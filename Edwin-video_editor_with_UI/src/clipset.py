"""ClipSet: a small declarative query layer over the FAISS/DuckDB shot index.

A ClipSet is just a list of candidate dicts (shot_id, source_file, start_sec,
end_sec, duration_sec, score, ...). Each function below takes a ClipSet (or
enough context to build one) and returns a new ClipSet -- queries compose by
nesting calls, e.g. topk(with_object(match("a busy street", k=50), "car", 2), 5),
mirroring the match/with_object/with_attribute/topk pattern from the project
spec instead of depending on the (now-archived) EvaDB package.
"""
import json
from pathlib import Path

import duckdb
import numpy as np
import torch
from transformers import CLIPModel, CLIPProcessor

DATA_DIR = Path(__file__).parent.parent / "data"

MODEL_NAME = "openai/clip-vit-base-patch32"


def load_clip_model():
    device = "cuda" if torch.cuda.is_available() else "cpu"
    model = CLIPModel.from_pretrained(MODEL_NAME).to(device)
    processor = CLIPProcessor.from_pretrained(MODEL_NAME)
    model.eval()
    return model, processor, device


def load_index(corpus=None):
    """corpus=None (default) loads the primary VSPD corpus at
    data/{embeddings,index}/. corpus="pexels" (or any other corpus name)
    loads the separate data/<corpus>/{embeddings,index}/ tree, so multiple
    independently-built corpora can coexist without colliding."""
    corpus_dir = DATA_DIR / corpus if corpus else DATA_DIR
    embeddings = np.load(str(corpus_dir / "embeddings" / "embeddings.npy"))
    con = duckdb.connect(str(corpus_dir / "index" / "shots.db"))
    with open(corpus_dir / "embeddings" / "embeddings_meta.json") as f:
        meta = json.load(f)
    return embeddings, con, meta


def embed_text(text, model, processor, device):
    inputs = processor(text=[text], return_tensors="pt", padding=True, truncation=True, max_length=77).to(device)
    with torch.no_grad():
        features = model.get_text_features(**inputs)
        if not isinstance(features, torch.Tensor):
            features = features.pooler_output
        features = features / features.norm(dim=-1, keepdim=True)
    return features.cpu().numpy()


def match(text, k, *, embeddings, meta, con, model, processor, device, used_shot_ids=None):
    """The base of every ClipSet query: CLIP similarity search against the
    shot index. Equivalent to retrieve_clips.py's current retrieval, wrapped
    as a named, composable function instead of being the whole query."""
    used_shot_ids = used_shot_ids or set()
    query_embedding = embed_text(text, model, processor, device)

    scores = (embeddings @ query_embedding.T).squeeze()
    indices = np.argsort(scores)[::-1]

    clipset = []
    for idx in indices:
        shot = meta[idx]
        shot_id = shot["shot_id"]
        if shot_id in used_shot_ids:
            continue

        row = con.execute("SELECT * FROM shots WHERE shot_id = ?", [shot_id]).fetchone()
        if row is None:
            continue

        clipset.append({
            "shot_id": shot_id,
            "source_file": shot["source_file"],
            "start_sec": shot["start_sec"],
            "end_sec": shot["end_sec"],
            "duration_sec": shot["duration_sec"],
            "score": round(float(scores[idx]), 4),
            "query_used": text,
            "constraints": [f"match('{text}')"],
        })

        if len(clipset) >= k:
            break

    return clipset


def topk(clipset, k):
    """Truncate a ClipSet to its best k entries by score."""
    ranked = sorted(clipset, key=lambda c: c["score"], reverse=True)
    return ranked[:k]


