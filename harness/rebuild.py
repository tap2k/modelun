#!/usr/bin/env python3
"""Regenerate a study's analyses and views after new runs, from the steps the study declares.

A study lists its steps in ``spec/rebuild.json``: ``{"steps": ["python analyze.py --battery {analyze}", ...]}``.
Each step runs from the study directory with this interpreter standing in for ``python``. A step containing
``{analyze}`` runs once per battery named by an ``analyze`` key in the study's ``spec/runs.json``. A failing step
stops the rebuild. Analyses also rewrite tracked files under ``paper*/gen/``; those are restored afterwards unless
``--keep-paper`` (a paper being revised).

    python3 harness/rebuild.py                        # every study with spec/rebuild.json, in the order below
    python3 harness/rebuild.py --study studies/consensus
    python3 harness/rebuild.py --dry-run
"""

import argparse
import datetime as dt
import json
import shlex
import subprocess
import sys
from pathlib import Path

REPO = Path(__file__).resolve().parent.parent
# cross-instrument reads the others' outputs, so it goes last
ORDER = ["consensus", "language", "suggestibility", "cross-instrument"]


def batteries(root: Path) -> list[str]:
    f = root / "spec" / "runs.json"
    if not f.exists():
        return []
    out = []
    for e in json.loads(f.read_text())["runs"]:
        a = e.get("analyze") or []
        for b in [a] if isinstance(a, str) else a:
            if b not in out:
                out.append(b)
    return out


def steps(root: Path) -> list[str]:
    spec = json.loads((root / "spec" / "rebuild.json").read_text())
    out = []
    for s in spec["steps"]:
        s = s.replace("{date}", dt.date.today().isoformat())
        out += [s.replace("{analyze}", b) for b in batteries(root)] if "{analyze}" in s else [s]
    return out


def run(root: Path, dry: bool) -> None:
    for s in steps(root):
        argv = shlex.split(s)
        if argv[0] == "python":
            argv[0] = sys.executable
        print(f"### {root.name}: {s}", flush=True)
        if dry:
            continue
        out = None
        if ">" in argv:                       # "cmd > file": the one redirect a step may use
            i = argv.index(">")
            out, argv = root / argv[i + 1], argv[:i]
        with open(out, "w") if out else open("/dev/null", "w") as sink:
            r = subprocess.run(argv, cwd=root, stdout=sink if out else None)
        if r.returncode:
            raise SystemExit(f"{root.name}: step failed ({r.returncode}): {s}")


def restore_paper() -> None:
    changed = subprocess.run(["git", "diff", "--name-only", "--", ":(glob)studies/*/paper*/gen/**"],
                             cwd=REPO, capture_output=True, text=True).stdout.split()
    if changed:
        subprocess.run(["git", "checkout", "--", *changed], cwd=REPO, check=True)
        print(f"restored {len(changed)} paper/gen files")


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--study", nargs="*", help="study directories (default: every study with spec/rebuild.json)")
    ap.add_argument("--dry-run", action="store_true", help="print the steps, run nothing")
    ap.add_argument("--keep-paper", action="store_true", help="keep the analyses' paper*/gen/ rewrites")
    args = ap.parse_args()
    found = {p.parent.parent.name: p.parent.parent for p in (REPO / "studies").glob("*/spec/rebuild.json")}
    roots = ([Path(s).resolve() for s in args.study] if args.study
             else [found[n] for n in ORDER if n in found] + [r for n, r in sorted(found.items()) if n not in ORDER])
    try:
        for root in roots:
            run(root, args.dry_run)
    finally:
        if not (args.dry_run or args.keep_paper):
            restore_paper()
    return 0


if __name__ == "__main__":
    sys.exit(main())
