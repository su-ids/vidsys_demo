"""Double-click launcher for VidSys (run by "Start VidSys.command" on macOS and
"Start VidSys.bat" on Windows).

Does every setup step a newcomer would otherwise do in a terminal, asking
questions through pop-up dialogs instead:
  1. finds a suitable Python (3.10-3.13) and creates venv/ with requirements
  2. makes sure ffmpeg/ffprobe are available (downloads a copy if not)
  3. asks for the OpenRouter API key and writes .env
  4. downloads the search index (and, optionally, the Pexels footage)
  5. locates the VSPD video folder
  6. starts the server and opens the editor in the browser

Only uses the standard library, and stays Python 3.8-compatible, because it
runs on whatever Python the system has before the venv exists.
"""
import hashlib
import json
import os
import platform
import shutil
import signal
import subprocess
import sys
import time
import urllib.request
import webbrowser
import zipfile
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
DATA_DIR = ROOT / "data"
VENV_DIR = ROOT / "venv"
ENV_FILE = ROOT / ".env"
SOURCES_FILE = ROOT / "scripts" / "data_sources.json"
SETUP_DOC = ROOT / "SETUP.md"
DEFAULT_VSPD_DIR = DATA_DIR / "vspd_shots"
PYTHON_DOWNLOAD_URL = "https://www.python.org/downloads/release/python-31311/"
OPENROUTER_KEYS_URL = "https://openrouter.ai/keys"
VSPD_DOWNLOAD_URL = "https://drive.google.com/drive/folders/1VFtgqw8QivFwUHx5E4vawIj7vW3oH0As"
FIRST_PORT = 8000

IS_MAC = sys.platform == "darwin"
IS_WINDOWS = os.name == "nt"
APP_TITLE = "VidSys"


# --------------------------------------------------------------------------
# Dialogs: AppleScript on macOS (always present), Tk elsewhere, console last.
# --------------------------------------------------------------------------

def _osascript(script):
    result = subprocess.run(["osascript", "-e", script], capture_output=True, text=True)
    return result.returncode, result.stdout.strip()


def _as_str(text):
    return '"' + text.replace("\\", "\\\\").replace('"', '\\"') + '"'


_tk_root = None


def _tk():
    global _tk_root
    if _tk_root is None:
        import tkinter
        _tk_root = tkinter.Tk()
        _tk_root.withdraw()
        _tk_root.attributes("-topmost", True)
    return _tk_root


def info(message):
    print("\n" + message + "\n")
    if IS_MAC:
        _osascript("display dialog %s with title %s buttons {\"OK\"} default button 1"
                   % (_as_str(message), _as_str(APP_TITLE)))
        return
    try:
        from tkinter import messagebox
        _tk()
        messagebox.showinfo(APP_TITLE, message)
    except Exception:
        input("Press Enter to continue...")


def choose(message, buttons):
    """Show `message` with up to three buttons; return the label clicked
    (the last button is the default)."""
    print("\n" + message)
    if IS_MAC:
        code, out = _osascript(
            "display dialog %s with title %s buttons {%s} default button %d"
            % (_as_str(message), _as_str(APP_TITLE), ", ".join(_as_str(b) for b in buttons), len(buttons)))
        if code != 0:
            return buttons[0]
        return out.split("button returned:", 1)[-1].split(",")[0].strip()
    try:
        import tkinter
        root = _tk()
        picked = {"value": buttons[0]}
        win = tkinter.Toplevel(root)
        win.title(APP_TITLE)
        win.attributes("-topmost", True)
        tkinter.Label(win, text=message, justify="left", wraplength=460, padx=16, pady=16).pack()
        row = tkinter.Frame(win, pady=10)
        row.pack()

        def pick(label):
            picked["value"] = label
            win.destroy()

        for label in buttons:
            tkinter.Button(row, text=label, width=18, command=lambda l=label: pick(l)).pack(side="left", padx=4)
        win.protocol("WM_DELETE_WINDOW", lambda: pick(buttons[0]))
        root.wait_window(win)
        return picked["value"]
    except Exception:
        for i, b in enumerate(buttons, 1):
            print("  %d) %s" % (i, b))
        answer = input("Choose a number: ").strip()
        return buttons[int(answer) - 1] if answer.isdigit() and 0 < int(answer) <= len(buttons) else buttons[-1]


def ask_text(message):
    print("\n" + message)
    if IS_MAC:
        code, out = _osascript(
            "display dialog %s with title %s default answer \"\" buttons {\"Cancel\", \"OK\"} default button 2"
            % (_as_str(message), _as_str(APP_TITLE)))
        if code != 0:
            return ""
        return out.split("text returned:", 1)[-1].strip()
    try:
        from tkinter import simpledialog
        return (simpledialog.askstring(APP_TITLE, message, parent=_tk()) or "").strip()
    except Exception:
        return input("> ").strip()


