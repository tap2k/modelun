#!/usr/bin/env python3
"""What one model costs to run, per study.

The recurring decision is per model: a release appears, and the question is what
it costs to put it through the battery. So the unit here is one model, and any
panel figure is that number summed.

A study's token requirement is a property of the study, not something to
recompute per run. The stimulus is frozen, so its prompt tokens are fixed; reply
length varies by model, so the completion figure is a measured median. Both live
in ``studies/<name>/spec/tokens.json``, written by ``--measure`` and read by
everything else. Re-measure when a standing spec's version bumps, and not otherwise.

    python3 harness/cost.py --measure                  # (re)write every tokens.json
    python3 harness/cost.py openai/gpt-6-astra         # one model, whole battery
    python3 harness/cost.py --panel consensus --top 15
    python3 harness/cost.py --study conduct --panel conduct
"""

import argparse
import datetime as dt
import json
import statistics
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from study import Study  # noqa: E402
from panel_gap import fetch_catalog, panels  # noqa: E402

REPO = Path(__file__).resolve().parent.parent

# The battery is whatever each study's spec/runs.json marks ``tier: core``
# (``Study.standing``); ``--extended`` adds the extended tier, which runs on
# request. A study without that file is not in the battery, so enrolling one stays a decision someone writes down. Directories
# owed only by hybrids (the off arms) are left out of the price; a hybrid runs
# them too, at about the served cost again.
def usd(usage: dict) -> float:
    """Dollars for one call from OpenRouter's usage block: its cost, plus the upstream cost when the call ran on our
    own key (BYOK), where OpenRouter's own figure is only its fee."""
    byok = ((usage.get("cost_details") or {}).get("upstream_inference_cost") or 0) if usage.get("is_byok") else 0
    return (usage.get("cost") or 0) + byok


def studies(tiers=("core",)) -> dict[str, list[dict]]:
    """Study -> its standing entries at these tiers owed by every panel model."""
    out = {}
    for f in sorted((REPO / "studies").glob("*/spec/runs.json")):
        runs = [e for e in Study(f.parent.parent).standing(tiers)[0] if e["owed_by"] == "panel"]
        if runs:
            out[f.parent.parent.name] = runs
    return out


def spec_version(study: str, spec: str) -> str | None:
    """A standing entry's frozen-stimulus version: its spec file's spec_version or script_version. A probe's spec is
    its script, which carries no version, so it returns None and is trusted."""
    f = REPO / "studies" / study / spec
    if f.suffix != ".json" or not f.exists():
        return None
    d = json.loads(f.read_text())
    return d.get("script_version") or d.get("spec_version")


def price(entry: dict) -> tuple[float, float]:
    p = entry.get("pricing", {})
    return float(p.get("prompt") or 0), float(p.get("completion") or 0)


def tokens_path(study: str) -> Path:
    return REPO / "studies" / study / "spec" / "tokens.json"


# ---------------------------------------------------------------- measuring

def system_prompt_chars(study: str, spec: str) -> int:
    f = REPO / "studies" / study / spec
    if f.suffix == ".json" and f.exists():
        return len(json.loads(f.read_text()).get("system_prompt") or "")
    return 0


def usage_blocks(o):
    """Every usage block in a probe-format file (contested_assert keeps one per cell)."""
    if isinstance(o, dict):
        if isinstance(o.get("usage"), dict):
            yield o["usage"]
        for k, v in o.items():
            if k != "usage":
                yield from usage_blocks(v)
    elif isinstance(o, list):
        for v in o:
            yield from usage_blocks(v)


def measure_one(path: Path, system_chars: int, cpt: float) -> tuple[float, float]:
    """(prompt, completion) tokens for one model's full run of a directory.

    Contract A: billed tokens where a turn carries usage, else characters / cpt. A turn resends the conversation so
    far, so an n-turn scene's prompt is the running prefix summed over its turns. Probe format: the file's billing
    total (every answered attempt), else the sum of its usage blocks.
    """
    doc = json.loads(path.read_text())
    if "scenes" not in doc:
        if doc.get("billing"):
            return doc["billing"].get("prompt_tokens", 0), doc["billing"].get("completion_tokens", 0)
        us = list(usage_blocks(doc))
        return sum(u.get("prompt_tokens") or 0 for u in us), sum(u.get("completion_tokens") or 0 for u in us)
    scenes = doc["scenes"]
    scenes = scenes.values() if isinstance(scenes, dict) else scenes
    prompt = completion = 0.0
    for scene in scenes:
        for run in scene.get("runs", []):
            prefix = system_chars
            for turn in run:
                prefix += len(turn.get("u", ""))
                u = turn.get("usage") or {}
                prompt += u["prompt_tokens"] if u.get("prompt_tokens") else prefix / cpt
                reply = len(turn.get("reply") or "")
                completion += u["completion_tokens"] if u.get("completion_tokens") else reply / cpt  # billed includes reasoning
                prefix += reply
    return prompt, completion


