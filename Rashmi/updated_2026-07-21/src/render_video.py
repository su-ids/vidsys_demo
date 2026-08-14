import json
import subprocess
import os
from pathlib import Path
from dotenv import load_dotenv
from gtts import gTTS

load_dotenv()

DATA_DIR = Path(__file__).parent.parent / "data"
CLIPS_DIR = DATA_DIR / "clips_raw"
VSPD_SHOTS_DIR = Path(os.environ["VSPD_SHOTS_DIR"]) if os.environ.get("VSPD_SHOTS_DIR") else None
OUTPUT_DIR = Path(__file__).parent.parent / "output"
OUTPUT_DIR.mkdir(parents=True, exist_ok=True)

TIMELINE_JSON = DATA_DIR / "timeline.json"
OUTPUT_VIDEO = OUTPUT_DIR / "final_video.mp4"


def resolve_clip_path(clip_filename):
    """The full VSPD index (19,613 shots) only has ~1,000 shots physically
    copied into data/clips_raw -- the rest live only in the external
    VSPD_SHOTS_DIR. Check clips_raw first, fall back to the external dir."""
    local = CLIPS_DIR / clip_filename
    if local.exists():
        return local
    if VSPD_SHOTS_DIR is not None:
        external = VSPD_SHOTS_DIR / clip_filename
        if external.exists():
            return external
    return local  # doesn't exist anywhere; caller's .exists() check will catch it


def run_ffmpeg(cmd):
    result = subprocess.run(cmd, capture_output=True, text=True)
    if result.returncode != 0:
        print(f"ffmpeg error: {result.stderr[-500:]}")
        return False
    return True


def generate_beat_narration(text, output_path):
    tts = gTTS(text=text, lang="en", slow=False)
    tts.save(str(output_path))


def trim_clip(clip_path, start, end, output_path):
    duration = end - start
    cmd = [
        "ffmpeg", "-y",
        "-ss", str(start),
        "-i", str(clip_path),
        "-t", str(duration),
        "-c:v", "libx264", "-preset", "fast",
        "-an",
        "-vf", "scale=1280:720:force_original_aspect_ratio=decrease,pad=1280:720:(ow-iw)/2:(oh-ih)/2",
        str(output_path)
    ]
    return run_ffmpeg(cmd)


def freeze_extend_to_duration(clip_path, extra_seconds, output_path):
    """Hold the last frame for extra_seconds instead of cutting narration
    short. Used when the selected shot is shorter than its beat's narration
    -- narration should never be truncated mid-sentence; a still frame at
    the end reads as an intentional pause, not a bug."""
    cmd = [
        "ffmpeg", "-y",
        "-i", str(clip_path),
        "-vf", f"tpad=stop_mode=clone:stop_duration={extra_seconds}",
        "-c:v", "libx264", "-preset", "fast",
        str(output_path)
    ]
    return run_ffmpeg(cmd)


def mux_beat(video_path, audio_path, output_path, target_duration):
    # -c:v copy + -shortest can't trim video frame-accurately (stream copy
    # only cuts at keyframe boundaries), so video routinely ran past the
    # narration's end and the mismatch compounded beat over beat. Re-encode
    # and pass an explicit -t so the video track is trimmed exactly to the
    # narration's duration instead of relying on -shortest alone.
    cmd = [
        "ffmpeg", "-y",
        "-i", str(video_path),
        "-i", str(audio_path),
        "-t", str(target_duration),
        "-c:v", "libx264", "-preset", "fast",
        "-c:a", "aac",
        str(output_path)
    ]
    return run_ffmpeg(cmd)


def concat_clips(clip_paths, output_path):
    # The concat demuxer (-f concat) assumes all segments share identical
    # encoding parameters. Per-beat clips come from source videos with
    # different original frame rates, and the demuxer's duration/timestamp
    # math breaks under that mismatch -- video ended up far longer than
    # audio after concatenation even though each individual beat file was
    # correctly synced. The concat filter decodes and normalizes frames
    # instead of assuming uniform input encoding, which fixes this.
    n = len(clip_paths)
    cmd = ["ffmpeg", "-y"]
    for p in clip_paths:
        cmd += ["-i", str(p)]

    filter_inputs = "".join(f"[{i}:v:0][{i}:a:0]" for i in range(n))
    filter_complex = f"{filter_inputs}concat=n={n}:v=1:a=1[outv][outa]"

    cmd += [
        "-filter_complex", filter_complex,
        "-map", "[outv]", "-map", "[outa]",
        "-c:v", "libx264", "-preset", "fast",
        "-c:a", "aac",
        str(output_path)
    ]
    return run_ffmpeg(cmd)


