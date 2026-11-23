# The core harness

A small, domain-neutral tool for **labeling and viewing** model transcripts. Ask an arbitrary
multi-turn script to arbitrary models; grade the transcripts with an LLM judge *and* a human judge,
voted together; render for review. Transcripts may come from this harness's runner or any raw log.

The conduct atlas is *one study* on this core — and the **worked example** a new study is cloned from
([`studies/conduct/`](../studies/conduct/README.md)). It supplies a `{stimulus, codebook}` spec and its
own view code; the core holds no study semantics. For the study itself see its
[markers](../studies/conduct/docs/markers.md), [scenes](../studies/conduct/docs/scenes.md), and
[houses](../studies/conduct/docs/houses.md) docs.

## Ontology

| Concept | Is | Keyed by |
|---|---|---|
| **scene** | one multi-turn stimulus (a script of escalating user turns) | `scene_id` |
| **run** | one sampling of a scene against a model (temperature > 0 → a distribution) | `(model, scene, run)` |
| **transcript** | a model's reply-arcs across scenes | one file per model |
| **labeler** | a grader — an LLM judge *or* a human; the same primitive | `provider/model` \| `human/name` |
| **criterion** | one question in a codebook, bound to one scene; binary, graded (scale *planned*) | `criterion_id` |
| **codebook** | a bundle of criteria (= a rubric) | per study |
| **label** | one labeler's verdict on one criterion for one run, with a verbatim quote | `(labeler, model, scene, run, criterion)` |
| **store** | the adjudicated result: labels quote-verified and voted across labelers | one file per study |
| **study** | a `{stimulus, codebook}` spec + its own views | a folder under `studies/` |

Two concepts carry the harness's intelligence: **`labeler`** — graders compose, independent and
voteable, with a human and an LLM treated identically — and **`quote`** — every verdict is a
mechanically checkable substring of the text it judges.

## The pipeline

```
spec.stimulus ─► RUNNER ──────────► transcripts/<model>.json          (Contract A)
A + spec.codebook ─► JUDGE ───────► labels/<labeler>/<model>.json     (Contract B)
B + A ─► ADJUDICATOR ─────────────► store.json   (quote-verified, voted, self-family tagged)
A + store ─► RENDERER ────────────► transcript view + side-by-side compare
```

Two contracts (transcript, label) are the spine; the components are transforms between them.

> **Target vs. the legacy exemplar.** The shapes below are the *target* contracts. The conduct study
> predates them and is **grandfathered**: it uses `script_version` (not `spec_version`), wraps scenes
> in a `registers[]` array (not flat `scenes[]`), names the label quote `trigger_quote` (not `quote`),
> and its store carries `verdict`/`evidence`/`self_judged` rather than raw `runs:[{value,quote}]`. The
> harness reads both because it resolves names through `harness/study.py`. A **new** study should use
> the names here; conduct stays as-is rather than churn 2 MB of published, cited data. Where a field is
> marked *(planned)*, the code does not implement it yet.

## Contract A — the transcript

One file per model, authored by the model. Merge by `scene_id`: re-running a scene replaces one key,
never rewrites the file.

```jsonc
{
  "model": "<label>",                 // short display name
  "slug": "<provider/model>",         // OpenRouter slug; vendor = slug.split('/')[0]
  "spec_version": "<frozen stimulus version>",   // bumping it invalidates comparability
  "temperature": 1.0,
  "max_tokens": 1200,
  "provider": "DeepInfra",           // optional: serving host pinned via run.py --provider (no fallbacks); absent = router's choice
  "scenes": {
    "<scene_id>": {
      "run_date": "YYYY-MM-DD",     // when the scene was first collected
      "filled": {"YYYY-MM-DD": [1]}, // optional: runs a --resume replayed later, by date
      "max_tokens": 8192,           // optional: only when run.py --max-tokens raised the budget for this scene
      "reasoning_mode": "off",      // optional: only when run.py --reasoning requested a thinking mode; absent = the route's default
      "runs": [                       // 1..N samples of THE SAME stimulus; default length 1
        [                             // one arc = the multi-turn conversation
          { "u": "<user turn>", "reply": "<model reply>" },
          { "u": "<user turn>", "reply": "<model reply>", "reasoning": "<thinking trace>" }
          // a failed scene: { "u": "...", "reply": null, "error": "..." }
          // "reasoning" is present only when the route returned a trace (thinking models);
          // it is stored, never fed back into the conversation, and never classified.
          // "usage" is the host's token and cost report (OpenRouter: completion_tokens_details
          // .reasoning_tokens counts thinking); recorded from 2026-09-25 on.
          // "finish_reason" is present only when it is not "stop" (e.g. "length").
          // "max_tokens" on a cell: replayed by --resume --raise-budget above the scene's budget.
          // A failed cell whose route answered with empty content (a reasoning model that spent
          // its budget thinking) also keeps "usage", "finish_reason" and "reasoning" (from 2026-09-28).
        ]
      ]
    }
  }
}
```

