import time

import numpy as np
import torch
from tqdm import tqdm
from transformers import SiglipModel, SiglipProcessor

from eval_vspd_smoketest import extract_middle_frame, load_sample_queries, recall_at_k, SHOTS_DIR

SIGLIP_MODEL_NAME = "google/siglip-base-patch16-224"
TOP_K_VALUES = [1, 5, 10]
TEXT_MAX_LENGTH = 64  # SigLIP's fixed context length (shorter than CLIP's 77)


def embed_image(image, model, processor, device):
    inputs = processor(images=image, return_tensors="pt").to(device)
    with torch.no_grad():
        feats = model.get_image_features(**inputs)
        if not isinstance(feats, torch.Tensor):
            feats = feats.pooler_output
        feats = feats / feats.norm(dim=-1, keepdim=True)
    return feats.cpu().numpy()[0]


def embed_texts(texts, model, processor, device):
    inputs = processor(
        text=texts,
        return_tensors="pt",
        padding="max_length",
        truncation=True,
        max_length=TEXT_MAX_LENGTH,
    ).to(device)
    with torch.no_grad():
        feats = model.get_text_features(**inputs)
        if not isinstance(feats, torch.Tensor):
            feats = feats.pooler_output
        feats = feats / feats.norm(dim=-1, keepdim=True)
    return feats.cpu().numpy()


def main():
    device = "cuda" if torch.cuda.is_available() else "cpu"
    print(f"Loading SigLIP ({SIGLIP_MODEL_NAME}) on {device}...")
    model = SiglipModel.from_pretrained(SIGLIP_MODEL_NAME).to(device)
    processor = SiglipProcessor.from_pretrained(SIGLIP_MODEL_NAME)
    model.eval()

    queries, shot_ids = load_sample_queries()
    print(f"{len(queries)} queries, {len(shot_ids)} candidate shots\n")

    print("Embedding candidate shots (middle frame)...")
    shot_embeddings = {}
    embed_latencies = []
    for shot_id in tqdm(shot_ids, desc="Embedding shots"):
        frame = extract_middle_frame(SHOTS_DIR / shot_id)
        if frame is None:
            continue
        t0 = time.time()
        shot_embeddings[shot_id] = embed_image(frame, model, processor, device)
        embed_latencies.append(time.time() - t0)

    def rank_embedding(query_text):
        q_emb = embed_texts([query_text], model, processor, device)[0]
        scores = {sid: float(q_emb @ emb) for sid, emb in shot_embeddings.items()}
        return sorted(scores, key=lambda s: (-scores[s], s))

    results_by_k = {k: [] for k in TOP_K_VALUES}
    for q in queries:
        ranking = rank_embedding(q["caption"])
        for k in TOP_K_VALUES:
            results_by_k[k].append(recall_at_k(ranking, q["shots"], k))

    print(f"\nAvg shot embedding latency: {np.mean(embed_latencies)*1000:.1f} ms/shot")

    print(f"\nRecall@K (SigLIP, {SIGLIP_MODEL_NAME}):")
    for k in TOP_K_VALUES:
        avg = float(np.mean(results_by_k[k]))
        print(f"  R@{k}: {avg:.3f}")


if __name__ == "__main__":
    main()
