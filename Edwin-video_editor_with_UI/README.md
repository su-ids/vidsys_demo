# Narrative Video Synthesis

Takes a plain-language narrative and automatically produces a short video by
retrieving and assembling real clips from a video library, with a continuous
voiceover reading the original narrative — plus a DaVinci Resolve-style
editing UI for fine-tuning the result by hand.

Two video corpora are searched together: **VSPD** (19,613 BBC/Attenborough-
style nature-documentary shots) and a smaller **Pexels**-sourced corpus of
everyday human/urban footage, added because VSPD alone has no good matches
for narratives involving people or cities. Retrieval merges results from
both by score automatically — no manual corpus selection needed.

Full writeup of the indexing/retrieval method comparison that led to CLIP +
3-frame pooling: `docs/indexing_smoketest_findings.md`. Step-by-step guide
with real example output: `docs/pipeline_walkthrough.md`.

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
retrieve_clips.py       → compiles/runs each beat's query against both
                          corpora (VSPD + Pexels, if built), with automatic
                          query repair, and merges results by score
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

Two ways to drive this pipeline:
- **`app.py`** — a Gradio UI, runs each stage as a subprocess in the order above.
- **`server.py` + `frontend/`** — a DaVinci Resolve-style editing UI (media
  bin / sequence timeline / viewer), see "Editing UI" below.

## Setup

```bash
python3 -m venv venv
source venv/bin/activate
pip install -r requirements.txt
```

Create a `.env` file at the project root (see `.env.example`) with:
- `OPENROUTER_API_KEY` — used for all LLM calls (beat planning, query
  composition, coherence reranking, example-narrative generation)
- `VSPD_SHOTS_DIR` — path to the full VSPD shot library on disk (only a
  subset is copied into `data/clips_raw/`; the rest are read from here).
  VSPD is downloadable from the RATV repo: https://github.com/RATVDemo/RATV
- `PEXELS_API_KEY` — only needed if you build the optional Pexels corpus
  (see below)

The index (`data/embeddings/`, `data/index/`) must already be built — see
"One-time indexing" below. Without it, nothing else in the pipeline will run.

## One-time indexing

Only needs to be run once (or whenever a shot library changes):

```bash
# VSPD (primary corpus, required)
python3 src/build_full_vspd_index.py   # embed all shots (CLIP, 3-frame pooling), ~7.5hr on CPU
python3 src/build_index.py             # build FAISS index + DuckDB tables
python3 src/tag_shots_clip.py          # tag shots with objects/attributes
python3 src/build_index.py             # re-run to load the tags into DuckDB
python3 src/generate_example_narratives.py   # optional: on-ramp examples for app.py

# Pexels (optional second corpus, for human/urban content VSPD doesn't have)
python3 src/download_clips.py               # needs PEXELS_API_KEY, fetches ~200 clips
python3 src/build_pexels_index.py            # segment + embed (3-frame pooling, same as VSPD)
python3 src/build_index.py pexels            # build FAISS/DuckDB for this corpus
python3 src/tag_shots_clip.py pexels         # tag this corpus too
python3 src/build_index.py pexels            # re-run to load the tags
```

`build_index.py` is run twice per corpus deliberately: once for the base
FAISS/DuckDB index right after embedding, and again after tagging to load
the `shot_objects`/`shot_attributes` tables (it's idempotent — safe to
re-run). The Pexels corpus is entirely optional and independent — retrieval
works fine with VSPD alone; if Pexels' index/tags don't exist, retrieval and
`with_object`/`with_attribute` filtering silently skip that corpus rather
than erroring.

## Running it

```bash
python3 src/app.py
```

Opens a Gradio UI (local + a temporary public share link). Type a
narrative, or click one of the suggested example narratives, and press
Generate.

Or run the pipeline from the command line, stage by stage:

```bash
python3 src/plan_beats.py "your narrative here"
python3 src/retrieve_clips.py
python3 src/rerank_coherence.py     # optional
python3 src/build_timeline.py
python3 src/render_video.py
```

Each stage reads/writes the same JSON files in `data/` (`beats.json` →
`candidates.json` → `timeline.json` → `output/final_video.mp4`), so you can
inspect intermediate output at any point.

## Editing UI (media bin / sequence / viewer)

A React frontend styled after DaVinci Resolve — **Bin** (per-beat candidate
clips), **Viewer** (preview), **Sequence** (drag-reorderable timeline, with
a right-click menu per shot) — backed by a small FastAPI server that runs
the same pipeline scripts as `app.py` (each stage still runs as its own
subprocess, for the same faiss/torch-in-one-process reason). Two dev
servers, run in separate terminals:

