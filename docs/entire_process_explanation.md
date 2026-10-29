# The Entire Process, Explained Simply

This is the "explain it to me like I'm smart but not in this codebase" version of everything we've done, plus answers to the open questions: how do we *score* a generated video, how do we make it faster, how do we let other tools use it, and how do we turn it into a desktop app.

---

## Part 1: The Story So Far — What We Actually Did

### The starting problem
Take a written story ("a wolf runs through a snowy forest, then a woman walks down a busy street") and turn it into an actual narrated video — automatically — using a library of real video clips instead of AI-generated footage.

### Step 1 — We tested *how* to find matching clips, before building anything else
Before writing the real pipeline, we ran a **bake-off** between different ways of matching a sentence to a video clip:

| Method | What it does | How it did |
|---|---|---|
| **Keyword tagging** | Tag each clip with words, match words in the sentence | Weak — misses anything phrased differently than the tag |
| **Object detection (YOLO)** | Detect fixed objects ("dog", "car") in each frame | Weak — real footage rarely matches the detector's narrow vocabulary |
| **Object detection (Grounding DINO / OWLv2)** | Open-vocabulary object detection — can look for *any* word, not just a fixed list | Better, but very slow (about a minute per clip) |
| **CLIP embeddings** | An AI that turns both pictures and sentences into comparable "coordinates," so you can measure how close a sentence is to a video frame | **Winner** — beat the others by 6-8x on recall |

We then improved the winner further: instead of embedding just *one* frame of a clip, we sampled the start, middle, and end frame and averaged them ("3-frame pooling"). That extra step meaningfully improved accuracy again. This comparison work and its numbers live in `docs/indexing_smoketest_findings.md`.

**Why this mattered:** it meant every later step of the project could be built on a matching method we'd already proven was the best one available, instead of guessing.

### Step 2 — We built the actual five-station pipeline
1. **Beat-splitting** — an LLM reads the story and breaks it into ordered "beats" (roughly: one shot per beat), each with a description, a mood, and search keywords.
2. **Retrieval** — CLIP searches a library of **almost 20,000 real video clips** and returns the **top 5** best-matching clips per beat (not just one).
3. **Coherence rerank** — a second LLM pass looks at *all* the beats' candidates together and picks the final clip per beat, factoring in how well it flows next to its neighbors (not just how well it matches its own beat in isolation).
4. **Timeline building** — clips get trimmed to a sensible length (based on how much of the story that beat covers) and placed in order, with dissolve-vs-cut transitions chosen by mood.
5. **Render** — one continuous narration is generated for the *whole* story (not choppy per-beat lines), and everything is assembled into a final video with `ffmpeg`. If the narration and video end up slightly different lengths, the video loops or the narration gets padded with silence so nothing gets cut short.

### Step 3 — We expanded the video library
The original library (VSPD, ~19,600 clips) is all nature-documentary footage — great for animals/forests/oceans, bad for anything involving people or cities. We added a second library (Pexels) of everyday human/urban footage, built with the exact same CLIP + 3-frame-pooling method so scores from both libraries are directly comparable. The system now searches both automatically and just keeps whichever clips score best — no manual toggle needed.

### Step 4 — We built a real editor on top of the pipeline
Originally this was a single-page form (Gradio). We built a proper three-panel editor styled after DaVinci Resolve / Premiere:
- **Bin** — every beat's candidate clips, click to preview
- **Sequence** — the assembled timeline, drag to reorder
- **Viewer** — the actual video screen

Backed by a small web server (FastAPI) that runs the same pipeline scripts, plus a React frontend. Along the way we found and fixed real bugs (edits silently undoing each other, a stale video-preview cache, a stuck preview state after rendering) — documented in `TECHNICAL_REPORT.md`.

### Step 5 — The editor became a real multi-track NLE, and a teammate's smarter search got merged in
This is everything added since the version above, documented in `WHATS_NEW.md` and `PROJECT_STATUS.md`:

