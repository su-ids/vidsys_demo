# How It Works — Narrative Video Synthesis Explained

A detailed, plain-language walkthrough of every part of the prototype: what
it does, why each design decision was made, and what's still broken. For
setup and quick usage, see `README.md` at the project root — this doc is the
deep dive for anyone who wants to actually understand the system.

## Pipeline overview

```
narrative (text)
   │
   ▼
plan_beats.py          → splits narrative into beats; each beat gets a
                          verbatim narrative excerpt (for voiceover) and a
                          declarative ClipSet query (for retrieval).
                          Also decides, once, whether one subject continues
                          across beats, and applies that to every beat it
                          touches.
   │
   ▼
retrieve_clips.py       → compiles/runs each beat's query against the
                          FAISS/DuckDB index, with automatic repair if a
                          query is over-constrained
   │
   ▼
rerank_coherence.py     → (optional) LLM picks one candidate per beat for
                          cross-beat visual coherence, not just raw score.
                          Tested rigorously — see "Does coherence reranking
                          actually help?" below.
   │
   ▼
build_timeline.py       → generates real narration audio per beat, measures
                          its duration, fits (and if needed, splices) shots
                          to match it
   │
   ▼
render_video.py          → assembles the final video with ffmpeg, narration
                          synced to video, no truncation, no drift
   │
   ▼
output/final_video.mp4
```

`app.py` wraps this whole pipeline in a Gradio UI and runs each stage as a
subprocess, in the same order as above.

## Setup

```
pip install -r requirements.txt
```

Create a `.env` file at the project root (see `.env.example`) with:
- `OPENROUTER_API_KEY` — used for all LLM calls (beat planning, query
  composition, coherence reranking, example-narrative generation)
- `VSPD_SHOTS_DIR` — path to the full VSPD shot library on disk (only a
  subset is copied into `data/clips_raw/`; the rest are read from here)

The index (`data/embeddings/`, `data/index/`) must already be built — see
"One-time indexing" below. Without it, nothing else in the pipeline will run.

## Running it

```
python3 src/app.py
```

Opens a Gradio UI (local + a temporary public share link). Type a narrative,
or click one of the suggested example narratives, and press Generate.

Or run the pipeline from the command line, stage by stage:

```
python3 src/plan_beats.py "your narrative here"
python3 src/retrieve_clips.py
python3 src/rerank_coherence.py     # optional
python3 src/build_timeline.py
python3 src/render_video.py
```

Each stage reads/writes the same JSON files in `data/` (`beats.json` →
`candidates.json` → `timeline.json` → `output/final_video.mp4`), so you can
inspect intermediate output at any point.

## One-time indexing

Only needs to be run once (or whenever the shot library changes):

```
python3 src/build_full_vspd_index.py   # embed all shots (CLIP, 3-frame pooling)
python3 src/build_index.py             # build FAISS index + DuckDB tables
python3 src/tag_shots_clip.py          # tag shots with objects/attributes
python3 src/build_index.py             # re-run to load the tags into DuckDB
python3 src/generate_example_narratives.py   # optional: on-ramp examples
```

`build_index.py` is run twice deliberately: once for the base FAISS/DuckDB
index right after embedding, and again after tagging to load the
`shot_objects`/`shot_attributes` tables (it's idempotent — safe to re-run).

---

## How it works, in plain terms

This section walks through what each design decision actually does and why
it exists — the story of the system, not just a function list.

### 1. Splitting the narrative into beats

A narrative is one block of text. The video needs to be a sequence of short
shots. `plan_beats.py` asks an LLM to cut the narrative into "beats" — one
beat per short visual moment, each roughly 3-10 seconds of spoken narration.

The LLM is told to split at the **clause level**, not just the sentence
level. A single sentence like *"A kingfisher dives into the river, catching
a fish in one swift motion"* actually contains two visual moments (the dive,
the catch) and should become two beats, not one. Left unchecked, the LLM
tends to under-split — merge a two-sentence narrative into 2 beats instead
of 5-6 — so the prompt explicitly pushes for more, shorter beats.