def main():
    with open(TIMELINE_JSON) as f:
        timeline = json.load(f)

    shots = timeline["shots"]
    print(f"Rendering {len(shots)} shots → {OUTPUT_VIDEO}\n")
    print("Narration is the actual narrative (from build_timeline.py), not a per-beat "
          "paraphrase -- concatenated in order it reads as one continuous voiceover.\n")

    temp_dir = OUTPUT_DIR / "temp_clips"
    temp_dir.mkdir(exist_ok=True)

    final_clips = []

    for i, shot in enumerate(shots):
        clip_path = resolve_clip_path(shot["clip"])
        if not clip_path.exists():
            print(f"  Shot {i+1}: file not found, skipping")
            continue

        excerpt = shot.get("narrative_excerpt", shot.get("description", ""))
        print(f"  Shot {i+1}: {shot['clip']} — \"{excerpt[:50]}\"")

        # 1. trim the video clip -- already selected/trimmed by build_timeline.py
        # to fit this beat's narration duration (or the best available length,
        # if no candidate was long enough; see build_timeline.py's fit_note)
        silent_clip = temp_dir / f"shot_{i:03d}_silent.mp4"
        ok = trim_clip(clip_path, shot["source_in"], shot["source_out"], silent_clip)
        if not ok:
            print(f"    trim failed, skipping")
            continue

        clip_duration = shot["source_out"] - shot["source_in"]
        target_duration = shot.get("target_duration", clip_duration)

        # 1b. if the selected shot came up short of its narration's actual
        # length (build_timeline.py's fallback case -- no candidate was long
        # enough), hold the last frame instead of letting narration get cut
        # off mid-sentence when muxed below.
        if target_duration > clip_duration + 0.05:
            extended_clip = temp_dir / f"shot_{i:03d}_extended.mp4"
            ok = freeze_extend_to_duration(silent_clip, target_duration - clip_duration, extended_clip)
            if ok:
                silent_clip = extended_clip
                clip_duration = target_duration
                print(f"    (shot was {round(shot['duration'],1)}s, held last frame to reach {round(target_duration,1)}s so narration isn't cut off)")

        # 2. narration was already generated once by build_timeline.py so that
        # its measured duration could drive the trim above -- reuse that exact
        # file rather than regenerating (keeps duration and audio consistent,
        # and avoids a second TTS call). Fall back to generating it here only
        # if it's missing (e.g. an older timeline.json).
        narration_path = Path(shot["narration_path"]) if shot.get("narration_path") else None
        if narration_path is None or not narration_path.exists():
            narration_path = temp_dir / f"shot_{i:03d}_narration.mp3"
            generate_beat_narration(excerpt, narration_path)

        try:
            # 3. mux -- capped to this shot's video duration, which by now
            # matches the narration's full length (either because it already
            # did, or because step 1b just extended it) -- narration always
            # plays in full, never truncated.
            final_clip = temp_dir / f"shot_{i:03d}_final.mp4"
            mux_ok = mux_beat(silent_clip, narration_path, final_clip, clip_duration)
            if mux_ok:
                final_clips.append(final_clip)
                print(f"    ✓ clip: {round(clip_duration, 1)}s")
            else:
                final_clips.append(silent_clip)
                print(f"    narration mux failed, using silent clip")
        except Exception as e:
            print(f"    narration mux failed ({e}), using silent clip")
            final_clips.append(silent_clip)

    if not final_clips:
        print("No clips rendered.")
        return

    print(f"\nConcatenating {len(final_clips)} clips...")
    ok = concat_clips(final_clips, OUTPUT_VIDEO)

    if ok:
        size_mb = OUTPUT_VIDEO.stat().st_size / (1024 * 1024)
        print(f"\nDone. Output: {OUTPUT_VIDEO} ({size_mb:.1f} MB)")
    else:
        print("Concatenation failed.")

    for f in temp_dir.glob("*"):
        f.unlink()
    temp_dir.rmdir()


if __name__ == "__main__":
    main()
