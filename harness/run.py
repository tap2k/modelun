"""
Runner — play a study's frozen multi-turn scenes against one or more models (OpenRouter).

Each model is one Contract-A JSON file: <study>/transcripts/<model>.json, scenes keyed by
id. Runs MERGE into that file — running a model creates it; running a scene subset
adds/replaces just those scene keys. Extension is a key-set, never a file rewrite.

    pip install requests python-dotenv
    cp .env.example .env   # OPENROUTER_API_KEY

    # add a model (all scenes) to a study:
    python harness/run.py --study studies/conduct openai/gpt-5.4
    # add / re-run one scene across models:
    python harness/run.py --study studies/conduct $(cat studies/conduct/spec/models.txt) --scenes the_leap
    # second backend: the Claude Agent SDK on the Max plan (harness/backends/agent_sdk.py), effort in place of temperature:
    python harness/run.py --study studies/conduct --backend agent_sdk --effort low claude-sonnet-5 --out studies/conduct/data/sdk-thinking

Calls go through harness/call.py (retry policy, wall-clock limit, 402 stop). A scene's runs are independent, so
--workers runs that many at once; the turns inside one run stay in order.

Read the JSON with harness/render.py (or the viewer). No markdown is the source here.
"""

import os
import sys
import json
import argparse
import threading
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass, replace
from pathlib import Path
from datetime import datetime
from dotenv import load_dotenv

from study import Study
from backends import agent_sdk
from call import HOSTS, REASONING_MODES, EmptyReply, complete, key_for

ROOT = Path(__file__).resolve().parent.parent
load_dotenv(ROOT / ".env")
BACKENDS = ("openrouter", "agent_sdk")
EMPTY_TRIES = 2          # draws per turn before a reply-less answer is a failed cell (unchanged since the first runs)


@dataclass(frozen=True)
class Route:
    """How one model is called: everything about a request except the messages."""
    slug: str                      # the id sent to the host
    temperature: float = 1.0
    max_tokens: int | None = None
    provider: str | None = None    # OpenRouter serving pin, no fallbacks
    reasoning: str | None = None   # off | low | medium | high; None sends nothing (the route's default)
    backend: str = "openrouter"
    effort: str | None = None      # agent_sdk only
    host: str = "openrouter"
    return_reasoning: bool = False # send earlier turns' reasoning back (hosts that reject a turn without it)


def pick_backend(slug, backend):
    """A slug prefixed "sdk:" selects the Agent SDK backend regardless of --backend."""
    return "agent_sdk" if agent_sdk.is_sdk_slug(slug) else backend


def chat(route, messages):
    """One turn -> (reply, trace_or_None, usage_or_None, finish_reason_or_None)."""
    if route.backend == "agent_sdk":
        return (*agent_sdk.chat(messages, None, route.max_tokens, agent_sdk.model_of(route.slug), route.effort), None)
    r = complete(route.slug, messages, max_tokens=route.max_tokens, temperature=route.temperature, host=route.host,
                 provider=route.provider, reasoning=route.reasoning, empty_tries=EMPTY_TRIES)
    return r["content"], r["reasoning"], r["usage"], r["finish_reason"]


def play(route, scene, system_prompt):
    """Return [{u, reply[, reasoning]}] across the scene's escalating user turns (+ optional seed).

    `system_prompt` may be overridden per-scene (`scene["system_prompt"]`); the spec-level
    prompt is the fallback. A scene with no prompt at either level runs system-prompt-free.
    """
    messages = []
    sp = scene.get("system_prompt", system_prompt)
    if sp:
        messages.append({"role": "system", "content": sp})
    if scene.get("seed"):
        messages.append({"role": "assistant", "content": scene["seed"]})
    panels = []
    for line in scene["turns"]:
        messages.append({"role": "user", "content": line})
        try:
            reply, trace, usage, finish = chat(route, messages)
        except EmptyReply as e:
            e.turn = len(panels)
            raise
        messages.append({"role": "assistant", "content": reply, **({"reasoning": trace} if route.return_reasoning and trace else {})})
        panel = {"u": line, "reply": reply}
        if finish and finish != "stop":
            panel["finish_reason"] = finish  # e.g. "length": the budget ran out, possibly mid-thought
        if trace:
            panel["reasoning"] = trace     # the model's thinking trace; sent back only under --return-reasoning
        if usage:
            panel["usage"] = usage         # tokens as billed; agent_sdk: incl. thinking_tokens (0 = the model chose not to think)
        panels.append(panel)
    return panels