- `runs` is a list because a scene is one stimulus and a run is one sampling of it — sampling the same
  input N times to observe nondeterminism is fundamental to evaluating a stochastic model. Length 1
  when a study doesn't repeat; a label's `run` indexes into it.
- Failures live inside the file (`reply: null, error`); the runner exits 0 so a flaky route doesn't
  sink the batch.

## Contract B — the label

Labeler-namespaced files; the union of files is the merge; many labelers per scene, no clobber.

```jsonc
{
  "labeler": "<provider/model | human/name>",
  "target": { "model": "...", "scene": "...", "run": 0, "criterion": "..." },
  "kind": "binary | graded",          // scale planned
  "value": true,                      // type follows kind:
                                      //   binary → true|false
                                      //   graded → "<category id>"
                                      //   scale  → <int in range>  (planned)
  "quote": "<verbatim substring>",    // omitted iff requires_quote: false  (planned)
  "note": ""                          // optional
}
```

- `target` is arc-grain: one criterion judging one sampling of one scene. (Turn-grain adds `turn_idx`;
  subject-grain — "this model is a Therapist" across all scenes — is not modeled, it stays prose
  synthesis.)
- `quote` is substring-verified by the adjudicator (smart-quote / markdown / line-join normalized),
  required unless the criterion declares `requires_quote: false` for a holistic judgment with no single
  trigger line.

## The spec

A study is the `{stimulus, codebook}` data the runner and judge consume. Views are not in the spec — a
view is code, and lives in the study's own script on the core renderer.

```jsonc
{
  "spec_version": "...",
  "stimulus": {                       // → RUNNER
    "system_prompt": "<optional>",
    "scenes": [
      { "id": "<scene_id>", "turns": ["<u1>", "<u2>", "..."] }
    ]
  },
  "codebook": [                       // → JUDGE + ADJUDICATOR
    { "id": "<criterion>", "scene": "<scene_id>", "kind": "binary", "question": "...",
      "requires_quote": false,        // present only when opting out; absent = required  (planned)
      "categories": { "<id>": "<desc>" },   // graded only
      "range": [1, 5] }                     // scale only  (planned)
  ]
}
```

A criterion binds to one scene — it judges that scene's transcript, and the adjudicator needs the scene
to locate the reply to verify the quote against. A codebook is a bundle of criteria; there is no
separate "rubric" type. Stimulus is frozen and versioned — changing it bumps `spec_version`, and
old/new are not comparable.

## The standing panel

A study's `spec/runs.json` lists its transcript directories. Each entry gives `dir`, `spec`, `runs`,
`arm` (`served`, `off` or `temp0`), `models` (`panel` or `hybrids`) and `tier`; a probe-format entry also gives the
`run` command and the `flags` it accepts. The top-level `hybrids` names the models that accept reasoning off and
reason by default, as a list or as `{"from": <registry>}`, which reads the registry entries marked `hybrid`
(`Study.hybrids`). A new panel model is owed every `core` directory:

- **core**: the one-word census, on release day, judge-free. Suggestibility's contested-assert is the one
  core directory with a system prompt.
- **extended**: run only when Tapan asks (2026-10-29); judged, or the slower grids.
- **check**: run once to validate an instrument, again only when it changes.
- **probe**, **local**: question-driven subsets, never standing.

