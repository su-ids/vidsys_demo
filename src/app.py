import json
import os
import random
import subprocess
import sys
from pathlib import Path

import gradio as gr

BASE_DIR = Path(__file__).parent.parent
DATA_DIR = BASE_DIR / "data"
OUTPUT_DIR = BASE_DIR / "output"
OUTPUT_DIR.mkdir(exist_ok=True)

BEATS_JSON = DATA_DIR / "beats.json"
CANDIDATES_JSON = DATA_DIR / "candidates.json"
TIMELINE_JSON = DATA_DIR / "timeline.json"
EXAMPLE_NARRATIVES_JSON = DATA_DIR / "example_narratives.json"
FINAL_VIDEO = OUTPUT_DIR / "final_video.mp4"

PYTHON = sys.executable

EXAMPLES_SHOWN = 6  # how many of the saved pool to display per app launch


def load_example_narratives():
    """On-ramps (project spec F1): suggested starting narratives, generated
    by generate_example_narratives.py from what's actually tagged in the
    library so they're likely to retrieve well. generate_example_narratives.py
    saves a large pool (100 by default); a different random EXAMPLES_SHOWN of
    them get picked each time the app starts, so the suggestions don't look
    identical on every launch. Falls back to an empty list if that script
    hasn't been run yet -- the UI still works without them."""
    if not EXAMPLE_NARRATIVES_JSON.exists():
        return []
    with open(EXAMPLE_NARRATIVES_JSON) as f:
        narratives = json.load(f).get("narratives", [])
    return random.sample(narratives, k=min(EXAMPLES_SHOWN, len(narratives)))


def run_step(script_name, arg=None):
    """Run a pipeline script as a subprocess, exactly as you would from the
    CLI. Deliberately not importing these scripts' functions directly --
    several of them (build_index.py in particular) import faiss, which
    segfaults if loaded in the same process as torch/transformers. Running
    each step as its own subprocess also means this UI always reflects
    whatever the actual scripts do, instead of drifting out of sync with a
    second copy of the logic."""
    cmd = [PYTHON, str(BASE_DIR / "src" / script_name)]
    if arg is not None:
        cmd.append(arg)
    result = subprocess.run(cmd, cwd=str(BASE_DIR), capture_output=True, text=True)
    return result.stdout, result.stderr, result.returncode


def format_beats():
    if not BEATS_JSON.exists():
        return ""
    with open(BEATS_JSON) as f:
        data = json.load(f)
    text = ""
    for b in data.get("beats", []):
        text += f"Beat {b['beat_id']}: {b['description']}\n"
        text += f"  Mood: {b.get('mood', '')} | Keywords: {', '.join(b.get('keywords', []))}\n\n"
    return text


def format_candidates():
    if not CANDIDATES_JSON.exists():
        return ""
    with open(CANDIDATES_JSON) as f:
        data = json.load(f)
    text = ""
    for beat in data.get("beats", []):
        text += f"Beat {beat['beat_id']}: {beat['description']}\n"
        candidates = beat.get("candidates", [])
        if candidates:
            best = candidates[0]
            text += f"  → {best['source_file']} score={best['score']}\n\n"
        else:
            text += "  → No match found\n\n"
    return text


def format_timeline():
    if not TIMELINE_JSON.exists():
        return ""
    with open(TIMELINE_JSON) as f:
        data = json.load(f)
    text = f"Total duration: {data.get('total_duration', 0)}s\n\n"
    for s in data.get("shots", []):
        segments = s.get("segments", [])
        clip_desc = " + ".join(
            f"{seg['clip']} [{seg['source_in']}s → {seg['source_out']}s]" for seg in segments
        )
        splice_note = f" ({len(segments)} clips spliced)" if len(segments) > 1 else ""
        text += f"Beat {s['beat_id']}: {clip_desc}{splice_note} ({s['transition']})\n"
    return text


def run_pipeline(narrative, use_rerank, use_verify):
    if not narrative.strip():
        return "Please enter a narrative.", "", "", None

    _, err, code = run_step("plan_beats.py", narrative)
    if code != 0:
        return f"Plan step failed:\n{err}", "", "", None

    _, err, code = run_step("retrieve_clips.py")
    if code != 0:
        return format_beats(), f"Retrieve step failed:\n{err}", "", None

    if use_rerank:
        _, err, code = run_step("rerank_coherence.py")
        if code != 0:
            return format_beats(), f"Rerank step failed:\n{err}", "", None

    _, err, code = run_step("build_timeline.py")
    if code != 0:
        return format_beats(), format_candidates(), f"Timeline step failed:\n{err}", None

    verify_note = ""
    if use_verify:
        verify_out, err, code = run_step("verify_objects_owlv2.py")
        verify_note = "\n\n--- OWLv2 verification ---\n" + verify_out if code == 0 else f"\n\n(verification failed: {err})"

    _, err, code = run_step("render_video.py")
    if code != 0:
        return format_beats(), format_candidates(), format_timeline() + verify_note, None

    video_path = str(FINAL_VIDEO) if FINAL_VIDEO.exists() else None
    return format_beats(), format_candidates(), format_timeline() + verify_note, video_path