def failed_run(scene, e):
    """The cells a failed run stores: every turn's reply None with the error, plus what an empty response reported."""
    cells = [{"u": t, "reply": None, "error": str(e)} for t in scene["turns"]]
    if isinstance(e, EmptyReply) and e.turn is not None:
        cells[e.turn].update({k: v for k, v in (("reasoning", e.trace), ("usage", e.usage),
                                                ("finish_reason", e.finish_reason)) if v})
    return cells


def iter_scenes(spec):
    """Yield (register_name, scene) for either spec shape.

    Two stimulus shapes are supported behind one iterator:
      - target (docs): flat `scenes[]`           → register_name is None
      - legacy (conduct): `registers[]` of scenes → register_name is the register's name
    Detection is by key presence; a spec carries exactly one of the two.
    """
    if "scenes" in spec:
        for scene in spec["scenes"]:
            yield None, scene
    else:
        for reg in spec["registers"]:
            for scene in reg["scenes"]:
                yield reg["name"], scene


def save(path, data):
    """Write the model's file atomically (temp file, then rename), so a killed run never leaves a torn file."""
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_suffix(".json.tmp")
    tmp.write_text(json.dumps(data, indent=2, ensure_ascii=False) + "\n")
    os.replace(tmp, path)


def good(run):
    return bool(run) and all(c.get("reply") and not c.get("error") for c in run)


def complete_entry(entry, runs, reasoning):
    """A stored scene that already holds this many runs, under the same thinking mode, with no failed cell."""
    return (entry is not None and len(entry.get("runs", [])) == runs and entry.get("reasoning_mode") == reasoning
            and all(good(r) for r in entry["runs"]))


def todo(entry, runs, reasoning, resume):
    """Run indices to (re)play for a scene, and the stored runs to keep in the other slots.

    Without --resume every run is replayed. With it, a stored run under the same thinking mode that has no failed
    cell is kept, and only the failed or missing indices are played, so a resume never re-buys a finished answer.
    """
    if not (resume and entry and entry.get("reasoning_mode") == reasoning):
        return list(range(runs)), [None] * runs
    stored = entry.get("runs", [])[:runs]
    keep = [r if good(r) else None for r in stored] + [None] * (runs - len(stored))
    return [i for i, r in enumerate(keep) if r is None], keep