Each beat also carries a **verbatim excerpt** of the original narrative text
(not a paraphrase), because the final voiceover reads the narrative exactly
as written, not a rewritten version of it. All the beats' excerpts, glued
back together in order, must reconstruct the original narrative exactly. If
the LLM's excerpts drift too far from the original (checked with a text
similarity score), the code throws them away and falls back to a
deterministic sentence-based split instead of trusting a possibly-broken
LLM output.

### 2. Keeping the same subject across beats (continuity)

Splitting into many small beats creates a new problem: **each beat is
planned independently, so nothing stops beat 4 from randomly matching a
different animal than beats 1-3 did**, even though the narrative was clearly
still about the same animal throughout. Finer-grained splitting makes this
worse, not better — more, smaller beats means more independent chances for
one of them to drift.

The first attempt at fixing this asked the LLM to repeat the same
"require this subject" instruction inside every beat's own query,
independently, once per beat. That didn't work reliably: in testing, the
LLM would apply it to only some of the relevant beats, or pick a slightly
different value for it in different beats.

The fix that actually works: ask the LLM to make **one flat decision for the
whole narrative**, separate from writing the beats themselves — "does this
narrative follow one continuous subject, and if so, which beats does it
apply to?" That decision gets applied to the listed beats **in code**,
deterministically, rather than trusting the LLM to repeat itself
consistently many times. One judgment call, applied mechanically, beats many
repeated judgment calls that can each go a different way.

This is not a perfect fix. The one remaining known gap: the LLM sometimes
excludes a beat that describes the *environment/aftermath* around the
subject (e.g. "prey navigate their surroundings, filled with unseen
threats") without naming the subject directly — even though the prompt gives
a worked example of exactly this pattern. Confirmed to recur across repeat
runs of the same narrative, not a one-off. Not yet fixed.

### 3. Describing a shot vs. searching for a shot — keeping them the same thing

Each beat has a `description` (a sentence describing what should be on
screen) and a `query` (the actual search sent to the video index). Originally
these were two **independent** things the LLM wrote in the same response —
and independent free-text fields written by the same model in one response
can quietly disagree with each other.

This actually happened: a beat's `description` explicitly said "...the
environment around the rabbit," but the LLM's separately-written search text
for that beat was "prey navigate surroundings unseen threats" — the word
"rabbit" never made it into the actual search, because that field had
drifted toward mirroring the beat's keyword list instead of its description.
The search, with no subject anchor at all, matched a tiger.

The fix: stop letting the LLM write the search text independently at all.
After the LLM responds, the code overwrites the query's search text with
that beat's own `description`, every time, no exceptions. Now there is only
one field describing "what this beat should look like," and it's
impossible for display text and search text to disagree, because they're
the same field.

### 4. The query language (declarative, not a plain text search)

Instead of one flat text search per beat, each beat's query is a small
structured expression, built by nesting a few functions:

- **`match(text, k)`** — semantic search: embed the text with CLIP, rank
  every shot in the library by similarity, return the top k.
- **`with_object(object, min_count)`** — narrow the results down to shots
  that were tagged (at indexing time) as containing a specific object
  (e.g. "animal", "predator", "water"). This is what the continuity fix
  above actually inserts.
- **`with_attribute(attribute, value)`** — narrow by a precomputed shot
  property: time of day, shot type (close-up/wide/aerial), or camera motion.
- **`topk(k)`** — always the outermost step: truncate to the best k
  results.

The LLM only adds `with_object`/`with_attribute` when a beat's content
clearly calls for it — most beats are just a plain semantic search. Object
and attribute values are restricted to a small fixed vocabulary
(`vocab.py`) — the same vocabulary the shots were actually tagged with, so
the LLM can't invent a filter that's guaranteed to match nothing.

If the LLM's query breaks the grammar (wrong shape, invalid vocabulary
value, or — a real bug caught during testing — a missing `k` on the outer
`topk`), the code silently repairs it: falls back to a plain
description-based search rather than crashing or silently returning nothing.

### 5. Running the query, and repairing it if it's too strict

`retrieve_clips.py` compiles each beat's query expression and runs it
against the index. If the constraints are too strict — too few results, or
the best result's score is too weak — the **repair loop** kicks in
automatically: drop the outermost constraint (e.g. remove a
`with_attribute` filter first, since those are usually the most specific)
and try again, up to 3 times, before giving up. A query is data (a JSON
tree), so "relaxing" it just means rewriting that tree and recompiling —
not patching a results list by hand.