```bash
# Terminal 1 — backend (from Edwin-video_editor_with_UI/, with venv activated)
uvicorn src.server:app --reload --port 8000

# Terminal 2 — frontend
cd frontend
npm install   # first time only
npm run dev
```

Open `http://localhost:5173`. The Vite dev server proxies `/api` to the
backend on port 8000. Type a narrative and click Generate; click a
candidate clip in the Bin to preview it, its "Use" button (or drag it onto
the Sequence) to assign it to that beat; drag Sequence blocks to reorder,
right-click one for more options (preview / swap / reset to auto / remove
from sequence); click Render to (re)build `output/final_video.mp4`, then
download or watch it in the Viewer.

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
telling the retrieval engine how to find a matching shot. Query composition
is validated against the real object/attribute vocabulary (`vocab.py`); an
invalid or missing query falls back to a plain match+topk query built from
the beat's description.

**`retrieve_clips.py`**
For each beat, compiles and runs its `query` expression against **every**
built corpus (VSPD always; Pexels too, if its index exists) independently
via `clipset.compile_query_with_repair()` — each corpus gets its own
compile-and-repair pass, since the repair loop is inherently tied to one
DuckDB connection — then pools every corpus's candidates together and keeps
the best-scoring k overall. Because both corpora are embedded with the same
CLIP model, scores are directly comparable, so a nature beat naturally ends
up all-VSPD and a human/urban beat naturally ends up all-Pexels within the
same narrative, with no manual corpus selection. Writes
`data/candidates.json` (each candidate tagged with which corpus it came
from) and appends one line per beat to `data/trajectory.jsonl` (query,
per-corpus repair attempts, coverage status, top choice — a debugging trail
without needing to re-run anything).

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
falls back to the longest available if nothing is long enough — shots trim
to fit narration, narration never stretches to fit a shot). Writes
`data/timeline.json` and per-beat narration audio to `data/narration/`.

**`render_video.py`**
Assembles the final video with ffmpeg: trims each shot, muxes it with its
narration (re-encoding with an explicit duration rather than stream-copy,
which can't trim frame-accurately), holds the last frame (freeze-extend) if
a shot came up short of its narration's length so narration is never cut
off mid-sentence, then concatenates all beats using ffmpeg's concat
*filter* (not the demuxer — the demuxer breaks when source clips have
different frame rates, which these shots do). Writes `output/final_video.mp4`.

**`app.py`**
Gradio UI. Runs each of the above scripts as a subprocess (not as direct
function imports — some of them, `build_index.py` in particular, import
`faiss`, which segfaults if loaded in the same process as
`torch`/`transformers`). Includes an "Improve a Shot" section to browse a
beat's other candidates and manually swap one in, then re-render. Loads
on-ramp example narratives from `data/example_narratives.json` if present.

**`server.py`** + **`frontend/`**
FastAPI backend + React frontend for the DaVinci-style editing UI described
above. `server.py` mutation endpoints (`/select`, `/reset`, `/add`,
`/remove`, `/timeline/reorder`) edit `candidates.json`/`timeline.json`
directly rather than re-running the whole pipeline, so manual edits are
fast and don't disturb other beats already in the sequence; `/select` and
`/reset` reuse a beat's already-known `target_duration` (no new narration
call), while `/add` (bringing a previously-removed beat back) generates
that beat's real narration once, same as a normal pipeline run would.

### ClipSet declarative query layer

**`clipset.py`**
The retrieval query language and engine. A "ClipSet" is just a list of
candidate dicts; each function takes a ClipSet (or enough context to build
one) and returns a new ClipSet, so queries compose by nesting:
- `match(text, k)` — CLIP similarity search, the base of every query.
- `with_object(clipset, object, min_count)` — filter to shots tagged with a
  given object (backed by the `shot_objects` DuckDB table; if a corpus
  hasn't been tagged, this constraint just matches nothing for that corpus
  instead of erroring).
- `with_attribute(clipset, attribute, value)` — filter by a precomputed
  attribute like time of day or shot type (`shot_attributes` table, same
  untagged-corpus fallback).
