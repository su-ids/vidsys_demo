import cv2
import numpy as np
import torch
from PIL import Image
from tqdm import tqdm
from transformers import CLIPModel, CLIPProcessor

from eval_vspd_smoketest import (
    CLIP_MODEL_NAME,
    SHOTS_DIR,
    embed_texts,
    load_sample_queries,
    recall_at_k,
)

TOP_K_VALUES = [1, 5, 10]
FRAME_FRACTIONS = [0.2, 0.5, 0.8]  # start-ish, middle, end-ish


def extract_frames_at_fractions(video_path, fractions=FRAME_FRACTIONS):
    cap = cv2.VideoCapture(str(video_path))
    frame_count = int(cap.get(cv2.CAP_PROP_FRAME_COUNT))
    frames = []
    for frac in fractions:
        idx = max(min(int(frame_count * frac), frame_count - 1), 0)
        cap.set(cv2.CAP_PROP_POS_FRAMES, idx)
        ret, frame = cap.read()
        if ret:
            frames.append(Image.fromarray(cv2.cvtColor(frame, cv2.COLOR_BGR2RGB)))
    cap.release()
    return frames


def embed_images(images, model, processor, device):
    inputs = processor(images=images, return_tensors="pt").to(device)
    with torch.no_grad():
        feats = model.get_image_features(**inputs)
        if not isinstance(feats, torch.Tensor):
            feats = feats.pooler_output
        feats = feats / feats.norm(dim=-1, keepdim=True)
    return feats.cpu().numpy()


def main():
    device = "cuda" if torch.cuda.is_available() else "cpu"
    print(f"Loading CLIP ({CLIP_MODEL_NAME}) on {device}...")
    model = CLIPModel.from_pretrained(CLIP_MODEL_NAME).to(device)
    processor = CLIPProcessor.from_pretrained(CLIP_MODEL_NAME)
    model.eval()

    queries, shot_ids = load_sample_queries()
    print(f"{len(queries)} queries, {len(shot_ids)} candidate shots, {len(FRAME_FRACTIONS)} frames/shot\n")

    print(f"Embedding {len(FRAME_FRACTIONS)} frames per shot...")
    shot_frame_embeddings = {}  # shot_id -> (n_frames, dim)
    shot_mean_embeddings = {}   # shot_id -> (dim,), mean-pooled + renormalized
    for shot_id in tqdm(shot_ids, desc="Embedding shots"):
        frames = extract_frames_at_fractions(SHOTS_DIR / shot_id)
        if not frames:
            continue
        embs = embed_images(frames, model, processor, device)
        shot_frame_embeddings[shot_id] = embs
        mean_emb = embs.mean(axis=0)
        mean_emb = mean_emb / np.linalg.norm(mean_emb)
        shot_mean_embeddings[shot_id] = mean_emb

    def rank_mean_pool(query_text):
        q_emb = embed_texts([query_text], model, processor, device)[0]
        scores = {sid: float(q_emb @ emb) for sid, emb in shot_mean_embeddings.items()}
        return sorted(scores, key=lambda s: (-scores[s], s))

    def rank_max_sim(query_text):
        q_emb = embed_texts([query_text], model, processor, device)[0]
        scores = {sid: float(np.max(embs @ q_emb)) for sid, embs in shot_frame_embeddings.items()}
        return sorted(scores, key=lambda s: (-scores[s], s))

    results = {
        "single_frame_baseline": {1: 0.074, 5: 0.261, 10: 0.352},  # from prior run, for reference only
        "mean_pool_3frame": {k: [] for k in TOP_K_VALUES},
        "max_sim_3frame": {k: [] for k in TOP_K_VALUES},
    }

    for q in tqdm(queries, desc="Scoring queries"):
        relevant = q["shots"]
        mean_ranking = rank_mean_pool(q["caption"])
        max_ranking = rank_max_sim(q["caption"])
        for k in TOP_K_VALUES:
            results["mean_pool_3frame"][k].append(recall_at_k(mean_ranking, relevant, k))
            results["max_sim_3frame"][k].append(recall_at_k(max_ranking, relevant, k))

    print("\nRecall@K (200 queries, 799-shot gallery):")
    print(f"\n  single_frame_baseline (from prior run, for reference):")
    for k in TOP_K_VALUES:
        print(f"    R@{k}: {results['single_frame_baseline'][k]:.3f}")
    for method in ["mean_pool_3frame", "max_sim_3frame"]:
        print(f"\n  {method}:")
        for k in TOP_K_VALUES:
            avg = float(np.mean(results[method][k]))
            print(f"    R@{k}: {avg:.3f}")


if __name__ == "__main__":
    main()
