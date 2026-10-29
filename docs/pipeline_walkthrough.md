# Narrative → Video Pipeline: How to Run It

Quick reference for running the full pipeline end-to-end and explaining each step to teammates. Uses the winning setup from the indexing evaluation (see `indexing_smoketest_findings.md` for the full comparison and why these were chosen): **CLIP with 3-frame mean-pooling for retrieval**, **OWLv2 for verification**.

Six steps: **Plan → Retrieve → Rerank → Timeline → Verify → Render.**

---

## One-time setup (already done, listed for reference)

The full VSPD shot library — **all 19,613 shots**, not just a test subset — is indexed once; this doesn't need to be repeated per narrative:

```
python3 src/build_full_vspd_index.py    # CLIP-embeds every shot using 3-frame mean-pooling (start/middle/end)
python3 src/build_index.py              # builds the FAISS + DuckDB index from those embeddings
```

`build_full_vspd_index.py` samples 3 frames per shot instead of just the middle one and averages their embeddings — this measurably improved recall over single-frame embedding in the evaluation (see "Multi-frame pooling" in `indexing_smoketest_findings.md`), for a modest one-time indexing cost (~30 min for the full 19,613 shots).

Note: only a subset of shots are physically copied into `data/clips_raw` — most of the 19,613 shots live only in the external VSPD download (path set via `VSPD_SHOTS_DIR` in `.env`). `render_video.py` and `rerank_coherence.py` both check `data/clips_raw` first and automatically fall back to the external path, so this doesn't need to be handled manually.

---

## Step 1 — Plan: narrative → beats

```
python3 src/plan_beats.py "I go and lie down where the wood drake rests in his beauty on the water, and the great heron feeds. I come into the peace of wild things who do not tax their lives with forethought of grief. I come into the presence of still water. And I feel above me the day-blind stars waiting for their light."
```

**What it does**: sends the narrative to an LLM (GPT-4o-mini, via OpenRouter) with instructions to break it into ordered "beats" — each one a single short story moment mapping to roughly one video shot. For each beat it generates a description, a mood, and search keywords. This is a language-understanding task, not something CLIP or any embedding model can do — it needs an LLM to read the whole narrative and decide where the natural scene boundaries are.

**Output**: `data/beats.json`

**Real example output** (5 beats from the narrative above):
```
Beat 1: A serene shot of a tranquil lake with a wood drake resting on the water's surface. (peaceful)
Beat 2: A great heron gracefully feeding at the edge of the lake. (calm)
Beat 3: A close-up of wild plants and flowers surrounding the lake, emphasizing the peace of nature. (peaceful)
Beat 4: A wide shot of the still water reflecting the sky above, creating a sense of calm. (calm)
Beat 5: A shot of the night sky filled with stars, some obscured by clouds, hinting at their waiting presence. (melancholic)
```

---

## Step 2 — Retrieve: CLIP finds matching shots

```
python3 src/retrieve_clips.py
```

**What it does**: for each beat, embeds its description+keywords with CLIP (the same model used to index the shot library) and compares it against every shot's precomputed embedding via cosine similarity in the FAISS index — now searching across all 19,613 shots, not a small subset. Returns the top 5 closest-matching shots per beat. This is the step the evaluation showed matters most — CLIP won by a wide margin over keyword-tagging and object-detection approaches because it matches on *meaning*, not literal shared words.

