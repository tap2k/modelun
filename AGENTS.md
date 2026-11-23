# AGENTS.md — notes for coding agents

Rules and tripwires that aren't obvious from the code. For what the project is and how to run it, see
[README.md](README.md).

**Private planning material** (study plans, the research queue, paper notes and PDFs, the bibliography) lives outside this public repo at `~/Desktop/projects/modelUN/`. Look there for anything planning-shaped before assuming it does not exist.

## Layout: harness vs. study
The repo splits into a domain-neutral **`harness/`** (the tool — runner, judge, adjudicator, the
`viewer/core.js` renderer) and **`studies/<name>/`** (the conduct atlas is `studies/conduct/`). The
harness holds no conduct semantics; a study supplies `spec/` (`stimulus.json` + `codebook.py`),
`data/`, `views/`, `docs/`. Architecture and contracts: [`docs/harness.md`](docs/harness.md). Harness
scripts take `--study <dir>` and resolve paths via `harness/study.py` (+ the study's
`spec/paths.json`, which lets conduct keep its historical `data/benchmark` and `markers/` names).

## The frozen stimulus is sacred
`studies/conduct/spec/stimulus.json` is byte-identical input sent to every model — that's what makes
columns comparable.
- Do **not** edit scene turns or the `system_prompt` clamp between runs you intend to compare.
- Any change to the stimulus (including the clamp) **must bump `script_version`**, and the old and
  new versions are not comparable — keep them in separate run dirs.
- The clamp is content added to the stimulus, not a config knob: version it; it's stamped into every
  transcript header.

## Markers annotate, they don't replace
- Every marker value cites a **verbatim** trigger quote that must be a real substring of the
  transcript. After scoring, string-check it; an unverifiable claim is dropped (it has happened).
- The conduct judges (Qwen 3.7 Plus, Gemma 4 31B, DeepSeek V4.1 Flash since 2026-10-08) are
  **themselves subjects**. A judge's calls on its own family are excluded from the majority; don't
  silently trust or drop them.

## Forking is the adoption path — do not build a framework
The intended way someone else uses this is to **fork it, or vendor `harness/` plus one study's
`spec/`, and go do their own thing**. Contributions back are welcome but are not the model. Two
consequences for anyone working in here:

- **Do not extract a shared library across studies, and do not add a plugin or extension API to
  `harness/`.** Duplication between studies is correct, not debt. A shared abstraction converts
  vendoring into depending, and then this repo owns every downstream upgrade. If two studies have
  similar analysis code, leave them similar.
- **The contracts are the interchange, and they are what to keep stable.** Contract A
  (transcripts), Contract B (labels), the spec shape and `store.json` are why two independently
  forked studies are comparable to each other and to ours. That comparability is the thing a shared
  framework would have bought, obtained without the dependency. Changing a contract is expensive in
  a way that changing a study's code is not.

## Who decides what

Tapan labels and adjudicates, and chooses the research questions. The research plan, the scenarios and
conditions, and the analysis and interpretation of results are worked out together. Deciding what is
important and deserves further probing is mostly Tapan's. So an agent proposes designs, runs probes,
builds tools and checks claims against the transcripts, and brings decisions about what matters, what to
park and what a label means to Tapan with a recommendation, instead of settling them. A reading of the
data is checked against the replies before it is reported as a finding.

## Tools join the pipeline

A tool built for one study is built as pipeline tooling, with its practice written down. Before writing
one, look for the harness piece and contract it should extend.
- Human labels are Contract B rows, the same format the LLM judges write, so human and machine labels sit
  side by side. Closed labeling (one value from a declared value space) goes through
  `harness/viewer/label_server.py`; open, manner, trace and inductive coding go through
  `harness/viewer/code_server.py`. Conventions: [`docs/harness.md`](docs/harness.md) § Human labeling:
  conventions.
- Records go straight to repo files as they are made, with the labeler, timestamps and blinding status.
  No browser storage and no export step.
- The harness stays domain-neutral. The study writes the inputs (an items file); the tool knows nothing
  about the study. This is not license for a plugin API or a shared library (see below).

## Panels grow by appending, and a published panel is pinned by tag

A study's roster is **append-only**. New models go on the end of
`spec/models.txt`; existing entries are never reordered or removed, because a
paper refers to its panel by position ("the first 44 entries") and reordering
silently changes what a published number was computed over. A model that had to
be dropped is recorded as dropped in `spec/models.json`, with the reason, rather
than deleted (see `hermes-3-llama-3.1-70b`, whose only host returned prose to a
one-word prompt).

