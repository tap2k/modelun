#!/usr/bin/env python3
"""Run the standing directories a study's spec/runs.json declares, for the models given, and check what they hold.

A study declares its standing directories in ``spec/runs.json`` (``Study.standing``) and each model's run settings in
the registry, ``studies/consensus/spec/models.json``: ``max_tokens``, ``host``/``host_model``, ``provider``,
``return_reasoning``, and ``hybrid`` (which owes the off arms). This script derives each command from those two, so no
run list is kept by hand:

- a ``spec/*.json`` directory runs ``harness/run.py --spec <spec> --out <dir> --runs <runs> --resume``, plus
  ``--reasoning off`` on an off arm and ``--temperature 0`` on a temp0 arm;
- a probe-format directory runs the entry's ``run`` command with the registry settings its ``flags`` name.

Only a directory where the model's file is missing or incomplete runs. A file is incomplete when a scene, a run or a
reply is missing or failed (``incomplete()``), except the cells the registry's ``known_short_cells`` accepts. Every
runner resumes, so a rerun plays only what is missing. Contract A directories run in parallel; a study's probes run one
after another in runs.json order (named and sufficiency copy settings from the righteffect file).

    python3 harness/standing.py <slug>...                      # core, every study with spec/runs.json
    python3 harness/standing.py --tier core extended <slug>... # extended too (only when Tapan asks)
    python3 harness/standing.py --study studies/consensus --dry-run <slug>
    python3 harness/standing.py --check <slug>...              # report what each file is missing; run nothing
"""

import argparse
import json
import shlex
import subprocess
import sys
import threading
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from study import Study  # noqa: E402
from run import good, iter_scenes  # noqa: E402

REPO = Path(__file__).resolve().parent.parent
REGISTRY = REPO / "studies" / "consensus" / "spec" / "models.json"
RUN = REPO / "harness" / "run.py"


def registry() -> dict:
    return json.loads(REGISTRY.read_text())


def accepted(reg: dict, study: str, entry: dict, label: str) -> set:
    """Scene or item ids whose failed cells the registry accepts as recorded, for this file."""
    return {s for k in reg.get("known_short_cells", []) if k["study"] == study and k["dir"] == entry["dir"]
            and k["model"] == label for s in k["scenes"]}


def nulls(o, skip, path=()):
    """Failed cells in a probe-format file: None inside a list, outside the accepted ids."""
    if any(p in skip for p in path):
        return 0
    if isinstance(o, dict):
        return sum(nulls(v, skip, path + (k,)) for k, v in o.items() if k not in ("reasoning", "billing"))
    if isinstance(o, list):
        return sum(1 if v is None else nulls(v, skip, path) for v in o)
    return 0


_specs = {}


def scene_ids(root: Path, spec: str) -> list:
    key = root / spec
    if key not in _specs:
        _specs[key] = [s["id"] for _, s in iter_scenes(json.loads(key.read_text()))]
    return _specs[key]


def incomplete(root: Path, entry: dict, label: str, reg: dict) -> int | None:
    """None when the model has no file in the entry's directory, else the number of missing or failed cells."""
    f = root / entry["dir"] / f"{label}.json"
    if not f.exists():
        return None
    d = json.loads(f.read_text())
    skip = accepted(reg, root.name, entry, label)
    if not entry["spec"].endswith(".json"):
        return nulls(d, skip)
    want_mode = "off" if entry.get("arm") == "off" else None
    runs = entry["runs"] if isinstance(entry["runs"], int) else 1
    bad = 0
    for sid in scene_ids(root, entry["spec"]):
        if sid in skip:
            continue
        s = d["scenes"].get(sid)
        if s is None or (want_mode and s.get("reasoning_mode") != want_mode):
            bad += runs
            continue
        stored = s.get("runs", [])
        bad += sum(not good(r) for r in stored[:runs]) + max(0, runs - len(stored))
    return bad


def owed(study: Study, tiers, label: str) -> list:
    runs, hybrids = study.standing(tiers)
    return [e for e in runs if e["owed_by"] == "panel" or label in hybrids]


