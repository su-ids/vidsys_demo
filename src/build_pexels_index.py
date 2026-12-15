"""One-time job: build a shots.json manifest + CLIP embeddings for the
Pexels demo library (data/clips_raw/pexels_*.mp4), using the same 3-frame
mean-pooling technique build_full_vspd_index.py uses for VSPD (the best-value
config found in the indexing evaluation -- see
docs/notes/indexing_smoketest_findings.md).

Writes to data/pexels/{shots,embeddings}/ -- a separate tree from VSPD's
data/{shots,embeddings}/, so this can be built and rebuilt without ever
touching the VSPD index. Run `python3 src/build_index.py pexels` afterward
to build the FAISS/DuckDB index from these embeddings, same two-step
pattern as VSPD (build_full_vspd_index.py -> build_index.py).

Deliberately does NOT import faiss here, for the same reason
build_full_vspd_index.py doesn't -- faiss and torch loaded in the same
process can segfault (both use OpenMP, known conflict especially on macOS)."""

import json
from pathlib import Path

import cv2
import numpy as np
import torch
from PIL import Image
from tqdm import tqdm
from transformers import CLIPModel, CLIPProcessor

from build_full_vspd_index import embed_images
from eval_vspd_multiframe_pooling import FRAME_FRACTIONS
from segment_shots import detect_shots

DATA_DIR = Path(__file__).parent.parent / "data"
CLIPS_DIR = DATA_DIR / "clips_raw"

SHOTS_JSON = DATA_DIR / "pexels" / "shots" / "shots.json"
EMBEDDINGS_DIR = DATA_DIR / "pexels" / "embeddings"
EMBEDDINGS_NPY = EMBEDDINGS_DIR / "embeddings.npy"
EMBEDDINGS_META = EMBEDDINGS_DIR / "embeddings_meta.json"

CLIP_MODEL_NAME = "openai/clip-vit-base-patch32"


def extract_shot_frames(video_path, start_sec, end_sec, fractions=FRAME_FRACTIONS):
    """Same idea as build_full_vspd_index.py's extract_frames_and_duration,
    but samples within a shot's [start_sec, end_sec] sub-range of the clip
    instead of the whole file -- a downloaded Pexels clip can contain more
    than one shot (when segment_shots.py's ContentDetector finds real scene
    cuts), unlike VSPD files which are each already exactly one shot."""
    cap = cv2.VideoCapture(str(video_path))
    duration = max(end_sec - start_sec, 0.0)

    frames = []
    for frac in fractions:
        ts_ms = (start_sec + duration * frac) * 1000
        cap.set(cv2.CAP_PROP_POS_MSEC, ts_ms)
        ret, frame = cap.read()
        if ret:
            frames.append(Image.fromarray(cv2.cvtColor(frame, cv2.COLOR_BGR2RGB)))
    cap.release()
    return frames


def main():
    EMBEDDINGS_DIR.mkdir(parents=True, exist_ok=True)
    SHOTS_JSON.parent.mkdir(parents=True, exist_ok=True)

    device = "cuda" if torch.cuda.is_available() else "cpu"
    print(f"Loading CLIP ({CLIP_MODEL_NAME}) on {device}...")
    model = CLIPModel.from_pretrained(CLIP_MODEL_NAME).to(device)
    processor = CLIPProcessor.from_pretrained(CLIP_MODEL_NAME)
    model.eval()

    clip_files = sorted(CLIPS_DIR.glob("pexels_*.mp4"))
    print(f"{len(clip_files)} Pexels clips found in {CLIPS_DIR}\n")

    shots_manifest = []
    embeddings = []
    meta = []
    skipped = 0
    shot_id = 0

    for clip_path in tqdm(clip_files, desc="Segmenting + indexing (3-frame mean-pool)"):
        try:
            shots = detect_shots(clip_path)
        except Exception as e:
            print(f"  Skipped {clip_path.name}: {e}")
            continue

        for shot in shots:
            frames = extract_shot_frames(clip_path, shot["start_sec"], shot["end_sec"])
            if not frames:
                skipped += 1
                continue

            embs = embed_images(frames, model, processor, device)
            mean_emb = embs.mean(axis=0)
            mean_emb = mean_emb / np.linalg.norm(mean_emb)

            entry = {
                "shot_id": f"pexels_{shot_id:05d}",
                "source_file": clip_path.name,
                "start_sec": shot["start_sec"],
                "end_sec": shot["end_sec"],
                "duration_sec": shot["duration_sec"],
            }
            shots_manifest.append(entry)
            embeddings.append(mean_emb)
            meta.append(entry)
            shot_id += 1

    with open(SHOTS_JSON, "w") as f:
        json.dump(shots_manifest, f, indent=2)

    embeddings_array = np.array(embeddings, dtype=np.float32)
    np.save(EMBEDDINGS_NPY, embeddings_array)
    with open(EMBEDDINGS_META, "w") as f:
        json.dump(meta, f, indent=2)

    print(f"\nEmbedded {len(embeddings)} shots from {len(clip_files)} clips ({skipped} skipped).")
    print(f"Shape: {embeddings_array.shape}")
    print(f"Saved to {EMBEDDINGS_DIR} and {SHOTS_JSON}")
    print("\nNext: run `python3 src/build_index.py pexels` to build the FAISS/DuckDB index from these embeddings.")


if __name__ == "__main__":
    main()
