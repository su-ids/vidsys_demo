"""Quick sanity check for the index: give it one text query, see the top
matching shots and their similarity scores, straight from the real index --
no narrative, no beats, no LLM calls involved. Uses the ClipSet match()
function directly (clipset.py), same retrieval mechanics the real pipeline
runs through."""

import sys

from clipset import MODEL_NAME, load_clip_model, load_index, match, topk

TOP_K = 5

if len(sys.argv) < 2:
    print('Usage: python3 src/test_query.py "your text query here" [corpus]')
    print('  corpus defaults to vspd; pass "pexels" to query the Pexels index instead.')
    sys.exit(1)

query = sys.argv[1]
corpus = sys.argv[2] if len(sys.argv) > 2 else None

print(f"Loading CLIP ({MODEL_NAME})...")
model, processor, device = load_clip_model()

print(f"Loading index (corpus={corpus or 'vspd (default)'})...")
embeddings, con, meta = load_index(corpus)
print(f"{len(embeddings)} shots in the index\n")

results = topk(
    match(query, 50, embeddings=embeddings, meta=meta, con=con,
          model=model, processor=processor, device=device),
    TOP_K,
)

print(f'Query: "{query}"\n')
print(f"Top {TOP_K} matches:")
for rank, shot in enumerate(results, start=1):
    print(f"  {rank}. {shot['source_file']}  score={shot['score']}  duration={shot['duration_sec']}s")

con.close()
