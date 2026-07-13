import re
import time

import numpy as np
from tqdm import tqdm
from ultralytics import YOLO

from eval_vspd_smoketest import extract_middle_frame, load_sample_queries, recall_at_k, SHOTS_DIR

TOP_K_VALUES = [1, 5, 10]
CONF_THRESHOLD = 0.25


def tokenize(text):
    return set(re.findall(r"[a-z]+", text.lower()))


def main():
    print("Loading YOLOv8n (fixed COCO-80 vocabulary)...")
    model = YOLO("yolov8n.pt")

    queries, shot_ids = load_sample_queries()
    print(f"{len(queries)} queries, {len(shot_ids)} candidate shots\n")

    print("Detecting objects in candidate shots (middle frame)...")
    shot_labels = {}
    latencies = []
    for shot_id in tqdm(shot_ids, desc="Detecting"):
        frame = extract_middle_frame(SHOTS_DIR / shot_id)
        if frame is None:
            continue
        t0 = time.time()
        results = model(frame, verbose=False, conf=CONF_THRESHOLD)
        latencies.append(time.time() - t0)
        names = {model.names[int(c)] for c in results[0].boxes.cls}
        shot_labels[shot_id] = names

    def rank_detection(query_text):
        query_tokens = tokenize(query_text)
        scores = {}
        for sid, names in shot_labels.items():
            label_tokens = set()
            for name in names:
                label_tokens |= tokenize(name)
            scores[sid] = len(query_tokens & label_tokens)
        return sorted(scores, key=lambda s: (-scores[s], s))

    results_by_k = {k: [] for k in TOP_K_VALUES}
    for q in queries:
        ranking = rank_detection(q["caption"])
        for k in TOP_K_VALUES:
            results_by_k[k].append(recall_at_k(ranking, q["shots"], k))

    print("\nDetected labels, sample of 10 shots:")
    for sid in list(shot_labels)[:10]:
        print(f"  {sid}: {sorted(shot_labels[sid])}")

    n_with_labels = sum(1 for names in shot_labels.values() if names)
    print(f"\nShots with at least 1 detection: {n_with_labels}/{len(shot_labels)}")

    print(f"\nAvg detection latency: {np.mean(latencies)*1000:.1f} ms/shot")

    print("\nRecall@K (YOLOv8n, fixed COCO-80 vocabulary):")
    for k in TOP_K_VALUES:
        avg = float(np.mean(results_by_k[k]))
        print(f"  R@{k}: {avg:.3f}")


if __name__ == "__main__":
    main()
