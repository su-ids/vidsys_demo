# Tutorial: using VidSys step by step

A screenshot walkthrough of a real VidSys session, recorded with
[Dubble](https://dubble.so). It covers making a video from an example story,
editing it, making a second video from your own story, and rendering and
downloading the result.

For a full description of every button, see
[`docs/USING_THE_EDITOR.md`](../../docs/USING_THE_EDITOR.md).

**Contents**

- [Part 1: Make a video from an example story](#part-1-make-a-video-from-an-example-story)
- [Part 2: Play, preview and edit](#part-2-play-preview-and-edit)
- [Part 3: Write your own story](#part-3-write-your-own-story)
- [Part 4: Render and download](#part-4-render-and-download)

---

## Part 1: Make a video from an example story

### 1. Open the editor

Start VidSys (see [`SETUP.md`](../../SETUP.md)). The editor opens in your
browser by itself, usually at `http://localhost:8000`. If you run it from the
terminal for development, it's at `http://localhost:5173`.

At first the Bin, Source Monitor, Program Monitor and Timeline are all empty.

![Empty editor](01_open_editor.jpg)

### 2. Click the story box

Click the **Type a narrative...** box at the top. You can type your own story
here (see [Part 3](#part-3-write-your-own-story)).

![Story box](02_click_story_box.jpg)

### 3. Or pick an example story

Click any button in the **Try one of these:** row. It fills the story box with
that example. Hover over a button to read the full text.

![Pick an example](03_pick_example_story.jpg)

### 4. Click Generate

Click **Generate**, or press **Enter** in the story box.

![Click Generate](04_click_generate.jpg)

### 5. Wait while VidSys builds the video

A progress window shows each stage: **Planning beats**, **Searching the clip
library**, **Checking coherence** and **Building the timeline**. This usually
takes a minute or two.

![Generation progress](05_generation_progress.jpg)

### 6. Your first draft is ready

The editor fills in:

- **Bin** (left): each beat of your story with its matching clips, best match
  first. The clip in use is marked **In use**.
- **Source Monitor** (middle): previews any single clip you click.
- **Program Monitor** (right): plays the whole sequence.
- **Timeline** (bottom): your video in order, with the narration for each beat
  underneath.

![Editor with a generated sequence](06_editor_populated.jpg)

---

## Part 2: Play, preview and edit

### 7. Jump between shots

In the Program Monitor, click **⏮** to go to the previous shot or **⏭** to go
to the next. The status line shows where you are, for example
*Shot 3 of 4 — Beat 3*.

![Previous and next shot](07_prev_next_shot.jpg)

### 8. Scrub through the sequence

Click or drag along the ruler at the top of the Timeline to move the playhead
to any point in the video.

![Scrub the Timeline ruler](08_scrub_timeline_ruler.jpg)

### 9. Preview a clip in the Source Monitor

Click any clip thumbnail in the Bin (or a shot on the Timeline). It plays on
its own in the **Source Monitor**, so you can check it before using it.

![Preview a clip](09_preview_clip_in_source_monitor.jpg)

### 10. Remove a beat you don't want

Right-click a beat on the Timeline and choose **Remove from sequence**. The
same menu also has **Preview**, **Use candidate**, **Reset to auto** and
**Voiceover…** (narration speed and volume).

To bring a removed beat back, click **Add to sequence** next to it in the Bin.

![Remove a beat](10_remove_beat_from_sequence.jpg)

### 11. Select a beat on the Timeline

Click a beat on the Timeline. It's highlighted, the Program Monitor jumps to
it, and its clip options are highlighted in the Bin.

![Select a beat](11_select_beat_on_timeline.jpg)

### 12. Replace a beat's clip

In the Bin, find a clip you like better for that beat and click **Use**. It
replaces the clip on the Timeline straight away.

![Click Use](12_click_use_to_replace_clip.jpg)

### 13. Manual override, and how to undo it

The beat is now marked **Manual override** in the Bin and **MANUAL** on the
Timeline. To go back to VidSys' own pick, click **Reset to auto**.

![Manual override](13_manual_override_and_reset.jpg)

### 14. Reorder beats

Drag a beat left or right on the Timeline to change the order of your video.

![Reorder beats](14_reorder_beats.jpg)

### 15. Smooth the narration after reordering

After a reorder, the clips have moved but the spoken words haven't. Click
**Smooth narration** to reword the narration (words like "then" and
"meanwhile") so it reads naturally in the new order. It changes only the
wording, never the clips.

![Smooth narration](15_smooth_narration.jpg)

### 16. Play the whole sequence

Click **▶** in the Program Monitor to play the video with its narration. Click
**⏸** to pause.

![Play the sequence](16_play_sequence.jpg)

### 17. Change a beat's narration speed

Click a beat, then drag the **Speed** slider on the Narration row (0.5× to
2×). The change applies when you let go.

![Narration speed](17_narration_speed.jpg)

### 18. Change a beat's narration volume

Drag the **Volume** slider on the same row to make that beat's narration
quieter or louder.

![Narration volume](18_narration_volume.jpg)

---

## Part 3: Write your own story

### 19. Start a new project

Click **Narrative Video Synthesis** at the top left. This clears the story,
Bin and Timeline so you can start fresh.

![Start a new project](19_start_new_project.jpg)

### 20. Pick another example, or...

You can click another example story...

![Pick another example](20_pick_another_example.jpg)

### 21. ...type your own story

...or type your own into the story box. For example: *"The streets were
filled with people, then it started raining."*

> Stories about people and cities need the optional Pexels footage. Without
> it, VidSys only has nature documentary clips to choose from.

![Type your own story](21_type_your_own_story.jpg)

### 22. Optional: OWLv2 verification

Tick **OWLv2 verification (slow)** to have each clip double-checked by an
object detector. It's more accurate but much slower (about a minute per beat),
so leave it off unless you need it.

![OWLv2 checkbox](22_owlv2_checkbox.jpg)

### 23. Generate

Click **Generate**.

![Generate again](23_generate_again.jpg)

### 24. Play the new video

Click **▶** in the Program Monitor to watch it.

![Play the new sequence](24_play_new_sequence.jpg)

### 25. Click a beat to inspect it

Click a beat on the Timeline...

![Click a beat](25_click_beat_on_timeline.jpg)

### 26. Source Monitor vs. Program Monitor

...and its clip appears in the **Source Monitor**, while the **Program
Monitor** jumps to the same point in the full sequence.

![Source and Program Monitors](26_source_and_program_monitors.jpg)

---

## Part 4: Render and download

### 27. Click Render

Click **Render** in the top bar to export the final video. If you've edited
anything since the last render, the button shows **Render\***.

![Click Render](27_click_render.jpg)

### 28. Click Download

When rendering finishes, the Program Monitor switches to **Final Render**.
Click **Download** to save the MP4.

![Click Download](28_click_download.jpg)

### 29. Watch the final render

The **Final Render** view uses your browser's standard video player. Play,
pause, scrub, change volume or go full screen. Click **Live Preview** to go
back to editing.

![Final render player](29_final_render_player.jpg)

---

## Updating these screenshots

The screenshots were recorded with Dubble. To redo them:

1. Record the walkthrough in Dubble.
2. Click **Copy Markdown** and download each image it links to. (Dubble's
   **Download HTML and all files** export may not work.)
3. Save the images here as JPEG, no wider than 1600 px, named in step order:
   `NN_short_description.jpg` (two-digit number, lowercase, underscores, no
   spaces).
4. Update the steps above to match.
