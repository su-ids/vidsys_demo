# What changed in this update

Context: the project spec named EvaDB as the intended engine for retrieval.
EvaDB's GitHub repo is archived (no commits since May 2024) and installing
it breaks this project's environment (forces an old `pydantic` version
incompatible with `gradio`/`fastapi`). This update replaces it with a
hand-built equivalent on top of the FAISS/DuckDB index already in use,
implementing the same declarative query pattern the spec described
(a search composed of `match` + optional `with_object`/`with_attribute`
filters + `topk`), without depending on the dead package.

## New files

- **`vocab.py`** — the fixed list of objects (e.g. "car", "mammal") and
  attributes (time of day, shot type, camera motion) the system can filter
  by. Kept in one place so the tagging step and the query-composition step
  can never drift out of sync with each other.

- **`clipset.py`** — the new query engine. A search can now be built as
  `match(text)` optionally narrowed by `with_object(...)` and/or
  `with_attribute(...)`, then cut down to the best results with `topk(...)`.
  Includes an automatic repair step: if a query's filters are too strict
  and return too few/weak results, it drops the least essential filter and
  retries, up to 3 times, before giving up.

- **`tag_shots_clip.py`** — one-time indexing job. Tags every shot in the
  library with which objects/attributes it appears to contain (using CLIP
  zero-shot classification against `vocab.py`'s lists), so `with_object`/
  `with_attribute` have something to check against. Only needs to be run
  once, or whenever the shot library changes.

- **`generate_example_narratives.py`** — generates the "click to try"
  example narratives shown under the input box in the UI. Picks example
  content grounded in what's actually well-represented in the library
  (reads real tag frequencies), so the examples are reasonably guaranteed
  to retrieve well.

## Modified files

- **`plan_beats.py`** — the LLM now also composes a structured search
  query per beat (not just keywords), following `clipset.py`'s query
  format. The query is validated against the real vocabulary and falls
  back to a plain search if it doesn't come out right. Also fixed: a
  token-limit bug where longer narratives could get cut off mid-response
  from the LLM.

- **`retrieve_clips.py`** — rewritten to run each beat's query through the
  new query engine instead of one flat text search. Also now writes a
  debug log (`data/trajectory.jsonl`) — one line per beat per run, showing
  what was searched, whether the query had to be auto-loosened, and what
  got picked.

- **`build_index.py`** — now also loads the object/attribute tags (from
  `tag_shots_clip.py`) into the database, in addition to what it already
  built.

- **`app.py`** — added the example-narratives row under the input
  textbox. No other UI or pipeline-calling changes.

- **`test_query.py`** — small standalone test script, updated to match the
  new query engine (a previous version briefly broke after the
  `retrieve_clips.py` rewrite; fixed and verified working).

## Removed

- **`grounding.py`** — an earlier, never-actually-wired-in attempt at the
  auto-repair idea above (it depended on a file that was never generated).
  Properly rebuilt inside `clipset.py` instead, so this was dead code and
  has been deleted rather than left alongside the working version.

## Not touched

`rerank_coherence.py`, `build_timeline.py`, `render_video.py` are
unchanged — same behavior as before this update.

## Relevant for UI work

- `data/beats.json` and `data/candidates.json` (generated at runtime, not
  included here) now carry a few extra fields per beat: `query` (the
  composed search expression), and in candidates also `final_query`,
  `repair_attempts`, `coverage_status`. Not currently shown in the UI, but
  available if a future UI wants to surface "this beat's search was
  auto-adjusted" or display the actual query used.
- No change to how the UI calls the pipeline — `app.py`'s `run_step()`/
  `run_pipeline()` functions and subprocess-per-stage pattern are
  untouched, so anything built on top of that calling convention keeps
  working without modification.

## Not included in this zip

`data/` (embeddings, index, video clips) and `.env` (API keys) — too large
and/or environment-specific to send this way. See `README.md` for how to
set those up (requires `OPENROUTER_API_KEY` and `VSPD_SHOTS_DIR`).
