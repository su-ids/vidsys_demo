import json
import numpy as np
import duckdb
import torch
from pathlib import Path
from transformers import CLIPProcessor, CLIPModel

INDEX_DIR = Path(__file__).parent.parent / "data" / "index"
EMBEDDINGS_DIR = Path(__file__).parent.parent / "data" / "embeddings"

DUCKDB_PATH = INDEX_DIR / "shots.db"
EMBEDDINGS_NPY = EMBEDDINGS_DIR / "embeddings.npy"
EMBEDDINGS_META = EMBEDDINGS_DIR / "embeddings_meta.json"
OBJECTS_JSON = EMBEDDINGS_DIR / "objects.json"

MODEL_NAME = "openai/clip-vit-base-patch32"

WEAK_SCORE_THRESHOLD = 0.20
MIN_CANDIDATES = 2


def load_resources():
    embeddings = np.load(str(EMBEDDINGS_NPY))
    with open(EMBEDDINGS_META) as f:
        meta = json.load(f)
    with open(OBJECTS_JSON) as f:
        objects = json.load(f)
    con = duckdb.connect(str(DUCKDB_PATH))
    return embeddings, meta, objects, con


def load_clip_model():
    device = "cuda" if torch.cuda.is_available() else "cpu"
    model = CLIPModel.from_pretrained(MODEL_NAME).to(device)
    processor = CLIPProcessor.from_pretrained(MODEL_NAME)
    model.eval()
    return model, processor, device


def embed_text(text, model, processor, device):
    inputs = processor(text=[text], return_tensors="pt", padding=True).to(device)
    with torch.no_grad():
        features = model.get_text_features(**inputs)
        if not isinstance(features, torch.Tensor):
            features = features.pooler_output
        features = features / features.norm(dim=-1, keepdim=True)
    return features.cpu().numpy()


def concept_exists(concept, objects):
    """Check if a concept exists in the object detection index."""
    concept_lower = concept.lower()
    count = 0
    for shot_data in objects.values():
        shot_objects = [o.lower() for o in shot_data["objects"]]
        if any(concept_lower in o or o in concept_lower for o in shot_objects):
            count += 1
    exists = count > 0
    print(f"  concept_exists('{concept}') → {exists} ({count} shots)")
    return exists, count


def search_concept(concept, objects):
    """Find similar concepts in the index (fuzzy match)."""
    concept_lower = concept.lower()
    all_labels = set()
    for shot_data in objects.values():
        all_labels.update(o.lower() for o in shot_data["objects"])

    matches = [label for label in all_labels
               if concept_lower in label or label in concept_lower
               or any(w in label for w in concept_lower.split())]

    print(f"  search_concept('{concept}') → {matches if matches else 'no matches'}")
    return matches


def check_coverage(beat_description, candidates):
    """Check if retrieval results are good enough."""
    if not candidates:
        status = "empty"
    elif len(candidates) < MIN_CANDIDATES:
        status = "weak"
    elif candidates[0]["score"] < WEAK_SCORE_THRESHOLD:
        status = "weak"
    else:
        status = "ok"

    print(f"  check_coverage → {status} "
          f"(top score={candidates[0]['score'] if candidates else 0}, "
          f"count={len(candidates)})")
    return status


def retrieve(query, embeddings, meta, top_k=5, used_shot_ids=set()):
    """Basic similarity search."""
    from src.retrieve_clips import embed_text as _embed
    # inline to avoid circular import
    return []


def relax(query, attempt):
    """Loosen the query to get more results."""
    words = query.split()
    if attempt == 1:
        # drop the last descriptive word
        relaxed = " ".join(words[:-1]) if len(words) > 2 else query
        print(f"  relax attempt {attempt}: '{query}' → '{relaxed}' (dropped last word)")
    elif attempt == 2:
        # keep only the first 2 words (core concept)
        relaxed = " ".join(words[:2])
        print(f"  relax attempt {attempt}: '{query}' → '{relaxed}' (core concept only)")
    else:
        relaxed = words[0]
        print(f"  relax attempt {attempt}: '{query}' → '{relaxed}' (single word)")
    return relaxed


def run_retrieval_with_repair(beat, embeddings, meta, model, processor, device,
                               used_shot_ids, top_k=5):
    """Full retrieval loop with grounding checks and repair."""
    description = beat["description"]
    keywords = beat.get("keywords", [])
    query = " ".join(keywords) + " " + description

    print(f"\nBeat {beat['beat_id']}: {description}")

    # grounding check — verify key concepts exist before searching
    with open(OBJECTS_JSON) as f:
        objects = json.load(f)
    for keyword in keywords[:2]:
        concept_exists(keyword, objects)

    # search
    scores = (embeddings @ embed_text(query, model, processor, device).T).squeeze()
    sorted_indices = np.argsort(scores)[::-1]

    candidates = []
    for idx in sorted_indices:
        shot = meta[idx]
        if shot["shot_id"] in used_shot_ids:
            continue
        candidates.append({
            "shot_id": shot["shot_id"],
            "source_file": shot["source_file"],
            "start_sec": shot["start_sec"],
            "end_sec": shot["end_sec"],
            "duration_sec": shot["duration_sec"],
            "score": round(float(scores[idx]), 4),
            "beat_id": beat["beat_id"],
            "query_used": query
        })
        if len(candidates) >= top_k:
            break

    # check coverage and repair if needed
    status = check_coverage(description, candidates)
    attempt = 0

    while status == "weak" and attempt < 3:
        attempt += 1
        relaxed_query = relax(query, attempt)
        scores = (embeddings @ embed_text(relaxed_query, model, processor, device).T).squeeze()
        sorted_indices = np.argsort(scores)[::-1]

        candidates = []
        for idx in sorted_indices:
            shot = meta[idx]
            if shot["shot_id"] in used_shot_ids:
                continue
            candidates.append({
                "shot_id": shot["shot_id"],
                "source_file": shot["source_file"],
                "start_sec": shot["start_sec"],
                "end_sec": shot["end_sec"],
                "duration_sec": shot["duration_sec"],
                "score": round(float(scores[idx]), 4),
                "beat_id": beat["beat_id"],
                "query_used": relaxed_query
            })
            if len(candidates) >= top_k:
                break

        query = relaxed_query
        status = check_coverage(description, candidates)

    return candidates, status


def main():
    print("Loading resources...")
    embeddings, meta, objects, con = load_resources()
    model, processor, device = load_clip_model()

    beats_path = Path(__file__).parent.parent / "data" / "beats.json"
    with open(beats_path) as f:
        data = json.load(f)

    beats = data["beats"]
    print(f"\nRunning grounding + repair loop for {len(beats)} beats...\n")

    all_candidates = []
    used_shot_ids = set()

    for beat in beats:
        candidates, status = run_retrieval_with_repair(
            beat, embeddings, meta, model, processor, device, used_shot_ids
        )

        if candidates:
            best = candidates[0]
            print(f"  Best match: {best['source_file']} score={best['score']} status={status}")
            used_shot_ids.add(best["shot_id"])
        else:
            print(f"  No match found")

        all_candidates.append({
            "beat_id": beat["beat_id"],
            "description": beat["description"],
            "mood": beat.get("mood", ""),
            "candidates": candidates,
            "coverage_status": status
        })

    output_path = Path(__file__).parent.parent / "data" / "candidates.json"
    with open(output_path, "w") as f:
        json.dump({"narrative": data["narrative"], "beats": all_candidates}, f, indent=2)

    print(f"\nSaved to {output_path}")


if __name__ == "__main__":
    main()