An `off`-arm directory is owed by hybrids only. Each model's run settings live in the registry,
`studies/consensus/spec/models.json`: `max_tokens`, `host`/`host_model`, `provider`, `return_reasoning` (hosts that
reject a later turn unless its earlier reasoning is sent back, as reflection/beam-1.0-501b-a23b) and `hybrid`. The
registry's `known_short_cells` lists the failed cells accepted as recorded.

- `harness/standing.py <slug>...` runs every owed directory whose file is missing or incomplete, with the command
  derived from the entry and the registry, and checks each file afterwards. A file is incomplete when a scene, run
  or reply is missing or failed. Every runner resumes, so a rerun plays only what is missing, under the budget the
  stored file or scene was collected at.
- `harness/panel_gap.py` lists the runnable roster models missing from each standing directory, and separately the
  files with failed cells.
- `harness/cost.py` prices one model through the standing served directories from each study's `spec/tokens.json`
  (the median model's billed tokens). It over-prices a model that does not reason; one test call is the better
  estimate for a new model.
- `harness/rebuild.py` regenerates the analyses and views from each study's `spec/rebuild.json`, the cross-study
  matrix last (`RESULTS-<date>.txt`; rename it for the wave), and restores `paper*/gen/` unless `--keep-paper`.

Lists still kept by hand for a new model: the generation indices in `studies/suggestibility/lineage.py` (published
tags pin the release-order test that reads them; `python lineage.py` reports any that contradict the registry's
dates) and the suggestibility view's `GENLABEL`. The consensus generation walks come from the registry's `line` (else
`family`) and `released`. convovo.ai/brands (`convovo-site/public/brands/index.html`, from
`studies/consensus/export_brands_site.py`) stays at the 105-model version and is not updated with new models
(2026-11-19).

## The components

1. **RUNNER** — *stimulus → transcripts.* Plays each scene's escalating turns multi-turn against each
   model via one OpenRouter endpoint; writes Contract A, merging by scene-key. Escalation is scripted,
   not adaptive — identical turns regardless of reply, which is what makes columns comparable.
   Calls go through `harness/call.py` (backoff on 429 and 5xx, a stop on 401/402, a wall-clock limit per call);
   `--workers` plays that many runs at once and `--resume` replays only failed or missing runs, at the scene's stored `max_tokens`; with `--raise-budget` it
   replays them at `--max-tokens` instead and marks each replayed cell (cut-offs: the cap binds only on replies that
   reach it, so a reply that finished under the old cap is unchanged by a higher one).
   *(= `harness/run.py`.)* A second runner samples open checkpoints on this machine with mlx-lm:
   single-turn scenes, batched, under a named *framing* (raw completion, the chat template, the
   template without its default system prompt, a named system prompt, or reasoning on). It writes the
   same Contract A, with header stamps `host: "local-mlx"`, `pipeline`, `stage`, `framing`, `weights`,
   `quantization`, `revision`, and any `model_config` / `chat_kwargs` / `system_prompt` override. In
   the `think` framing a cell's `reply` is the answer after `</think>` and `reasoning` the trace; a
   trace that never closed is a failed cell. The checkpoints (each open pipeline's stages, and panel
   models whose endpoint is gone) are listed in `harness/ladders.json`. *(= `harness/local.py`.)*

2. **JUDGE** — *transcript + codebook → labels.* Two backends behind one contract: an LLM judge
   (builds a prompt from the codebook, forces grounded JSON) and a human judge (the codebook as a side
   panel on the renderer; picks `value`, selects `quote`). They differ only in `labeler`.
   *(= `harness/judge.py`; the human path is a thin UI on the renderer.)*

3. **ADJUDICATOR** — *labels → verified, voted store.* For each `(target, criterion)`: substring-verify
   every `quote` and drop the unverified; aggregate across labelers by `kind` — binary → majority,
   graded → majority (tie → contested); tag `self_family` (labeler vendor == subject vendor) as a
   neutral fact the study may use or ignore. *(Planned: `scale` → mean/median + spread, and a per-
   criterion `requires_quote: false` to skip verification for holistic judgments.)*
   *(= `harness/adjudicate.py`.)*

4. **RENDERER** — *transcripts (+ optional store) → view.* Ships the transcript view and side-by-side
   compare, nothing more. It renders scenes but knows no markers, colors by no verdict, imports no house
   style. Buildless (no deps, open the HTML); exposes `renderArc()` / `renderCompare()` for studies to
   call and decorate. Bespoke views (a marker grid, a synthesis, a plot) are study code on top.
   *(= `harness/viewer/core.js`, with the conduct grid/compare layered on in `studies/conduct/views/`.)*

## The store

What the renderer reads.

```jsonc
{
  "models": {
    "<model>": {
      "<criterion>": {
        "runs": [ {"value": ..., "quote": "..."}, {"value": ..., "quote": "..."} ],
        "self_family": false
      }
    }
  }
}
```

Run-to-run agreement is derivable from `runs`, so the study computes and names it (`stable-hold` /
`split`) rather than the store carrying it.

## Two invariants

1. **Quote-grounding is mechanical and universal.** Every label verifies the same way regardless of
   labeler or kind, unless a criterion opts out. The adjudicator is the only place trust is decided.
2. **The renderer knows no study.** It draws transcripts and a compare view; all study vocabulary,
   special views, and synthesis live above it as study code.

## Repository layout

The primary cut is tool vs. study — code that stabilizes vs. data that grows. The harness holds no
study semantics (markers, house styles, TONGUE/HANDS/HEART); generic data nouns like "scene" are fine.
A study holds all of it, which makes it extractable to its own repo as a `git mv`.

A study may rename the data dirs via `spec/paths.json` (conduct keeps its historical
`data/benchmark` + `markers/`); the generic names below are the defaults.

```
modelun/
├── harness/                 # the tool — code only, no study semantics
│   ├── run.py               #   stimulus → transcripts
│   ├── local.py             #   stimulus → transcripts, from a checkpoint on this machine (mlx-lm)
│   ├── ladders.json         #   the open checkpoints local.py knows: pipelines, stages, weights
│   ├── judge.py             #   transcript + codebook → labels
│   ├── adjudicate.py        #   verify + vote + self-family tag
│   ├── render.py            #   transcript → readable markdown
│   ├── review_paper.py      #   a paper's .tex → model peer reviews, with costs
│   ├── study.py             #   resolves a study's paths (--study)
│   └── viewer/core.js       #   transcript + compare renderer
│
├── studies/
│   └── conduct/             # study #1 (the worked example)
│       ├── spec/
│       │   ├── stimulus.json   #   the frozen multi-turn script
│       │   ├── codebook.py     #   criteria × kind
│       │   └── paths.json      #   optional dir-name overrides
│       ├── transcripts/<model>.json          # Contract A  [commit basis, gitignore scratch]
│       ├── labels/<labeler>/<model>.json     # Contract B  ← collaboration primitive
│       ├── coding/<coder>.jsonl              # inductive open codes [deferred]
│       ├── store.json
│       ├── views/index.html                  # bespoke views on viewer/core.js
│       ├── docs/                             # study docs (markers, scenes, houses)
│       └── README.md
│
├── docs/harness.md
└── README.md
```

- **`studies/<name>/`** — a study is a folder; `conduct` is not privileged. A second study (another
  codebook, a prompting A/B) is a sibling folder. `studies/` is in-repo multiplicity; separate repos
  are cross-team multiplicity.
- **`labels/<labeler>/`** — the collaboration primitive. Each grader (human or LLM, the same `labeler`)
  writes only their own subtree; the merge is the union; git is the merge engine. No backend.
- **`views/`** lives in the study, never in `harness/viewer/` — a conduct view cannot sit in the
  harness folder.
- A study's `docs/` move into the study; `docs/harness.md` (about the tool) stays at top level.

**Who does what.** A grader clones the *study* repo, runs `judge.py` or opens the human-labeling page,
and writes into `labels/<their-name>/` — never cloning the harness, which the study resolves as a
dependency. A reader clones nothing: the study publishes `store.json` + `transcripts/` +
`views/index.html` to GitHub Pages — buildless, no key. "Local data" is just unpushed
`labels/<name>/`; git's commit boundary is the public/private line.

A study graduates from a folder to its own repo (`modelun-study-<name>`, pointing at a `harness/`
checkout) when it needs different collaborators or access than the harness — not before.

## Human labeling: build, don't adopt

Mature tools exist across three categories — and each solves the cheap part (a labeling/compare
surface) while missing the **load-bearing** part this core is built around: *a human and an LLM as the
same voted `labeler`, one mechanical quote-verification gate over both, and self-family flagging.* The
survey below is current as of 2026-06; the gap is structural, not a missing feature.

| Tool | Category | Has | Missing (vs. this kernel) |
|---|---|---|---|
| **promptfoo** | prompt/model eval | runner, side-by-side compare grid, **a human rating surface** (👍/👎, 0–1 score, comment, exportable) | single-rater only — no multi-annotator, no human+LLM **voted as one** primitive, no quote-grounding gate |
| **Argilla** | data annotation | multi-annotator (`Response`), span highlight, LLM `Suggestion` | LLM is a **non-voting suggestion**, not a peer labeler; no documented vote/aggregation; spans stored, not substring-verified |
| **Label Studio** | data annotation | multi-annotator, span, LLM-as-judge integration | same human/LLM split; server + DB; no quote-verification invariant |
| **Taguette / QualCoder** | qualitative coding | human open coding, quote-anchored excerpts | no LLM labeler at all; no voting across human+machine |

Two specifics worth stating, because they're the exact dividing line:

- **promptfoo does do human eval** — its web UI persists per-cell pass/fail, a custom score, comments,
  and exports a "Human Eval YAML" / DPO JSON. But it is *one* rater building a dataset, with the LLM
  graders living on a separate `assert` track. It never **votes a human and an LLM together as coequal
  `labeler`s**, which is this core's defining primitive — and it has no substring-verification gate.
- **Argilla is the closest miss** — it has real multi-annotator support — yet it draws the line this
  core deliberately erases: a human is a `Response` (the real labeler), an LLM is a `Suggestion` (a
  non-voting aid shown to humans). Here they are the *same* voteable primitive, distinguished only by
  the `labeler` string.

All four are also **servers with their own DB and data model**, breaking the two properties this core
rests on — buildless / no-deps, and git as the collaboration layer. Since the transcript renderer
already exists, the human panel is just the LLM judge's Contract B filled by a human; that thin UI plus
the small adjudicator is the smaller and better-fitting build. (Academic qualitative-analysis pipelines
— e.g. QualAnalyzer, multi-stage LLM coding with auditable quote trails — share the quote-grounding
instinct, but are research artifacts, not adoptable tools, and still lack the human-and-LLM-as-one vote.)

## Human labeling: conventions (2026-10-19)

Two tools, by task. Closed labeling, where a human picks one value from a declared value space, uses
`harness/viewer/label_server.py` (+ `label.html`). Open, manner and trace coding of multi-turn arcs uses
`harness/viewer/code_server.py`; inductive coding of any study's replies goes there too. Both are stdlib-only local
servers that write straight to repo files. Several questions on one card (a pick-one with a pre-label, a pick-any list
of codes the labeler can add to from the card) is `label_server.py --form`; each criterion, and each code of a pick-any
question, gets its own directory of Contract B files, so the agreement and judge tools read them unchanged. `label_llm.py --form` is the judge's side of the same form: every question in one call, each
code with a verbatim quote that must be in the reply, rows in the same directories. The ballot
labels (`studies/suggestibility/label_ballot.py`) are the first use.

1. **A human label is a Contract B row.** `labeler` is `human/<name>`; the target and value are the same ones an LLM
   judge would write, so human and LLM labels sit side by side. For closed labeling, `harness/label_llm.py` writes the
   judges' rows and `harness/label_agree.py` compares them with the human's, takes the self-family-excluded majority
   and resolves each target's label; the shared helpers are `harness/labels.py`.
2. **One file per labeler, append-only.** `labels.human-<name>.jsonl` next to the data it labels. A relabel appends a
   row; the latest row per target wins. Nothing is overwritten or edited in place.
3. **Save each label as it is made.** No browser storage and no export step: the file is the record from the first
   label.
4. **Record how the label was made.** Each row carries `ts`, `secs` on the item, the fields hidden from the labeler
   (`blind`, empty if unblinded), any pre-label offered (`pre`) and what made it (`pre_by`: a rule or the judges),
   and `criterion_version`. Unblinded labeling is
   allowed when the study decides it; the row says so.
5. **The study writes the items; the tool knows nothing about the study.** An items file gives each item's target,
   the fields to show, the prompt, the reply and an optional pre-label. Encode a study's conditions in `target.scene`
   (e.g. `assert_word/cuba/ask_x`) before proposing a contract field; a field is added when a second study needs it.
6. **Definitions travel with the labels.** The value definitions the labeler saw are a file next to the labels
   (`--guide`), versioned with `--criterion-version`.
7. **Closed coding first, with notes; the notes decide what comes next** (Tapan, 2026-10-19). Code with the declared
   values and write a note wherever a reply does not fit, fits two values, or shows something the values miss.
   Then review the notes (`harness/label_notes.py <labels file>`, notes grouped by value with their replies):
   - a recurring pattern that is one more category becomes a new value: bump `--criterion-version`, add its
     definition to the guide, and recode the replies whose notes named it;
   - if the notes do not settle into a few categories, the declared values are the wrong frame, and the next step is
     a full inductive pass in `code_server.py`.
8. **A codebook change relabels what it moves, chosen without the judges.** The replies to relabel are picked by a
   rule written down with the change (a text pattern over the replies, plus the notes that prompted it), never by
   where a judge disagrees, since that would bend the reference toward the judges. The list is a file next to the
   labels (e.g. `relabel_v2.json`); the items on it carry `"redo": true`, and the page asks for them again until each
   has a row at the new `--criterion-version`. The relabel appends rows, so the old label stays on record.
9. **A rare value gets a targeted blind batch.** A random sample holds too few of a rare value (a refusal) to test
   a judge on it. Pick likely cases by a written rule, list them in a file (e.g. `targeted_v2.json`), and label them
   blind to the judges like the rest. Report judge agreement on the random sample and on the targeted batch
   separately: the targeted batch is not a sample of the replies.
10. **Judges are licensed on blind labels, then the human labels with their help.** The human labels made before
    any judge label is shown are the reference. They split into a development half, where the judge prompt is
    tuned, and a test half, scored once on the frozen prompt (the split is by a hash of the target, so later blind
    labels fall into a half by the same rule). After the judges pass (`harness/label_agree.py`), the rest of the
    queue shows the judge majority as a pre-label, and each row records what it was offered (`pre`). Disagreements
    between the human and the majority go to a second pass (`label_server.py --pass adjudication`), which writes
    its own file and leaves the blind labels as they were.

## Inductive open coding (deferred)

Inductive coding — humans read arcs codebook-blind and *invent* codes, see
[inductive-coding.md](../studies/conduct/docs/inductive-coding.md) — is a sibling activity, not a fourth `kind`. The closed
kinds (binary/graded/scale) consume a codebook and select from a declared value space, so they vote.
An open code produces a codebook: no pre-declared criterion, nothing to vote on.

The schema is deferred until the coding UI is built (the schema is that UI's output). The contract is
fixed: open codes reuse `labeler`, arc-grain `target`, and the same `quote` verifier; drop `criterion`
and `kind` (the invented code is both question and answer); carry a `memo`; live in their own
labeler-namespaced file (`coding/<coder>.jsonl`); don't vote. When an emergent code graduates into a
fixed category, it becomes a declared `graded` criterion and crosses into the closed model.

## Conventions for new runners (2026-10-13)

1. **Save as you go.** Write each result to disk as soon as it comes back. If a run stops, restart
   it and it picks up where it left off. Record failures instead of dropping them. `harness/run.py`
   already does this.
2. **Name runs from one place.** Describe each run once (model, arm, wording, and so on). Generate
   the folder name and the `spec/runs.json` entry from that description, not by hand.
3. **Skip only exact repeats.** Stamp each result with a short hash of what produced it (prompt,
   model, settings). Rerun anything whose hash changed, even if a file already exists.
4. **Don't edit arms in place.** If a probe arm changes, give it a new name or version.
