# How to run VidSys

This folder is the starting point for getting VidSys running. It covers what
platforms VidSys runs on, the two ways to start it, and a step-by-step picture
tutorial (in [`tutorial_screenshots/`](tutorial_screenshots/)).

| I want to... | Go to |
|---|---|
| Run it without a terminal (double-click) | [Option A](#option-a-double-click-mac-or-windows) and the full guide in [`../SETUP.md`](../SETUP.md) |
| Run it from the terminal / develop on it | [Option B](#option-b-from-the-terminal-developers) and [`../docs/RUNNING_THE_UI.md`](../docs/RUNNING_THE_UI.md) |
| Follow along with pictures | [`tutorial_screenshots/`](tutorial_screenshots/) |

---

## Running platform

### Operating systems

| Platform | Supported | How to start |
|---|---|---|
| **macOS** (Apple Silicon M1–M4 or Intel) | Yes | Double-click `Start VidSys.command` |
| **Windows 10 / 11** (64-bit) | Yes | Double-click `Start VidSys.bat` |
| **Linux** | Terminal only | Option B below (or `python3 scripts/launcher.py`) |

Developed and tested on macOS (Apple Silicon).

### Software

| Requirement | Version | Notes |
|---|---|---|
| **Python** | **3.10 – 3.13** (3.13 recommended) | 3.14+ won't work yet because PyTorch doesn't support it. Download: https://www.python.org/downloads/release/python-31311/ |
| **ffmpeg / ffprobe** | any recent | The launcher downloads a copy automatically if it isn't installed. |
| **Node.js** | 18+ | Only needed for frontend development (Option B). The built editor (`frontend/dist`) is included, so the double-click launchers don't need it. |
| **Web browser** | Chrome, Edge, Safari or Firefox (current) | The editor runs at `http://localhost:8000`. |
| **OpenRouter API key** | — | Required for the AI steps (beat planning, narration smoothing). A few cents per video. https://openrouter.ai/keys |
| **Pexels API key** | — | Optional, only for rebuilding the Pexels corpus. |

### Hardware

| | Minimum | Recommended |
|---|---|---|
| **Disk space** | ~15 GB free | 20 GB+ (VSPD videos 5 GB, Python packages ~5 GB, optional Pexels footage 1.6 GB) |
| **Memory (RAM)** | 8 GB | 16 GB |
| **GPU** | Not needed | Running the editor works on CPU. An NVIDIA (CUDA) GPU only speeds up *rebuilding* the search index from scratch, which most users never do. |
| **Internet** | Needed for first-time setup and for the AI steps | |

### Ports

The app runs locally on **port 8000** (the launcher picks the next free port,
8001–8049, if 8000 is busy). In developer mode the frontend dev server uses
**port 5173**.

---

## Option A: Double-click (Mac or Windows)

1. Install **Python 3.13** (on Windows, tick **"Add python.exe to PATH"**).
2. Download this repo (green **Code** button → **Download ZIP**) and unzip it.
3. Download `shots.tar` (the VSPD nature videos, 5 GB) and put it in a `data/`
   folder inside the repo. Don't unzip it.
4. Double-click **`Start VidSys.command`** (Mac) or **`Start VidSys.bat`** (Windows).
5. The first run installs everything (5–15 min), asks for your OpenRouter key,
   downloads the search index and opens the editor in your browser.

After that, starting VidSys is a single double-click. Keep the VidSys window
open while you use it; close it to stop.

Full details, download links and troubleshooting: [`../SETUP.md`](../SETUP.md).

**Once it's open:** see [`../docs/USING_THE_EDITOR.md`](../docs/USING_THE_EDITOR.md) for how to
use the editor (stories, Bin, Source and Program Monitors, swapping clips, rendering), or follow the
[screenshot tutorial](tutorial_screenshots/README.md). A printable version with install steps and
troubleshooting is in [`../docs/VidSys_User_Guide.pdf`](../docs/VidSys_User_Guide.pdf).

## Option B: From the terminal (developers)

```bash
# 1. Python environment
python3.13 -m venv venv
source venv/bin/activate            # Windows: venv\Scripts\activate
pip install -r requirements.txt

# 2. Secrets
cp .env.example .env                # fill in OPENROUTER_API_KEY and VSPD_SHOTS_DIR

# 3. Search index: download the pre-built index into data/
#    (scripts/data_sources.json has the link; the launcher does this for you)

# 4. Run (two terminals)
uvicorn src.server:app --reload --port 8000
cd frontend && npm install && npm run dev       # open http://localhost:5173
```

Full developer guide: [`../docs/RUNNING_THE_UI.md`](../docs/RUNNING_THE_UI.md).
