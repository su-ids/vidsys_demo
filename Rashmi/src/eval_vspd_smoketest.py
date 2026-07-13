import json
import os
import re
from collections import Counter
from pathlib import Path

import cv2
import numpy as np
import torch
from dotenv import load_dotenv
from PIL import Image
from tqdm import tqdm
from transformers import CLIPModel, CLIPProcessor

load_dotenv()

DATA_DIR = Path(__file__).parent.parent / "data" / "vspd"
CAPTIONS_JSONL = DATA_DIR / "test_captions.jsonl"
SHOTS_DIR = Path(os.environ.get("VSPD_SHOTS_DIR", DATA_DIR / "shots"))

CLIP_MODEL_NAME = "openai/clip-vit-base-patch32"
TOP_K_VALUES = [1, 5, 10]
KEYWORDS_PER_SHOT = 5
VOCAB_SIZE = 150

STOPWORDS = {
    "the", "and", "for", "are", "but", "not", "you", "with", "this", "that",
    "its", "his", "her", "they", "them", "than", "then", "into", "over",
    "some", "such", "will", "just", "now", "out", "who", "what", "when",
    "where", "have", "has", "had", "was", "were", "been", "being", "our",
    "their", "these", "those", "each", "more", "most", "only", "even",
}


def load_sample_queries():
    """Load caption entries whose full shot list is present in SHOTS_DIR.

    The candidate gallery is the union of shots referenced by these queries
    (the standard "retrieve against the test split's own gallery" setup),
    not every file in SHOTS_DIR — SHOTS_DIR may hold the full VSPD corpus.
    """
    available_shots = {p.name for p in SHOTS_DIR.glob("*.mp4")}
    queries = []
    with open(CAPTIONS_JSONL) as f:
        for line in f:
            entry = json.loads(line)
            if entry["shots"] and set(entry["shots"]).issubset(available_shots):
                queries.append(entry)
    candidate_shots = sorted({s for q in queries for s in q["shots"]})
    return queries, candidate_shots


def extract_middle_frame(video_path):
    cap = cv2.VideoCapture(str(video_path))
    frame_count = int(cap.get(cv2.CAP_PROP_FRAME_COUNT))
    cap.set(cv2.CAP_PROP_POS_FRAMES, max(frame_count // 2, 0))
    ret, frame = cap.read()
    cap.release()
    if not ret:
        return None
    return Image.fromarray(cv2.cvtColor(frame, cv2.COLOR_BGR2RGB))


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
        text=texts, return_tensors="pt", padding=True, truncation=True, max_length=77
    ).to(device)
    with torch.no_grad():
        feats = model.get_text_features(**inputs)
        if not isinstance(feats, torch.Tensor):
            feats = feats.pooler_output
        feats = feats / feats.norm(dim=-1, keepdim=True)
    return feats.cpu().numpy()


def build_vocabulary(queries, top_n=VOCAB_SIZE):
    """Candidate keyword vocabulary drawn from the query captions themselves."""
    counts = Counter()
    for q in queries:
        for token in re.findall(r"[a-z]+", q["caption"].lower()):
            if token not in STOPWORDS and len(token) > 2:
                counts[token] += 1
    return [word for word, _ in counts.most_common(top_n)]


def recall_at_k(ranked_shot_ids, relevant_shot_ids, k):
    top_k = set(ranked_shot_ids[:k])
    hit = top_k & set(relevant_shot_ids)
    return len(hit) / len(relevant_shot_ids)


def main():
    device = "cuda" if torch.cuda.is_available() else "cpu"
    print(f"Loading CLIP ({CLIP_MODEL_NAME}) on {device}...")
    model = CLIPModel.from_pretrained(CLIP_MODEL_NAME).to(device)
    processor = CLIPProcessor.from_pretrained(CLIP_MODEL_NAME)
    model.eval()

    queries, shot_ids = load_sample_queries()
    print(f"{len(queries)} queries, {len(shot_ids)} candidate shots\n")

    print("Embedding candidate shots (middle frame)...")
    shot_embeddings = {}
    for shot_id in tqdm(shot_ids, desc="Embedding shots"):
        frame = extract_middle_frame(SHOTS_DIR / shot_id)
        if frame is None:
            continue
        shot_embeddings[shot_id] = embed_image(frame, model, processor, device)

    # --- Method 1: embedding-based (CLIP image-text cosine similarity) ---
    def rank_embedding(query_text):
        q_emb = embed_texts([query_text], model, processor, device)[0]
        scores = {sid: float(q_emb @ emb) for sid, emb in shot_embeddings.items()}
        return sorted(scores, key=lambda s: (-scores[s], s))

    # --- Method 2: keyword-based ---
    # VSPD shots have no per-shot text metadata, only the multi-shot narration
    # caption. To get keywords per shot without training or a second heavy
    # captioning model, we zero-shot classify each shot's frame against a
    # vocabulary drawn from the query captions (CLIP-as-tagger), then score
    # queries against shots by keyword overlap.
    vocabulary = build_vocabulary(queries)
    vocab_embeddings = embed_texts(vocabulary, model, processor, device)

    shot_keywords = {}
    for shot_id, emb in shot_embeddings.items():
        sims = vocab_embeddings @ emb
        top_idx = np.argsort(sims)[::-1][:KEYWORDS_PER_SHOT]
        shot_keywords[shot_id] = [vocabulary[i] for i in top_idx]

    def rank_keyword(query_text):
        query_tokens = set(re.findall(r"[a-z]+", query_text.lower()))
        scores = {
            sid: len(query_tokens & set(kws)) for sid, kws in shot_keywords.items()
        }
        return sorted(scores, key=lambda s: (-scores[s], s))

    # --- Evaluate ---
    results = {
        "embedding": {k: [] for k in TOP_K_VALUES},
        "keyword": {k: [] for k in TOP_K_VALUES},
    }

    for q in queries:
        relevant = q["shots"]
        emb_ranking = rank_embedding(q["caption"])
        kw_ranking = rank_keyword(q["caption"])

        for k in TOP_K_VALUES:
            results["embedding"][k].append(recall_at_k(emb_ranking, relevant, k))
            results["keyword"][k].append(recall_at_k(kw_ranking, relevant, k))

    print(f"\nVocabulary ({len(vocabulary)} words):", vocabulary)
    print("\nShot keywords (CLIP zero-shot tags), sample of 10:")
    for sid in list(shot_keywords)[:10]:
        print(f"  {sid}: {shot_keywords[sid]}")

    print("\nRecall@K (averaged over queries, candidate pool = local sample only):")
    for method, per_k in results.items():
        print(f"\n  {method}:")
        for k in TOP_K_VALUES:
            avg = float(np.mean(per_k[k]))
            print(f"    R@{k}: {avg:.3f}")


if __name__ == "__main__":
    main()