def get_beat_candidates(beat_number):
    if not CANDIDATES_JSON.exists():
        return "Run the pipeline first.", gr.Dropdown(choices=[])

    with open(CANDIDATES_JSON) as f:
        data = json.load(f)
    beats = data.get("beats", [])
    if not beats:
        return "No beats found.", gr.Dropdown(choices=[])

    try:
        beat_idx = int(beat_number) - 1
        if beat_idx < 0 or beat_idx >= len(beats):
            return f"Beat {beat_number} not found. Available: 1-{len(beats)}", gr.Dropdown(choices=[])
    except (ValueError, TypeError):
        return "Enter a valid beat number.", gr.Dropdown(choices=[])

    beat = beats[beat_idx]
    candidates = beat.get("candidates", [])

    result = f"Candidates for Beat {beat_number}:\nDescription: {beat['description']}\n\n"
    for i, c in enumerate(candidates):
        result += f"{i+1}. {c['source_file']} score={c['score']}\n"

    choices = [f"{i+1}. {c['source_file']} (score={c['score']})" for i, c in enumerate(candidates)]
    return result, gr.Dropdown(choices=choices, label="Select a clip")


def apply_improved_shot(beat_number, selected_clip):
    if not selected_clip:
        return "Select a clip first.", None
    if not CANDIDATES_JSON.exists():
        return "Run the pipeline first.", None

    with open(CANDIDATES_JSON) as f:
        data = json.load(f)
    beats = data["beats"]

    beat_idx = int(beat_number) - 1
    if beat_idx >= len(beats):
        return f"Beat {beat_number} not in candidates.", None

    clip_filename = selected_clip.split(". ", 1)[1].split(" (score=")[0]
    candidates = beats[beat_idx]["candidates"]
    match_idx = next((i for i, c in enumerate(candidates) if c["source_file"] == clip_filename), None)
    if match_idx is None:
        return f"Could not find {clip_filename} in this beat's candidates.", None

    # Move the chosen candidate to the front -- build_timeline.py always
    # picks the first eligible candidate per beat, same convention used by
    # rerank_coherence.py's LLM-choice reordering.
    chosen = candidates.pop(match_idx)
    candidates.insert(0, chosen)

    with open(CANDIDATES_JSON, "w") as f:
        json.dump(data, f, indent=2)

    _, err, code = run_step("build_timeline.py")
    if code != 0:
        return f"Timeline rebuild failed:\n{err}", None

    _, err, code = run_step("render_video.py")
    if code != 0:
        return f"Render failed:\n{err}", None

    status = f"Beat {beat_number} updated to {clip_filename}. Re-rendered."
    video_path = str(FINAL_VIDEO) if FINAL_VIDEO.exists() else None
    return status, video_path


with gr.Blocks(title="Narrative Video Synthesis") as demo:
    gr.Markdown("# Narrative Video Synthesis")
    gr.Markdown(
        "Type a narrative and the system will find matching clips and assemble a video. "
        "Runs the real pipeline scripts (plan_beats → retrieve_clips → rerank_coherence → "
        "build_timeline → render_video), same as the CLI."
    )

    with gr.Row():
        narrative_input = gr.Textbox(
            label="Narrative",
            placeholder="I go and lie down where the wood drake rests in his beauty on the water...",
            lines=3
        )

    example_narratives = load_example_narratives()
    if example_narratives:
        gr.Examples(
            examples=[[n] for n in example_narratives],
            inputs=[narrative_input],
            label="Or try one of these",
        )

    with gr.Row():
        use_rerank = gr.Checkbox(label="LLM coherence rerank", value=True)
        use_verify = gr.Checkbox(label="OWLv2 verification (slow, a few minutes)", value=False)

    run_btn = gr.Button("Generate Video", variant="primary")

    with gr.Row():
        beats_output = gr.Textbox(label="Stage A — Beats", lines=12)
        candidates_output = gr.Textbox(label="Stage B — Candidates", lines=12)

    with gr.Row():
        timeline_output = gr.Textbox(label="Stage C — Timeline", lines=8)

    video_output = gr.Video(label="Stage D — Rendered Video")

    run_btn.click(
        fn=run_pipeline,
        inputs=[narrative_input, use_rerank, use_verify],
        outputs=[beats_output, candidates_output, timeline_output, video_output]
    )

    gr.Markdown("---")
    gr.Markdown("## Improve a Shot")
    gr.Markdown("Pick a beat number, see its candidate clips, choose a different one, and re-render.")

    with gr.Row():
        beat_number_input = gr.Number(label="Beat number", value=1, precision=0)
        show_candidates_btn = gr.Button("Show candidates")

    improve_candidates_output = gr.Textbox(label="Candidates", lines=8)
    clip_dropdown = gr.Dropdown(label="Select a clip to use", choices=[])

    apply_btn = gr.Button("Apply & Re-render", variant="primary")
    improve_status = gr.Textbox(label="Status", lines=2)
    improved_video_output = gr.Video(label="Updated Video")

    show_candidates_btn.click(
        fn=get_beat_candidates,
        inputs=beat_number_input,
        outputs=[improve_candidates_output, clip_dropdown]
    )

    apply_btn.click(
        fn=apply_improved_shot,
        inputs=[beat_number_input, clip_dropdown],
        outputs=[improve_status, improved_video_output]
    )

if __name__ == "__main__":
    # Local only by default. A public Gradio link would let anyone run the
    # pipeline on your API keys, so it has to be turned on explicitly.
    demo.launch(share=os.environ.get("GRADIO_SHARE") == "1")