def pick_folder(message):
    print("\n" + message)
    if IS_MAC:
        code, out = _osascript("POSIX path of (choose folder with prompt %s)" % _as_str(message))
        return Path(out) if code == 0 and out else None
    try:
        from tkinter import filedialog
        folder = filedialog.askdirectory(title=message, parent=_tk())
        return Path(folder) if folder else None
    except Exception:
        answer = input("Folder path: ").strip().strip('"')
        return Path(answer) if answer else None


def fail(message, url=None):
    if url and choose(message, ["Close", "Open download page"]) == "Open download page":
        webbrowser.open(url)
    elif not url:
        info(message)
    sys.exit(1)


def step(text):
    print("\n==> " + text, flush=True)


# --------------------------------------------------------------------------
# .env helpers
# --------------------------------------------------------------------------

def read_env():
    values = {}
    if ENV_FILE.exists():
        for line in ENV_FILE.read_text(encoding="utf-8").splitlines():
            if "=" in line and not line.lstrip().startswith("#"):
                key, value = line.split("=", 1)
                values[key.strip()] = value.strip().strip('"').strip("'")
    return values


def set_env(key, value):
    lines = ENV_FILE.read_text(encoding="utf-8").splitlines() if ENV_FILE.exists() else []
    lines = [l for l in lines if not l.split("=", 1)[0].strip() == key]
    lines.append("%s=%s" % (key, value))
    ENV_FILE.write_text("\n".join(lines) + "\n", encoding="utf-8")


# --------------------------------------------------------------------------
# Setup steps
# --------------------------------------------------------------------------

def python_version(exe):
    try:
        out = subprocess.run([exe, "-c", "import sys; print('%d.%d' % sys.version_info[:2])"],
                             capture_output=True, text=True, timeout=30).stdout.strip()
        major, minor = out.split(".")
        return int(major), int(minor)
    except Exception:
        return None


def find_python():
    """A Python 3.10-3.13 (PyTorch doesn't support newer ones yet), newest first."""
    candidates = [sys.executable]
    for minor in (13, 12, 11, 10):
        if IS_WINDOWS:
            launcher = shutil.which("py")
            if launcher:
                out = subprocess.run([launcher, "-3.%d" % minor, "-c", "import sys; print(sys.executable)"],
                                     capture_output=True, text=True).stdout.strip()
                if out:
                    candidates.append(out)
            candidates.append(str(Path(os.environ.get("LOCALAPPDATA", "")) / "Programs" / "Python"
                                  / ("Python3%d" % minor) / "python.exe"))
        else:
            candidates += [shutil.which("python3.%d" % minor) or "",
                           "/Library/Frameworks/Python.framework/Versions/3.%d/bin/python3" % minor,
                           "/opt/homebrew/bin/python3.%d" % minor,
                           "/usr/local/bin/python3.%d" % minor]
    best = None
    for exe in candidates:
        if exe and Path(exe).exists():
            version = python_version(exe)
            if version and (3, 10) <= version <= (3, 13) and (best is None or version > best[0]):
                best = (version, exe)
    return best[1] if best else None


def venv_python():
    if IS_WINDOWS:
        return VENV_DIR / "Scripts" / "python.exe"
    return VENV_DIR / "bin" / "python"


def ensure_venv():
    requirements = ROOT / "requirements.txt"
    marker = VENV_DIR / ".vidsys-installed"
    wanted = hashlib.sha256(requirements.read_bytes()).hexdigest()
    if venv_python().exists() and marker.exists() and marker.read_text().strip() == wanted:
        return
    if not venv_python().exists():
        python = find_python()
        if not python:
            fail("VidSys needs Python 3.13 (3.10 to 3.13 also work).\n\n"
                 "Download and install it, then double-click Start VidSys again.\n"
                 "On Windows, tick \"Add python.exe to PATH\" in the installer.",
                 PYTHON_DOWNLOAD_URL)
        step("Creating the Python environment (first run only)")
        subprocess.run([python, "-m", "venv", str(VENV_DIR)], check=True)
    step("Installing packages. The first run takes 5-15 minutes; later runs skip this.")
    subprocess.run([str(venv_python()), "-m", "pip", "install", "--upgrade", "pip"], check=False)
    result = subprocess.run([str(venv_python()), "-m", "pip", "install", "-r", str(requirements)])
    if result.returncode != 0:
        fail("Installing packages failed. Check your internet connection and try again.\n"
             "The messages in the VidSys window say what went wrong.")
    marker.write_text(wanted)


