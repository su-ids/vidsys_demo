import re

import numpy as np
import torch
from tqdm import tqdm
from transformers import CLIPModel, CLIPProcessor
from ultralytics import YOLO

from eval_vspd_smoketest import (
    CLIP_MODEL_NAME,
    KEYWORDS_PER_SHOT,
    SHOTS_DIR,
    build_vocabulary,
    embed_image,
    embed_texts,
    extract_middle_frame,
    load_sample_queries,
)

N_EXAMPLE_QUERIES = 8
TOP_N_SHOWN = 5


def tokenize(text):
    return set(re.findall(r"[a-z]+", text.lower()))


def rank_by_score(scores):
    return sorted(scores, key=lambda s: (-scores[s], s))


def format_ranking(ranking, relevant, scores=None, n=TOP_N_SHOWN):
    parts = []
    for sid in ranking[:n]:
        mark = "✓" if sid in relevant else " "
        if scores is not None:
            parts.append(f"{sid}{mark}({scores[sid]:.2f})")
        else:
            parts.append(f"{sid}{mark}")
    return "  ".join(parts)


def first_hit_rank(ranking, relevant):
    for i, sid in enumerate(ranking, start=1):
        if sid in relevant:
            return i
    return None


def main():
    device = "cuda" if torch.cuda.is_available() else "cpu"
    print(f"Loading CLIP ({CLIP_MODEL_NAME}) on {device}...")
    clip_model = CLIPModel.from_pretrained(CLIP_MODEL_NAME).to(device)
    clip_processor = CLIPProcessor.from_pretrained(CLIP_MODEL_NAME)
    clip_model.eval()

    print("Loading YOLOv8n...")
    yolo_model = YOLO("yolov8n.pt")

    queries, shot_ids = load_sample_queries()
    print(f"{len(queries)} queries, {len(shot_ids)} candidate shots\n")

    print("Embedding shots (CLIP) + detecting objects (YOLO)...")
    shot_embeddings = {}
    shot_yolo_labels = {}
    for shot_id in tqdm(shot_ids, desc="Processing shots"):
        frame = extract_middle_frame(SHOTS_DIR / shot_id)
        if frame is None:
            continue
        shot_embeddings[shot_id] = embed_image(frame, clip_model, clip_processor, device)

        results = yolo_model(frame, verbose=False, conf=0.25)
        shot_yolo_labels[shot_id] = {yolo_model.names[int(c)] for c in results[0].boxes.cls}

    vocabulary = build_vocabulary(queries)
    vocab_embeddings = embed_texts(vocabulary, clip_model, clip_processor, device)
    shot_keywords = {}
    for shot_id, emb in shot_embeddings.items():
        sims = vocab_embeddings @ emb
        top_idx = np.argsort(sims)[::-1][:KEYWORDS_PER_SHOT]
        shot_keywords[shot_id] = [vocabulary[i] for i in top_idx]

    def rank_embedding(query_text):
        q_emb = embed_texts([query_text], clip_model, clip_processor, device)[0]
        scores = {sid: float(q_emb @ emb) for sid, emb in shot_embeddings.items()}
        return rank_by_score(scores), scores

    def rank_keyword(query_text):
        query_tokens = tokenize(query_text)
        scores = {
            sid: len(query_tokens & set(kws)) for sid, kws in shot_keywords.items()
        }
        return rank_by_score(scores), scores

    def rank_yolo(query_text):
        query_tokens = tokenize(query_text)
        scores = {}
        for sid, names in shot_yolo_labels.items():
            label_tokens = set()
            for name in names:
                label_tokens |= tokenize(name)
            scores[sid] = len(query_tokens & label_tokens)
        return rank_by_score(scores), scores

    print("\n" + "=" * 100)
    for i, q in enumerate(queries[:N_EXAMPLE_QUERIES], start=1):
        caption = q["caption"]
        relevant = set(q["shots"])

        emb_ranking, emb_scores = rank_embedding(caption)
        kw_ranking, kw_scores = rank_keyword(caption)
        yolo_ranking, yolo_scores = rank_yolo(caption)

        print(f"\nQuery {i}: \"{caption[:140]}{'...' if len(caption) > 140 else ''}\"")
        print(f"Ground truth shots: {sorted(relevant)}")

        print(f"  Embedding (top {TOP_N_SHOWN}, first hit @rank {first_hit_rank(emb_ranking, relevant)}):")
        print(f"    {format_ranking(emb_ranking, relevant, emb_scores)}")

        print(f"  Keyword tags (top {TOP_N_SHOWN}, first hit @rank {first_hit_rank(kw_ranking, relevant)}):")
        print(f"    {format_ranking(kw_ranking, relevant, kw_scores)}")
        print(f"    (shown as example: {list(shot_keywords.items())[0][0]} -> {list(shot_keywords.items())[0][1]})")

        print(f"  YOLO detection (top {TOP_N_SHOWN}, first hit @rank {first_hit_rank(yolo_ranking, relevant)}):")
        print(f"    {format_ranking(yolo_ranking, relevant, yolo_scores)}")
        top_yolo_shot = yolo_ranking[0]
        print(f"    (detected in top shot {top_yolo_shot}: {sorted(shot_yolo_labels.get(top_yolo_shot, []))})")

        print("-" * 100)


if __name__ == "__main__":
    main()
