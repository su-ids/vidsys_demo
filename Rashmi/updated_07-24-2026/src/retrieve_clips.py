import json
import uuid
from datetime import datetime, timezone
from pathlib import Path

from clipset import compile_query_with_repair, load_clip_model, load_index

DATA_DIR = Path(__file__).parent.parent / "data"
BEATS_JSON = DATA_DIR / "beats.json"
CANDIDATES_JSON = DATA_DIR / "candidates.json"
TRAJECTORY_LOG = DATA_DIR / "trajectory.jsonl"


def log_trajectory(run_id, narrative, beat, candidates, status, final_expr, attempts):
    """Append one JSONL record per beat per run: what was asked for, what
    the compiler actually did (including any repair), and what it picked --
    a trail for debugging why a given beat ended up with the shot it did,
    without having to re-run the pipeline to find out."""
    entry = {
        "run_id": run_id,
        "timestamp": datetime.now(timezone.utc).isoformat(),
        "narrative": narrative,
        "beat_id": beat["beat_id"],
        "description": beat["description"],
        "initial_query": beat["query"],
        "final_query": final_expr,
        "repair_attempts": attempts,
        "coverage_status": status,
        "n_candidates": len(candidates),
        "top_choice": {
            "shot_id": candidates[0]["shot_id"],
            "source_file": candidates[0]["source_file"],
            "score": candidates[0]["score"],
        } if candidates else None,
    }
    with open(TRAJECTORY_LOG, "a") as f:
        f.write(json.dumps(entry) + "\n")


def retrieve_for_beat(beat, embeddings, meta, con, model, processor, device, used_shot_ids):
    """Compile and run this beat's ClipSet query expression (composed by
    plan_beats.py) against the index. Every beat is guaranteed to have a
    valid query by this point -- plan_beats.py's validate_and_repair_queries
    falls back to a plain match+topk if the LLM's query didn't parse.

    If the query's constraints (with_object/with_attribute) leave too few
    or too weak candidates, compile_query_with_repair relaxes the query --
    dropping the outermost constraint and recompiling -- rather than
    returning a thin result set."""
    candidates, status, final_expr, attempts = compile_query_with_repair(
        beat["query"],
        embeddings=embeddings, meta=meta, con=con,
        model=model, processor=processor, device=device,
        used_shot_ids=used_shot_ids,
    )
    for c in candidates:
        c["beat_id"] = beat["beat_id"]
    return candidates, status, final_expr, attempts


def main():
    print("Loading CLIP model...")
    model, processor, device = load_clip_model()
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
    run_id = str(uuid.uuid4())

    for beat in beats:
        candidates, status, final_expr, attempts = retrieve_for_beat(
            beat, embeddings, meta, con, model, processor, device, used_shot_ids
        )
        log_trajectory(run_id, narrative, beat, candidates, status, final_expr, attempts)

        print(f"Beat {beat['beat_id']}: {beat['description']}")
        print(f"  Query: {json.dumps(beat['query'])}")
        if attempts:
            print(f"  Repaired: relaxed query {attempts}x -> {json.dumps(final_expr)} (status={status})")
        if candidates:
            best = candidates[0]
            print(f"  Best match: {best['source_file']} ({best['start_sec']}s - {best['end_sec']}s) "
                  f"score={best['score']} constraints={best['constraints']}")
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
            "final_query": final_expr,
            "repair_attempts": attempts,
            "coverage_status": status,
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
