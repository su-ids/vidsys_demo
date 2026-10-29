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


def mux_beat(video_path, audio_path, output_path, target_duration, narration_speed=1.0, narration_volume_db=0.0):
    # -c:v copy + -shortest can't trim video frame-accurately (stream copy
    # only cuts at keyframe boundaries), so video routinely ran past the
    # narration's end and the mismatch compounded beat over beat. Re-encode
    # and pass an explicit -t so the video track is trimmed exactly to the
    # narration's duration instead of relying on -shortest alone.
    #
    # narration_speed/narration_volume_db come from /api/beats/{id}/narration-tune
    # (src/server.py) -- the narration mp3 on disk is always the raw,
    # untouched TTS output; speed/volume are applied here at mux time so
    # re-tuning never needs a new TTS call, and target_duration (passed in
    # by the caller) already accounts for the sped-up/slowed-down length.
    audio_filters = []
    if abs(narration_speed - 1.0) > 1e-3:
        audio_filters.append(f"atempo={narration_speed}")
    if abs(narration_volume_db) > 1e-3:
        audio_filters.append(f"volume={narration_volume_db}dB")

    cmd = ["ffmpeg", "-y", "-i", str(video_path), "-i", str(audio_path)]
    if audio_filters:
        cmd += ["-filter:a", ",".join(audio_filters)]
    cmd += [
        "-t", str(target_duration),
        "-c:v", "libx264", "-preset", "fast",
        "-c:a", "aac",
        str(output_path)
    ]
    return run_ffmpeg(cmd)


def concat_video_only(clip_paths, output_path):
    """Same concat-filter approach as concat_clips() (normalizes frames
    instead of assuming uniform encoding across source clips), but for
    video-only streams -- used to splice a beat's segments (each already
    silent, from trim_clip()'s -an) into one continuous clip before the
    beat's narration is muxed on as a single track."""
    n = len(clip_paths)
    cmd = ["ffmpeg", "-y"]
    for p in clip_paths:
        cmd += ["-i", str(p)]

    filter_inputs = "".join(f"[{i}:v:0]" for i in range(n))
    filter_complex = f"{filter_inputs}concat=n={n}:v=1:a=0[outv]"

    cmd += [
        "-filter_complex", filter_complex,
        "-map", "[outv]",
        "-c:v", "libx264", "-preset", "fast",
        str(output_path)
    ]
    return run_ffmpeg(cmd)


def mix_audio_tracks(video_path, audio_tracks, output_path):
    """Mixes extra background audio tracks (music/SFX, added via
    /api/audio-tracks -- src/server.py) under the narration+video audio
    that's already baked into video_path. Each track gets delayed to its
    start_time and gain-adjusted, then amix'd with the main audio.
    normalize=0 so per-track volume_db is respected as an absolute gain
    rather than amix's default of auto-scaling every input down by 1/N,
    which would quietly duck the narration every time a track is added."""
    tracks = [t for t in audio_tracks if not t.get("muted")]
    if not tracks:
        return False

    cmd = ["ffmpeg", "-y", "-i", str(video_path)]
    for track in tracks:
        cmd += ["-i", str(track["path"])]

    mix_labels = ["[0:a]"]
    filter_parts = []
    for idx, track in enumerate(tracks, start=1):
        delay_ms = max(int(round(track.get("start_time", 0) * 1000)), 0)
        volume_db = track.get("volume_db", -15)
        label = f"[a{idx}]"
        filter_parts.append(f"[{idx}:a]adelay={delay_ms}:all=1,volume={volume_db}dB{label}")
        mix_labels.append(label)

    filter_parts.append(
        f"{''.join(mix_labels)}amix=inputs={len(mix_labels)}:duration=first:"
        f"dropout_transition=0:normalize=0[aout]"
    )

    cmd += [
        "-filter_complex", ";".join(filter_parts),
        "-map", "0:v",
        "-map", "[aout]",
        "-c:v", "copy",
        "-c:a", "aac",
        str(output_path),
    ]
    return run_ffmpeg(cmd)


