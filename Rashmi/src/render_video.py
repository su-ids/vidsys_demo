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


def get_audio_duration(audio_path):
    cmd = [
        "ffprobe", "-v", "error",
        "-show_entries", "format=duration",
        "-of", "default=noprint_wrappers=1:nokey=1",
        str(audio_path)
    ]
    result = subprocess.run(cmd, capture_output=True, text=True)
    try:
        return float(result.stdout.strip())
    except:
        return 5.0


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


def extend_clip_to_duration(clip_path, target_duration, output_path):
    """Extend a clip by looping it if narration is longer than the clip."""
    cmd = [
        "ffmpeg", "-y",
        "-stream_loop", "-1",
        "-i", str(clip_path),
        "-t", str(target_duration),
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
    print(f"Rendering {len(shots)} shots with per-beat narration → {OUTPUT_VIDEO}\n")

    temp_dir = OUTPUT_DIR / "temp_clips"
    temp_dir.mkdir(exist_ok=True)

    final_clips = []

    for i, shot in enumerate(shots):
        clip_path = resolve_clip_path(shot["clip"])
        if not clip_path.exists():
            print(f"  Shot {i+1}: file not found, skipping")
            continue

        description = shot.get("description", "")
        print(f"  Shot {i+1}: {shot['clip']} — \"{description[:50]}\"")

        # 1. trim the video clip
        silent_clip = temp_dir / f"shot_{i:03d}_silent.mp4"
        ok = trim_clip(clip_path, shot["source_in"], shot["source_out"], silent_clip)
        if not ok:
            print(f"    trim failed, skipping")
            continue

        # 2. generate narration for this beat
        narration_mp3 = temp_dir / f"shot_{i:03d}_narration.mp3"
        try:
            generate_beat_narration(description, narration_mp3)
            narration_duration = get_audio_duration(narration_mp3)
            clip_duration = shot["source_out"] - shot["source_in"]

            # 3. if narration is longer than clip, extend the clip by looping
            if narration_duration > clip_duration:
                extended_clip = temp_dir / f"shot_{i:03d}_extended.mp4"
                extend_clip_to_duration(silent_clip, narration_duration, extended_clip)
                silent_clip = extended_clip

            # 4. mux narration into clip
            final_clip = temp_dir / f"shot_{i:03d}_final.mp4"
            mux_ok = mux_beat(silent_clip, narration_mp3, final_clip, narration_duration)
            if mux_ok:
                final_clips.append(final_clip)
                print(f"    ✓ narration: {round(narration_duration, 1)}s, clip: {round(clip_duration, 1)}s")
            else:
                final_clips.append(silent_clip)
                print(f"    narration mux failed, using silent clip")
        except Exception as e:
            print(f"    TTS failed ({e}), using silent clip")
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
