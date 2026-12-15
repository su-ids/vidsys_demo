# Using the VidSys editor

This guide walks through the editor screen by screen: writing or picking a
story, reviewing the clips VidSys found, swapping clips, playing back your
sequence, and rendering the final video.

If VidSys isn't running yet, follow [`SETUP.md`](../SETUP.md) first.

Prefer pictures? The [screenshot tutorial](../how_to_run/tutorial_screenshots/README.md)
walks through a real session step by step.

---

## The screen at a glance

```
┌──────────────────────────────────────────────────────────────────────────┐
│ Top bar: story box · Coherence rerank · OWLv2 · Generate · Render        │
│ Try one of these:  [example] [example] [example] ...                     │
│ ▸ Narrative          ▸ Narrative coherence                               │
├──────────────┬───────────────────┬───────────────────────────────────────┤
│ Bin          │ Source Monitor    │ Program Monitor                       │
│ (clip        │ (one clip)        │ (the whole sequence)                  │
│  choices for │                   │ ⏮  ▶  ⏭   Final Render | Live Preview │
│  each beat)  │                   │                                       │
├──────────────┴───────────────────┴───────────────────────────────────────┤
│ Timeline: ruler · video shots · Narration · overlay & audio tracks       │
└──────────────────────────────────────────────────────────────────────────┘
```

| Area | What it's for |
|---|---|
| **Top bar** | Type your story and click **Generate**. Click **Render** to export the final video. |
| **Try one of these** | Example stories you can use instead of writing your own. |
| **Bin** | The clips VidSys found for each beat (each part of your story), best match first. |
| **Source Monitor** | Plays one clip on its own, so you can check it before using it. |
| **Program Monitor** | Plays your whole video in order: clips, narration, music and overlays. |
| **Timeline** | The order of your video. Reorder beats, tune narration, and add music or overlays. |

You can drag the thin dividers between panels to resize them.

---

## 1. Write a story, or pick one

**Your own story:** click the **Type a narrative...** box at the top and
describe what you want to see, in a few sentences. For example:

> A lion wakes at dawn, stalks across the savanna, and finally rests under a tree.

**An example story:** click any button in the **Try one of these:** row. It
fills the story box with that example. Hover over a button to read the full
text first.

Then click **Generate** (or press **Enter** in the story box). A progress
window shows each step. Generating usually takes a minute or two.

VidSys splits your story into **beats** (short scenes), searches the video
library for clips that match each beat, writes narration, and builds a first
version of your video.

> **Tip:** VidSys' main library is nature documentary footage, so stories about
> animals, landscapes and weather match best. Stories about people and cities
> work only if you installed the optional Pexels footage.

**Optional checkboxes** (leave them off for your first try):

- **Coherence rerank:** asks the AI to choose clips that flow better together.
  It's slower, and in testing it didn't reliably help.
- **OWLv2 verification (slow):** checks each clip with an object detector. It's
  very slow (about a minute per beat).

---

## 2. Review the clips in the Bin

The **Bin** on the left lists every beat. Each one shows:

- **Beat number and mood**, plus what the beat is about.
- **Auto pick** (VidSys chose the clip) or **Manual override** (you chose it).
- A row of **candidate clips**, best match first, each with a **match score**.
  Higher is better.
- The clip currently in your video is highlighted, and its button says
  **In use**.

**Preview a clip:** click its thumbnail. It plays in the **Source Monitor**.

---

## 3. Source Monitor vs. Program Monitor

| | Source Monitor (middle) | Program Monitor (right) |
|---|---|---|
| **Shows** | **One clip**, the beat's chosen or candidate clip | **The whole video**, in timeline order |
| **Opens when** | You click a clip in the Bin or a shot on the Timeline | Always shows your current sequence |
| **Sound** | The clip only | Clips plus narration, music and overlays, in sync |
| **Use it to** | Check a clip before you use it | Watch how the finished video will flow |

The Source Monitor label tells you what you're looking at, for example
*"Beat 3 candidate — 1234.mp4"* or *"Beat 3 on timeline — 1234.mp4"*. The
clip loops so you can watch it as many times as you need.