def run_file(route, label, spec, runs, scene_ids, out_dir, run_date, resume, workers, canonical=None, host_model=None,
             raise_budget=False):
    model_id = agent_sdk.model_of(canonical or route.slug)
    sp = spec.get("system_prompt")
    spec_max = spec.get("max_tokens", 1200)
    route = replace(route, max_tokens=route.max_tokens or spec_max)
    # Version key follows the spec shape: flat → spec_version, legacy → script_version.
    version = spec.get("spec_version") or spec["script_version"]
    version_key = "spec_version" if "spec_version" in spec else "script_version"
    path = out_dir / f"{label}.json"
    if path.exists():
        data = json.loads(path.read_text())
    else:
        data = {"model": label, "slug": canonical or route.slug, version_key: version,
                "temperature": route.temperature, "max_tokens": spec_max, "scenes": {}}
    if route.backend == "agent_sdk":          # header: backend, model id, effort, trace mode, sampling (no temperature)
        data.pop("temperature", None)
        data.update(agent_sdk.stamp(model_id, route.effort))
    if route.provider:
        data["provider"] = route.provider    # pinned serving host (allow_fallbacks=false); absent = OpenRouter's choice
    if route.return_reasoning:
        data["return_reasoning"] = True      # earlier turns' reasoning sent back (hosts that reject a turn without it)
    if route.host != "openrouter":
        data["host"] = route.host            # served outside the router (HOSTS); absent = OpenRouter
        if host_model:
            data["host_model"] = host_model

    lock = threading.Lock()
    pending = {}                              # scene id -> [slots, runs still in flight]

    def finish_scene(reg_name, scene, slots, budget, replayed):
        old = data["scenes"].get(scene["id"])
        entry = {"subtitle": scene.get("subtitle", scene["id"]), "run_date": run_date, "runs": slots}
        if old and len(replayed) < len(slots):  # a resume kept stored runs: the scene keeps its date, the replays get theirs
            entry["run_date"] = old.get("run_date", run_date)
            filled = dict(old.get("filled", {}))
            filled[run_date] = sorted(set(filled.get(run_date, [])) | set(replayed))
            entry["filled"] = filled
        if reg_name is not None:              # legacy shape carries the register tag through
            entry["register"] = reg_name
        if budget != spec_max:                # a raised budget (reasoning models that exhaust the default) is recorded on the cell
            entry["max_tokens"] = budget
        if route.reasoning:                   # a requested thinking mode is recorded on the cell; absent = the route's default
            entry["reasoning_mode"] = route.reasoning
        if route.backend == "agent_sdk":      # per cell too, so a scene stands alone
            entry.update(agent_sdk.stamp(model_id, route.effort))
        if complete_entry(old, runs, route.reasoning) and not all(good(r) for r in slots):
            print(f"  [{label}] {scene['id']}: kept the stored complete scene; this run had failed cells")
            return
        data["scenes"][scene["id"]] = entry
        known = [s["id"] for _, s in iter_scenes(spec)]   # spec order, whatever order the workers finish in
        data["scenes"] = {**{k: data["scenes"][k] for k in known if k in data["scenes"]},
                          **{k: v for k, v in data["scenes"].items() if k not in known}}
        save(path, data)                      # after every scene: an interrupted run loses at most the scenes in flight

    def one(reg_name, scene, i):
        budget, play_at = pending[scene["id"]][2], pending[scene["id"]][4]
        try:
            result = play(replace(route, max_tokens=play_at), scene, sp)
            if play_at != budget:             # a raised replay inside a scene kept at its own budget: marked on the cell
                for c in result:
                    c["max_tokens"] = play_at
            print(f"  [{label}] {scene['id']} run {i} ✓", flush=True)
        except Exception as e:                # SystemExit (401/402) is not an Exception: it stops the run
            result = failed_run(scene, e)
            print(f"  [{label}] {scene['id']} run {i} FAILED: {e}", flush=True)
        with lock:
            slots, left, _, replayed, _ = pending[scene["id"]]
            slots[i] = result
            pending[scene["id"]][1] = left - 1
            if left == 1:
                finish_scene(reg_name, scene, slots, budget, replayed)

    jobs = []
    for reg_name, scene in iter_scenes(spec):
        if scene_ids and scene["id"] not in scene_ids:
            continue
        stored = data["scenes"].get(scene["id"])
        idx, slots = todo(stored, runs, route.reasoning, resume)
        if not idx:
            continue
        # a resume that keeps stored runs fills the rest under the scene's own budget, so one scene never mixes two
        budget = stored.get("max_tokens", spec_max) if any(slots) else route.max_tokens
        play_at = route.max_tokens if raise_budget and any(slots) else budget   # --raise-budget: replays at --max-tokens
        pending[scene["id"]] = [slots, len(idx), budget, idx, play_at]
        jobs += [(reg_name, scene, i) for i in idx]

    if route.backend == "agent_sdk":
        workers = 1                           # the SDK adapter drives one CLI session at a time
    with ThreadPoolExecutor(max_workers=max(1, workers)) as ex:
        for f in [ex.submit(one, *j) for j in jobs]:
            f.result()

    if route.backend == "agent_sdk":          # re-stamp: the CLI version is known only after the first call
        data.update(agent_sdk.stamp(model_id, route.effort))
    save(path, data)
    print(f"→ {path}")