- **Multi-track timeline.** The Timeline stopped being a single row of clips and became a layered editor: a **background audio track** (music/SFX, drag to position, volume, mute), **video overlay tracks** (lower-thirds, cutaways, watermarks — genuinely composited into the final render, not just cosmetic), and **narration as its own visible track** (previously baked silently into each clip) that you can click to adjust speed/volume per beat.
- **A Program Monitor that actually behaves like a preview.** Live preview now plays video + narration + music + overlays together, in sync, before you ever render. Cuts between clips used to stutter/reload — fixed by preloading the next clip in the background. A draggable playhead (scrub bar) lets you jump anywhere in the sequence, and clicking any beat in the Timeline jumps the playhead there too.
- **Narrative panel + "Update."** The story text is now its own editable panel — you can tweak the wording after generating and re-plan the beats from the edited text without starting a new project. Pressing Enter also generates, instead of requiring a button click.
- **Reordering beats, done carefully.** Dragging a beat to reorder now moves its narration with it as a single unit (wording never silently changes). A **"Smooth narration"** button appears only after a reorder and only rewords transitions ("then," "meanwhile," etc.) if you explicitly click it — this was a deliberate walk-back from an earlier version that reworded automatically, which turned out to be too aggressive. A **Narrative Coherence panel** shows a word-by-word diff of how much a beat's narration has drifted from the original text, so the effect of any reorder or smoothing pass is always visible.
- **A structured search system (`clipset.py`), merged in from a teammate's parallel work.** Independently of the editor work above, retrieval was upgraded from a single similarity search into a small composable query layer: `match()` (the existing CLIP search), `with_object()` and `with_attribute()` (filter candidates by things like time-of-day, shot framing, or objects actually present), `topk()`, and a `relax_query()` step that automatically loosens an over-strict query if it comes back empty. Two people were improving the search/generation logic at the same time; this was reviewed and merged into one working copy rather than picking one side.

### Known limitations (surfaced by real testing, not yet fixed)
Documented directly from hands-on use, in `PROJECT_STATUS.md`:

