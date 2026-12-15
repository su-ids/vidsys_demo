# VidSys: Narrative Video Synthesis

Turn a written story into a narrated video built from **real stock footage**, then fine-tune it in a
DaVinci Resolve / Premiere-style editor.

Type something like:

> *"In the stillness of dusk, a great blue heron wades through the shallows of a tranquil marsh, its
> sharp gaze locked on the shimmering fish swimming beneath the surface. With a swift strike, it
> captures its meal."*

The system splits the story into shots ("beats"), searches ~20,000 real video clips for the best
match for each beat, arranges them on a timeline, adds a voiceover reading the story, and renders
the final video with `ffmpeg`. You can then swap clips, reorder shots, add music and overlays, and
re-render, all from the browser.

![The VidSys editor with a generated sequence](how_to_run/tutorial_screenshots/06_editor_populated.jpg)

## Get started

| I want to... | Read |
|---|---|
| **Install and run it** (Mac or Windows, no terminal) | [`SETUP.md`](SETUP.md) |
| **Learn the editor** with pictures | [Screenshot tutorial](how_to_run/tutorial_screenshots/README.md) · [printable user guide (PDF)](docs/VidSys_User_Guide.pdf) |
| **Look up a button or panel** | [`docs/USING_THE_EDITOR.md`](docs/USING_THE_EDITOR.md) |
| **Run from the terminal / develop** | [`docs/DEVELOPER_GUIDE.md`](docs/DEVELOPER_GUIDE.md) |
| **Understand how it works** | [How it works](#how-it-works) below, then [`docs/HOW_IT_WORKS.md`](docs/HOW_IT_WORKS.md) |
| **Check system requirements** | [`how_to_run/`](how_to_run/README.md) |

Every document is listed in [`docs/README.md`](docs/README.md).

---

## How it works

```
narrative (text)
   │
   ▼  plan_beats.py         LLM splits the story into ordered beats (description, mood, keywords,
   │                        verbatim narration excerpt, and a structured ClipSet query)
   ▼  retrieve_clips.py     CLIP (3-frame pooled) search over VSPD + Pexels, top-k candidates per beat,
   │                        with automatic query relaxation when a query is too strict
   ▼  rerank_coherence.py   (optional) LLM picks one candidate per beat for cross-beat visual flow
   ▼  build_timeline.py     TTS narration per beat; trims each chosen shot to fit its narration
   ▼  render_video.py       ffmpeg assembly: transitions, narration, music/overlay tracks
   │
   ▼
output/final_video.mp4
```

**Why CLIP?** Before building the pipeline we compared ways of matching a sentence to a video shot:
keyword tagging, fixed-vocabulary object detection (YOLO), open-vocabulary detection (Grounding DINO,
OWLv2), and image-text embeddings (CLIP, SigLIP). CLIP embeddings with **3-frame pooling** (start /
middle / end frame) won by a wide margin (roughly 6-8x the recall of the alternatives). Details are in
[`docs/notes/indexing_smoketest_findings.md`](docs/notes/indexing_smoketest_findings.md) and
[`docs/notes/recall_comparison_100shot.md`](docs/notes/recall_comparison_100shot.md).

### Video libraries

| Corpus | Size | Content |
|---|---|---|
| **VSPD** | 19,613 shots | Nature documentary footage (animals, forests, oceans, weather). From the [RATV repo](https://github.com/RATVDemo/RATV). |
| **Pexels** (optional) | ~290 clips | Everyday human/urban footage, added because VSPD has no people or cities. |

Both libraries are embedded the same way, so their scores are directly comparable. Retrieval
searches both and keeps whichever clips score best.

---

## The editor

A browser-based editor in the style of Premiere Pro or DaVinci Resolve. Full instructions are in
[`docs/USING_THE_EDITOR.md`](docs/USING_THE_EDITOR.md).

| Panel | What it does |
|---|---|
| **Bin** | Every beat's candidate clips with similarity scores. Click to preview, **Use** to swap into the sequence. |
| **Source / Program Monitor** | Preview a single candidate, or play the whole sequence live (video + narration + music + overlays in sync) before rendering. |
| **Timeline** | Drag to reorder beats, right-click for swap / reset / remove. Add **video overlay** and **background audio** tracks. |
| **Narration track** | Per-beat narration; click a beat to adjust speed and volume. |
| **Narrative panel** | Edit the story text and re-plan beats without starting over. |
| **Narrative Coherence panel** | Word-level diff showing how much each beat's narration drifted after reordering or "Smooth narration". |

| Start screen | Narrative + coherence panels |
|---|---|
| ![Start screen](docs/screenshots/01_start_screen.png) | ![Narrative and coherence panels](docs/screenshots/03_narrative_and_coherence_panels.png) |

> These two screenshots show a sample six-beat run (`examples/sample_run/`) with no video files on disk,
> so the clip thumbnails appear black. The [screenshot tutorial](how_to_run/tutorial_screenshots/README.md)
> shows the editor with real footage.

---

## Repository layout

```
vidsys_demo/
├── README.md                 ← you are here
├── requirements.txt
├── .env.example
├── src/                      Python backend + pipeline
│   ├── server.py             FastAPI backend for the editor
│   ├── app.py                Legacy single-page Gradio UI
│   ├── plan_beats.py  retrieve_clips.py  rerank_coherence.py  build_timeline.py  render_video.py
│   ├── clipset.py  vocab.py  ClipSet query layer (match / with_object / with_attribute / topk / relax)
│   ├── grounding.py          Earlier retrieval-grounding experiment
│   ├── renarrate_beats.py    Rewords transitions after beats are reordered
│   ├── build_*_index.py  download_clips.py  segment_shots.py  embed_shots.py  tag_shots_clip.py
│   └── eval_*.py  compare_methods_examples.py  detect_objects.py  verify_objects_owlv2.py
│                             Retrieval-method comparisons and quality metrics
├── how_to_run/               Start here: which guide to read, system requirements
│   └── tutorial_screenshots/ Screenshot tutorial (recorded with Dubble)
├── SETUP.md                  Install and run, no terminal (Mac / Windows)
├── Start VidSys.command/.bat Double-click launchers
├── scripts/launcher.py       Setup + start logic used by the launchers
├── frontend/                 React + TypeScript + Vite editor
├── docs/                     Index of every document: docs/README.md
│   ├── USING_THE_EDITOR.md   Every panel and button
│   ├── VidSys_User_Guide.pdf Illustrated user guide (printable)
│   ├── DEVELOPER_GUIDE.md    Terminal setup, index building, sharing a link
│   ├── PROJECT_OVERVIEW.md   The project in plain language
│   ├── HOW_IT_WORKS.md       Design walkthrough and known issues
│   ├── CODE_REFERENCE.md     What each source file does, data/ layout
│   ├── PIPELINE_WALKTHROUGH.md  Run the pipeline stage by stage
│   └── notes/                Research results and project history
├── notebooks/owlv2.ipynb     OWLv2 object-detection exploration
└── examples/sample_run/      Real beats / candidates / timeline JSON from a sample run
```

Large and regenerable data (`data/`, `output/`, videos, embeddings) and secrets (`.env`) are not
committed.

---

## Known limitations

- **No "no match" answer.** CLIP always returns a best guess. A beat about "a woman glancing at a
  grey sky in a crowd" once matched a clip of penguins. A confidence floor and weak-match warning is
  the top next step.
- **The Pexels library is small** (~290 clips), so human and urban stories have weak coverage.
- **LLM coherence reranking is unproven.** Across 10 test narratives it helped 3, hurt 4 and changed
  nothing in 3 ([`docs/notes/coherence_rerank_ab_test.md`](docs/notes/coherence_rerank_ab_test.md)).
- **One project at a time, and no authentication** on the backend.

---

## Contributors

- **Edwin Okwor**: editing UI (FastAPI backend + React frontend), multi-track timeline, live preview,
  narrative editing and coherence tools, Pexels corpus, quality metrics.
- **Rashmi**: retrieval-method comparison and indexing, core narrative-to-video pipeline, ClipSet
  query layer, coherence-rerank A/B test.

## License

MIT. See [LICENSE](LICENSE).
