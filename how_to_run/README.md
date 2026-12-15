# Start here

Pick the guide that fits you. This page also lists what VidSys runs on.

| I want to... | Read |
|---|---|
| Install and run VidSys with no terminal (Mac or Windows) | [`SETUP.md`](../SETUP.md) |
| Learn the editor step by step, with pictures | [Screenshot tutorial](tutorial_screenshots/README.md), or the printable [user guide PDF](../docs/VidSys_User_Guide.pdf) |
| Look up what a button or panel does | [`docs/USING_THE_EDITOR.md`](../docs/USING_THE_EDITOR.md) |
| Run it from the terminal, build the index, or change the code | [`docs/DEVELOPER_GUIDE.md`](../docs/DEVELOPER_GUIDE.md) |
| Understand how it works | [`docs/HOW_IT_WORKS.md`](../docs/HOW_IT_WORKS.md) |

---

## Running platform

### Operating systems

| Platform | Supported | How to start |
|---|---|---|
| **macOS** (Apple Silicon M1–M4 or Intel) | Yes | Double-click `Start VidSys.command` |
| **Windows 10 / 11** (64-bit) | Yes | Double-click `Start VidSys.bat` |
| **Linux** | Terminal only | `python3 scripts/launcher.py`, or see the [developer guide](../docs/DEVELOPER_GUIDE.md) |

Developed and tested on macOS (Apple Silicon).

### Software

| Requirement | Version | Notes |
|---|---|---|
| **Python** | **3.10 – 3.13** (3.13 recommended) | 3.14+ won't work yet because PyTorch doesn't support it. Download: https://www.python.org/downloads/release/python-31311/ |
| **ffmpeg / ffprobe** | any recent | The launcher downloads a copy automatically if it isn't installed. |
| **Node.js** | 18+ | Only needed for frontend development. The built editor (`frontend/dist`) is included, so the double-click launchers don't need it. |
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