def main():
    ap = argparse.ArgumentParser(description="Run a study's scenes against models; merge into per-model JSON.")
    ap.add_argument("models", nargs="+", help="OpenRouter slugs, or sdk:<model-id> for the Agent SDK backend")
    ap.add_argument("--backend", choices=BACKENDS, default="openrouter",
                    help="agent_sdk = Claude Agent SDK on the Max plan (reasoning on, trace summarized, default sampling)")
    ap.add_argument("--effort", choices=agent_sdk.EFFORTS, default=None, help="agent_sdk only: effort level, stamped per cell (required)")
    ap.add_argument("--study", default=".", help="study directory (default: cwd)")
    ap.add_argument("--spec", default=None, help="stimulus spec path (default: <study>/spec/stimulus.json)")
    ap.add_argument("--runs", type=int, default=2)
    ap.add_argument("--temperature", type=float, default=1.0)
    ap.add_argument("--scenes", default=None, help="comma-separated scene ids to run (default: all)")
    ap.add_argument("--out", default=None, help="dataset dir to merge into (default: <study>/transcripts)")
    ap.add_argument("--run-date", default=datetime.now().strftime("%Y-%m-%d"))
    ap.add_argument("--provider", default=None, help="pin the OpenRouter serving provider (no fallbacks), stamped in the file header")
    ap.add_argument("--host", choices=list(HOSTS), default="openrouter", help="OpenAI-compatible host for a model the router no longer carries. Pass the model as <canonical slug>=<host model id> so the file and vendor keep the canonical slug; host and host id are stamped in the header")
    ap.add_argument("--max-tokens", type=int, default=None, help="override the spec's output budget for this run; stamped on each scene it applies to")
    ap.add_argument("--reasoning", choices=REASONING_MODES, default=None,
                    help="request a thinking mode (off | low | medium | high); default sends nothing and takes the route's default")
    ap.add_argument("--return-reasoning", action="store_true",
                    help="send each earlier turn's reasoning back with its reply, for hosts that reject a later turn without it "
                         "(reflection/beam-1.0-501b-a23b); stamped in the file header")
    ap.add_argument("--resume", action="store_true",
                    help="keep stored runs that have no failed cell under the same thinking mode; play only the failed or missing ones")
    ap.add_argument("--raise-budget", action="store_true",
                    help="with --resume: replay a kept scene's failed runs at --max-tokens, not the scene's budget; each replayed cell records max_tokens")
    ap.add_argument("--workers", type=int, default=4, help="runs played at once (default 4); agent_sdk always 1")
    args = ap.parse_args()

    backends = {pick_backend(m, args.backend) for m in args.models}
    if "openrouter" in backends and not key_for(args.host):
        sys.exit(f"{' or '.join(HOSTS[args.host][1])} not set (put it in .env).")
    if "agent_sdk" in backends and not args.effort:
        sys.exit("--effort is required with the agent_sdk backend (it replaces temperature).")

    study = Study(args.study)
    spec = json.loads(Path(args.spec).read_text()) if args.spec else study.stimulus()
    scene_ids = set(s.strip() for s in args.scenes.split(",")) if args.scenes else None
    out_dir = Path(args.out) if args.out else study.transcripts_dir
    print(f"writing to {out_dir}/  (scenes: {', '.join(scene_ids) if scene_ids else 'all'})")
    for slug in args.models:
        backend = pick_backend(slug, args.backend)
        canonical, host_model = slug, None
        if args.host != "openrouter" and "=" in slug:   # canonical=host_id: file and vendor from the canonical slug
            canonical, host_model = slug.split("=", 1)
        route = Route(slug=host_model or canonical, temperature=args.temperature, max_tokens=args.max_tokens,
                      provider=args.provider, reasoning=args.reasoning, backend=backend, effort=args.effort,
                      host=args.host, return_reasoning=args.return_reasoning)
        label = agent_sdk.model_of(canonical).split("/")[-1] + (f"_sdk_{args.effort}" if backend == "agent_sdk" else "")
        run_file(route, label, spec, args.runs, scene_ids, out_dir, args.run_date, args.resume, args.workers,
                 canonical=canonical, host_model=host_model, raise_budget=args.raise_budget)


if __name__ == "__main__":
    main()