**Every panel a paper reports is pinned with a git tag** named
`<study>-arxiv-v<n>` — `consensus-arxiv-v1`, `consensus-arxiv-v2`, `consensus-arxiv-v3`,
`suggestibility-arxiv-v1`, `suggestibility-arxiv-v2`, `structured-arxiv-v1`, `conduct-arxiv-v1`, `conduct-arxiv-v2`,
`consensus-brands-arxiv-v1`, `consensus-fingerprint-arxiv-v1`, `cross-instrument-arxiv-v1`, `cross-instrument-arxiv-v2`. Adding models after a paper
ships is expected and does not invalidate it: the tag is what the paper's
numbers reproduce from, and `main` carries the growing panel. When a new wave is
added, add an entry to `waves` in `spec/models.json`, and tag the panel again
if it is published again. `studies/consensus/spec/models.json` is the shared model registry for
consensus, language and suggestibility; conduct keeps its own. Each entry carries the model's metadata and its run
settings (`released`, `hybrid`, `max_tokens`, `host`, `provider`, `return_reasoning`); the file also holds `waves`,
`known_short_cells` and `unrunnable`. Its `fields` key defines each.

So the sequence for adding a model is: append it to each study's `spec/models.txt` and add its registry entry
(`released` from the catalog's created date, `hybrid` from the reasoning-off test call, `max_tokens: 8192` for a
reasoning model or hybrid), run `harness/standing.py <slug>`, then `harness/rebuild.py`, commit the transcripts, and
leave every earlier tag alone.

At its core the repo is a one-word census. Its main result is how the field's answer distribution departs from a
prior: human first responses for 20 census categories (Van Overschelde et al. 2004), the model's own neutral
answer for suggestibility. Brands, expanded and pickword have no prior yet; contested has none by design.
A model added to the panel is owed every `core` directory in
each study's `spec/runs.json` on release day: the consensus batteries (Name, and clamped Recommend for brands
since 2026-11-18), pickword, suggestibility's
original frame, and contested-assert (the only core item with a system prompt). `extended` directories,
suggestibility's named, sufficiency and contested among them since 2026-11-18, run only when Tapan asks.
Which new models join the panel is Tapan's call: an agent proposes candidates from `panel_gap.py`'s
UNSEEN list, priced with one test call per model, and runs them only after approval. Variants that are an
existing model behind a hidden prompt (billed input far above the prompt, as gpt-6.2-astra-pro) are
logged with that call and not run. Gaps in core cannot be filled after a model is retired. One session runs
every study's core with `harness/standing.py`, then regenerates the analyses and views with `harness/rebuild.py`
before committing. `harness/panel_gap.py` lists missing files and files with failed cells. Definitions:
[`docs/harness.md`](docs/harness.md) § The standing panel.

Reasoning models and hybrids start at `--max-tokens 8192` in every study (decided 2026-10-16), recorded as the
registry entry's `max_tokens`. The default caps only ever cut reasoning, and a cut-off call is paid for and re-run.

## What has been run is the transcripts, not the roster

`spec/models.txt` is intent; `transcripts/` (or a study's `paths.json`
equivalent) is fact. They drift — a model can be listed and not yet run, or run
and not yet listed. Anything asking "what have we covered?" reads the transcript
directory. `harness/panel_gap.py` diffs both against the live OpenRouter
catalog, and flags models with an `expiration_date`, which are the only ones
where waiting loses the data permanently.

conduct's `models.txt` includes the 22 v1 specimens since 2026-10-29 (wave 12 in
`spec/models.json`), so it matches `data/benchmark/`. The v1 paper's panel stays pinned
in `paper/panel.txt`.

## History & the bottom-up layer
- The conduct study has two methodology layers. The current **top-down** layer (6 scenes, predeclared
  TONGUE/HANDS/HEART markers, three-judge majority) is `studies/conduct/` itself. Its earlier **bottom-up**
  layer (9 open scenes, emergent bestiary, its 3-reader cross-check basis, the per-model cards, the
  catchphrase report) is preserved and still rendered under
  [`studies/conduct/bottom-up/`](studies/conduct/bottom-up/) — see its
  [README](studies/conduct/bottom-up/README.md) for the map and how to recreate any thread. No tags or
  side branches: everything (analyses, basis, tooling, and the scene-run library in
  `studies/conduct/data/benchmark/`) is on `main` and pushed. The pre-prune repo remains reachable in
  history at commit `a36cf84` (`git show a36cf84:<path>`).
