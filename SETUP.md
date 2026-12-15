# Setting up VidSys (no terminal needed)

This guide gets VidSys running on your own computer, on **Mac or Windows**. You
only click and drag files. There's no terminal and no coding.

You set it up once (about 30 minutes, mostly downloads). After that, starting
VidSys is a single double-click.

---

## What you need

- A Mac or Windows computer with about **15 GB of free space**
- An internet connection
- A free **OpenRouter** account, for the AI steps. Each story you turn into a
  video costs a few cents of credit.

Full system requirements (supported systems, memory, ports) are in
[`how_to_run/`](how_to_run/README.md).

---

## Step 1: Install Python

VidSys is written in Python, so your computer needs it once.

1. Go to **https://www.python.org/downloads/release/python-31311/**
2. Scroll to **Files** and download:
   - **Mac:** *macOS 64-bit universal2 installer*
   - **Windows:** *Windows installer (64-bit)*
3. Open the downloaded file and click through the installer.
   - **Windows:** on the first screen, tick **"Add python.exe to PATH"** before
     clicking *Install Now*.

## Step 2: Download VidSys

1. On the VidSys GitHub page, click the green **Code** button, then
   **Download ZIP**.
2. Unzip it by double-clicking the file. You get a folder called
   `vidsys_demo-main`.
3. Move that folder somewhere easy to find, like **Documents**.

## Step 3: Download the nature videos (VSPD)

VidSys builds videos from about 19,600 short nature clips called the **VSPD
dataset**, shared by the RATV research project.

1. Go to the RATV download page:
   **https://drive.google.com/drive/folders/1VFtgqw8QivFwUHx5E4vawIj7vW3oH0As**
2. Download **`shots.tar`** (5 GB). Google will say it can't scan the file for
   viruses because it's large. Click **Download anyway**.
3. Inside your VidSys folder, create a folder called **`data`** (if it isn't
   there already) and move `shots.tar` into it:

   ```
   vidsys_demo-main/
     data/
       shots.tar      <- put it here; don't unzip it
     Start VidSys.command
     Start VidSys.bat
     ...
   ```

   VidSys unpacks it for you the first time it starts, then deletes the
   `.tar` to free up space.

> Already have the VSPD videos unpacked somewhere? Skip this step. VidSys asks
> where they are, and you can pick the folder.

## Step 4: Get an OpenRouter API key

1. Go to **https://openrouter.ai**, sign up, and add a few dollars of credit.
2. Go to **https://openrouter.ai/keys** and click **Create key**.
3. Copy the key (it starts with `sk-or-`). VidSys asks you to paste it in the
   next step.

Keep your key private. Anyone who has it can spend your credit.

## Step 5: Start VidSys

Open your VidSys folder and double-click:

- **Mac:** `Start VidSys.command`
- **Windows:** `Start VidSys.bat`

**The first time only,** your computer may block it because it came from the
internet:

- **Mac:** a message says it "cannot be opened". Click **Done**, then
  **right-click** `Start VidSys.command` → **Open** → **Open**. If there's no
  Open button, go to **System Settings → Privacy & Security**, scroll down and
  click **Open Anyway**.
- **Windows:** a blue "Windows protected your PC" box appears. Click
  **More info** → **Run anyway**.

A window opens and VidSys sets itself up. The first time, it:

1. installs what it needs (**5–15 minutes**)
2. asks you to paste your **OpenRouter key**
3. downloads its search index (about 80 MB)
4. asks whether you want the optional **people & city footage**
   (1.6 GB). The nature clips have no people or cities, so say yes if your
   stories have them.
5. unpacks the nature videos (a few minutes)

Then the editor opens in your web browser. 🎉

**Keep the VidSys window open while you use it.** Close it to stop VidSys.

## Every time after that

Double-click **Start VidSys**. The editor opens in your browser in a few
seconds.

---

## Using VidSys

1. Type a short story in the box at the top, **or** click one of the
   **Try one of these** examples, then click **Generate**. It takes a minute
   or two.
2. The **Bin** on the left shows clip choices for each part (beat) of your
   story. Click a clip to watch it in the **Source Monitor**. Click **Use** to
   put it in your video in place of the current clip.
3. The **Program Monitor** on the right plays your whole video. Use **▶ / ⏸**
   to play or pause, and **⏮ / ⏭** to jump between shots. Drag along the
   Timeline ruler to scrub.
4. The **Timeline** at the bottom is your video in order. Drag beats to
   reorder them, or right-click a beat for more options.
5. Click **Render** to make the final video, then click **Download**.

Every button is explained in [`docs/USING_THE_EDITOR.md`](docs/USING_THE_EDITOR.md),
and the [screenshot tutorial](how_to_run/tutorial_screenshots/README.md) walks
through a real session.

---

## If something goes wrong

| Problem | Fix |
|---|---|
| "VidSys needs Python 3.13" | Do Step 1, then double-click Start VidSys again. |
| Mac says the file "cannot be opened" | See the right-click → **Open** tip in Step 5. |
| Windows opens the file in Notepad | You double-clicked the `.command` file. Use **`Start VidSys.bat`**. |
| "Installing packages failed" | Check your internet connection and double-click Start VidSys again. It continues where it left off. |
| "Couldn't download the search index" | Download `vidsys-index.zip` from the link below, unzip it, and move the `data` folder inside it into your VidSys folder. If a `data` folder already exists, merge them. |
| Clip previews are black, or Render fails | VidSys can't find the nature videos. Put `shots.tar` in the `data` folder (Step 3) and restart VidSys. |
| Generate fails right away | Your OpenRouter key is wrong or out of credit. Open the `.env` file in the VidSys folder with a text editor, fix the `OPENROUTER_API_KEY=` line, save, and restart VidSys. (On Mac, press **Cmd+Shift+.** in Finder to see hidden files like `.env`.) |

**Manual download links** (VidSys normally downloads these itself):

- Search index, required (76 MB): [`vidsys-index.zip`](https://github.com/su-ids/vidsys_demo/releases/download/data-v1/vidsys-index.zip)
- People & city footage, optional (1.6 GB): [`vidsys-pexels.zip`](https://drive.google.com/file/d/1ZfplZqanHhL_SQGtu9Z59v5awleo4XKj/view?usp=sharing)

Both zips contain a `data` folder that goes inside your VidSys folder.
