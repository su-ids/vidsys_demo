import json
import numpy as np
import duckdb
import torch
from pathlib import Path
from transformers import CLIPProcessor, CLIPModel

INDEX_DIR = Path(__file__).parent.parent / "data" / "index"
EMBEDDINGS_DIR = Path(__file__).parent.parent / "data" / "embeddings"
DATA_DIR = Path(__file__).parent.parent / "data"

DUCKDB_PATH = INDEX_DIR / "shots.db"
EMBEDDINGS_NPY = EMBEDDINGS_DIR / "embeddings.npy"
EMBEDDINGS_META = EMBEDDINGS_DIR / "embeddings_meta.json"
BEATS_JSON = DATA_DIR / "beats.json"
CANDIDATES_JSON = DATA_DIR / "candidates.json"

MODEL_NAME = "openai/clip-vit-base-patch32"
TOP_K = 5


def load_index():
    embeddings = np.load(str(EMBEDDINGS_NPY))
    con = duckdb.connect(str(DUCKDB_PATH))
    with open(EMBEDDINGS_META) as f:
        meta = json.load(f)
    return embeddings, con, meta


def embed_text(text, model, processor, device):
    inputs = processor(text=[text], return_tensors="pt", padding=True).to(device)
    with torch.no_grad():
        features = model.get_text_features(**inputs)
        if not isinstance(features, torch.Tensor):
            features = features.pooler_output
        features = features / features.norm(dim=-1, keepdim=True)
    return features.cpu().numpy()


def retrieve_for_beat(beat, embeddings, con, meta, model, processor, device, used_shot_ids):
    query = " ".join(beat["keywords"]) + " " + beat["description"]
    query_embedding = embed_text(query, model, processor, device)

    # cosine similarity via dot product (embeddings are already normalized)
    scores = (embeddings @ query_embedding.T).squeeze()
    indices = np.argsort(scores)[::-1]

    candidates = []
    for idx in indices:
        shot = meta[idx]
        score = float(scores[idx])
        shot_id = shot["shot_id"]

        if shot_id in used_shot_ids:
            continue

        row = con.execute(
            "SELECT * FROM shots WHERE shot_id = ?", [shot_id]
        ).fetchone()

        if row is None:
            continue

        candidates.append({
            "shot_id": shot_id,
            "source_file": shot["source_file"],
            "start_sec": shot["start_sec"],
            "end_sec": shot["end_sec"],
            "duration_sec": shot["duration_sec"],
            "score": round(float(score), 4),
            "beat_id": beat["beat_id"],
            "query_used": query
        })

        if len(candidates) >= TOP_K:
            break

    return candidates


def main():
    print("Loading CLIP model...")
    device = "cuda" if torch.cuda.is_available() else "cpu"
    model = CLIPModel.from_pretrained(MODEL_NAME).to(device)
    processor = CLIPProcessor.from_pretrained(MODEL_NAME)
    model.eval()
    print(f"Model loaded on {device}")

    print("Loading index...")
    embeddings, con, meta = load_index()

    with open(BEATS_JSON) as f:
        data = json.load(f)

    narrative = data["narrative"]
    beats = data["beats"]

    print(f"\nNarrative: {narrative}")
    print(f"Retrieving clips for {len(beats)} beats...\n")

    all_candidates = []
    used_shot_ids = set()

    for beat in beats:
        candidates = retrieve_for_beat(
            beat, embeddings, con, meta, model, processor, device, used_shot_ids
        )

        print(f"Beat {beat['beat_id']}: {beat['description']}")
        if candidates:
            best = candidates[0]
            print(f"  Best match: {best['source_file']} ({best['start_sec']}s - {best['end_sec']}s) score={best['score']}")
            used_shot_ids.add(best["shot_id"])
        else:
            print(f"  No match found")
        print()

        all_candidates.append({
            "beat_id": beat["beat_id"],
            "description": beat["description"],
            "mood": beat.get("mood", ""),
            "candidates": candidates
        })

    con.close()

    with open(CANDIDATES_JSON, "w") as f:
        json.dump({
            "narrative": narrative,
            "beats": all_candidates
        }, f, indent=2)

    print(f"Saved candidates to {CANDIDATES_JSON}")


if __name__ == "__main__":
    main()