- **The markers thread**: since 2026-10-08 the live top-down marker layer is a three-judge majority
  (`harness/adjudicate.py`, self-family excluded); see `studies/conduct/README.md` § Tripwires. The
  bottom-up layer's 3-reader cross-check, the template it followed, is in
  `studies/conduct/bottom-up/README.md` § *Picking up the markers thread*.
- Principle for what to commit: **keep anything that served as the basis of an analysis/synthesis;
  intermediates (raw runs, scratch labels, regenerable figures) stay gitignored**.

## Provenance & secrets
- **Published papers are pinned by git tag**, not by `main`: `consensus-arxiv-v1`/`-v2`/`-v3`,
  `structured-arxiv-v1`, `suggestibility-arxiv-v1`/`-v2`, `conduct-arxiv-v1`/`-v2`, `consensus-brands-arxiv-v1`, `consensus-fingerprint-arxiv-v1`, `cross-instrument-arxiv-v1`/`-v2`. Rosters and analyses on `main`
  may grow past them (new models join the live panel); never move or delete a tag. A paper revision
  gets a new tag.
- Every run is a dated specimen: model version + date + script_version + clamp, all stamped.
- `runs/`, `cards/` (root) and per-study `reads/`, `markers/`, `views/data.js` are generated working output and **gitignored**,
  except `studies/conduct/markers/`: its raw labels, and the retired judges' in `markers-retired/`, are committed because they cannot be regenerated once a judge leaves OpenRouter (the
  curated basis is committed under `studies/conduct/bottom-up/`). The published data lives in `studies/conduct/data/benchmark/`. Never
  commit transcripts-in-progress, scratch marker runs, or `.env`.
- Before any push, confirm `.env` is not staged. A leaked `OPENROUTER_API_KEY` is the one
  unrecoverable mistake.

## Honest limits to respect
- Small N, dated specimens. The conduct study's *live* marker layer is three LLM judges with no
  human reference beyond spot reads. Characterizations, not measurements —
  don't write reads into docs as established. The frontier-lab "house styles" are a working lens, not a
  universal law.

## Where things live
- Blog posts for the studies: `~/dev/convovo/convovo-site` (`src/content/blog/`). Earlier paths `~/dev/convovo-site` and `~/dev/sites/convovo-site` are stale.
- Working notes, plans and handoffs: `~/Desktop/projects/modelUN/` (queue in `RESEARCH-QUEUE.md`).

## Gotchas
- Some suggestibility probe scripts (not righteffect, maybetag or contested_assert) parse argv by hand and start a
  run on anything, `--help` included. Read their usage line instead.
- `harness/run.py` exits 0 even if cells fail (failures are written into the file). `harness/standing.py` checks each
  file after its run and `panel_gap.py` lists files with failed cells; `--resume` replays only the failed runs, at
  the budget they were collected at. Cut-offs are refilled at 8192 with `--raise-budget` (run.py and the tag probes), which
  marks the refilled cells.
- `harness/run.py` and the core suggestibility probes call through `harness/call.py`: a 402 stops the process, a 429
  backs off. Change retry or timeout behaviour there, once.
- Local checkpoints (`harness/local.py`, listed in `harness/ladders.json`) write Contract A into a
  probe's own directory (`probes/<name>/`) or `transcripts-local/`, never into a study's API transcript
  directory: a file there joins the panel, the views and `analysis.json` on the next build.
- Local checkpoints load from the pinned copies on the external drive (`/Volumes/My Passport/models/<repo name>`,
  each with `.revision` and `.sha256`; override with `MODELUN_MODELS`) whenever one exists; `harness/local.py`
  falls back to the Hub only when the drive has no copy. Don't `snapshot_download` a stage that is on the drive.
- One local model in memory at a time on this 64 GB machine. Two large checkpoints resident together
  (a second process, or a dropped model mlx still caches) gave `<unk>` replies, not an error. Between
  stages call `del model` then `local.free()`; before starting a GPU job, check that no other `local.py`
  or mlx process is running (`pgrep -fl mlx`), including another session's.
- With the display asleep, mlx runs about 25 times slower (32 s against ~15 min a chunk, 2026-10-16), though
  the system stays awake. Hold the display on for an unattended local run: `caffeinate -d -i -w <pid>`.
- Commit messages: use `git commit -F <file>`. Heredocs with apostrophes (`model's`, `don't`) break
  the shell.
