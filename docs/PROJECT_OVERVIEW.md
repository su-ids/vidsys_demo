# What This Project Is (the simple version)

This project turns a **written story** into an **actual video** — automatically — and then gives you a professional video-editing screen (like Adobe Premiere or DaVinci Resolve) to fine-tune the result by hand.

Type something like:

> "A wolf runs through a snowy forest at dawn, then a woman walks down a busy city street."

...and the system finds real video clips that match, arranges them in order, adds a computer voice reading your story out loud, and gives you an editor to swap out any clip you don't like before the final video gets made.

---

## The big idea

Normally, making a video like this takes hours: you'd have to search through thousands of video clips yourself, pick the right ones, cut them to the right length, arrange them in order, record a voiceover, and stitch it all together in a video editor.

This project does the first 90% of that automatically using AI, and then hands you a familiar-looking video editor (media library + timeline + preview screen) to do the last 10% — the creative fine-tuning — yourself.

---

## How it works, step by step

Think of it like an assembly line with five AI-powered stations:

1. **You type a story.** Just a sentence or a paragraph — whatever you want the video to be about.

2. **An AI breaks your story into "beats."** A "beat" is one small moment in the story — roughly what would be one shot in a movie. This AI is a large language model (the same technology behind ChatGPT) — it reads your whole story and decides where the natural scene breaks are, kind of like a movie storyboard artist would.

3. **A second AI searches a huge video library for matching footage.** For every beat, it searches through **almost 20,000 real video clips** and finds the ones that look most like what that beat describes. This works using something called **CLIP** — an AI model that understands pictures and words in the same "language," so it can compare a sentence like "a wolf running in snow" directly against actual video frames and score how well they match.

4. **A third AI double-checks the choices for flow.** The clip that scores best for one beat in isolation might not look good *next to* the clip chosen for the beat before or after it (imagine cutting from a bright sunny scene straight to a dark night scene — jarring). This step looks at all the choices together and picks the version that flows best as a *sequence*, not just shot-by-shot.

5. **The clips get trimmed and arranged.** Each clip is cut down to a sensible length and placed in order. A computer voice (text-to-speech, like Siri reading a book) narrates your **entire original story**, and everything gets combined into one finished video file using video-editing software running behind the scenes (called `ffmpeg`).

Once that's done, you land in the actual editor — see below.

---

## The video library — two sources

The system searches two different libraries of video clips, and automatically pulls from whichever one actually has the right content for each beat:

- **VSPD**: ~19,600 nature-documentary clips (animals, forests, oceans, weather).
- **Pexels**: a smaller library of everyday human/city footage (people walking, streets, crowds) — added specifically because the nature library alone couldn't find good matches for anything involving people or cities.

You never have to pick which library to search — the system searches both for every beat and just keeps whichever clips score best, regardless of which library they came from.

---

## The editor you get afterward

Once a video is generated, you land in a three-panel editor styled after professional tools like DaVinci Resolve:

- **Bin** (left panel): every beat, with its best-matching video clips shown as thumbnails. Click one to preview it. Click "Use" (or drag it) to swap it into your video.
- **Sequence** (bottom panel): your video's timeline — one block per shot, arranged in order. Drag blocks to reorder them. Right-click a block for more options (preview, swap, remove).
- **Viewer** (center panel): the actual video screen — shows either your finished video or whatever clip you're currently previewing.

You can:
- Swap any beat's clip for a different one (by clicking or dragging).
- Reorder shots by dragging them.
- Remove a shot from the sequence, or add it back later.
- See at a glance which shots are "auto-picked" by the AI vs. ones you manually chose, and reset any manual choice back to the AI's original pick.
- Click **Render** to actually build the final video file, then download it.

---

## The techniques used, explained simply

| Term | What it actually means here |
|---|---|
| **LLM (large language model)** | The same kind of AI behind ChatGPT. Used to read your story and split it into beats, and later to judge which clips flow best together. |
| **CLIP** | An AI that can compare a sentence and a picture/video frame and tell you how well they match — this is what "finds matching footage" actually means under the hood. |
| **Embeddings** | A way of turning both text and images into lists of numbers that can be directly compared for similarity — this is the math CLIP uses to "search" video by meaning instead of by keyword. |
| **Text-to-speech (TTS)** | A computer-generated voice reading text out loud — this is what narrates your story in the final video. |
| **ffmpeg** | Free video-editing software with no visual interface, controlled entirely by typed commands — used behind the scenes to trim, combine, and export video/audio. |
| **Backend / API** | The "engine room" — a Python program that does all the AI work and video processing, and answers requests from the editor screen. |
| **Frontend** | The part you actually see and click on — built with React (a common tool for building interactive websites). |

---

## What we've achieved so far

- A working pipeline: **story → beats → matching video clips → coherence check → arranged timeline → narrated final video.**
- Searches **two** video libraries at once (nature + everyday/city footage) and automatically uses whichever fits each beat.
- Finds the **top 5** matching clips per beat (not just one), so you have real choices, not just whatever the AI picked first.
- A professional-style editor: media bin, drag-and-drop timeline, right-click menus, live preview, add/remove/reorder shots, manual-override tracking with one-click "reset to AI's pick."
- The narration reads your **whole story**, not robotic disconnected sentences per scene.
- Shot lengths are no longer one-size-fits-all — they're sized based on how much of the story that scene actually covers, so pacing feels more natural.
- Found and fixed several real bugs along the way — including one where editing the sequence could silently undo earlier edits, and one where the preview screen could get "stuck" showing an old clip instead of your finished video.

## What we're still working on

- Right now, shot **selection** timing (how long a clip *could* be trimmed to) is smarter, but the actual video-vs-narration length matching still happens somewhat after the fact (looping video or padding the voiceover with silence to make the lengths meet) rather than being perfectly planned out from the start.

---

## Future plans for the editor

Ideas for what could come next (not yet built):

- **Real thumbnail images** for clips instead of using the video files themselves as previews (faster loading).
- **On-screen progress steps** while a video is generating ("Planning story → Finding clips → Checking flow → Building video") instead of one generic "please wait."
- **More editing tools** — trimming a clip's in/out points directly on the timeline, splitting a shot into two, adjusting volume/narration pacing per section.
- **Saving and loading multiple projects**, instead of only ever having one story "in progress" at a time.
- **A real, permanent web address** instead of a temporary link that expires whenever the demo server restarts.
- **Login/accounts**, so the editor isn't wide open to anyone who has the link.
- **A bigger, more varied video library**, so more kinds of stories find good matching footage.