- `topk(clipset, k)` — truncate to the best k by score.
- `compile_query(expr, ...)` — walks a nested query expression (the JSON
  tree `plan_beats.py`'s LLM composes) and evaluates it.
- `compile_query_with_repair(expr, ...)` — compiles, and if the result is
  empty/weak (fewer than 2 candidates, or top score below 0.20), relaxes
  the query (drops its outermost constraint) and recompiles, up to 3 times.
- `load_index(corpus=None)` — loads a given corpus's embeddings/FAISS/DuckDB
  (`None` = VSPD, `"pexels"` = the Pexels corpus).

**`vocab.py`**
The fixed object vocabulary (30 words, picked for VSPD's nature-documentary
content) and attribute vocabulary (`time_of_day`, `shot_type`,
`camera_motion`, each with a few allowed values). Shared by
`tag_shots_clip.py` (what gets tagged) and `plan_beats.py` (what the LLM is
allowed to query for) — kept in one place so they can never drift apart.

**`tag_shots_clip.py`**
One-time indexing job: tags every shot in a corpus with objects/attributes
using CLIP zero-shot classification against `vocab.py`'s vocabularies,
reusing the embeddings already computed by `build_full_vspd_index.py` /
`build_pexels_index.py` (no video decoding needed — just a matrix multiply,
so it covers all 19,613 VSPD shots in well under a minute; Pexels' much
smaller corpus is near-instant). Takes an optional corpus argument (same
convention as `build_index.py`). This is presence tagging, not a real
detector — no bounding boxes, no true counts (every tagged object gets
count=1). A real detector (OWLv2) was evaluated — its per-shot detections are
more precise, but it scored worse for retrieval (R@5=0.060 at full scale,
see `docs/indexing_smoketest_findings.md`) and runs ~65s/shot on CPU, so
it isn't viable at full-index scale. Writes
`<corpus>/embeddings/shot_tags.json`, which `build_index.py` loads into
DuckDB.

**`generate_example_narratives.py`**
Generates a handful of "on-ramp" example narratives grounded in what's
actually well-represented in the (VSPD) library (reads the real
object/attribute tag frequencies from `shot_tags.json`, so examples are
reasonably guaranteed to retrieve well rather than describing content the
library doesn't have). Writes `data/example_narratives.json`, which
`app.py` loads into a `gr.Examples` row under the narrative textbox.

### Indexing / one-time setup

**`build_full_vspd_index.py`**
Embeds all 19,613 VSPD shots using CLIP with 3-frame mean-pooling (start/
middle/end frame, averaged and renormalized — the best-value config found
during method evaluation, see the findings doc). Deliberately does not
import `faiss` in the same process (faiss + torch can segfault together).
Writes `data/embeddings/embeddings.npy` + `embeddings_meta.json` and
`data/shots/shots.json`.

**`build_pexels_index.py`**
The Pexels-corpus equivalent of the above: segments each downloaded clip
into shots (reuses `segment_shots.py`'s scene detector — most Pexels clips
have no internal scene cuts, so it falls back to treating the whole clip as
one shot, which is correct here) and embeds them the same 3-frame
mean-pooling way as VSPD, into `data/pexels/{shots,embeddings}/`. Entirely
separate from VSPD's data — safe to build, rebuild, or skip without
touching it.

**`build_index.py`**
Builds the FAISS `IndexFlatIP` index and DuckDB tables from a corpus's
embeddings: `shots` (core metadata), plus `shot_objects`/`shot_attributes`
if `tag_shots_clip.py` has been run for that corpus. Takes an optional
corpus argument: no arg = VSPD (`data/{embeddings,index}/`), `pexels` =
`data/pexels/{embeddings,index}/`. Safe to re-run any time the underlying
data changes.

**`download_clips.py`**, **`segment_shots.py`**, **`embed_shots.py`**
`download_clips.py` (needs `PEXELS_API_KEY`) and `segment_shots.py` are
actively reused by `build_pexels_index.py` to build the Pexels corpus (see
above). `embed_shots.py` (single-frame embedding, no multi-frame pooling)
is fully superseded by `build_pexels_index.py` for that purpose — kept for
reference only.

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
Uses `clipset.match()`/`topk()` directly. Optional 2nd argument selects the
corpus: `python3 src/test_query.py "a lady walking" pexels`.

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

- `data/embeddings/` — VSPD's CLIP embeddings + metadata, plus
  `shot_tags.json` (object/attribute tags).
- `data/index/` — VSPD's `shots.faiss` (vector index) and `shots.db`
  (DuckDB: `shots`, `shot_objects`, `shot_attributes` tables).
- `data/shots/` — VSPD shot manifest (`shots.json`).
- `data/pexels/{shots,embeddings,index}/` — the same structure, for the
  optional Pexels corpus. Entirely independent of the `data/` VSPD files
  above.
- `data/clips_raw/` — a local subset of shot video files (VSPD's remainder
  is read from `VSPD_SHOTS_DIR`; Pexels clips live here in full).
- `data/narration/` — per-beat narration audio (gTTS), generated by
  `build_timeline.py` and reused by `render_video.py`.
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
- `PROJECT_OVERVIEW.md` — plain-language explainer of the whole project.
- `TECHNICAL_REPORT.md` — technical progress report on the editing UI and
  pipeline extensions built on top of the original pipeline.
