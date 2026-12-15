"""Measures how visually smooth a rendered timeline's shot sequence is --
the metric used in docs/notes/coherence_rerank_ab_test.md to check whether
rerank_coherence.py's reordering actually helps.

Not a validated "good video" metric on its own -- see that doc's caveats
(the LLM is told to avoid *jarring* jumps, not minimize raw visual distance,
so those aren't necessarily the same objective). Treat this as one data
point, not ground truth.

Usage:
  python3 src/eval_beat_coherence.py data/timeline.json
      -- report one timeline's average cross-shot distance

  python3 src/eval_beat_coherence.py data/timeline_a.json data/timeline_b.json
      -- report both and the difference between them (for an A/B comparison,
      e.g. the same beats with/without rerank_coherence.py)
"""
import json
import sys
from pathlib import Path

import numpy as np

DATA_DIR = Path(__file__).parent.parent / "data"
EMBEDDINGS_NPY = DATA_DIR / "embeddings" / "embeddings.npy"
EMBEDDINGS_META = DATA_DIR / "embeddings" / "embeddings_meta.json"


def load_shot_vectors():
    embeddings = np.load(str(EMBEDDINGS_NPY))
    with open(EMBEDDINGS_META) as f:
        meta = json.load(f)
    return embeddings, {m["shot_id"]: i for i, m in enumerate(meta)}


def sequence_coherence(timeline_path, embeddings, shot_id_to_idx):
    """Average (1 - cosine similarity) between consecutive shots in a
    timeline.json -- lower means visually closer neighbors, i.e. a
    smoother-looking sequence. Returns (shot_ids, per_transition_distances,
    average) so a caller can print as much or as little detail as wanted.

    Flattens every beat's segments in playback order, not one shot per beat
    -- a beat can have more than one segment (build_timeline.py splices in a
    filler clip when nothing fits the duration alone), and that internal cut
    is a real transition this metric should see, same as a cut between two
    different beats."""
    with open(timeline_path) as f:
        shots = json.load(f)["shots"]
    shot_ids = [seg["clip"].replace(".mp4", "") for s in shots for seg in s["segments"]]

    distances = []
    for a, b in zip(shot_ids, shot_ids[1:]):
        va = embeddings[shot_id_to_idx[a]]
        vb = embeddings[shot_id_to_idx[b]]
        distances.append(round(1 - float(va @ vb), 4))

    average = round(sum(distances) / len(distances), 4) if distances else None
    return shot_ids, distances, average


def main():
    if len(sys.argv) not in (2, 3):
        print('Usage: python3 src/eval_beat_coherence.py <timeline.json> [<other_timeline.json>]')
        sys.exit(1)

    embeddings, shot_id_to_idx = load_shot_vectors()

    paths = sys.argv[1:]
    results = []
    for path in paths:
        shot_ids, distances, average = sequence_coherence(path, embeddings, shot_id_to_idx)
        results.append((path, shot_ids, distances, average))
        print(f"{path}")
        print(f"  shots: {' -> '.join(shot_ids)}")
        print(f"  per-transition distances: {distances}")
        print(f"  average: {average}")
        print()

    if len(results) == 2:
        (path_a, _, _, avg_a), (path_b, _, _, avg_b) = results
        delta = round(avg_b - avg_a, 4)
        direction = "improved" if delta < 0 else "worse" if delta > 0 else "no change"
        print(f"Comparing {path_a} -> {path_b}: delta={delta:+.4f} ({direction}, lower is smoother)")


if __name__ == "__main__":
    main()
