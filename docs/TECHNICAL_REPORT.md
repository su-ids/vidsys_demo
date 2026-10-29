# Technical Report: Editing UI for the Narrative Video Synthesis Pipeline

## Purpose of this document

This is a progress report on work done on top of the existing narrative-video-synthesis pipeline (narrative → LLM beat decomposition → CLIP retrieval → coherence rerank → timeline → ffmpeg render, documented in `docs/pipeline_reference.md`). The pipeline itself — the retrieval methodology, the model comparisons, the evaluation numbers — is prior work and is not re-litigated here. This report covers what was added on top of it: a full interactive editing UI, several extensions to the pipeline itself, and a number of bugs found and fixed along the way.

## 1. System architecture

Two new components were added, communicating over HTTP, both sitting on top of the unmodified CLI pipeline scripts:

```
┌─────────────────────┐      HTTP/JSON       ┌──────────────────────┐
│  React frontend      │◄────────────────────►│  FastAPI backend      │
│  (frontend/src/)      │   (Vite dev proxy)    │  (src/server.py)      │
└─────────────────────┘                        └───────────┬──────────┘
                                                             │ subprocess
                                                             ▼
                                          plan_beats.py → retrieve_clips.py →
                                          rerank_coherence.py → build_timeline.py →
                                          render_video.py
                                                             │
                                                             ▼
                                          data/{beats,candidates,timeline}.json
                                          output/final_video.mp4
```

**Backend (`src/server.py`, FastAPI).** Each pipeline stage still runs as an independent subprocess, exactly as the original CLI/Gradio (`app.py`) design does — this is deliberate, not incidental: `build_index.py` imports `faiss`, and `faiss` + `torch` loaded in the same process is a known segfault risk on macOS (both link OpenMP). Running each stage as a fresh process avoids that entirely and keeps the API a thin wrapper that can never drift out of sync with what the CLI scripts actually do. State is not held in server memory; each endpoint reads/writes the same `data/*.json` files the CLI pipeline already uses, so the API and the CLI tools are always looking at the same ground truth.

**Frontend (`frontend/`, React 19 + TypeScript + Vite).** A three-pane layout modeled on professional NLE (non-linear editor) software — DaVinci Resolve / Premiere Pro — rather than the original single-page Gradio form:
- **Bin** (media pool): per-beat candidate clips.
- **Sequence** (timeline): the assembled shot-by-shot cut, drag-reorderable.
- **Viewer**: video preview, either a candidate/shot preview or the rendered final output.

State is fetched from the backend on each mutating action's response (no client-side caching layer); every action (select, reorder, remove, add, render) is a `POST` that returns the full updated state, which the frontend applies directly.

## 2. Core pipeline extensions