---

## 4. Play your video in the Program Monitor

The Program Monitor has two modes, switched at the top right of the panel:

- **Live Preview:** plays your current edits straight away, with no render
  needed. Use this while you're editing.
- **Final Render:** plays the exported video file after you click **Render**.
  Use this to check the finished result and **Download** it.

**Live Preview controls:**

| Control | What it does |
|---|---|
| **▶ / ⏸** | Play or pause the whole sequence |
| **⏮** | Jump back to the previous shot (beat) |
| **⏭** | Skip forward to the next shot |
| **Timeline ruler** | Click or drag along the ruler at the top of the Timeline to scrub to any point |
| **Click a beat on the Timeline** | Jump the playhead to the start of that beat |

The status line under the player shows where you are, for example
*"Shot 3 of 6 — Beat 3 (1234.mp4)"*.

**Final Render mode** uses your browser's standard video player. Play, pause,
scrub with the progress bar, change volume, go full screen, and on most
browsers change the playback speed from the **⋮** menu.

> There's no reverse playback. To go back, use **⏮** or drag the
> Timeline ruler.

---

## 5. Replace a clip for a beat

If a beat's clip doesn't fit, swap it. You can do this three ways:

1. **Click Use** on any candidate in the Bin. It replaces that beat's clip
   right away, and the beat is marked **Manual override**.
2. **Drag** a candidate thumbnail from the Bin and drop it anywhere on the
   Timeline. It replaces the clip for the beat it belongs to. If that beat was
   removed, dropping it puts the beat back.
3. **Right-click** the beat on the Timeline and choose **Use candidate ▸**,
   then pick a clip from the list.

**Undo a swap:** click **Reset to auto** next to the beat in the Bin, or
right-click the beat and choose **Reset to auto**. VidSys goes back to its own
pick.

**Removed a beat by mistake?** In the Bin it now says **Not in sequence**.
Click **Add to sequence** to put it back.

---

## 6. Edit on the Timeline

- **Reorder beats:** drag a shot left or right.
  - After a reorder, a **Smooth narration** button appears. Click it to
    reword the narration so it still reads naturally in the new order (for
    example "then", "meanwhile", "it"). It changes only the words, never the
    clips.
- **Right-click a beat** for more options:
  - **Preview:** plays the top candidate in the Source Monitor.
  - **Use candidate ▸:** swap the clip.
  - **Reset to auto:** go back to VidSys' pick.
  - **Voiceover… ▸:** change that beat's narration **Speed** (0.5×–2×) and
    **Volume**, then click **Apply**.
  - **Remove from sequence:** take the beat out of your video.
  - Press **Esc** to close the menu.
- **Narration track:** click a beat, then use the **Speed** and **Volume**
  sliders on the Narration row. The change applies when you let go of the
  slider.
- **+ Audio Track:** add background music or sound effects from your
  computer. Drag the track to change where it starts. You can mute it or
  remove it with **✕**. Up to 8 audio tracks.
- **+ Video Track:** add an overlay video on top of the main sequence. Use
  **▲ / ▼** to change which overlay is in front, and the eye button to hide
  or show it. Up to 8 overlay tracks.

---

## 7. Change the story without starting over

Click **▸ Narrative** under the top bar to open the full story text. Edit it,
then click **Update**. VidSys re-plans the beats for the new text.

Click **▸ Narrative coherence** (shown after a reorder or **Smooth narration**)
to see how much each beat's narration was reworded. Changed words are
highlighted.

---

## 8. Render and download

1. Click **Render** in the top bar. It takes a little while.
2. The Program Monitor switches to **Final Render** and plays the result.
3. Click **Download** to save the MP4.

If you edit anything after rendering, the button changes to **Render\*** to
remind you that the exported video is out of date. Render again to update it.

---

## Other handy things

- **Start over:** click **Narrative Video Synthesis** (the name at the top
  left). This clears the story, Bin and Timeline.
- **Refreshed the page?** Click **Restore last session** to reload your last
  project.
- **Something failed?** The error appears in red at the right of the top bar.
  See *If something goes wrong* in [`SETUP.md`](../SETUP.md).
