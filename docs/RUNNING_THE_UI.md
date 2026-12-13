# Running the Editing UI

A quick-start guide for running the DaVinci Resolve-style editing UI (media bin /
sequence timeline / viewer) end to end — what to install, what the dataset is,
and how to bring both servers up. For a plain-language overview of what the
project does, see `PROJECT_OVERVIEW.md`. For the file-by-file pipeline
reference, see `docs/pipeline_reference.md`.

## 1. Prerequisites

Install these before anything else:

- **Python 3.13**
- **Node.js** (18+ recommended, for the Vite/React frontend)
- **ffmpeg** — must be on your `PATH` (`ffmpeg -version` to check). This is
  what actually trims/muxes/concatenates the final video; without it,
  `render_video.py` (and the "Render" button in the UI) will fail.
  - macOS: `brew install ffmpeg`
  - Ubuntu/Debian: `sudo apt install ffmpeg`
- API keys (see step 3):
  - An **OpenRouter** account/key — used for every LLM call (beat planning,
    query composition, coherence reranking).
  - A **Pexels** API key — only if you also want the optional Pexels corpus
    built (nature-only VSPD retrieval works without it).

## 2. The dataset — what it is and how to get it

Two video corpora are searched together at retrieval time:

- **VSPD** — ~19,600 BBC/Attenborough-style nature-documentary shots. This is
  the primary, required corpus. It is **not included in this repo** (raw
  video is never committed — see `.gitignore`); download it from the RATV
  repo: https://github.com/RATVDemo/RATV
- **Pexels** — a smaller, optional corpus of everyday human/urban footage
  (people, streets, crowds), fetched via the Pexels API. Added because VSPD
  alone has no good matches for narratives involving people or cities.
  Retrieval works fine with VSPD alone if you skip this.

None of the actual clips, embeddings, or FAISS/DuckDB index files live in
git — they're large, regenerable, and excluded by `.gitignore` (`data/`,
`output/`). You have two options:

- **Build the index yourself** from a fresh VSPD download (one-time, see step
  4 below — the full-library embedding step takes a while on CPU, see the
  timing note in `docs/pipeline_reference.md`'s "One-time indexing" section).
- **Download the pre-built index (recommended)**: already-built
  `embeddings/` and `index/` folders are shared as one zip (76 MB), so you
  don't need to re-embed ~20,000 shots from scratch:
  [`vidsys-index.zip`](https://drive.google.com/file/d/19Vutb6fUq0hsSjEGnRSvW2-c1pWoe5bK/view?usp=sharing)
  (the `Start VidSys` launchers download this automatically).

  Unzip it and merge the `data` folder inside into this project's `data/`
  directory, so you end up with:
  ```
  vidsys_demo/
    data/
      embeddings/
        embeddings.npy
        embeddings_meta.json
        shot_tags.json
      index/
        shots.faiss
        shots.db
  ```
  (`data/` doesn't exist yet in a fresh checkout — create it if needed.)
  This covers the VSPD corpus only; retrieval works with just this, no
  further indexing required. The optional Pexels corpus (step 4) still
  needs to be built separately if you want it.

Either way, once `data/embeddings/` and `data/index/` exist, you don't need
to touch indexing again unless the shot library changes.

## 3. Environment setup

```bash
python3 -m venv venv
source venv/bin/activate
pip install -r requirements.txt
```

Copy `.env.example` to `.env` and fill in the real values:

```bash
cp .env.example .env
```

- `OPENROUTER_API_KEY` — your OpenRouter key.
- `VSPD_SHOTS_DIR` — absolute path to wherever you downloaded the full VSPD
  shot library (only a subset is copied into `data/clips_raw/`; the rest are
  read from here at render/verify time).
- `PEXELS_API_KEY` — only required if building the optional Pexels corpus.

**Never commit `.env`** — it's already gitignored.

## 4. One-time indexing (skip if you downloaded the pre-built `data/` from step 2)

```bash
python3 src/build_full_vspd_index.py   # embed all shots (CLIP, 3-frame pooling)
python3 src/build_index.py             # build FAISS index + DuckDB tables
python3 src/tag_shots_clip.py          # tag shots with objects/attributes
python3 src/build_index.py             # re-run to load the tags into DuckDB
```

Optional Pexels corpus:

```bash
python3 src/download_clips.py          # needs PEXELS_API_KEY, fetches ~200 clips
python3 src/build_pexels_index.py
python3 src/build_index.py pexels
python3 src/tag_shots_clip.py pexels
python3 src/build_index.py pexels
```

See `docs/pipeline_reference.md`'s "One-time indexing" section for why `build_index.py` runs
twice per corpus, and `docs/indexing_smoketest_findings.md` for why this
particular embedding method (CLIP + 3-frame pooling) was chosen.

## 5. Running the UI

Two dev servers, in separate terminals, both from this folder
(the repo root, `vidsys_demo/`):

```bash
# Terminal 1 — backend (venv activated)
uvicorn src.server:app --reload --port 8000

# Terminal 2 — frontend
cd frontend
npm install   # first time only
npm run dev
```

Open `http://localhost:5173`. The Vite dev server proxies `/api` requests to
the backend on port 8000 (see `frontend/vite.config.ts`).

Not a developer? The double-click launchers in [`SETUP.md`](../SETUP.md) do all
of this for you. They serve the built editor (`frontend/dist`) straight from the
backend at `http://localhost:8000`, so Node.js isn't needed. After changing
the frontend, run `npm run build` and commit `frontend/dist`.

### Sharing a link so others can use it

To let someone on another computer open the app, keep both servers from
above running and start a Cloudflare quick tunnel in a third terminal
(no account needed). If you started VidSys with the launcher instead, use
`--url http://localhost:8000`.

```bash
# Terminal 3 — public link (install once: brew install cloudflared)
cloudflared tunnel --url http://localhost:5173
```

After a few seconds it prints a URL like
`https://random-words-here.trycloudflare.com`. Send that to anyone; it opens
the same editor. Only port 5173 needs to be shared, because the frontend
already proxies `/api` to the backend, and `vite.config.ts` already allows
`*.trycloudflare.com` hosts.

Things to know:

- **The link only works while all three terminals are running** and your
  computer is awake. Closing the tunnel ends the link.
- **The URL changes every time** you restart `cloudflared`, so send the new one.
- **Everyone shares one project.** There's a single `data/` folder, so two
  people generating at once overwrite each other's beats and timeline.
- **Runs use your OpenRouter key**, so anyone with the link spends your
  credits. Only share it with people you trust, and stop the tunnel when done.

For people on the same Wi-Fi only, you can skip the tunnel: run
`npm run dev -- --host`, and they open `http://<your-computer's-IP>:5173`
(find the IP with `ipconfig getifaddr en0`).

## 6. Using the UI

1. Type a narrative (or click a suggested example, if
   `data/example_narratives.json` exists) and click **Generate**.
2. **Bin** (left panel) shows each beat's candidate clips — click one to
   preview it in the **Viewer** (center), click **Use** (or drag it) to
   assign it to that beat.
3. **Sequence** (bottom panel) is the timeline — drag blocks to reorder,
   right-click a block for preview / swap / reset-to-auto / remove.
4. Click **Render** to (re)build `output/final_video.mp4`, then download it
   or watch it in the Viewer.

## Troubleshooting

- **`ffmpeg: command not found`** — install it (step 1) and restart both
  servers.
- **Retrieval returns nothing / "index not built"** — `data/embeddings/` and
  `data/index/` don't exist yet; run step 4, or copy a pre-built `data/`.
- **Pexels beats never show candidates** — expected if you skipped the
  optional Pexels corpus; VSPD-only retrieval still works, it just won't
  find good matches for human/urban content.
- **Frontend loads but Generate does nothing** — check the backend terminal
  for errors; confirm it's running on port 8000 and `.env` has a valid
  `OPENROUTER_API_KEY`.

## Further reading

- `docs/pipeline_reference.md` — full file-by-file pipeline reference.
- `docs/pipeline_walkthrough.md` — step-by-step run-through with real output.
- `docs/how_it_works.md` / `PROJECT_OVERVIEW.md` — plain-language explanation
  of the whole system.
- `docs/indexing_smoketest_findings.md` — why CLIP + 3-frame pooling was
  chosen for retrieval.