def with_object(clipset, object, min_count, *, con):
    """Filter a ClipSet to shots tagged with `object` at least min_count
    times. Backed by shot_objects (populated by tag_shots_clip.py), which
    is CLIP zero-shot presence tagging, not a real detector -- count is
    always 0 or 1, so min_count > 1 can never match (see tag_shots_clip.py
    module docstring for why: real per-shot object counts would need
    OWLv2, which is too slow to run across the full index on CPU)."""
    if not clipset:
        return clipset
    if min_count > 1:
        print(f"  Warning: with_object('{object}', min_count={min_count}) -- "
              f"object tags are presence-only (max count is 1), so this can "
              f"never match. Treating as min_count=1.")
        min_count = 1

    shot_ids = [c["shot_id"] for c in clipset]
    placeholders = ",".join("?" * len(shot_ids))
    try:
        rows = con.execute(
            f"SELECT shot_id FROM shot_objects "
            f"WHERE object = ? AND count >= ? AND shot_id IN ({placeholders})",
            [object, min_count] + shot_ids,
        ).fetchall()
    except duckdb.Error:
        # This corpus hasn't been tagged yet (tag_shots_clip.py + build_index.py
        # haven't been (re-)run for it) -- treat the constraint as matching
        # nothing for this corpus rather than crashing the whole query. Other
        # corpora with tags still filter normally.
        return []
    matching_ids = {r[0] for r in rows}

    filtered = []
    for c in clipset:
        if c["shot_id"] in matching_ids:
            c = dict(c)
            c["constraints"] = c["constraints"] + [f"with_object('{object}', min_count={min_count})"]
            filtered.append(c)
    return filtered


def with_attribute(clipset, attribute, value, *, con):
    """Filter a ClipSet to shots whose precomputed `attribute` equals
    `value` (e.g. attribute='time_of_day', value='day'). Backed by
    shot_attributes (populated by tag_shots_clip.py)."""
    if not clipset:
        return clipset

    shot_ids = [c["shot_id"] for c in clipset]
    placeholders = ",".join("?" * len(shot_ids))
    try:
        rows = con.execute(
            f"SELECT shot_id FROM shot_attributes "
            f"WHERE attribute = ? AND value = ? AND shot_id IN ({placeholders})",
            [attribute, value] + shot_ids,
        ).fetchall()
    except duckdb.Error:
        return []  # see with_object's matching comment above
    matching_ids = {r[0] for r in rows}

    filtered = []
    for c in clipset:
        if c["shot_id"] in matching_ids:
            c = dict(c)
            c["constraints"] = c["constraints"] + [f"with_attribute('{attribute}'='{value}')"]
            filtered.append(c)
    return filtered


DEFAULT_MATCH_K = 50


def compile_query(expr, *, embeddings, meta, con, model, processor, device, used_shot_ids=None):
    """Walk a query expression tree (the shape plan_beats.py's LLM composes
    per beat -- nested match/with_object/with_attribute/topk dicts) and
    evaluate it by calling the matching ClipSet function at each node.
    This is the whole point of the declarative design: a query is data, so
    the repair loop can rewrite the tree and recompile instead of patching
    a result list by hand."""
    op = expr["op"]

    if op == "match":
        return match(
            expr["text"], expr.get("k", DEFAULT_MATCH_K),
            embeddings=embeddings, meta=meta, con=con,
            model=model, processor=processor, device=device,
            used_shot_ids=used_shot_ids,
        )

    if op == "with_object":
        inner = compile_query(expr["input"], embeddings=embeddings, meta=meta, con=con,
                               model=model, processor=processor, device=device,
                               used_shot_ids=used_shot_ids)
        return with_object(inner, expr["object"], expr.get("min_count", 1), con=con)

    if op == "with_attribute":
        inner = compile_query(expr["input"], embeddings=embeddings, meta=meta, con=con,
                               model=model, processor=processor, device=device,
                               used_shot_ids=used_shot_ids)
        return with_attribute(inner, expr["attribute"], expr["value"], con=con)

    if op == "topk":
        inner = compile_query(expr["input"], embeddings=embeddings, meta=meta, con=con,
                               model=model, processor=processor, device=device,
                               used_shot_ids=used_shot_ids)
        return topk(inner, expr["k"])

    raise ValueError(f"Unknown ClipSet op: {op!r}")


WEAK_SCORE_THRESHOLD = 0.20
MIN_CANDIDATES = 2
MAX_REPAIR_ATTEMPTS = 3