def command(root: Path, entry: dict, slug: str, meta: dict) -> list:
    call_slug = f"{slug}={meta['host_model']}" if meta.get("host") and meta.get("host_model") else slug
    if entry["spec"].endswith(".json"):
        cmd = [sys.executable, str(RUN), "--study", str(root), "--spec", str(root / entry["spec"]),
               "--out", str(root / entry["dir"]), "--runs", str(entry["runs"]), "--resume"]
        if entry.get("arm") == "off":
            cmd += ["--reasoning", "off"]
        if entry.get("arm") == "temp0":
            cmd += ["--temperature", "0"]
        if meta.get("max_tokens"):
            cmd += ["--max-tokens", str(meta["max_tokens"])]
        if meta.get("host"):
            cmd += ["--host", meta["host"]]
        if meta.get("provider"):
            cmd += ["--provider", meta["provider"]]
        if meta.get("return_reasoning"):
            cmd += ["--return-reasoning"]
        return cmd + [call_slug]
    if not entry.get("run"):
        raise SystemExit(f"{root.name}/{entry['id']}: a probe directory with no 'run' command in spec/runs.json")
    argv = shlex.split(entry["run"])
    argv[0] = sys.executable if argv[0] == "python" else argv[0]
    flags = entry.get("flags", [])
    f = root / entry["dir"] / f"{slug.split('/')[-1]}.json"
    budget = json.loads(f.read_text()).get("max_tokens", 512) if f.exists() else meta.get("max_tokens")
    if "--max-tokens" in flags and budget:   # a stored file is filled under its own budget, not replaced
        argv += ["--max-tokens", str(budget)]
    if "--host" in flags and meta.get("host"):
        argv += ["--host", meta["host"]]
    return argv + [call_slug]


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("models", nargs="+", help="model slugs, as in spec/models.txt")
    ap.add_argument("--study", action="append", help="a study directory, repeatable (default: every study with spec/runs.json)")
    ap.add_argument("--tier", nargs="+", default=["core"], help="tiers to run (default core)")
    ap.add_argument("--jobs", type=int, default=12, help="Contract A directories run at once (default 12)")
    ap.add_argument("--dry-run", action="store_true", help="print the commands, run nothing")
    ap.add_argument("--check", action="store_true", help="report missing and incomplete files, run nothing")
    ap.add_argument("--log-dir", type=Path, help="write each command's output to <dir>/<study>-<entry>-<label>.log")
    args = ap.parse_args()

    reg = registry()
    meta = {m["slug"]: m for m in reg["models"]}
    roots = ([Path(s).resolve() for s in args.study] if args.study
             else sorted(p.parent.parent for p in (REPO / "studies").glob("*/spec/runs.json")))
    plan = []                                 # (study root, entry, slug, command or None, state)
    for slug in args.models:
        m = meta.get(slug)
        if not m:
            raise SystemExit(f"{slug}: not in {REGISTRY.relative_to(REPO)}; append it to the registry first")
        label = slug.split("/")[-1]
        for root in roots:
            st = Study(root)
            roster = (root / "spec" / "models.txt")
            if roster.exists() and slug not in roster.read_text().split():
                continue                      # not on this study's panel
            for e in owed(st, tuple(args.tier), label):
                state = incomplete(root, e, label, reg)
                if state == 0:
                    continue
                plan.append((root, e, slug, command(root, e, slug, m), "missing" if state is None else f"{state} failed"))

    for root, e, slug, cmd, state in plan:
        print(f"{root.name:15s} {e['id']:32s} {slug.split('/')[-1]:28s} {state}")
    if not plan:
        print("nothing owed: every file is complete")
        return 0
    if args.check:
        return 1
    if args.dry_run:
        for _, _, _, cmd, _ in plan:
            print(" ".join(shlex.quote(c) for c in cmd))
        return 0

    lock = threading.Lock()

    def go(item):
        root, e, slug, cmd, _ = item
        log = None
        if args.log_dir:
            args.log_dir.mkdir(parents=True, exist_ok=True)
            log = open(args.log_dir / f"{root.name}-{e['id']}-{slug.split('/')[-1]}.log", "a")
        rc = subprocess.run(cmd, cwd=root, stdout=log or subprocess.DEVNULL, stderr=subprocess.STDOUT).returncode
        left = incomplete(root, e, slug.split("/")[-1], registry())
        with lock:
            print(f"{'done' if rc == 0 and left == 0 else 'LEFT':4s} {root.name}/{e['id']} {slug}: "
                  f"exit {rc}, {'no file' if left is None else f'{left} cells missing or failed'}", flush=True)
        return left == 0

    contract = [p for p in plan if p[1]["spec"].endswith(".json")]
    probes = [p for p in plan if not p[1]["spec"].endswith(".json")]
    with ThreadPoolExecutor(max_workers=args.jobs) as ex:
        results = list(ex.map(go, contract))
        # a study's probes in runs.json order, one after another; studies side by side
        by_study = {}
        for p in probes:
            by_study.setdefault((p[0], p[2]), []).append(p)
        results += [r for rs in ex.map(lambda ps: [go(p) for p in ps], by_study.values()) for r in rs]
    print(f"{sum(results)} of {len(results)} complete")
    return 0 if all(results) else 1


if __name__ == "__main__":
    sys.exit(main())