def ensure_ffmpeg(env):
    if shutil.which("ffmpeg") and shutil.which("ffprobe"):
        return
    step("Getting ffmpeg (first run only)")
    out = subprocess.run(
        [str(venv_python()), "-c",
         "from static_ffmpeg import run; print(run.get_or_fetch_platform_executables_else_raise()[0])"],
        capture_output=True, text=True)
    lines = out.stdout.strip().splitlines()
    if out.returncode != 0 or not lines:
        print(out.stderr)
        fail("Couldn't download ffmpeg, which VidSys needs to make videos.\n"
             "Check your internet connection and try again.")
    env["PATH"] = str(Path(lines[-1]).parent) + os.pathsep + env["PATH"]


def ensure_api_key():
    if read_env().get("OPENROUTER_API_KEY"):
        return
    webbrowser.open(OPENROUTER_KEYS_URL)
    key = ask_text("VidSys uses OpenRouter for its AI steps.\n\n"
                   "Sign in on the page that just opened, click \"Create key\",\n"
                   "then paste the key here:")
    if not key:
        fail("VidSys can't run without an OpenRouter API key.\n"
             "Double-click Start VidSys again when you have one.")
    set_env("OPENROUTER_API_KEY", key)


def load_sources():
    try:
        return json.loads(SOURCES_FILE.read_text(encoding="utf-8"))
    except Exception:
        return {}


def download_zip(url, label):
    """Download a data zip (Google Drive or a direct link) and unpack it into
    the repo root; the zips contain a top-level data/ folder."""
    DATA_DIR.mkdir(exist_ok=True)
    target = DATA_DIR / ("_download_%s.zip" % label)
    step("Downloading %s" % label)
    if "drive.google.com" in url:
        # Pass gdown the bare file id from a ".../file/d/<id>/view" share
        # link: every gdown version accepts that (newer ones dropped --fuzzy).
        import re
        match = re.search(r"/file/d/([\w-]+)|[?&]id=([\w-]+)", url)
        file_id = (match.group(1) or match.group(2)) if match else url
        result = subprocess.run([str(venv_python()), "-m", "gdown", file_id, "-O", str(target)])
        ok = result.returncode == 0
    else:
        try:
            urllib.request.urlretrieve(url, str(target))
            ok = True
        except Exception as exc:
            print(exc)
            ok = False
    if not ok or not zipfile.is_zipfile(str(target)):
        if target.exists():
            target.unlink()
        return False
    step("Unpacking %s" % label)
    with zipfile.ZipFile(str(target)) as z:
        z.extractall(str(ROOT))
    target.unlink()
    return True


def ensure_index():
    if (DATA_DIR / "index" / "shots.db").exists() and (DATA_DIR / "embeddings" / "embeddings.npy").exists():
        return
    url = load_sources().get("index", "")
    if not url or not download_zip(url, "the search index"):
        fail("Couldn't download the VidSys search index (vidsys-index.zip).\n\n"
             "Download it yourself using the link in SETUP.md, unzip it, and put the\n"
             "\"data\" folder inside the vidsys_demo folder. Then double-click Start VidSys again.")


def ensure_pexels():
    skip_marker = DATA_DIR / ".skip-pexels"
    if (DATA_DIR / "pexels" / "index" / "shots.db").exists() or skip_marker.exists():
        return
    url = load_sources().get("pexels", "")
    if not url:
        return
    answer = choose("Download the optional people & city footage (Pexels, 1.6 GB)?\n\n"
                    "VSPD only has nature footage. Without this, stories about people\n"
                    "or cities get poor matches. You can add it later by deleting\n"
                    "data/.skip-pexels.",
                    ["Skip", "Download"])
    if answer == "Download" and download_zip(url, "the Pexels footage"):
        return
    if answer == "Download":
        info("The Pexels download failed. VidSys will run with nature footage only.")
    skip_marker.write_text("")


def find_mp4_folder(folder, depth=3):
    """The folder itself if it holds .mp4 shots, else the first sub-folder
    (up to `depth` levels down) that does, since unpacking RATV's shots.tar
    can add extra folder levels."""
    if not folder or not folder.is_dir():
        return None
    if next(folder.glob("*.mp4"), None) is not None:
        return folder
    if depth > 0:
        for sub in sorted(p for p in folder.iterdir() if p.is_dir()):
            found = find_mp4_folder(sub, depth - 1)
            if found:
                return found
    return None


def unpack_vspd_tar():
    """If the user dropped RATV's shots.tar into data/ (or data/vspd_shots/),
    unpack it into data/vspd_shots/ and delete the tar to free 5 GB."""
    for tar_path in (DATA_DIR / "shots.tar", DEFAULT_VSPD_DIR / "shots.tar"):
        if not tar_path.exists():
            continue
        import tarfile
        step("Unpacking the VSPD videos (5 GB, a few minutes, first run only)")
        DEFAULT_VSPD_DIR.mkdir(parents=True, exist_ok=True)
        with tarfile.open(str(tar_path)) as tar:
            if hasattr(tarfile, "data_filter"):
                tar.extractall(str(DEFAULT_VSPD_DIR), filter="data")
            else:
                tar.extractall(str(DEFAULT_VSPD_DIR))
        tar_path.unlink()
        return


