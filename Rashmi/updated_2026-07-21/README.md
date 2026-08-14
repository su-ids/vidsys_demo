# Narrative Video Synthesis — Prototype

Takes a plain-language narrative and automatically produces a short video by
retrieving and assembling real clips from a video library (the VSPD dataset:
19,613 BBC/Attenborough-style documentary shots), with a continuous
voiceover reading the original narrative.

## Pipeline overview

```
narrative (text)
   │
   ▼
plan_beats.py          → splits narrative into beats; each beat gets a
                          verbatim narrative excerpt (for voiceover) and a
                          declarative ClipSet query (for retrieval)
   │
   ▼
retrieve_clips.py       → compiles/runs each beat's query against the
                          FAISS/DuckDB index, with automatic repair if a
                          query is over-constrained
   │
   ▼
rerank_coherence.py     → (optional) LLM picks one candidate per beat for
                          cross-beat visual coherence, not just raw score
   │
   ▼
build_timeline.py       → generates real narration audio per beat, measures
                          its duration, trims the chosen shot to fit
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

## File-by-file reference

### Core pipeline (run in this order)

**`plan_beats.py`**
Splits a narrative into ordered "beats" using an LLM. Each beat gets:
`narrative_excerpt` (an exact, verbatim slice of the original narrative —
validated to reconstruct the full narrative with no gaps/overlaps, with a
deterministic sentence-split fallback if the LLM's excerpts don't
reconstruct closely enough), `description`/`mood`/`keywords` (for display),
and `query` — a structured ClipSet query expression (see `clipset.py`)
telling the retrieval engine how to find a matching shot. Query
composition is validated against the real object/attribute vocabulary
(`vocab.py`); an invalid or missing query falls back to a plain
match+topk query built from the beat's description.

**`retrieve_clips.py`**
For each beat, compiles and runs its `query` expression against the index
via `clipset.compile_query_with_repair()`. If a query's constraints leave
too few/weak candidates, the repair loop drops the outermost constraint and
recompiles automatically. Writes `data/candidates.json` (up to 8 ranked
candidates per beat) and appends one line per beat to
`data/trajectory.jsonl` (query, repair attempts, coverage status, top
choice — a debugging trail without needing to re-run anything).

**`rerank_coherence.py`**
Optional step. Since an LLM can't see raw video pixels, this tags each
candidate shot with CLIP zero-shot labels, then asks an LLM to pick one
shot per beat considering the whole narrative sequence — avoiding jarring
visual jumps or reusing the same shot across beats, rather than each beat
being scored in isolation.

**`build_timeline.py`**
Generates real narration audio (gTTS) from each beat's `narrative_excerpt`,
measures its actual duration, and picks/trims the best-fitting candidate to
match that duration (prefers the first candidate long enough to trim down;
falls back to the longest available if nothing is long enough). Writes
`data/timeline.json`.

**`render_video.py`**
Assembles the final video with ffmpeg: trims each shot, muxes it with its
narration (re-encoding with an explicit duration rather than stream-copy,
which can't trim frame-accurately), holds the last frame (freeze-extend)
if a shot came up short of its narration's length so narration is never
cut off mid-sentence, then concatenates all beats using ffmpeg's concat
*filter* (not the demuxer — the demuxer breaks when source clips have
different frame rates, which VSPD shots do). Writes
`output/final_video.mp4`.

**`app.py`**
Gradio UI. Runs each of the above scripts as a subprocess (not as direct
function imports — some of them, `build_index.py` in particular, import
`faiss`, which segfaults if loaded in the same process as
`torch`/`transformers`). Includes an "Improve a Shot" section to browse a
beat's other candidates and manually swap one in, then re-render. Loads
on-ramp example narratives from `data/example_narratives.json` if present.

### ClipSet declarative query layer

**`clipset.py`**
The retrieval query language and engine. A "ClipSet" is just a list of
candidate dicts; each function takes a ClipSet (or enough context to build
one) and returns a new ClipSet, so queries compose by nesting:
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

**`tag_shots_clip.py`**
One-time indexing job: tags every shot in the index with objects/attributes
using CLIP zero-shot classification against `vocab.py`'s vocabularies,
reusing the embeddings already computed by `build_full_vspd_index.py` (no
video decoding needed — just a matrix multiply, so it covers all 19,613
shots in well under a minute). This is presence tagging, not a real
detector — no bounding boxes, no true counts (every tagged object gets
count=1). A real detector (OWLv2) was evaluated and works better, but runs
~65s/shot on CPU — about 15 days across the full index, not viable here.
Writes `data/embeddings/shot_tags.json`, which `build_index.py` loads into
DuckDB.

**`generate_example_narratives.py`**
Generates a handful of "on-ramp" example narratives grounded in what's
actually well-represented in the library (reads the real object/attribute
tag frequencies from `shot_tags.json`, so examples are reasonably
guaranteed to retrieve well rather than describing content the library
doesn't have). Writes `data/example_narratives.json`, which `app.py` loads
into a `gr.Examples` row under the narrative textbox.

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
the final ~5-8 shots actually selected for a rendered video — fast enough
to be worth running on a small set, unlike tagging the whole 19,613-shot
library. A sanity check on the final output, separate from
`with_object()`'s job of filtering candidates during retrieval.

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
  eval — the strongest-performing detector tested.
- **`compare_methods_examples.py`** — side-by-side qualitative comparison
  of methods on a few example queries.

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
- `data/example_narratives.json` — on-ramp examples for the UI.
- `output/final_video.mp4` — the rendered result.

## Docs

- `docs/indexing_smoketest_findings.md` — full writeup of the indexing
  method comparison (why CLIP + 3-frame pooling was chosen).
- `docs/pipeline_walkthrough.md` — step-by-step runnable guide with real
  command output.
- `docs/what_makes_a_good_video.md` — research notes on video quality
  evaluation criteria (preliminary, not the official criteria).
