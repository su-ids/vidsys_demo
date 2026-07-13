import json
from pathlib import Path

DATA_DIR = Path(__file__).parent.parent / "data"
CANDIDATES_JSON = DATA_DIR / "candidates.json"
TIMELINE_JSON = DATA_DIR / "timeline.json"

DEFAULT_SHOT_DURATION = 5.0  # seconds per shot if clip is longer
MIN_SHOT_DURATION = 3.0     # skip shots shorter than this


def pick_transition(mood):
    if mood in ("calm", "peaceful", "melancholic"):
        return "dissolve:0.5"
    elif mood in ("energetic", "busy", "dramatic"):
        return "cut"
    return "cut"


def trim_shot(start_sec, end_sec, max_duration=DEFAULT_SHOT_DURATION):
    duration = end_sec - start_sec
    if duration > max_duration:
        end_sec = start_sec + max_duration
    return round(start_sec, 3), round(end_sec, 3)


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

        # pick first candidate with enough duration
        best = None
        for candidate in candidates:
            source_in, source_out = trim_shot(candidate["start_sec"], candidate["end_sec"])
            if (source_out - source_in) >= MIN_SHOT_DURATION:
                best = candidate
                break

        if best is None:
            print(f"Beat {beat['beat_id']}: no candidate with duration >= {MIN_SHOT_DURATION}s, skipping")
            continue

        mood = beat.get("mood", "neutral")
        source_in, source_out = trim_shot(best["start_sec"], best["end_sec"])
        duration = source_out - source_in
        transition = pick_transition(mood)

        shot = {
            "beat_id": beat["beat_id"],
            "description": beat["description"],
            "mood": mood,
            "clip": best["source_file"],
            "source_in": source_in,
            "source_out": source_out,
            "duration": round(duration, 3),
            "timeline_in": round(timeline_cursor, 3),
            "timeline_out": round(timeline_cursor + duration, 3),
            "transition": transition,
            "score": best["score"]
        }

        shots.append(shot)
        timeline_cursor += duration

        print(f"Beat {beat['beat_id']}: {best['source_file']} "
              f"[{source_in}s → {source_out}s] "
              f"duration={round(duration,1)}s "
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