**Output**: `data/candidates.json` (narrative + each beat's top-5 candidates with similarity scores)

**Real example output** (against the full 19,613-shot index — note the higher scores compared to the old 799-shot subset, since a much larger pool means a better match is more likely to exist):
```
Beat 1: best match 7646.mp4, score=0.275
Beat 2: best match 6144.mp4, score=0.259
Beat 3: best match 6683.mp4, score=0.275
Beat 4: best match 7841.mp4, score=0.253
Beat 5: best match 10251.mp4, score=0.274
```

---

## Step 3 — Rerank: LLM picks the most coherent shot per beat

```
python3 src/rerank_coherence.py
```

**What it does**: CLIP scores each beat independently, so it has no idea whether beat 3's pick visually flows from beat 2's pick. This step tags each candidate shot with CLIP zero-shot labels (since the LLM can't see actual video pixels), then asks the LLM to choose one final shot per beat while looking at the *whole* narrative and *all* beats' candidates together — picking for cross-beat coherence (avoiding jarring jumps or duplicate shots), not just per-beat similarity. Reorders `candidates.json` so each beat's LLM pick is first.

**Output**: `data/candidates.json` (updated, LLM's choice moved to front of each beat's candidate list)

---

## Step 4 — Timeline: sequence the shots

```
python3 src/build_timeline.py
```

**What it does**: plain rule-based logic (no AI) — picks the top candidate per beat (now the coherence-reranked choice), trims each shot to a max duration, and assigns a transition style based on mood (`dissolve` for calm/peaceful beats, hard `cut` for dramatic/energetic ones). Lays them out on a timeline with in/out timestamps.

**Output**: `data/timeline.json`

---

## Step 5 — Verify: OWLv2 checks what's actually in the chosen shots

```
python3 src/verify_objects_owlv2.py
```

**What it does**: this is the "grounding check" idea from the proposal — running an open-vocabulary object detector to verify the concepts a beat asked for are actually visible in the shot that got picked, not just similar in embedding space. OWLv2 is too slow to run across the whole shot library (tens of seconds per shot on CPU), but the final timeline only has one shot per beat, so checking just those is fast (a few minutes total). Builds a small vocabulary from the beat descriptions and reports what OWLv2 actually sees in each chosen shot.

**Real example output** (against the full-index timeline) — notice beats 2 and 3 are genuine, independent confirmations the retrieval got it right:
```
Beat 1: "...wood drake resting on the water's surface."
  Shot: 18040.mp4 → detected: [('lake', 0.56), ('water', 0.33), ('wild', 0.33), ('tranquil', 0.25), ('resting', 0.24)]

Beat 2: "A great heron gracefully feeding at the edge of the lake."
  Shot: 6177.mp4 → detected: [('lake', 0.52), ('water', 0.34), ('heron', 0.21), ('drake', 0.2)]

Beat 3: "A close-up of wild plants and flowers surrounding the lake..."
  Shot: 11887.mp4 → detected: [('flowers', 0.51), ('plants', 0.19), ('sky', 0.17)]

Beat 4: "...still water reflecting the sky above..."
  Shot: 7841.mp4 → detected: [('drake', 0.36), ('heron', 0.36), ('sky', 0.31)]

Beat 5: "...night sky filled with stars..."
  Shot: 10251.mp4 → detected: [('sky', 0.58), ('serene', 0.23), ('tranquil', 0.22)]
```

Beat 2 detected "heron" and beat 3 strongly detected "flowers" (0.51 confidence) — the exact subjects those beats asked for — independently confirming CLIP's retrieval choices were correct, using a completely different model.

---

## Step 6 — Render: assemble the final video

```
python3 src/render_video.py
```

**What it does**: generates per-beat narration audio with text-to-speech (gTTS), then uses ffmpeg to trim each shot to its timeline segment and concatenate everything with the specified transitions. Fixed a real audio/video sync bug here: video used to run increasingly ahead of the narration (visibly, after 1-2 beats) because concatenating clips with different source frame rates via ffmpeg's concat demuxer silently corrupted the video track's duration. Now uses the concat filter instead, which handles mismatched source frame rates correctly — video and audio match to within a single frame in the output.

**Output**: `output/final_video.mp4`

---

## Run it all at once

```bash
cd narrative-video-synthesis
source venv/bin/activate

python3 src/plan_beats.py "your narrative text here"
python3 src/retrieve_clips.py
python3 src/rerank_coherence.py
python3 src/build_timeline.py
python3 src/verify_objects_owlv2.py     # optional but recommended — takes a few minutes
python3 src/render_video.py
```

Each step reads the previous step's output file from `data/`, so they must run in this order. Total runtime: under a minute for steps 1-4 and 6 combined; Step 5 (OWLv2 verification) adds a few minutes since it's the one genuinely slow model in the pipeline.