- **CLIP always returns *a* best guess, even when nothing actually matches.** There's no "I don't know." Concrete example caught in testing: a beat about "a woman glancing at a grey sky in a crowd" had no real match in either library, so the system's top pick was a clip of **penguins** — an overcast sky and a loosely crowd-like grouping of animals scored close enough to fool the ranking, despite being about a completely different subject. A confident-looking score does not mean a correct match.
- **The Pexels (human/urban) library is still small** (~289 clips) — not enough to cover most people/city scenarios, which is what drives the penguin-style failure above.
- **The two project folders share the same underlying video data and Python environment via symlinks** (`data/` and `venv/` in this folder point back at `/Users/edwinokwor/Downloads/video_editor/Rashmi/`), done deliberately to avoid re-processing ~20,000 videos twice. Worth remembering before treating these as fully independent copies, and relevant to the desktop-app packaging question in Part 7 below.
- **No login/access control on the shareable link yet** — anyone with the link can run it, including against real API usage/cost.
- **Only one project can be "in progress" at a time** — starting a new story replaces the current editable project state (rendered video files themselves persist; the editable state doesn't).

### Where that leaves us
A working pipeline end-to-end, a proven-best retrieval method, two content libraries, a genuine multi-track editing surface, and a structured/filterable search layer on top of plain CLIP similarity — but (as covered below) no formal way yet to *score* how good a generated video actually is, and no packaged way to distribute it beyond a local dev server.

---

## Part 2: The Techniques, in Plain English

| Term | What it means here |
|---|---|
| **LLM** | The ChatGPT-style AI that splits stories into beats and judges coherence |
| **CLIP** | The AI that lets you compare a sentence and a video frame directly, by turning both into "coordinates" you can measure distance between |
| **Embedding** | Those coordinates — a list of numbers representing meaning, so similarity = closeness |
| **FAISS** | A search engine built for finding "closest coordinates" fast, across thousands of clips |
| **DuckDB** | Where we store the boring facts about each clip (file path, duration, source) |
| **TTS (Text-to-Speech)** | The computer voice narrating your story |
| **ffmpeg** | The engine that actually trims, joins, and exports video/audio files |

---

## Part 3: How Do We Score a Video? (The Core Question)

Right now, "is this a good video" is judged by eyeballing it. Here's a real scoring framework, broken into the same pieces you named: local relevance, transition smoothness, and a combined global score.

### Think of it like grading a movie edit on three separate report cards

**1. Local score — "did each shot match what it was supposed to show?"**
This one's basically free — it already exists as a byproduct of retrieval. Every candidate clip already has a CLIP similarity score against its beat's description. The **local score for a beat** = that similarity score of whichever clip actually got used.

> Local Score (whole video) = average of each beat's chosen-clip similarity score

**This is also the direct fix for the "penguin problem" noted above.** A confidently-wrong match (grey sky + loosely crowd-shaped animals, scored as if it were "a woman in a crowd under a grey sky") doesn't look different from a genuinely good match *unless you set a floor*. Concretely: flag any beat whose best available local score falls below a threshold (calibrated from known-bad examples like the penguin case) as a **weak match**, and surface that as a warning badge in the editor *before* rendering, rather than discovering it in the finished video. This was already identified as the top-priority next step in `PROJECT_STATUS.md` — the scoring framework here is what makes it a real, tunable check instead of a gut feeling.

The structured search layer (`clipset.py`'s `with_object`/`with_attribute`/`relax_query`) also raises the local score directly, independent of any scoring formula: filtering candidates by objects actually present or by attributes like time-of-day narrows the field before ranking, so a "grey sky + crowd" query is less likely to settle on penguins in the first place. Scoring tells you *when* a match is bad; the structured filters are one of the tools for making fewer bad matches happen.

**2. Transition score — "does clip A flow into clip B, or does it feel jarring?"**
This is the "sunny scene cutting straight to a dark night scene" problem. We can measure this without a human watching, using two signals:
- **Visual continuity**: compare the *last frame* of clip A to the *first frame* of clip B using CLIP's image embeddings (or something cheaper like average color/brightness). A big jump = a jarring cut.
- **Mood continuity**: compare the mood tags already generated for each beat (calm, tense, joyful, etc.) — an abrupt mood swing isn't automatically bad (sometimes the story *wants* a jarring cut), but an *unplanned* one is a red flag.

> Transition Score (whole video) = average visual-similarity between every pair of adjacent clips, weighted so that mood-appropriate jumps aren't penalized

**3. Global score — combine the two, plus a couple of housekeeping checks**

```
Global Score =
    (weight_1 × Local Score)
  + (weight_2 × Transition Score)
  - (weight_3 × Duration Mismatch Penalty)   ← how much looping/padding was needed
  - (weight_4 × Repetition Penalty)          ← same clip reused too often
```

The weights (`weight_1`...`weight_4`) don't need to be guessed — you can **calibrate them against human taste**: collect ~20-30 generated videos, have a few people rate each one 1-10, then find the weights that make the formula's score line up best with the human ratings (a simple regression — nothing fancy needed). Redo this calibration occasionally as the pipeline changes.

**On top of the automatic score**, periodically spot-check with an **LLM-as-judge**: show it a strip of the sequence's thumbnails plus the story, ask it to rate flow 1-10 and explain why. This catches things pure math misses (like "this shot is literally the wrong species of animal") without needing a human every single time.

---

## Part 4: "Limit This to a Retrieval Problem" — The Elegant Version

You asked about narrowing this down to a retrieval problem to make it optimizable. Here's the actual clean way to do that — and it also *replaces* the current LLM-based coherence reranker with something faster and deterministic.

**The insight:** picking the best clip per beat, while also caring about how each choice flows into its neighbors, is *exactly* the same shape of problem as finding the best route on a map, or as how speech-recognition software picks the most likely sentence. It's called a **shortest-path / Viterbi problem**, and it has a fast, exact solution — no LLM guesswork required:

```
Beat 1        Beat 2        Beat 3
 ○ clip A ---- ○ clip A ---- ○ clip A
 ○ clip B ---- ○ clip B ---- ○ clip B      Pick ONE clip per beat (one path
 ○ clip C ---- ○ clip C ---- ○ clip C       left to right) that maximizes:
 ○ clip D ---- ○ clip D ---- ○ clip D       (sum of local scores) +
 ○ clip E ---- ○ clip E ---- ○ clip E       (sum of transition scores)
```

- Each **node** = one of the top-5 candidate clips for a beat, weighted by its local score.
- Each **edge** between a beat's candidate and the next beat's candidate = the transition score between those two specific clips.
- The "best video" = the highest-total-score path through this grid — solvable exactly, in a fraction of a second, because there are only 5 candidates per beat.

**Why this matters practically:**
- It's the *same math* used for the scoring formula in Part 3 — so scoring and picking-the-best-sequence become the same system, not two separate ones.
- It's dramatically faster and cheaper than sending everything to an LLM for coherence judgment, and it's deterministic (same inputs → same output, easy to test).
- The LLM reranker isn't necessarily thrown away — it can stay as a *tie-breaker* or a periodic quality auditor, while this graph-search approach handles the actual per-render decision.

### Making retrieval itself faster
- FAISS already supports approximate search indexes (HNSW / IVF) that trade a tiny bit of accuracy for much faster lookup — worth switching to once the library grows past current size.
- Cache embeddings (already done — that's what the index *is*), and batch multiple beats' searches into one FAISS call instead of one-at-a-time.
- The DP/graph-search step above is cheap by construction (5 candidates × a handful of beats), so it's not a speed concern — the actual bottleneck is LLM calls (beat-splitting, and reranking if kept) and the render step (TTS + ffmpeg), not retrieval.

---

## Part 5: How Do We Grade the *Entire* Video (End-to-End)?

Combine three layers, each catching what the others miss:

1. **Automatic composite score** (Part 3's formula) — run on every single generated video, free, instant, trendable over time.
2. **Occasional LLM-judge pass** — catches semantic mistakes math-based scoring can't see (wrong content, factual mismatches).
3. **Real usage signal** — the editor already tracks whether a user kept or swapped out each AI-picked clip (`is_override`). Track the **override rate** over time across real sessions — it's the closest thing to ground truth for "was the AI's pick actually good," and it's already being captured with zero extra instrumentation needed.

Watch all three trend in the same direction as you improve the pipeline — if the automatic score goes up but the override rate doesn't improve, the formula's weights need recalibrating against real behavior.

---

## Part 6: Exporting to Other Platforms

Two very different meanings of "export," worth separating:

**A. Exporting the finished video** — already solved. The output is a standard `.mp4`, which already works everywhere (YouTube, TikTok, Premiere, DaVinci, anywhere).

**B. Exporting the *editable project*** — so someone could open your exact cut (clip choices, order, trim points) inside Premiere, DaVinci Resolve, or Final Cut and keep editing there. This needs an **EDL / XML export** — professional video editors all understand a shared interchange format:
- **CMX3600 EDL** — the oldest, simplest, universally-supported format (just clip in/out points and order).
- **Final Cut Pro XML (FCPXML)** or **Premiere XML** — richer (supports transitions, some metadata), each NLE can import these.
- Since we already know exactly which clip, in-point, out-point, and transition was used for every shot (it's all sitting in `timeline.json`), writing an EDL/XML exporter is mostly a formatting exercise, not new logic.

**C. Exposing this as a service other apps can call** — the FastAPI backend already speaks JSON over HTTP; turning it into something other tools can integrate with mainly means adding authentication (API keys), rate limiting, and stable versioned endpoints — the pipeline logic itself wouldn't need to change.

---

## Part 7: Turning This into a Desktop App

Current shape: a Python backend (with heavy ML libraries — CLIP, FAISS, PyTorch) + a React frontend, run as two separate local dev servers.

Two realistic paths:

| Approach | How it works | Trade-off |
|---|---|---|
| **Fully local desktop app** | Wrap the React frontend in a lightweight desktop shell (**Tauri** is the modern lightweight choice — smaller and faster than Electron), and bundle the Python backend as a background "sidecar" process (packaged with PyInstaller so users don't need to install Python themselves) | Everything runs offline, no server costs, but the download is large (PyTorch + CLIP + the video library are multiple GB) |
| **Thin desktop client + hosted backend** | Same desktop shell, but it just talks to a backend running on a server you host (the video library and CLIP model stay server-side) | Small, fast download; users need internet; you carry hosting cost |

**Recommendation:** start with the thin-client version — it reuses the FastAPI backend almost unchanged (same one that would power "export as a service" in Part 6B), and it avoids asking every user to download several gigabytes of ML models and an entire nature-documentary video library just to open the app. If offline use becomes a real requirement later, the fully-local bundled version is the fallback, not the starting point.

One packaging detail worth flagging now: the current working copy's `data/` and `venv/` are **symlinks** pointing at a separate folder on this machine, not real local copies (done to avoid re-processing ~20,000 clips twice across two working folders). Either desktop-app path needs those resolved to real, self-contained paths before packaging — a symlink to a specific developer's machine obviously won't exist on a user's computer.

---

## Quick-Reference Summary

| Question | Short answer |
|---|---|
| How do we know a *shot choice* is good? | Its CLIP similarity score to its beat — already computed, just needs to be tracked as "Local Score" |
| How do we know two shots flow well together? | Compare last-frame-of-A to first-frame-of-B (visual) + mood-tag continuity (semantic) |
| How do we grade the whole video? | Weighted formula: Local + Transition − Duration-mismatch − Repetition, calibrated against a small human-rated sample |
| How do we make picking clips faster/more principled? | Reframe it as a shortest-path problem across the 5 candidates per beat — solvable exactly, instantly, replacing/backing up the LLM reranker |
| How do we speed up search itself? | Approximate FAISS indexes (HNSW/IVF) + batched queries as the library grows |
| How do we export elsewhere? | `.mp4` already works everywhere; add EDL/XML export for NLE software; add API auth for other apps |
| How do we make it a desktop app? | Tauri shell + thin client talking to a hosted backend (recommended first step), with a fully-bundled offline version as a later option |