Every beat's query, repair attempts, and final choice get logged to
`data/trajectory.jsonl` — a debugging trail so you can see exactly what
happened for any past run without re-running anything.

### 6. Coherence reranking — and whether it actually helps

Raw retrieval scores each beat's candidates in isolation — beat 4's shot is
picked without knowing what beat 3 or beat 5 picked. `rerank_coherence.py`
is an optional extra step: it tags each candidate shot with cheap
CLIP-based labels (since the LLM can't see raw pixels), then asks an LLM to
look at the *whole sequence* and pick one shot per beat that avoids jarring
visual jumps between neighbors, rather than picking each beat's winner
independently.

**This was directly tested, not just assumed to help** — a fair A/B test
across 10 different narratives, holding retrieval identical and only
toggling this step on/off, measured by average visual distance between
consecutive shots (see `docs/coherence_rerank_ab_test.md`). Result: 3
narratives improved, 4 got worse, 3 had no effect at all. Only 20% of all
beats tested actually ended up with a different final clip than plain
retrieval alone would have picked — the reasoning behind each choice sounds
confident, but downstream duration-fitting frequently overrides it before
it ever reaches the render. **"Coherence reranking clearly helps" is not a
supportable claim** — it's roughly a coin flip whether it helps or hurts,
and it adds real time (~20 seconds per narrative) either way.

### 7. Fitting a shot to the narration's length

The video shot for a beat rarely lasts exactly as long as that beat's
spoken narration. `build_timeline.py` generates the real narration audio
first (so the target duration is measured from an actual voice clip, not
guessed), then picks a shot to fit it, in three tiers:

1. **Search the top few ranked candidates** (not just the single best
   match, and not the whole list either) for one that's already long
   enough — trim it down to fit exactly.
2. **If none of the top candidates are long enough**, use the best-ranked
   one anyway and hold its last frame still for the shortfall — but only if
   that gap is small (under 1.5 seconds). Past that, a frozen hold reads as
   the video looking stuck, not an intentional pause.
3. **If even that gap is too large**, splice in a second candidate clip
   (from the same beat's own already-filtered results) to cover the rest of
   the duration, instead of freezing on one clip for several seconds or
   jumping to a much-worse-ranked single "longest available" clip. Capped
   at 2 clips per beat — enough to solve the duration problem without
   turning one beat into a rapid montage.

This replaced an earlier, simpler version that always forced the single
top-ranked candidate and froze on it no matter how large the gap — which
produced real, visible "video looks stuck" bugs on longer mismatches.

### 8. Rendering

`render_video.py` trims each beat's shot(s) with ffmpeg, splices multiple
segments together if a beat needed one (step 7, tier 3), holds the last
frame if the beat is still short after that, muxes the result with that
beat's real narration audio (re-encoded with an explicit duration, since
frame-accurate trimming isn't possible with a plain stream copy), and
finally concatenates every beat into one continuous video. Concatenation
uses ffmpeg's concat *filter*, not the simpler concat *demuxer* — the
demuxer assumes every source clip shares identical encoding, which breaks
across VSPD shots that come from different original frame rates.

### 9. Suggested example narratives (on-ramps)

A blank text box is intimidating for a first-time user. `app.py` shows a
handful of clickable example narratives instead of nothing. These aren't
hand-written — `generate_example_narratives.py` reads the *actual* object
and attribute tag frequencies already computed for the library, and asks
an LLM to write example narratives grounded in what the library really
contains (so an example about "a bear in a snowy forest" isn't suggested if
the library has neither bears nor snow). It generates a pool of 100 of
these once (in small batches, to avoid both response-truncation and
repetitive-sounding examples), and the UI randomly shows a different 6 of
them each time the app launches, so the suggestions don't look identical
every session.

### 10. Quality metrics — an open, unfinished question

There's no single agreed "is this a good video" score yet. `docs/what_makes_a_good_video.md`
proposes a rubric (per-shot relevance, cross-shot coherence, sequence
alignment, narration-timing fit, narrative coverage, camera-language
consistency), based on published work on this same dataset plus what's
already computable from this pipeline's own output. `eval_quality_metrics.py`
computes the first five of those dimensions from real pipeline output as a
working prototype — deliberately printing them as a breakdown, not one
combined number, since how to weight them against each other is still an
open question, not something to guess at in code.

---

## File-by-file reference

### Core pipeline (run in this order)

**`plan_beats.py`**
Splits a narrative into ordered beats using an LLM (see sections 1-4
above): clause-level splitting, verbatim narrative excerpts with a
deterministic fallback, a structured query per beat with grammar validation,
a single narrative-wide subject-continuity decision applied in code, and a
step that forces each beat's search text to match its own description so
the two can't silently disagree.

**`retrieve_clips.py`**
For each beat, compiles and runs its `query` expression against the index
via `clipset.compile_query_with_repair()`. If a query's constraints leave
too few/weak candidates, the repair loop drops the outermost constraint and
recompiles automatically. Writes `data/candidates.json` (up to 8 ranked
candidates per beat) and appends one line per beat to
`data/trajectory.jsonl` (query, repair attempts, coverage status, top
choice — a debugging trail without needing to re-run anything).

**`rerank_coherence.py`**
Optional step (see section 6). Tags each candidate shot with CLIP zero-shot
labels, then asks an LLM to pick one shot per beat considering the whole
narrative sequence. Tested and found not to reliably help — see
`docs/coherence_rerank_ab_test.md`.

**`build_timeline.py`**
Generates real narration audio (gTTS) from each beat's `narrative_excerpt`,
measures its actual duration, and selects/trims/splices shots to match it
(the three-tier logic in section 7). Each beat in the output has a
`segments` list (usually one clip, sometimes two if splicing was needed) —
not a single clip field, so a beat can represent more than one shot glued
together. Writes `data/timeline.json`.

**`render_video.py`**
Assembles the final video with ffmpeg (section 8): trims each segment,
concatenates a beat's segments together if it has more than one, holds the
last frame if still short of the narration length, muxes with narration
audio, then concatenates every beat using ffmpeg's concat filter. Writes
`output/final_video.mp4`.

**`app.py`**
Gradio UI. Runs each of the above scripts as a subprocess (not as direct
function imports — some of them, `build_index.py` in particular, import
`faiss`, which segfaults if loaded in the same process as
`torch`/`transformers`). Includes an "Improve a Shot" section to browse a
beat's other candidates and manually swap one in, then re-render (this
edits `candidates.json`, upstream of the `segments` schema, so it doesn't
need to know about splicing — though it doesn't yet let you choose which
candidate becomes a *filler* clip specifically). Loads on-ramp example
narratives from `data/example_narratives.json` if present (section 9).

### ClipSet declarative query layer

**`clipset.py`**
The retrieval query language and engine (section 4). A "ClipSet" is just a
list of candidate dicts; each function takes a ClipSet (or enough context
to build one) and returns a new ClipSet, so queries compose by nesting:
- `match(text, k)` — CLIP similarity search, the base of every query.
- `with_object(clipset, object, min_count)` — filter to shots tagged with a
  given object (backed by the `shot_objects` DuckDB table).
- `with_attribute(clipset, attribute, value)` — filter by a precomputed
  attribute like time of day or shot type (`shot_attributes` table).
- `topk(clipset, k)` — truncate to the best k by score.
- `compile_query(expr, ...)` — walks a nested query expression (the JSON
  tree `plan_beats.py`'s LLM composes) and evaluates it.
- `compile_query_with_repair(expr, ...)` — compiles, and if the result is
  empty/weak (fewer than 2 candidates, or top score below 0.20), relaxes
  the query (drops its outermost constraint) and recompiles, up to 3
  times.

**`vocab.py`**
The fixed object vocabulary (30 words, picked for VSPD's nature-documentary
content) and attribute vocabulary (`time_of_day`, `shot_type`,
`camera_motion`, each with a few allowed values). Shared by
`tag_shots_clip.py` (what gets tagged) and `plan_beats.py` (what the LLM is
allowed to query for) — kept in one place so they can never drift apart.
The vocabulary is broad-category only (e.g. "animal", "predator" — no
species-level words), which is a known, real limitation: two visually
different animals in the same broad category are indistinguishable to
`with_object()`, regardless of how well continuity or query-text fixes
work upstream.

**`tag_shots_clip.py`**
One-time indexing job: tags every shot in the index with objects/attributes
using CLIP zero-shot classification against `vocab.py`'s vocabularies,
reusing the embeddings already computed by `build_full_vspd_index.py` (no
video decoding needed — just a matrix multiply, so it covers all 19,613
shots in well under a minute). This is presence tagging, not a real
detector — no bounding boxes, no true counts (every tagged object gets
count=1), and it can genuinely mistag a shot (a distinctive marking or
texture can score close to an unrelated category). A real detector (OWLv2)
was evaluated for this — see "Known issues" below.

**`generate_example_narratives.py`**
Generates 100 "on-ramp" example narratives grounded in what's actually
well-represented in the library (section 9). Writes
`data/example_narratives.json`; `app.py` randomly samples 6 of them per
app launch.

**`eval_beat_coherence.py`**
Standalone script that measures how visually smooth a rendered timeline's
shot sequence is (average CLIP embedding distance between consecutive
shots, flattened across every segment in every beat) — the metric used to
evaluate `rerank_coherence.py` in `docs/coherence_rerank_ab_test.md`.
Explicitly not a validated "good video" metric on its own — one data point,
not ground truth (see that doc's caveats).

**`eval_quality_metrics.py`**
Prototype implementing 5 of the 6 rubric items from
`docs/what_makes_a_good_video.md` (relevance, coherence, sequence
alignment, timing fit, narrative coverage) against real pipeline output.
Personal exploration of the open "how do we score a generated video"
question — not a finished or official answer.

### Indexing / one-time setup

**`build_full_vspd_index.py`**
Embeds all 19,613 VSPD shots using CLIP with 3-frame mean-pooling (start/
middle/end frame, averaged and renormalized — the best-value config found
during method evaluation, see the findings doc). Deliberately does not
import `faiss` in the same process (faiss + torch can segfault together).
Writes `data/embeddings/embeddings.npy` + `embeddings_meta.json` and
`data/shots/shots.json`.

**`build_index.py`**
Builds the FAISS `IndexFlatIP` index and DuckDB tables from the embeddings:
`shots` (core metadata), plus `shot_objects`/`shot_attributes` if
`tag_shots_clip.py` has been run. Safe to re-run any time the underlying
data changes.

**`embed_shots.py`**, **`download_clips.py`**, **`segment_shots.py`**
Superseded by the VSPD-based indexing above. These were the original
small-scale pipeline for a Pexels-sourced clip library: download stock
clips (`download_clips.py`), split them into shots with PySceneDetect
(`segment_shots.py`), embed with a single frame per shot (`embed_shots.py`).
Kept for reference, not part of the current production path.

**`detect_objects.py`**
Superseded by `tag_shots_clip.py`. An earlier OWLViT-based object tagger
(OWLViT is an older, weaker open-vocabulary detector than OWLv2) that wrote
to `data/embeddings/objects.json`. Never actually run at full scale.

### Verification / QA

**`verify_objects_owlv2.py`**
Runs OWLv2 (a real, slower, more accurate open-vocabulary detector) only on
the segments actually selected for a rendered video — fast enough to be
worth running on a small set, unlike tagging the whole 19,613-shot library.
A sanity check on the final output, separate from `with_object()`'s job of
filtering candidates during retrieval.

**`test_query.py`**
Standalone single-query sanity check: give it one text string, see the top
matches straight from the live index, no LLM/narrative/beats involved.
Uses `clipset.match()`/`topk()` directly.

### Research / evaluation scripts (not part of the production pipeline)

These were used to compare indexing/retrieval methods before choosing
CLIP + 3-frame pooling; see `docs/indexing_smoketest_findings.md` for the
full writeup and results.

- **`eval_vspd_smoketest.py`** — shared utilities (frame extraction,
  vocabulary building, Recall@K scoring) used by the eval scripts below.
- **`eval_vspd_embedding_siglip.py`** — SigLIP single-frame embedding eval.
- **`eval_vspd_multiframe_pooling.py`** — CLIP multi-frame pooling eval
  (start/middle/end frames, mean-pooled).
- **`eval_vspd_multiframe_siglip.py`** — SigLIP + multi-frame pooling eval.
- **`eval_vspd_object_detection_yolo.py`** — YOLOv8n (fixed-vocabulary
  detector) eval.
- **`eval_vspd_object_detection_dino.py`** — Grounding DINO (open-vocab
  detector) eval.
- **`eval_vspd_object_detection_owlv2.py`** — OWLv2 (open-vocab detector)
  eval.
- **`compare_methods_examples.py`** — side-by-side qualitative comparison
  of methods on a few example queries.

## Known issues and limitations

- **Object vocabulary is broad-category only** (`vocab.py`) — no
  species-level words. Two different animals in the same broad category
  (e.g. a lizard and a bird, or a lion and a polar bear) can be
  indistinguishable to `with_object()` no matter how well retrieval or
  continuity works otherwise.
- **`tag_shots_clip.py`'s tagging can genuinely mistag a shot** — it's a
  similarity guess, not a real detector, and a visually distinctive but
  wrong subject can score close enough to a tag to be picked up.
- **OWLv2's early accuracy claim was wrong and has been corrected.** A
  small 6-query/20-shot test looked strong (R@5=0.458); re-tested at the
  full, standard 799-shot/200-query scale on a GPU, it dropped to
  R@5=0.060 — below the weakest method tried. Root causes measured
  directly (vocabulary only covers 57% of real captions; VSPD's captions
  are narrative prose, not object lists, which caps any word-matching
  method regardless of vocabulary). Full writeup and the corrected numbers
  are in `docs/indexing_smoketest_findings.md`, marked superseded rather
  than deleted so the reasoning trail stays visible.
- **Subject continuity still has a known gap**: the LLM sometimes excludes
  a beat describing the environment/aftermath around a subject (without
  naming it directly) from the continuity group, even when the prompt's
  own worked example covers that exact pattern. Confirmed to recur across
  repeated runs of the same narrative.
- **Coherence reranking does not reliably help** (section 6, tested across
  10 narratives) — worth treating as optional rather than default-on,
  given it costs real time either way.
- **The shot library doesn't have good coverage of every scenario a
  narrative might describe** — e.g. no strong "predator lurking unseen in
  shadows" footage, so a beat describing that retrieves whatever CLIP's
  closest (but still poor) guess is. Not something query-composition fixes
  can solve; it's a content-coverage gap in the library itself.
- **"Improve a Shot" in the UI is single-clip-per-beat only** — it can't
  yet target which candidate becomes a filler clip when a beat has more
  than one segment.

## Data directory

- `data/embeddings/` — CLIP embeddings + metadata for the full index, plus
  `shot_tags.json` (object/attribute tags).
- `data/index/` — `shots.faiss` (vector index) and `shots.db` (DuckDB:
  `shots`, `shot_objects`, `shot_attributes` tables).
- `data/shots/` — shot manifest (`shots.json`).
- `data/clips_raw/` — a local subset of shot video files (the rest are
  read from `VSPD_SHOTS_DIR`).
- `data/beats.json`, `candidates.json`, `timeline.json` — per-run pipeline
  state, overwritten each time the pipeline runs.
- `data/trajectory.jsonl` — append-only log, one record per beat per
  retrieval run.
- `data/example_narratives.json` — 100 on-ramp examples for the UI (6
  randomly shown per app launch).
- `output/final_video.mp4` — the rendered result.

## Docs

- `docs/indexing_smoketest_findings.md` — full writeup of the indexing
  method comparison (why CLIP + 3-frame pooling was chosen), including the
  corrected OWLv2 result.
- `docs/pipeline_walkthrough.md` — step-by-step runnable guide with real
  command output.
- `docs/what_makes_a_good_video.md` — research notes on video quality
  evaluation criteria (preliminary, not the official criteria).
- `docs/coherence_rerank_ab_test.md` — the 10-narrative A/B test of
  whether coherence reranking actually helps (it doesn't, reliably).
