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
    """Pick the best-fitting candidate for a target duration, from the
    already coherence-reranked candidate list (so earlier = LLM-preferred).
    Prefer the first candidate long enough to trim down to the target --
    per the advisor's guidance, shots get trimmed to fit the narration, the
    narration never gets stretched to fit a shot. If nothing is long enough,
    fall back to the longest available candidate (best effort; that beat's
    video will end up shorter than its narration)."""
    for candidate in candidates:
        available = candidate["end_sec"] - candidate["start_sec"]
        if available >= target_duration and available >= MIN_SHOT_DURATION:
            source_in = candidate["start_sec"]
            source_out = source_in + target_duration
            return candidate, round(source_in, 3), round(source_out, 3)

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
