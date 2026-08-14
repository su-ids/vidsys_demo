import json
import re
from collections import Counter
from pathlib import Path

from transformers import pipeline

from eval_vspd_smoketest import extract_middle_frame, SHOTS_DIR as VSPD_SHOTS_DIR, STOPWORDS

DATA_DIR = Path(__file__).parent.parent / "data"
CLIPS_DIR = DATA_DIR / "clips_raw"
TIMELINE_JSON = DATA_DIR / "timeline.json"
VERIFICATION_JSON = DATA_DIR / "verification.json"

VOCAB_SIZE = 20
TOP_LABELS_PER_SHOT = 5
SCORE_THRESHOLD = 0.1


def build_vocabulary(shots, top_n=VOCAB_SIZE):
    counts = Counter()
    for shot in shots:
        for token in re.findall(r"[a-z]+", shot["description"].lower()):
            if token not in STOPWORDS and len(token) > 2:
                counts[token] += 1
    return [word for word, _ in counts.most_common(top_n)]


def resolve_shot_path(clip_filename):
    local = CLIPS_DIR / clip_filename
    if local.exists():
        return local
    return VSPD_SHOTS_DIR / clip_filename


def main():
    with open(TIMELINE_JSON) as f:
        timeline = json.load(f)
    shots = timeline["shots"]

    vocabulary = build_vocabulary(shots)
    print(f"Verification vocabulary ({len(vocabulary)} words, drawn from beat descriptions): {vocabulary}\n")

    print("Loading OWLv2 (open-vocabulary object detector)...")
    detector = pipeline(
        model="google/owlv2-base-patch16-ensemble",
        task="zero-shot-object-detection",
        device=-1,
    )

    total_segments = sum(len(shot["segments"]) for shot in shots)
    print(f"\nVerifying {total_segments} segments across {len(shots)} beats "
          f"(a beat has more than one segment when build_timeline.py had to "
          f"splice in a filler clip)...\n")
    results = []
    for shot in shots:
        print(f"Beat {shot['beat_id']}: \"{shot['description']}\"")
        segment_results = []
        for seg in shot["segments"]:
            frame = extract_middle_frame(resolve_shot_path(seg["clip"]))
            if frame is None:
                print(f"  Shot: {seg['clip']} — could not read frame, skipping")
                segment_results.append({"clip": seg["clip"], "detected": None})
                continue

            preds = detector(frame, candidate_labels=vocabulary)
            top = sorted(preds, key=lambda p: -p["score"])[:TOP_LABELS_PER_SHOT]
            detected = [(p["label"], round(p["score"], 2)) for p in top if p["score"] >= SCORE_THRESHOLD]

            print(f"  Shot: {seg['clip']}")
            print(f"    OWLv2 detected: {detected if detected else '(nothing above threshold)'}")

            segment_results.append({
                "clip": seg["clip"],
                "detected": [{"label": label, "score": score} for label, score in detected],
            })
        print()

        results.append({
            "beat_id": shot["beat_id"],
            "description": shot["description"],
            "segments": segment_results,
        })

    with open(VERIFICATION_JSON, "w") as f:
        json.dump({"vocabulary": vocabulary, "results": results}, f, indent=2)
    print(f"Saved to {VERIFICATION_JSON}")


if __name__ == "__main__":
    main()
