import json
import cv2
import torch
import duckdb
from pathlib import Path
from PIL import Image
from transformers import pipeline
from tqdm import tqdm

CLIPS_DIR = Path(__file__).parent.parent / "data" / "clips_raw"
EMBEDDINGS_DIR = Path(__file__).parent.parent / "data" / "embeddings"
INDEX_DIR = Path(__file__).parent.parent / "data" / "index"

EMBEDDINGS_META = EMBEDDINGS_DIR / "embeddings_meta.json"
DUCKDB_PATH = INDEX_DIR / "shots.db"
OBJECTS_JSON = EMBEDDINGS_DIR / "objects.json"

MODEL_NAME = "google/owlvit-base-patch32"
SCORE_THRESHOLD = 0.1

CANDIDATE_LABELS = [
    "person", "people", "crowd", "car", "vehicle", "bus", "truck",
    "building", "skyscraper", "street", "road", "tree", "sky",
    "sunset", "sunrise", "night", "water", "river", "mountain",
    "office", "desk", "coffee", "food", "animal", "dog", "cat"
]


def extract_frame(video_path, timestamp_sec):
    cap = cv2.VideoCapture(str(video_path))
    cap.set(cv2.CAP_PROP_POS_MSEC, timestamp_sec * 1000)
    ret, frame = cap.read()
    cap.release()
    if not ret:
        return None
    return Image.fromarray(cv2.cvtColor(frame, cv2.COLOR_BGR2RGB))


def main():
    print("Loading OWLv2 model...")
    device = 0 if torch.cuda.is_available() else -1
    detector = pipeline("zero-shot-object-detection", model=MODEL_NAME, device=device)
    print("Model loaded")

    with open(EMBEDDINGS_META) as f:
        meta = json.load(f)

    print(f"Detecting objects in {len(meta)} shots...")

    all_objects = {}
    skipped = 0

    for shot in tqdm(meta, desc="Detecting"):
        video_path = CLIPS_DIR / shot["source_file"]
        if not video_path.exists():
            skipped += 1
            continue

        mid_sec = (shot["start_sec"] + shot["end_sec"]) / 2
        frame = extract_frame(video_path, mid_sec)
        if frame is None:
            skipped += 1
            continue

        results = detector(frame, candidate_labels=CANDIDATE_LABELS)

        detected = {}
        for r in results:
            if r["score"] >= SCORE_THRESHOLD:
                label = r["label"]
                if label not in detected or r["score"] > detected[label]:
                    detected[label] = round(r["score"], 3)

        all_objects[shot["shot_id"]] = {
            "objects": list(detected.keys()),
            "scores": detected
        }

    with open(OBJECTS_JSON, "w") as f:
        json.dump(all_objects, f, indent=2)

    # add objects column to DuckDB
    con = duckdb.connect(str(DUCKDB_PATH))
    con.execute("ALTER TABLE shots ADD COLUMN IF NOT EXISTS objects VARCHAR DEFAULT ''")

    for shot_id, data in all_objects.items():
        objects_str = ",".join(data["objects"])
        con.execute("UPDATE shots SET objects = ? WHERE shot_id = ?", [objects_str, shot_id])

    con.close()

    print(f"\nDone. {len(all_objects)} shots processed ({skipped} skipped)")
    print(f"Objects saved to {OBJECTS_JSON}")
    print("DuckDB updated with object labels")


if __name__ == "__main__":
    main()
