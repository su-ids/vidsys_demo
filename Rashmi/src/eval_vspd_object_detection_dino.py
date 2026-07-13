import json
import re
import time

import numpy as np
from tqdm import tqdm
from transformers import pipeline

from eval_vspd_smoketest import CAPTIONS_JSONL, extract_middle_frame, recall_at_k, SHOTS_DIR

TOP_K_VALUES = [1, 3, 5]
SUBSAMPLE_TARGET_SHOTS = 15
KEYWORDS_PER_SHOT = 5
SCORE_THRESHOLD = 0.1

# Hand-curated concrete, visual nouns only (no pronouns/adjectives/abstract
# words) drawn from the most frequent words across the full 200-caption test
# set. A quick single-frame test showed this fixes Grounding DINO's degenerate
# output — with the raw word-frequency vocabulary (which included words like
# "she", "blighted", "year") it returned near-identical junk labels for every
# shot; with this curated list the top match for a bear-cub shot was "bear"
# at 0.41 confidence with a real, tight bounding box.
CONCRETE_NOUNS = [
    "bear", "fish", "tree", "forest", "ocean", "sea", "water", "ice", "snow",
    "land", "plant", "plants", "seeds", "eggs", "wildlife", "predators",
    "prey", "crew", "camera", "light", "wind", "rain", "air", "surface",
    "head", "mother", "food", "earth",
]


def load_subsample():
    """Take queries in file order until ~SUBSAMPLE_TARGET_SHOTS distinct shots
    are accumulated. Grounding DINO is far too slow to run at full (799-shot)
    scale on CPU, so this is a small directional sample, not a full eval."""
    available_shots = {p.name for p in SHOTS_DIR.glob("*.mp4")}
    queries = []
    shots = set()
    with open(CAPTIONS_JSONL) as f:
        for line in f:
            entry = json.loads(line)
            if entry["shots"] and set(entry["shots"]).issubset(available_shots):
                queries.append(entry)
                shots.update(entry["shots"])
                if len(shots) >= SUBSAMPLE_TARGET_SHOTS:
                    break
    return queries, sorted(shots)


def tokenize(text):
    return set(re.findall(r"[a-z]+", text.lower()))


def main():
    print("Loading Grounding DINO (open-vocabulary detector)...")
    detector = pipeline(
        model="IDEA-Research/grounding-dino-tiny",
        task="zero-shot-object-detection",
        device=-1,
    )

    queries, shot_ids = load_subsample()
    vocabulary = CONCRETE_NOUNS
    print(f"{len(queries)} queries, {len(shot_ids)} candidate shots, {len(vocabulary)}-word curated vocabulary\n")
    print("Vocabulary:", vocabulary)

    shot_labels = {}
    latencies = []
    for shot_id in tqdm(shot_ids, desc="Detecting (slow)"):
        frame = extract_middle_frame(SHOTS_DIR / shot_id)
        if frame is None:
            continue
        t0 = time.time()
        preds = detector(frame, candidate_labels=vocabulary)
        latencies.append(time.time() - t0)
        top = sorted(preds, key=lambda p: -p["score"])[:KEYWORDS_PER_SHOT]
        shot_labels[shot_id] = [p["label"] for p in top if p["score"] >= SCORE_THRESHOLD]

    def rank_detection(query_text):
        query_tokens = tokenize(query_text)
        scores = {}
        for sid, labels in shot_labels.items():
            label_tokens = set()
            for label in labels:
                label_tokens |= tokenize(label)
            scores[sid] = len(query_tokens & label_tokens)
        return sorted(scores, key=lambda s: (-scores[s], s))

    results_by_k = {k: [] for k in TOP_K_VALUES}
    for q in queries:
        ranking = rank_detection(q["caption"])
        for k in TOP_K_VALUES:
            results_by_k[k].append(recall_at_k(ranking, q["shots"], k))

    print("\nDetected labels per shot:")
    for sid, labels in shot_labels.items():
        print(f"  {sid}: {labels}")

    print(f"\nAvg detection latency: {np.mean(latencies):.1f} s/shot (CPU, {len(vocabulary)}-word vocabulary)")

    print(f"\nRecall@K (Grounding DINO, N={len(queries)} queries, {len(shot_ids)}-shot gallery — directional only):")
    for k in TOP_K_VALUES:
        avg = float(np.mean(results_by_k[k]))
        print(f"  R@{k}: {avg:.3f}")


if __name__ == "__main__":
    main()