def check_coverage(candidates):
    """Is this compiled query's result good enough to use, or does it need
    repair? Same thresholds as the original grounding.py prototype."""
    if not candidates:
        return "empty"
    if len(candidates) < MIN_CANDIDATES:
        return "weak"
    if candidates[0]["score"] < WEAK_SCORE_THRESHOLD:
        return "weak"
    return "ok"


def concept_exists(concept, con):
    """Check whether an object concept was actually tagged on any shot in
    the index -- lets the repair loop tell 'this constraint eliminated
    everything' apart from 'this constraint was never going to match
    anything to begin with'."""
    row = con.execute("SELECT COUNT(*) FROM shot_objects WHERE object = ?", [concept]).fetchone()
    count = row[0] if row else 0
    exists = count > 0
    print(f"  concept_exists('{concept}') -> {exists} ({count} shots)")
    return exists, count


def relax_query(expr):
    """Drop the outermost with_object/with_attribute node from a query
    expression tree and return the relaxed tree -- this is the repair
    mechanism: rewrite the expression, then recompile, rather than
    patching a result list by hand. Returns None once there's nothing
    left to relax (down to a bare match, optionally wrapped in topk)."""
    op = expr["op"]

    if op in ("with_object", "with_attribute"):
        print(f"  relax: dropping {op}({expr.get('object', expr.get('attribute'))!r})")
        return expr["input"]

    if op == "topk":
        relaxed_input = relax_query(expr["input"])
        if relaxed_input is None:
            return None
        return {**expr, "input": relaxed_input}

    return None  # op == "match" -- nothing left to drop


def compile_query_with_repair(expr, *, embeddings, meta, con, model, processor, device,
                               used_shot_ids=None, max_attempts=MAX_REPAIR_ATTEMPTS):
    """compile_query(), but if the result is empty/weak, relax the query
    (drop its outermost constraint) and recompile, up to max_attempts times.
    Returns (candidates, status, final_expr, attempts) so callers can log
    what happened without re-deriving it."""
    current_expr = expr
    candidates = compile_query(current_expr, embeddings=embeddings, meta=meta, con=con,
                                model=model, processor=processor, device=device,
                                used_shot_ids=used_shot_ids)
    status = check_coverage(candidates)
    attempts = 0

    while status in ("empty", "weak") and attempts < max_attempts:
        relaxed = relax_query(current_expr)
        if relaxed is None:
            break
        attempts += 1
        current_expr = relaxed
        candidates = compile_query(current_expr, embeddings=embeddings, meta=meta, con=con,
                                    model=model, processor=processor, device=device,
                                    used_shot_ids=used_shot_ids)
        status = check_coverage(candidates)

    return candidates, status, current_expr, attempts


def main():
    """Quick sanity check: match() alone should behave like current
    retrieve_clips.py's per-beat retrieval for the same query."""
    print("Loading CLIP model...")
    model, processor, device = load_clip_model()
    print("Loading index...")
    embeddings, con, meta = load_index()

    query = "a busy city street at rush hour"
    print(f"\nquery: {query}")
    base = match(query, 50, embeddings=embeddings, meta=meta, con=con,
                  model=model, processor=processor, device=device)
    for c in topk(base, 5):
        print(f"  {c['source_file']} [{c['start_sec']}s-{c['end_sec']}s] score={c['score']}")

    print(f"\nwith_object('car', min_count=1) on the same 50 candidates:")
    filtered = topk(with_object(base, "car", 1, con=con), 5)
    if filtered:
        for c in filtered:
            print(f"  {c['source_file']} [{c['start_sec']}s-{c['end_sec']}s] score={c['score']} constraints={c['constraints']}")
    else:
        print("  (no matches)")

    print(f"\nwith_attribute('time_of_day', 'day') on the same 50 candidates:")
    filtered = topk(with_attribute(base, "time_of_day", "day", con=con), 5)
    if filtered:
        for c in filtered:
            print(f"  {c['source_file']} [{c['start_sec']}s-{c['end_sec']}s] score={c['score']} constraints={c['constraints']}")
    else:
        print("  (no matches)")

    con.close()


if __name__ == "__main__":
    main()