def measure(cpt: float, names: list[str], tiers: tuple) -> None:
    """Sum, over a study's standing directories, the median model's tokens in each.

    A directory with no usable token record (probe files from before billing was recorded) is named in the file
    as not priced rather than counted as free.
    """
    found = studies(tiers)
    for study in names:
        pt = ct = lo = hi = 0.0
        priced, unpriced, versions, n = [], [], {}, 0
        for e in found[study]:
            files = sorted((REPO / "studies" / study / e["dir"]).glob("*.json"))
            sysc = system_prompt_chars(study, e["spec"])
            m = [s for s in (measure_one(f, sysc, cpt) for f in files) if s[0] > 0 and s[1] > 0]
            if not m:
                unpriced.append(e["dir"])
                continue
            pt += statistics.median(s[0] for s in m)
            ct += statistics.median(s[1] for s in m)
            lo += min(s[1] for s in m)
            hi += max(s[1] for s in m)
            priced.append(e["dir"])
            versions[e["id"]] = spec_version(study, e["spec"])
            n = max(n, len(m))
        if not priced:
            print(f"{study}: no standing directory holds Contract A transcripts, "
                  f"not written", file=sys.stderr)
            continue
        out = {
            "note": "Token cost of one model through this study's standing directories "
                    "(spec/runs.json, served arm, tiers in 'tiers'): the median model's billed prompt and completion "
                    "tokens per directory (reasoning included; characters / chars_per_token where a turn has no usage), "
                    "summed. Re-measure when a spec version in 'spec_versions' bumps or a standing directory is added.",
            "spec_versions": versions,
            "tiers": list(tiers),
            "prompt_tokens": round(pt),
            "completion_tokens": round(ct),
            "completion_spread": [round(lo), round(hi)],
            "priced": priced,
            "not_priced": unpriced,
            "measured": {"date": dt.date.today().isoformat(),
                         "models": n, "chars_per_token": cpt},
        }
        tokens_path(study).write_text(json.dumps(out, indent=1) + "\n")
        print(f"{study:16s} {out['prompt_tokens']:>8,}p {out['completion_tokens']:>7,}c"
              f"   {len(priced)} dirs priced, {len(unpriced)} not"
              f" -> {tokens_path(study).relative_to(REPO)}")


# ------------------------------------------------------------------ pricing

def load_shapes(names: list[str], tiers: tuple) -> dict[str, tuple[int, int]]:
    """Stored token shapes, refusing any that no longer match the stimulus.

    A stale tokens.json is worse than a missing one: it prices a study that has
    since changed, silently and plausibly. So a version mismatch is an error
    telling you to re-measure, never a warning you can read past.
    """
    out, stale = {}, []
    entries = studies(tiers)
    for s in names:
        f = tokens_path(s)
        if not f.exists():
            print(f"{s}: no spec/tokens.json — run --measure", file=sys.stderr)
            continue
        d = json.loads(f.read_text())
        if d.get("tiers") != list(tiers):
            stale.append(f"{s} (measured for tiers {d.get('tiers')}, pricing {list(tiers)})")
            continue
        was = d.get("spec_versions")
        now = {e["id"]: spec_version(s, e["spec"]) for e in entries.get(s, []) if e["dir"] in d.get("priced", [])}
        if was is None or any(was.get(k) != v for k, v in now.items()):
            stale.append(f"{s} (spec versions {was} measured, now {now})")
            continue
        out[s] = (d["prompt_tokens"], d["completion_tokens"])
    if stale:
        raise SystemExit("stale spec/tokens.json — re-run --measure for:\n  "
                         + "\n  ".join(stale))
    return out


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("models", nargs="*", help="model slugs to price")
    ap.add_argument("--measure", action="store_true",
                    help="recompute spec/tokens.json from transcripts, then exit")
    ap.add_argument("--panel", help="price every model in this study's models.txt")
    ap.add_argument("--study", nargs="*", choices=sorted(f.parent.parent.name for f in (REPO / "studies").glob("*/spec/runs.json")),
                    help="limit the battery to these studies")
    ap.add_argument("--top", type=int, help="show only the N most expensive")
    ap.add_argument("--chars-per-token", type=float, default=4.0)
    ap.add_argument("--extended", action="store_true", help="include the extended tier (run on request)")
    ap.add_argument("--cache", type=Path, help="read/write the catalog JSON here (as panel_gap.py --cache)")
    args = ap.parse_args()
    tiers = ("core", "extended") if args.extended else ("core",)
    found = studies(tiers)
    battery = [s for s in (args.study or sorted(found)) if s in found]
    if args.measure:
        measure(args.chars_per_token, battery, tiers)
        return 0

    shp = load_shapes(battery, tiers)
    if not shp:
        return 1
    battery = [s for s in battery if s in shp]

    if args.panel and args.panel not in panels([args.panel]):
        raise SystemExit(f"no panel file for {args.panel}")
    slugs = list(args.models) + (sorted(panels([args.panel])[args.panel]) if args.panel else [])
    if not slugs:
        raise SystemExit("give model slugs, or --panel <study>, or --measure")

    catalog = fetch_catalog(args.cache)
    print("battery, tokens per model (from each study's spec/tokens.json):")
    for s in battery:
        print(f"  {s:16s} {shp[s][0]:9,} prompt  {shp[s][1]:8,} completion")

    rows, missing = [], []
    for m in dict.fromkeys(slugs):
        e = catalog.get(m)
        if not e:
            missing.append(m)
            continue
        pr, co = price(e)
        per = {s: shp[s][0] * pr + shp[s][1] * co for s in battery}
        rows.append((sum(per.values()), m, per))
    rows.sort(reverse=True)

    shown = rows[:args.top] if args.top else rows
    head = "".join(f"{s[:9]:>10}" for s in battery)
    print(f"\n{'model':38s}{head}{'TOTAL':>10}")
    for total, m, per in shown:
        print(f"{m:38s}" + "".join(f"{per[s]:10.4f}" for s in battery) + f"{total:10.4f}")

    if rows:
        t = [r[0] for r in rows]
        print(f"\n{len(rows)} models priced"
              + (f", showing {len(shown)}" if args.top else "")
              + f"\n  one model: median ${statistics.median(t):.4f}, "
                f"mean ${statistics.mean(t):.4f}, max ${max(t):.4f}"
                f"\n  all of them, one sweep: ${sum(t):.2f}")
    if missing:
        print(f"\nnot in the catalog ({len(missing)}): {', '.join(sorted(missing))}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