def ensure_vspd():
    configured = read_env().get("VSPD_SHOTS_DIR", "")
    if configured and find_mp4_folder(Path(configured), depth=0):
        return
    unpack_vspd_tar()
    found = find_mp4_folder(DEFAULT_VSPD_DIR)
    while not found:
        answer = choose("VidSys can't find the VSPD nature videos (~19,600 .mp4 files).\n\n"
                        "Download shots.tar (5 GB), put it in the vidsys_demo/data folder,\n"
                        "and double-click Start VidSys again. If you already have the\n"
                        "videos somewhere else, click \"Choose folder\".",
                        ["Continue without videos", "Open download page", "Choose folder"])
        if answer == "Open download page":
            webbrowser.open(VSPD_DOWNLOAD_URL)
            continue
        if answer == "Continue without videos":
            info("VidSys will start, but clip previews and rendering need the VSPD videos.")
            return
        found = find_mp4_folder(pick_folder("Choose the folder that contains the VSPD .mp4 files"))
    set_env("VSPD_SHOTS_DIR", found.resolve().as_posix())


def ensure_frontend():
    if (ROOT / "frontend" / "dist" / "index.html").exists():
        return
    npm = shutil.which("npm")
    if not npm:
        fail("The editor page (frontend/dist) is missing and Node.js isn't installed to build it.\n"
             "Download the project again from GitHub; the download includes it.")
    step("Building the editor page")
    subprocess.run([npm, "install"], cwd=str(ROOT / "frontend"), check=True, shell=IS_WINDOWS)
    subprocess.run([npm, "run", "build"], cwd=str(ROOT / "frontend"), check=True, shell=IS_WINDOWS)


# --------------------------------------------------------------------------
# Running the server
# --------------------------------------------------------------------------

def url_ok(url):
    try:
        with urllib.request.urlopen(url, timeout=2) as response:
            return response.status == 200
    except Exception:
        return False


def port_free(port):
    import socket
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as s:
        return s.connect_ex(("127.0.0.1", port)) != 0


def run_server(env):
    # Already running from an earlier double-click: just open it again.
    if url_ok("http://127.0.0.1:%d/api/state" % FIRST_PORT) and url_ok("http://127.0.0.1:%d/" % FIRST_PORT):
        webbrowser.open("http://localhost:%d" % FIRST_PORT)
        print("VidSys is already running; opened it in your browser.")
        return
    port = next(p for p in range(FIRST_PORT, FIRST_PORT + 50) if port_free(p))
    url = "http://localhost:%d" % port
    step("Starting VidSys")
    server = subprocess.Popen(
        [str(venv_python()), "-m", "uvicorn", "src.server:app", "--host", "127.0.0.1", "--port", str(port)],
        cwd=str(ROOT), env=env)

    stopping = []

    def stop(*_):
        # Only ask the server to quit; the main code below notices it exited.
        # (Waiting on it here would deadlock with the main code's own wait.)
        stopping.append(True)
        if server.poll() is None:
            server.terminate()

    for sig in ("SIGINT", "SIGTERM", "SIGHUP"):
        if hasattr(signal, sig):
            signal.signal(getattr(signal, sig), stop)

    deadline = time.time() + 180
    while not url_ok(url + "/api/state"):
        if server.poll() is not None:
            if stopping:
                return
            fail("VidSys stopped while starting. The messages in the VidSys window say why.")
        if time.time() > deadline:
            server.terminate()
            fail("VidSys took too long to start. Try double-clicking Start VidSys again.")
        time.sleep(1)

    webbrowser.open(url)
    print("\n" + "=" * 60)
    print("  VidSys is running at %s" % url)
    print("  Keep this window open while you use it.")
    print("  To stop VidSys, close this window.")
    print("=" * 60 + "\n", flush=True)
    server.wait()


def main():
    os.chdir(str(ROOT))
    print("VidSys launcher (%s, Python %s)" % (platform.system(), platform.python_version()))
    env = dict(os.environ)
    if IS_MAC:
        # Finder-launched apps don't get Homebrew on PATH.
        env["PATH"] = os.pathsep.join(["/opt/homebrew/bin", "/usr/local/bin", env.get("PATH", "")])
        os.environ["PATH"] = env["PATH"]
    ensure_venv()
    ensure_ffmpeg(env)
    ensure_api_key()
    ensure_index()
    ensure_pexels()
    ensure_vspd()
    ensure_frontend()
    run_server(env)


if __name__ == "__main__":
    try:
        main()
    except SystemExit:
        raise
    except Exception as exc:
        import traceback
        traceback.print_exc()
        fail("VidSys hit an unexpected error:\n\n%s\n\nThe VidSys window has the details." % exc)
