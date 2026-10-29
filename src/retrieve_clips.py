import json
import uuid
from datetime import datetime, timezone
from pathlib import Path

from clipset import DATA_DIR, compile_query_with_repair, load_clip_model, load_index

BEATS_JSON = DATA_DIR / "beats.json"
CANDIDATES_JSON = DATA_DIR / "candidates.json"
TRAJECTORY_LOG = DATA_DIR / "trajectory.jsonl"

DEFAULT_TOPK = 8  # matches plan_beats.py's DEFAULT_TOPK; used if a beat's
                  # query is missing its own outer topk k for some reason


def log_trajectory(run_id, narrative, beat, candidates, status, per_corpus_results):
    """Append one JSONL record per beat per run: what was asked for, what
    each corpus's compiler actually did (including any repair), and what
    got picked overall -- a trail for debugging why a given beat ended up
    with the shot it did, without having to re-run the pipeline to find out.

    Also surfaces the winning candidate's own corpus's final_query/
    repair_attempts at the top level of the entry (not just nested in
    per_corpus) -- eval_quality_metrics.py's narrative_coverage() reads
    candidates.json's beat-level repair_attempts to flag which beats needed
    relaxation, same field whether retrieval ran against one corpus or
    several. Returns that pair so main() can also stamp it onto the beat's
    candidates.json entry."""
    winner_corpus = candidates[0]["corpus"] if candidates else None
    winner = next((r for r in per_corpus_results if r["corpus"] == winner_corpus), None)
    final_query = winner["final_query"] if winner else None
    repair_attempts = winner["repair_attempts"] if winner else 0

    entry = {
        "run_id": run_id,
        "timestamp": datetime.now(timezone.utc).isoformat(),
        "narrative": narrative,
        "beat_id": beat["beat_id"],
        "description": beat["description"],
        "initial_query": beat["query"],
        "final_query": final_query,
        "repair_attempts": repair_attempts,
        "coverage_status": status,
        "per_corpus": per_corpus_results,
        "n_candidates": len(candidates),
        "top_choice": {
            "shot_id": candidates[0]["shot_id"],
            "source_file": candidates[0]["source_file"],
            "score": candidates[0]["score"],
            "corpus": candidates[0]["corpus"],
        } if candidates else None,
    }
    with open(TRAJECTORY_LOG, "a") as f:
        f.write(json.dumps(entry) + "\n")
    return final_query, repair_attempts


def retrieve_for_beat(beat, corpora, model, processor, device, used_shot_ids):
    """Run this beat's ClipSet query expression (composed by plan_beats.py)
    independently against each corpus -- the repair loop is inherently
    per-connection, so each corpus gets its own compile-and-repair pass --
    then pool every corpus's candidates together and keep the best k by
    score. This is the same "merge across corpora by score" approach used
    before clipset.py existed, now wrapping the richer query engine instead
    of a flat text search: a nature-themed beat naturally ends up all-VSPD,
    a human/urban beat naturally ends up all-Pexels, automatically, because
    both corpora are embedded with the same CLIP model and are therefore
    directly comparable on score."""
    pooled = []
    per_corpus_results = []

    for corpus_name, embeddings, con, meta in corpora:
        candidates, status, final_expr, attempts = compile_query_with_repair(
            beat["query"],
            embeddings=embeddings, meta=meta, con=con,
            model=model, processor=processor, device=device,
            used_shot_ids=used_shot_ids,
        )
        for c in candidates:
            c["beat_id"] = beat["beat_id"]
            c["corpus"] = corpus_name
        pooled.extend(candidates)
        per_corpus_results.append({
            "corpus": corpus_name,
            "status": status,
            "final_query": final_expr,
            "repair_attempts": attempts,
        })

    k = beat["query"].get("k", DEFAULT_TOPK) if isinstance(beat.get("query"), dict) else DEFAULT_TOPK
    pooled.sort(key=lambda c: c["score"], reverse=True)
    merged = pooled[:k]

    if any(r["status"] == "ok" for r in per_corpus_results):
        overall_status = "ok"
    elif any(r["status"] == "weak" for r in per_corpus_results):
        overall_status = "weak"
    else:
        overall_status = "empty"

    return merged, overall_status, per_corpus_results


def main():
    print("Loading CLIP model...")
    model, processor, device = load_clip_model()
    print(f"Model loaded on {device}")

    print("Loading index...")
    corpora = [("vspd", *load_index())]
    if (DATA_DIR / "pexels" / "index" / "shots.db").exists():
        corpora.append(("pexels", *load_index("pexels")))
    print(f"Corpora: {', '.join(name for name, *_ in corpora)}")

    with open(BEATS_JSON) as f:
        data = json.load(f)

    narrative = data["narrative"]
    beats = data["beats"]

    print(f"\nNarrative: {narrative}")
    print(f"Retrieving clips for {len(beats)} beats...\n")

    all_candidates = []
    used_shot_ids = set()
    run_id = str(uuid.uuid4())

    for beat in beats:
        candidates, status, per_corpus_results = retrieve_for_beat(
            beat, corpora, model, processor, device, used_shot_ids
        )
        final_query, repair_attempts = log_trajectory(
            run_id, narrative, beat, candidates, status, per_corpus_results
        )

        print(f"Beat {beat['beat_id']}: {beat['description']}")
        print(f"  Query: {json.dumps(beat['query'])}")
        for r in per_corpus_results:
            if r["repair_attempts"]:
                print(f"  [{r['corpus']}] Repaired: relaxed query {r['repair_attempts']}x "
                      f"-> {json.dumps(r['final_query'])} (status={r['status']})")
        if candidates:
            best = candidates[0]
            print(f"  Best match: {best['source_file']} ({best['start_sec']}s - {best['end_sec']}s) "
                  f"score={best['score']} corpus={best['corpus']} constraints={best['constraints']}")
            used_shot_ids.add(best["shot_id"])
        else:
            print(f"  No match found (status={status})")
        print()

        all_candidates.append({
            "beat_id": beat["beat_id"],
            "description": beat["description"],
            "narrative_excerpt": beat.get("narrative_excerpt", beat["description"]),
            "mood": beat.get("mood", ""),
            "query": beat["query"],
            "final_query": final_query,
            "repair_attempts": repair_attempts,
            "coverage_status": status,
            "candidates": candidates
        })

    for _, _, con, _ in corpora:
        con.close()

    with open(CANDIDATES_JSON, "w") as f:
        json.dump({
            "narrative": narrative,
            "beats": all_candidates
        }, f, indent=2)

    print(f"Saved candidates to {CANDIDATES_JSON}")


if __name__ == "__main__":
    main()
