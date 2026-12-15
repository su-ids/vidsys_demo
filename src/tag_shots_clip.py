"""One-time job: tag every shot in a corpus with object and attribute
labels, for with_object()/with_attribute() in clipset.py.

Uses CLIP zero-shot classification against fixed vocabularies, reusing the
mean-pooled embeddings already computed by build_full_vspd_index.py /
build_pexels_index.py -- no video decoding needed, this is just a matrix
multiply against embeddings already on disk, so it covers all 19,613 VSPD
shots in well under a minute (Pexels' much smaller corpus is near-instant).

This is NOT a real object detector (no bounding boxes, no true counts).
OWLv2 (already evaluated -- see docs/notes/indexing_smoketest_findings.md) gives
real detections but runs ~65s/shot on CPU, which is ~354 CPU-hours across
the full index -- not viable here. This trades detection accuracy for
being able to cover the whole library: each shot's "object count" is
really a presence flag (1 if the label is one of its top-K CLIP tags, by
the same top-K tagging convention already used in rerank_coherence.py).

Run with an optional corpus argument, same convention as build_index.py:
no arg = the primary VSPD corpus (data/embeddings/); "pexels" = the
separate data/pexels/embeddings/ tree. Each corpus's shot_tags.json is
independent, so tagging one doesn't require or affect the other.
"""
import json
import sys
from pathlib import Path

import numpy as np
import torch
from transformers import CLIPModel, CLIPProcessor

from vocab import ATTRIBUTE_VOCAB, OBJECT_VOCAB

DATA_DIR = Path(__file__).parent.parent / "data"

corpus = sys.argv[1] if len(sys.argv) > 1 else None
EMBEDDINGS_DIR = (DATA_DIR / corpus if corpus else DATA_DIR) / "embeddings"
EMBEDDINGS_NPY = EMBEDDINGS_DIR / "embeddings.npy"
EMBEDDINGS_META = EMBEDDINGS_DIR / "embeddings_meta.json"
SHOT_TAGS_JSON = EMBEDDINGS_DIR / "shot_tags.json"

CLIP_MODEL_NAME = "openai/clip-vit-base-patch32"

TOP_OBJECTS_PER_SHOT = 5


def embed_texts(texts, model, processor, device):
    inputs = processor(text=texts, return_tensors="pt", padding=True, truncation=True, max_length=77).to(device)
    with torch.no_grad():
        feats = model.get_text_features(**inputs)
        if not isinstance(feats, torch.Tensor):
            feats = feats.pooler_output
        feats = feats / feats.norm(dim=-1, keepdim=True)
    return feats.cpu().numpy()


def main():
    print(f"Corpus: {corpus or 'vspd (default)'}")

    device = "cuda" if torch.cuda.is_available() else "cpu"
    print(f"Loading CLIP ({CLIP_MODEL_NAME}) on {device}...")
    model = CLIPModel.from_pretrained(CLIP_MODEL_NAME).to(device)
    processor = CLIPProcessor.from_pretrained(CLIP_MODEL_NAME)
    model.eval()

    print("Loading shot embeddings...")
    embeddings = np.load(str(EMBEDDINGS_NPY))
    with open(EMBEDDINGS_META) as f:
        meta = json.load(f)
    print(f"  {len(embeddings)} shots")

    print(f"\nEmbedding object vocabulary ({len(OBJECT_VOCAB)} words)...")
    object_embeddings = embed_texts(OBJECT_VOCAB, model, processor, device)
    object_sims = embeddings @ object_embeddings.T  # (n_shots, n_objects)

    attribute_sims = {}
    for attr_name, values in ATTRIBUTE_VOCAB.items():
        print(f"Embedding attribute vocabulary '{attr_name}' ({len(values)} values)...")
        value_embeddings = embed_texts(values, model, processor, device)
        attribute_sims[attr_name] = embeddings @ value_embeddings.T  # (n_shots, n_values)

    print("\nTagging shots...")
    tags = {}
    for i, shot in enumerate(meta):
        shot_id = shot["shot_id"]

        top_idx = np.argsort(object_sims[i])[::-1][:TOP_OBJECTS_PER_SHOT]
        objects = [OBJECT_VOCAB[j] for j in top_idx]

        attributes = {}
        for attr_name, values in ATTRIBUTE_VOCAB.items():
            best_idx = int(np.argmax(attribute_sims[attr_name][i]))
            attributes[attr_name] = values[best_idx]

        tags[shot_id] = {"objects": objects, "attributes": attributes}

    with open(SHOT_TAGS_JSON, "w") as f:
        json.dump(tags, f, indent=2)

    print(f"\nTagged {len(tags)} shots.")
    print(f"Saved to {SHOT_TAGS_JSON}")
    print(f"\nNext: run `python3 src/build_index.py{' ' + corpus if corpus else ''}` to load these "
          f"tags into the shot_objects/shot_attributes DuckDB tables.")


if __name__ == "__main__":
    main()
