import json
import subprocess
from pathlib import Path

from gtts import gTTS

DATA_DIR = Path(__file__).parent.parent / "data"
CANDIDATES_JSON = DATA_DIR / "candidates.json"
TIMELINE_JSON = DATA_DIR / "timeline.json"
NARRATION_DIR = DATA_DIR / "narration"
NARRATION_DIR.mkdir(parents=True, exist_ok=True)

MIN_SHOT_DURATION = 1.0  # a candidate shorter than this isn't worth using at all
TOP_N_FOR_FIT_SEARCH = 5  # per the advisor's top-3/5 guidance: search this many ranked
                           # candidates for a duration fit, not the whole list --
                           # searching further down is what let a much-lower-ranked,
                           # worse-matched candidate silently win purely on duration
MAX_FREEZE_EXTEND_GAP = 1.5  # beyond this, holding the last frame reads as the video
                              # looking stuck rather than an intentional pause


def pick_transition(mood):
    if mood in ("calm", "peaceful", "melancholic"):
        return "dissolve:0.5"
    elif mood in ("energetic", "busy", "dramatic"):
        return "cut"
    return "cut"


def generate_narration(text, beat_id):
    """Narration for this beat's actual narrative excerpt (not a rephrased
    description) -- this becomes both part of the continuous voiceover and
    the source of truth for how long this beat's shot needs to be."""
    path = NARRATION_DIR / f"beat_{beat_id:03d}.mp3"
    gTTS(text=text, lang="en", slow=False).save(str(path))
    return path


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
    except ValueError:
        return 5.0


def select_and_trim(candidates, target_duration):
    """Three-tier selection, bounded to stay within the top-3/5 candidates
    the advisor asked for rather than either extreme: always forcing rank 1
    (which produced multi-second frozen holds when the top pick was short),
    or searching the entire list (which is what silently let a much-lower-
    ranked, worse-matched candidate win purely for being longer, discarding
    a deliberately reasoned pick from rerank_coherence.py or a manual
    "Improve a Shot" choice with no visibility into that happening).

    1. Search only the top TOP_N_FOR_FIT_SEARCH candidates for one that
       already covers the full narration -- trim it to fit.
    2. If none of those fit, use the top-ranked candidate as-is and let
       render_video.py's freeze-extend (holds the last frame) cover the
       gap -- but only if that gap is small enough to read as an
       intentional pause (MAX_FREEZE_EXTEND_GAP) rather than the video
       looking stuck.
    3. Only if even the top pick's shortfall is too large for a graceful
       freeze does this fall back to the longest available candidate in
       the full list -- reserved for the rare extreme case, not the
       default path."""
    if not candidates:
        return None, None, None

    for candidate in candidates[:TOP_N_FOR_FIT_SEARCH]:
        available = candidate["end_sec"] - candidate["start_sec"]
        if available >= target_duration and available >= MIN_SHOT_DURATION:
            source_in = candidate["start_sec"]
            source_out = source_in + target_duration
            return candidate, round(source_in, 3), round(source_out, 3)

    best = candidates[0]
    available = best["end_sec"] - best["start_sec"]
    gap = target_duration - available
    if available >= MIN_SHOT_DURATION and gap <= MAX_FREEZE_EXTEND_GAP:
        source_in = best["start_sec"]
        source_out = source_in + available
        return best, round(source_in, 3), round(source_out, 3)

    eligible = [c for c in candidates if (c["end_sec"] - c["start_sec"]) >= MIN_SHOT_DURATION]
    if not eligible:
        return None, None, None

    longest = max(eligible, key=lambda c: c["end_sec"] - c["start_sec"])
    return longest, round(longest["start_sec"], 3), round(longest["end_sec"], 3)


def main():
    with open(CANDIDATES_JSON) as f:
        data = json.load(f)

    narrative = data["narrative"]
    beats = data["beats"]

    print(f"Building timeline for: {narrative}\n")

    shots = []
    timeline_cursor = 0.0

    for beat in beats:
        candidates = beat.get("candidates", [])
        if not candidates:
            print(f"Beat {beat['beat_id']}: no candidate found, skipping")
            continue

        excerpt = beat.get("narrative_excerpt", beat["description"])
        narration_path = generate_narration(excerpt, beat["beat_id"])
        target_duration = get_audio_duration(narration_path)

        best, source_in, source_out = select_and_trim(candidates, target_duration)
        if best is None:
            print(f"Beat {beat['beat_id']}: no usable candidate (all shots < {MIN_SHOT_DURATION}s), skipping")
            continue

        duration = source_out - source_in
        mood = beat.get("mood", "neutral")
        transition = pick_transition(mood)
        if duration < target_duration - 0.05:
            # This shot will get freeze-extended (render_video.py holds the
            # last frame to cover the gap) -- a hard cut straight out of a
            # held-still frame reads as the video looking stuck, regardless
            # of mood. Dissolve eases out of the stillness instead.
            transition = "dissolve:0.5"

        shot = {
            "beat_id": beat["beat_id"],
            "description": beat["description"],
            "narrative_excerpt": excerpt,
            "mood": mood,
            "clip": best["source_file"],
            "source_in": source_in,
            "source_out": source_out,
            "duration": round(duration, 3),
            "target_duration": round(target_duration, 3),
            "narration_path": str(narration_path),
            "timeline_in": round(timeline_cursor, 3),
            "timeline_out": round(timeline_cursor + duration, 3),
            "transition": transition,
            "score": best["score"]
        }

        shots.append(shot)
        timeline_cursor += duration

        fit_note = "" if duration >= target_duration - 0.01 else f" (shot shorter than target {target_duration}s)"
        print(f"Beat {beat['beat_id']}: {best['source_file']} "
              f"[{source_in}s → {source_out}s] "
              f"duration={round(duration,1)}s target={round(target_duration,1)}s{fit_note} "
              f"transition={transition}")

    total_duration = round(timeline_cursor, 2)

    timeline = {
        "narrative": narrative,
        "total_duration": total_duration,
        "shot_count": len(shots),
        "shots": shots
    }

    with open(TIMELINE_JSON, "w") as f:
        json.dump(timeline, f, indent=2)

    print(f"\nTimeline: {len(shots)} shots, {total_duration}s total")
    print(f"Saved to {TIMELINE_JSON}")


if __name__ == "__main__":
    main()
