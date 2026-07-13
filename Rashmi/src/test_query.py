"""Quick sanity check for the index: give it one text query, see the top
matching shots and their similarity scores, straight from the real index --
no narrative, no beats, no LLM calls involved."""

import sys

import torch
from transformers import CLIPModel, CLIPProcessor

from retrieve_clips import MODEL_NAME, TOP_K, embed_text, load_index

if len(sys.argv) < 2:
    print('Usage: python3 src/test_query.py "your text query here"')
    sys.exit(1)

query = sys.argv[1]

print(f"Loading CLIP ({MODEL_NAME})...")
device = "cuda" if torch.cuda.is_available() else "cpu"
model = CLIPModel.from_pretrained(MODEL_NAME).to(device)
processor = CLIPProcessor.from_pretrained(MODEL_NAME)
model.eval()

print("Loading index...")
embeddings, con, meta = load_index()
print(f"{len(embeddings)} shots in the index\n")

query_embedding = embed_text(query, model, processor, device)
scores = (embeddings @ query_embedding.T).squeeze()
top_indices = scores.argsort()[::-1][:TOP_K]

print(f'Query: "{query}"\n')
print(f"Top {TOP_K} matches:")
for rank, idx in enumerate(top_indices, start=1):
    shot = meta[idx]
    print(f"  {rank}. {shot['source_file']}  score={round(float(scores[idx]), 4)}  duration={shot['duration_sec']}s")

con.close()
