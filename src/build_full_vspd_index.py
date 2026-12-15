"""One-time job: build the full 19,613-shot VSPD shots.json manifest and
CLIP embeddings using 3-frame mean-pooling (the best-value config found in
the indexing evaluation -- see docs/notes/indexing_smoketest_findings.md).

Deliberately does NOT import faiss/build_index here -- faiss and torch
loaded in the same process can segfault (both use OpenMP, known conflict
especially on macOS). Run `python3 src/build_index.py` as a separate step
afterward, same as the existing embed_shots.py -> build_index.py pattern."""

import json
import os
from pathlib import Path

import cv2
import numpy as np
import torch
from dotenv import load_dotenv
from PIL import Image
from tqdm import tqdm
from transformers import CLIPModel, CLIPProcessor

from eval_vspd_multiframe_pooling import FRAME_FRACTIONS

load_dotenv()

DATA_DIR = Path(__file__).parent.parent / "data"
VSPD_SHOTS_DIR = Path(os.environ["VSPD_SHOTS_DIR"])

SHOTS_JSON = DATA_DIR / "shots" / "shots.json"
EMBEDDINGS_DIR = DATA_DIR / "embeddings"
EMBEDDINGS_NPY = EMBEDDINGS_DIR / "embeddings.npy"
EMBEDDINGS_META = EMBEDDINGS_DIR / "embeddings_meta.json"

CLIP_MODEL_NAME = "openai/clip-vit-base-patch32"


def extract_frames_and_duration(video_path, fractions=FRAME_FRACTIONS):
    cap = cv2.VideoCapture(str(video_path))
    frame_count = int(cap.get(cv2.CAP_PROP_FRAME_COUNT))
    fps = cap.get(cv2.CAP_PROP_FPS) or 25.0
    duration = frame_count / fps if fps > 0 else 0.0

    frames = []
    for frac in fractions:
        idx = max(min(int(frame_count * frac), frame_count - 1), 0)
        cap.set(cv2.CAP_PROP_POS_FRAMES, idx)
        ret, frame = cap.read()
        if ret:
            frames.append(Image.fromarray(cv2.cvtColor(frame, cv2.COLOR_BGR2RGB)))
    cap.release()
    return frames, round(duration, 3)


def embed_images(images, model, processor, device):
    inputs = processor(images=images, return_tensors="pt").to(device)
    with torch.no_grad():
        feats = model.get_image_features(**inputs)
        if not isinstance(feats, torch.Tensor):
            feats = feats.pooler_output
        feats = feats / feats.norm(dim=-1, keepdim=True)
    return feats.cpu().numpy()


def main():
    EMBEDDINGS_DIR.mkdir(parents=True, exist_ok=True)
    SHOTS_JSON.parent.mkdir(parents=True, exist_ok=True)

    device = "cuda" if torch.cuda.is_available() else "cpu"
    print(f"Loading CLIP ({CLIP_MODEL_NAME}) on {device}...")
    model = CLIPModel.from_pretrained(CLIP_MODEL_NAME).to(device)
    processor = CLIPProcessor.from_pretrained(CLIP_MODEL_NAME)
    model.eval()

    shot_files = sorted(VSPD_SHOTS_DIR.glob("*.mp4"))
    print(f"{len(shot_files)} shots found in {VSPD_SHOTS_DIR}\n")

    shots_manifest = []
    embeddings = []
    meta = []
    skipped = 0

    for path in tqdm(shot_files, desc="Indexing (3-frame mean-pool)"):
        frames, duration = extract_frames_and_duration(path)
        if not frames:
            skipped += 1
            continue

        embs = embed_images(frames, model, processor, device)
        mean_emb = embs.mean(axis=0)
        mean_emb = mean_emb / np.linalg.norm(mean_emb)

        shot_id = path.stem
        shots_manifest.append({
            "shot_id": shot_id,
            "source_file": path.name,
            "start_sec": 0.0,
            "end_sec": duration,
            "duration_sec": duration,
        })
        embeddings.append(mean_emb)
        meta.append({
            "shot_id": shot_id,
            "source_file": path.name,
            "start_sec": 0.0,
            "end_sec": duration,
            "duration_sec": duration,
        })

    with open(SHOTS_JSON, "w") as f:
        json.dump(shots_manifest, f, indent=2)

    embeddings_array = np.array(embeddings, dtype=np.float32)
    np.save(EMBEDDINGS_NPY, embeddings_array)
    with open(EMBEDDINGS_META, "w") as f:
        json.dump(meta, f, indent=2)

    print(f"\nEmbedded {len(embeddings)} shots ({skipped} skipped).")
    print(f"Shape: {embeddings_array.shape}")
    print(f"Saved to {EMBEDDINGS_DIR} and {SHOTS_JSON}")
    print("\nNext: run `python3 src/build_index.py` to build the FAISS/DuckDB index from these embeddings.")


if __name__ == "__main__":
    main()
