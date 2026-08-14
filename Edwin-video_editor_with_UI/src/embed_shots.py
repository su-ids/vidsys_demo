import csv
import json
import numpy as np
from pathlib import Path
from PIL import Image
import cv2
import torch
from transformers import CLIPProcessor, CLIPModel
from tqdm import tqdm

SHOTS_DIR = Path(__file__).parent.parent / "data" / "shots"
CLIPS_DIR = Path(__file__).parent.parent / "data" / "clips_raw"
EMBEDDINGS_DIR = Path(__file__).parent.parent / "data" / "embeddings"
EMBEDDINGS_DIR.mkdir(parents=True, exist_ok=True)

SHOTS_JSON = SHOTS_DIR / "shots.json"
EMBEDDINGS_NPY = EMBEDDINGS_DIR / "embeddings.npy"
EMBEDDINGS_META = EMBEDDINGS_DIR / "embeddings_meta.json"

MODEL_NAME = "openai/clip-vit-base-patch32"


def extract_frame(video_path, timestamp_sec):
    cap = cv2.VideoCapture(str(video_path))
    cap.set(cv2.CAP_PROP_POS_MSEC, timestamp_sec * 1000)
    ret, frame = cap.read()
    cap.release()
    if not ret:
        return None
    frame_rgb = cv2.cvtColor(frame, cv2.COLOR_BGR2RGB)
    return Image.fromarray(frame_rgb)


def main():
    print("Loading CLIP model...")
    device = "cuda" if torch.cuda.is_available() else "cpu"
    model = CLIPModel.from_pretrained(MODEL_NAME).to(device)
    processor = CLIPProcessor.from_pretrained(MODEL_NAME)
    model.eval()
    print(f"Model loaded on {device}")

    with open(SHOTS_JSON) as f:
        shots = json.load(f)

    print(f"Embedding {len(shots)} shots...")

    embeddings = []
    meta = []
    skipped = 0

    for shot in tqdm(shots, desc="Embedding"):
        video_path = CLIPS_DIR / shot["source_file"]
        if not video_path.exists():
            skipped += 1
            continue

        mid_sec = (shot["start_sec"] + shot["end_sec"]) / 2
        frame = extract_frame(video_path, mid_sec)
        if frame is None:
            skipped += 1
            continue

        inputs = processor(images=frame, return_tensors="pt").to(device)
        with torch.no_grad():
            embedding = model.get_image_features(**inputs)
            if not isinstance(embedding, torch.Tensor):
                embedding = embedding.pooler_output
            embedding = embedding / embedding.norm(dim=-1, keepdim=True)

        embeddings.append(embedding.cpu().numpy()[0])
        meta.append({
            "shot_id": shot["shot_id"],
            "source_file": shot["source_file"],
            "start_sec": shot["start_sec"],
            "end_sec": shot["end_sec"],
            "duration_sec": shot["duration_sec"],
        })

    embeddings_array = np.array(embeddings, dtype=np.float32)
    np.save(EMBEDDINGS_NPY, embeddings_array)

    with open(EMBEDDINGS_META, "w") as f:
        json.dump(meta, f, indent=2)

    print(f"\nDone. {len(embeddings)} embeddings saved ({skipped} skipped).")
    print(f"Shape: {embeddings_array.shape}")
    print(f"Saved to {EMBEDDINGS_DIR}")


if __name__ == "__main__":
    main()
