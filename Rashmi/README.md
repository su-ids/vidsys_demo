# Rashmi — Indexing & Retrieval

Code only — no `data/`, `venv/`, `output/`, or `.env` (too large / regenerable / secret). See setup below.

## What this is

Comparison of indexing/retrieval methods (embedding-based, keyword-based, object detection) for matching narrative text to video shots, plus a working narrative → video pipeline built on the winning method. Full writeup of findings: `docs/indexing_smoketest_findings.md`. Full step-by-step guide to running the pipeline with real example output: `docs/pipeline_walkthrough.md`.

**Bottom line finding**: CLIP-style embedding retrieval (with 3-frame pooling) beats keyword-tagging and object detection by 6-8x on recall. Full reasoning and numbers in the docs above.

## Setup

```bash
python3 -m venv venv
source venv/bin/activate
pip install -r requirements.txt
```

Create a `.env` file with:
```
PEXELS_API_KEY=...
OPENROUTER_API_KEY=...
VSPD_SHOTS_DIR=/absolute/path/to/vspd_raw/shots_full
```
VSPD dataset (19,613 shots) is downloadable from the RATV repo: https://github.com/RATVDemo/RATV

Build the index once (~30 min):
```bash
python3 src/build_full_vspd_index.py
python3 src/build_index.py
```

## The production pipeline (use these)

Run in order — each step reads the previous step's output from `data/`:

| Script | What it does |
|---|---|
| `plan_beats.py` | LLM (GPT-4o-mini via OpenRouter) splits a narrative into ordered "beats," each with a description, mood, and search keywords. `python3 src/plan_beats.py "your narrative here"` |
| `retrieve_clips.py` | Embeds each beat with CLIP and finds the top-5 closest-matching shots from the FAISS index (searches across all 19,613 shots). |
| `rerank_coherence.py` | LLM picks one final shot per beat considering the *whole* narrative and all beats' candidates together (for visual/narrative flow), not just each beat's best score in isolation. |
| `build_timeline.py` | Rule-based (no AI): sequences the chosen shots, trims durations, picks transitions (dissolve vs. cut) based on mood. |
| `verify_objects_owlv2.py` | Runs OWLv2 (open-vocabulary object detection) on just the final selected shots to independently confirm the retrieved content actually contains what each beat asked for. Slow (~65s/shot), but only runs on ~5-6 shots so it's fast enough to use. |
| `render_video.py` | Generates per-beat narration (gTTS) and assembles the final video with ffmpeg. |
| `app.py` | Gradio UI wrapping the whole pipeline above — run `python3 src/app.py`, open `http://localhost:7860`. Includes a "improve a shot" feature to manually swap a beat's clip and re-render. |

Supporting/one-time scripts:

| Script | What it does |
|---|---|
| `build_full_vspd_index.py` | One-time: embeds all 19,613 VSPD shots using CLIP with 3-frame mean-pooling (samples start/middle/end of each shot, averages the embeddings — this is the improvement that beat plain single-frame embedding). Run once before using the pipeline. |
| `build_index.py` | Builds the FAISS (similarity search) + DuckDB (metadata) index from the embeddings `build_full_vspd_index.py` produces. Run right after it. |
| `test_query.py` | Quick sanity check — give it one text query, see the top-5 matching shots with scores, no narrative/beats/LLM needed. `python3 src/test_query.py "a bear cub walking through snow"` |

## Evaluation scripts (used to decide CLIP was the best method — not part of the live pipeline)

These were used to produce the numbers in `docs/indexing_smoketest_findings.md`, run against the full 200-query VSPD test set:

| Script | What it tests |
|---|---|
| `eval_vspd_smoketest.py` | CLIP single-frame embedding retrieval, and a keyword-tagging baseline (CLIP used as a zero-shot tagger + literal word-overlap scoring). |
| `eval_vspd_embedding_siglip.py` | Same as above but with SigLIP instead of CLIP. |
| `eval_vspd_multiframe_pooling.py` | CLIP with 3-frame mean-pooling and max-similarity pooling (the improvement that beat single-frame). |
| `eval_vspd_multiframe_siglip.py` | Same multi-frame pooling test but with SigLIP — checks whether the CLIP/SigLIP gap and the pooling gain stack (they don't — see doc). |
| `eval_vspd_object_detection_yolo.py` | YOLOv8n (fixed 80-class vocabulary) as an indexing method — scores badly, vocabulary mismatch with nature-documentary content. |
| `eval_vspd_object_detection_dino.py` | Grounding DINO (open-vocabulary detector) — too slow on CPU for full-scale testing, and doesn't reliably discriminate between different shots even with a good vocabulary. |
| `eval_vspd_object_detection_owlv2.py` | OWLv2 (open-vocabulary detector, the model actually named in the proposal) — genuinely discriminates between shots correctly, unlike Grounding DINO, but still slow on CPU (~65s/shot). |
| `compare_methods_examples.py` | Prints side-by-side ranked results (embedding vs. keyword vs. YOLO) for a handful of real queries, so you can see *why* one method beats another on a concrete example, not just the aggregate numbers. |

## Earlier scaffolding (predates the indexing comparison above — some superseded, some unfinished)

| Script | Status |
|---|---|
| `download_clips.py` | Downloads a small demo library from Pexels (~200 clips, categories like "city street," "crowd people," "sunrise sunset"). Used for early testing before switching to VSPD for evaluation (VSPD has ground truth to measure recall against; Pexels doesn't). |
| `segment_shots.py` | Uses PySceneDetect to split downloaded clips into shots. Found to work poorly on the Pexels clips specifically (not enough scene change within each clip to split on) — not an issue for VSPD, which is already pre-segmented into individual shots. |
| `embed_shots.py` | CLIP single-frame embedding for a small/demo shot library (`data/clips_raw`) — superseded by `build_full_vspd_index.py` for the full VSPD corpus, but still useful if you want to index a smaller custom library (e.g. the Pexels demo set) quickly. |
| `detect_objects.py` | Runs OWLViT (an earlier, lighter model than OWLv2) over a shot library with a fixed candidate-label list, producing `objects.json`. Written to support `grounding.py` below, but never actually run in this project — `objects.json` doesn't exist anywhere. |
| `grounding.py` | Implements part of the proposal's "concept existence check before searching" idea: `concept_exists()` checks whether a beat's keyword appears anywhere in the object-detection index before bothering to search, plus a `relax()` step that loosens a query if results come back weak. **Not wired into the live pipeline and never actually run** — it depends on `objects.json` (see `detect_objects.py` above), which doesn't exist. Worth resurrecting if we want the proposal's grounding-check feature for real; would need `detect_objects.py` run first (ideally with OWLv2 instead of the older OWLViT) to generate `objects.json`.