def composite_video_tracks(video_path, video_tracks, output_path):
    """Composites overlay video tracks (added via /api/video-tracks --
    src/server.py) onto the base video. List order is z-order: later
    entries are composited on top, so where two tracks' active windows
    overlap, the later one wins -- this is what chained `overlay` filters
    naturally do (real "A over B" alpha compositing, not an approximation).
    Each track is scaled/padded to the 1280x720 canvas (same filter as
    trim_clip) and shifted with -itsoffset so its own frame 0 lands at
    start_time on the base timeline; `enable='between(t,start,end)'` hides
    it outside its window. Overlays always render muted -- audio is never
    mapped from them (add a separate audio track for that).

    -itsoffset is an input-level flag (goes before that track's -i), not a
    filter inside -filter_complex -- unlike audio's adelay, there's no clean
    filter-graph equivalent for shifting a stream that still carries an
    alpha channel through scale/pad/format. This is a deliberate difference
    from mix_audio_tracks's all-in-filter_complex approach, not an
    inconsistency."""
    tracks = [t for t in video_tracks if not t.get("hidden")]
    if not tracks:
        return False

    cmd = ["ffmpeg", "-y", "-i", str(video_path)]
    for track in tracks:
        cmd += ["-itsoffset", str(track.get("start_time", 0)), "-i", str(track["path"])]

    filter_parts = []
    prev_label = "0:v"
    for idx, track in enumerate(tracks, start=1):
        start = track.get("start_time", 0)
        end = start + track.get("duration", 0)
        opacity = track.get("opacity", 100)
        ov_label = f"ov{idx}"
        chain = (
            f"[{idx}:v]scale=1280:720:force_original_aspect_ratio=decrease,"
            f"pad=1280:720:(ow-iw)/2:(oh-ih)/2,format=yuva420p"
        )
        if abs(opacity - 100) > 1e-3:
            chain += f",colorchannelmixer=aa={opacity / 100:.4f}"
        chain += f"[{ov_label}]"
        filter_parts.append(chain)

        out_label = f"tmp{idx}" if idx < len(tracks) else "vout"
        filter_parts.append(f"[{prev_label}][{ov_label}]overlay=enable='between(t,{start},{end})'[{out_label}]")
        prev_label = out_label

    cmd += [
        "-filter_complex", ";".join(filter_parts),
        "-map", f"[{prev_label}]",
        "-map", "0:a?",
        "-c:v", "libx264", "-preset", "fast",
        "-c:a", "copy",
        str(output_path),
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
        segments = shot["segments"]
        excerpt = shot.get("narrative_excerpt", shot.get("description", ""))
        clip_desc = " + ".join(s["clip"] for s in segments)
        print(f"  Shot {i+1}: {clip_desc} — \"{excerpt[:50]}\"")

        # 1. trim each segment -- already selected/trimmed by build_timeline.py
        # to fit this beat's narration duration (or the best available length,
        # if no single candidate was long enough; see select_and_trim()'s
        # tier 3, which splices in a second candidate rather than freezing on
        # one that's much too short). Concat first if there's more than one.
        segment_clips = []
        trim_failed = False
        for j, seg in enumerate(segments):
            clip_path = resolve_clip_path(seg["clip"])
            if not clip_path.exists():
                print(f"    segment {j+1} ({seg['clip']}) not found, skipping shot")
                trim_failed = True
                break
            seg_silent = temp_dir / f"shot_{i:03d}_seg{j}_silent.mp4"
            if not trim_clip(clip_path, seg["source_in"], seg["source_out"], seg_silent):
                print(f"    segment {j+1} trim failed, skipping shot")
                trim_failed = True
                break
            segment_clips.append(seg_silent)
        if trim_failed:
            continue

        if len(segment_clips) > 1:
            silent_clip = temp_dir / f"shot_{i:03d}_silent.mp4"
            if not concat_video_only(segment_clips, silent_clip):
                print(f"    segment concat failed, skipping")
                continue
            print(f"    ({len(segment_clips)} clips spliced together to cover this beat)")
        else:
            silent_clip = segment_clips[0]

        clip_duration = sum(s["duration"] for s in segments)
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
            mux_ok = mux_beat(
                silent_clip, narration_path, final_clip, clip_duration,
                narration_speed=shot.get("narration_speed", 1.0),
                narration_volume_db=shot.get("narration_volume_db", 0.0),
            )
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

    video_tracks = timeline.get("video_tracks", [])
    if ok and video_tracks:
        print(f"\nCompositing {len(video_tracks)} overlay video track(s)...")
        composited = temp_dir / "composited_final.mp4"
        if composite_video_tracks(OUTPUT_VIDEO, video_tracks, composited):
            composited.replace(OUTPUT_VIDEO)
        else:
            print("  Video track composite failed or all tracks hidden -- keeping base video.")

    audio_tracks = timeline.get("audio_tracks", [])
    if ok and audio_tracks:
        print(f"\nMixing {len(audio_tracks)} background audio track(s)...")
        mixed = temp_dir / "mixed_final.mp4"
        if mix_audio_tracks(OUTPUT_VIDEO, audio_tracks, mixed):
            mixed.replace(OUTPUT_VIDEO)
        else:
            print("  Audio track mix failed or all tracks muted -- keeping narration-only audio.")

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