### 2.1 Multi-candidate retrieval (already present, verified)
`retrieve_clips.py` returns the top-5 (`TOP_K = 5`) candidates per beat with cosine-similarity scores, not a single best match. `rerank_coherence.py` reorders this list (moving the LLM's coherence pick to index 0) but never discards the remainder — this was confirmed by reading the code rather than assumed, since it was a prerequisite for building a "pick a different candidate" UI feature.

### 2.2 Dual-corpus retrieval
The original pipeline only indexed VSPD (~19,613 nature-documentary shots). A second, independently-built index was added for human/urban content:
- `build_pexels_index.py` (new): downloads via the existing `download_clips.py`/Pexels API, segments each clip with the existing `segment_shots.py` scene detector (its "no scene cuts found → treat whole clip as one shot" fallback turns out to be exactly correct for short single-subject stock clips), then embeds with the same CLIP model and 3-frame mean-pooling technique used for VSPD, for embedding-space consistency between corpora.
- `build_index.py` was parameterized with an optional `corpus` argument (`None` = VSPD, unchanged default; `"pexels"` = the new corpus) so both indexes can be built independently without file-path collisions.
- `retrieve_clips.py`'s `retrieve_for_beat()` was changed to accept a list of `(corpus_name, embeddings, con, meta)` tuples, rank each corpus independently, and **merge the results by score** rather than by any manual corpus selection. This is sound because both corpora share the same embedding model and pooling method, so cosine-similarity scores are directly comparable across them. Verified with a mixed narrative (wolf/snow + woman/city-sidewalk in one prompt): the nature beat's candidates came back 100% VSPD, the urban beat's came back 100% Pexels, automatically, in a single retrieval pass.

### 2.3 Narration redesign: narrative-level instead of per-beat
Originally, `render_video.py` generated one gTTS clip per beat (from each beat's short auto-generated description) and drove each shot's on-screen duration by looping/trimming it to match that beat's own narration length. This was restructured so narration is generated **once**, from the full original narrative text, and muxed over the whole assembled sequence:
1. Every shot is trimmed to a silent clip (unchanged) and concatenated into one silent video (`concat_silent_clips`, a video-only variant of the existing concat-filter technique).
2. One narration file is generated from the complete narrative (`generate_narration`, renamed from `generate_beat_narration`).
3. Durations are reconciled without truncating either track: if the narration is longer than the assembled video, the video is loop-extended to match; if the video is longer, the narration is padded with trailing silence (`apad` filter) to match.

Net effect, beyond the requested behavior change: fewer ffmpeg/TTS invocations per render (one narration call and one duration-reconciliation step instead of N of each), so render time also improved.

### 2.4 Duration-aware shot trimming
`build_timeline.py` previously trimmed every shot to a flat 5-second cap regardless of narrative length or beat content. This was replaced with a target-duration model: total narration length is estimated from word count (150 wpm, a standard spoken-word-rate approximation) *before* any TTS call is made, then allocated across beats proportional to each beat's own description length, and used as a per-beat trim ceiling (bounded below by the existing 3-second minimum, and above by whatever footage is actually available for the chosen candidate). This was deliberately scoped to change only the *trim target*, not *candidate selection order* — the existing "first candidate meeting the duration floor, in score/rerank-priority order" logic is untouched, which matters because the UI's auto-pick/manual-override tracking (§2.5) depends on `candidates[0]` being what the timeline actually used.

Verified with beats of deliberately uneven description length: the longest-described beat produced the longest actual shot, the shortest produced the shortest, each bounded by the candidate's real available footage where that was the binding constraint.

### 2.5 Auto-pick vs. manual-override tracking
Each beat's algorithmic pick (`candidates[0]` immediately after generation) is frozen as `auto_shot_id` in `candidates.json`, stamped once per generation and never mutated afterward. `is_override` is computed on every state read (never stored) as `current_top_candidate.shot_id != auto_shot_id`, so it cannot drift out of sync with the underlying data. This backs the UI's "Auto pick" / "Manual override" badges and a "Reset to auto" action.

## 3. Editing UI features

- **Drag-and-drop, Bin → Sequence**: native HTML5 drag-and-drop (not a library) — dragging a candidate onto the Sequence either updates that beat's existing shot in place, or inserts it if the beat isn't in the sequence yet, reusing the existing `/select` and `/add` endpoints rather than a new one.
- **Right-click context menu** on Sequence shots: preview, pick a different candidate (submenu), reset to auto, remove from sequence — standard desktop-app conventions (outside-click/Escape to dismiss).
- **Remove / re-add a beat from the sequence**: previously impossible — `build_timeline.py` always included every beat. New endpoints (`POST /api/beats/{id}/remove`, `.../add`) allow dropping a beat's shot from the assembled sequence and re-inserting it later without regenerating anything.
- **Cache-busted final-video preview**: the rendered video's URL now includes a version token derived from the output file's mtime, so the viewer can't show a stale cached copy after a re-render.

## 4. Bugs found and fixed

Documented here because each was a genuine defect discovered during implementation and verification, not a pre-planned feature:

1. **Silent "undo" of sequence edits.** The handler backing both "select a candidate" and "reset to auto" unconditionally re-ran `build_timeline.py`, which rebuilds the entire sequence from `beats.json` from scratch — silently reintroducing any beat that had been previously removed from the sequence. Fixed by making both operations update the affected shot in place instead of triggering a full rebuild. Confirmed via regression test: remove a beat, perform an unrelated select/reset on a different beat, confirm the removed beat stays removed.
2. **Stale final-video cache.** The viewer's video element used a constant URL/React key, so after a re-render the browser could keep displaying a previously cached version. Fixed via the mtime-based cache-busting described in §3.
3. **Viewer stuck on preview after render.** Rendering never cleared the "currently previewing a candidate/shot" UI state, so if the user had previewed any clip during the session (normal usage), a subsequent successful render would complete on the backend but the screen would continue showing the old preview indefinitely, giving the appearance that render had silently failed.
4. **Broken Python environment.** Unrelated to application code — the project's virtual environment had been built against an Anaconda Python installation that was later uninstalled from the host machine, breaking every subprocess-spawning endpoint while leaving the already-running server process itself (and simple `GET` endpoints) apparently fine. Diagnosed from the `FileNotFoundError` in server logs and resolved by rebuilding the virtual environment from a working interpreter.

## 5. Techniques and technologies used

| Layer | Technology | Role |
|---|---|---|
| Scene/beat decomposition | LLM (GPT-4o-mini via OpenRouter) | Splits narrative into ordered beats with description/mood/keywords |
| Retrieval | CLIP (ViT-B/32), 3-frame mean-pooled embeddings, FAISS + DuckDB | Text-to-video-shot similarity search across two independently built indexes |
| Coherence reranking | LLM + CLIP zero-shot tagging | Cross-beat visual-flow-aware re-selection among top-K candidates |
| Rendering | ffmpeg (concat filter, `apad`, stream-loop extension), gTTS | Shot assembly, narration synthesis, duration reconciliation |
| Backend | FastAPI, Python subprocess orchestration | Stateless HTTP layer over the existing CLI pipeline; no reimplementation of pipeline logic |
| Frontend | React 19, TypeScript, Vite, `@dnd-kit` (sequence reordering), native HTML5 DnD (bin→sequence) | Three-pane NLE-style editor |

## 6. Verification methodology and known limitations

All verification this session was performed via direct API calls against the running backend (real OpenRouter key, real CLIP index, real ffmpeg renders) rather than through the browser — no automated browser-driving tool was available in this environment. This means: retrieval, reranking, timeline construction, rendering, and all state-mutation endpoints were exercised and checked end-to-end against real data; the actual drag gesture, right-click menu rendering, and other purely visual/interactive behavior were **not** independently confirmed and should be manually spot-checked.

## 7. Suggested future work

- Replace the current word-count-based narration-duration *estimate* (used for pre-sizing shots) with the actual gTTS-measured duration where feasible, to remove the remaining estimate/reality gap that render-time loop/pad reconciliation currently absorbs.
- Persistent multi-project storage (currently a single in-progress project, stored as flat files with no history).
- Authenticated deployment (current setup is an unauthenticated local server, only reachable via a temporary tunnel for demonstration purposes).
- Expand the shot library beyond the two current corpora (VSPD, Pexels) for broader narrative coverage.
