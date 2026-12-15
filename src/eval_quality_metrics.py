"""Personal exploration of local (per-beat) and global (whole-video) quality
metrics, extending rubric items 1-5 from docs/notes/what_makes_a_good_video.md
with one new local metric (subject verification via OWLv2) that came out of
investigating a real mismatch: a beat asking for "a lioness chasing an
antelope" retrieved a cheetah instead, because with_object('animal') can't
distinguish species and CLIP's semantic match favored the shot whose
action/composition fit best, regardless of which predator it actually was.

This is NOT the official quality-metrics deliverable (that's a teammate's,
per the 2026-07-31 meeting) -- just a way to see these numbers on real
output, and to check whether OWLv2-based subject verification actually
catches the kind of mismatch that a broad-category with_object() filter
structurally cannot.

Deliberately prints a per-dimension breakdown, not one composite score --
docs/notes/what_makes_a_good_video.md leaves weighting as an open question, and
picking weights myself would just be a guess dressed up as a number.

Usage:
  python3 src/eval_quality_metrics.py data/timeline.json data/candidates.json
"""
import json
import re
import sys
from pathlib import Path

import numpy as np

from clipset import load_clip_model, embed_text as clip_embed_text
from eval_beat_coherence import load_shot_vectors, sequence_coherence
from eval_vspd_smoketest import extract_middle_frame, SHOTS_DIR as VSPD_SHOTS_DIR, STOPWORDS

DATA_DIR = Path(__file__).parent.parent / "data"
CLIPS_DIR = DATA_DIR / "clips_raw"

SUBJECT_WORDS_PER_BEAT = 4
SUBJECT_SCORE_THRESHOLD = 0.1  # same threshold verify_objects_owlv2.py uses


def resolve_shot_path(clip_filename):
    local = CLIPS_DIR / clip_filename
    if local.exists():
        return local
    return VSPD_SHOTS_DIR / clip_filename


# ---------------------------------------------------------------------------
# LOCAL (per-beat) metrics
# ---------------------------------------------------------------------------

def relevance_scores(timeline):
    """Local item 1: per-shot relevance, straight from the retrieval/rerank
    score already stored on each chosen shot. A beat with more than one
    segment (build_timeline.py spliced in a filler clip) is scored by its
    primary segment -- the one actually selected for matching the beat's
    content, not the filler chosen only to cover leftover duration."""
    return [(s["beat_id"], s["segments"][0]["score"]) for s in timeline["shots"]]


def timing_fit_scores(timeline):
    """Local item 4: how closely each shot's duration matches its beat's
    natural narration length. 1.0 = exact fit, lower = more freeze-extend/
    trim was needed to make it work."""
    fits = []
    for s in timeline["shots"]:
        target = s["target_duration"]
        actual = s["duration"]
        error = abs(actual - target) / target if target else 0.0
        fits.append((s["beat_id"], round(max(0.0, 1.0 - error), 4)))
    return fits


def extract_subject_words(description, max_words=SUBJECT_WORDS_PER_BEAT):
    """Content words from a beat's OWN description -- not a vocabulary
    shared across all beats (verify_objects_owlv2.py's approach, built for
    a different purpose: a general QA pass). Each beat is checked only
    against its own stated subject, in order of appearance, so the first
    word is usually the beat's actual subject (e.g. "lioness" in "The
    lioness chases the antelope...")."""
    words = [w for w in re.findall(r"[a-z]+", description.lower())
             if w not in STOPWORDS and len(w) > 2]
    seen, unique = set(), []
    for w in words:
        if w not in seen:
            seen.add(w)
            unique.append(w)
    return unique[:max_words]


def subject_confidence_scores(timeline, detector):
    """Local item 1b (new): does OWLv2 -- open-vocabulary, not limited to
    vocab.py's broad categories -- actually detect this beat's own specific
    subject word in its chosen shot? Catches what with_object() structurally
    cannot: a cheetah satisfies with_object('animal') exactly as well as a
    lioness does, but OWLv2 asked specifically for "lioness" does not
    confuse the two. Reports every extracted word's confidence, not just a
    pass/fail, since which word scored low is the actually useful signal
    (e.g. beat 6 of the lioness narrative: antelope=0.82, lioness=0.03 --
    the shot has the right prey, wrong predator)."""
    results = []
    for shot in timeline["shots"]:
        words = extract_subject_words(shot["description"])
        if not words:
            results.append((shot["beat_id"], None, []))
            continue

        primary_clip = shot["segments"][0]["clip"]
        frame = extract_middle_frame(resolve_shot_path(primary_clip))
        if frame is None:
            results.append((shot["beat_id"], None, []))
            continue

        preds = detector(frame, candidate_labels=words)
        scores_by_label = {p["label"]: round(p["score"], 3) for p in preds}
        ordered = [(w, scores_by_label.get(w, 0.0)) for w in words]
        primary_word, primary_score = ordered[0]
        verified = primary_score >= SUBJECT_SCORE_THRESHOLD
        results.append((shot["beat_id"], (primary_word, primary_score, verified), ordered))
    return results


# ---------------------------------------------------------------------------
# GLOBAL (whole-video) metrics
# ---------------------------------------------------------------------------

def sequence_alignment(timeline):
    """Global item 3: shots appear in narrative order by construction
    (beats come from a top-to-bottom narrative split) -- always true here,
    unlike general video-editing tasks. Stated explicitly rather than
    assumed. Not a real check (can't fail) -- see
    narrative_visual_alignment() below for one that can."""
    beat_ids = [s["beat_id"] for s in timeline["shots"]]
    return beat_ids == sorted(beat_ids)


def narrative_visual_alignment(timeline, embeddings, shot_id_to_idx, model, processor, device):
    """Global item 3b (the real check): does the video's visual pacing
    actually track the narrative's own textual pacing? Two independent
    transition sequences for the same narrative -- how much each beat's
    DESCRIPTION shifts from the next (text), and how much each beat's
    chosen SHOT shifts from the next (visual, primary segment only, one
    point per beat so it lines up 1:1 with the text transitions).
    Correlating them checks something cross-shot coherence alone can't:
    coherence only looks at the shots and has no idea what the text is
    doing, so a video can be perfectly smooth while completely ignoring
    where the story actually shifts scenes. This is the closest
    reference-free analogue to what RATV's SMS checks with a real
    ground-truth sequence -- here there's no ground truth, so alignment is
    checked against the narrative's own shape instead of an external one."""
    shots = timeline["shots"]
    if len(shots) < 3:
        return None, None, None  # need at least 2 transitions to correlate meaningfully

    text_vecs = [clip_embed_text(s["description"], model, processor, device)[0] for s in shots]
    text_dists = [
        round(1 - float(text_vecs[i] @ text_vecs[i + 1]), 4)
        for i in range(len(text_vecs) - 1)
    ]

    shot_ids = [s["segments"][0]["clip"].replace(".mp4", "") for s in shots]
    visual_dists = [
        round(1 - float(embeddings[shot_id_to_idx[shot_ids[i]]] @ embeddings[shot_id_to_idx[shot_ids[i + 1]]]), 4)
        for i in range(len(shot_ids) - 1)
    ]

    if np.std(text_dists) == 0 or np.std(visual_dists) == 0:
        return None, text_dists, visual_dists  # correlation undefined -- one side never varies

    correlation = round(float(np.corrcoef(text_dists, visual_dists)[0, 1]), 4)
    return correlation, text_dists, visual_dists


def narrative_coverage(candidates, timeline):
    """Global item 5: fraction of planned beats that made it into the final
    video, plus which beats needed the repair loop to relax their query
    (weaker match, even if a shot was ultimately found)."""
    planned_ids = {b["beat_id"] for b in candidates["beats"]}
    final_ids = {s["beat_id"] for s in timeline["shots"]}
    dropped = sorted(planned_ids - final_ids)
    relaxed = [
        b["beat_id"] for b in candidates["beats"]
        if b.get("coverage_status") != "ok" or b.get("repair_attempts", 0) > 0
    ]
    coverage = round(len(final_ids) / len(planned_ids), 4) if planned_ids else None
    return coverage, dropped, relaxed


def main():
    if len(sys.argv) != 3:
        print("Usage: python3 src/eval_quality_metrics.py <timeline.json> <candidates.json>")
        sys.exit(1)

    timeline_path, candidates_path = sys.argv[1], sys.argv[2]
    with open(timeline_path) as f:
        timeline = json.load(f)
    with open(candidates_path) as f:
        candidates = json.load(f)

    print(f"Narrative: {timeline['narrative'][:80]}...")
    print(f"Shots: {timeline['shot_count']}, total duration: {timeline['total_duration']}s\n")

    print("=" * 60)
    print("LOCAL (per-beat) metrics")
    print("=" * 60)

    print("\n-- 1. Per-shot relevance (CLIP score) --")
    rel = relevance_scores(timeline)
    for beat_id, score in rel:
        print(f"  beat {beat_id}: {score}")
    avg_rel = round(sum(s for _, s in rel) / len(rel), 4)
    print(f"  average: {avg_rel}")

    print("\n-- 2. Timing fit (narration vs. shot duration) --")
    fits = timing_fit_scores(timeline)
    for beat_id, fit in fits:
        print(f"  beat {beat_id}: {fit}")
    avg_fit = round(sum(f for _, f in fits) / len(fits), 4)
    print(f"  average: {avg_fit}")

    print("\n-- 3. Subject verification (OWLv2, open-vocabulary) --")
    print("  Loading OWLv2 (slower than the metrics above)...")
    from transformers import pipeline
    detector = pipeline(model="google/owlv2-base-patch16-ensemble",
                         task="zero-shot-object-detection", device=-1)
    subj = subject_confidence_scores(timeline, detector)
    verified_count = 0
    checked_count = 0
    for beat_id, primary, ordered in subj:
        if primary is None:
            print(f"  beat {beat_id}: no subject words extracted, skipped")
            continue
        word, score, verified = primary
        checked_count += 1
        verified_count += int(verified)
        flag = "OK" if verified else "LOW CONFIDENCE"
        detail = ", ".join(f"{w}={s}" for w, s in ordered)
        print(f"  beat {beat_id}: primary subject '{word}'={score} [{flag}]  (all words: {detail})")

    print("\n" + "=" * 60)
    print("GLOBAL (whole-video) metrics")
    print("=" * 60)

    print("\n-- 4. Cross-shot coherence --")
    embeddings, shot_id_to_idx = load_shot_vectors()
    shot_ids, distances, avg_dist = sequence_coherence(timeline_path, embeddings, shot_id_to_idx)
    print(f"  shots: {' -> '.join(shot_ids)}")
    print(f"  per-transition distances: {distances}")
    print(f"  average distance (lower = smoother): {avg_dist}")

    print("\n-- 5. Sequence alignment --")
    print(f"  in narrative order: {sequence_alignment(timeline)} (trivially true by construction)")
    print("  Real check: does visual pacing track the narrative's own pacing?")
    clip_model, clip_processor, clip_device = load_clip_model()
    correlation, text_dists, visual_dists = narrative_visual_alignment(
        timeline, embeddings, shot_id_to_idx, clip_model, clip_processor, clip_device
    )
    if correlation is None:
        print(f"  not enough beats to correlate (need >= 3), or one sequence never varies "
              f"(text transitions: {text_dists}, visual transitions: {visual_dists})")
    else:
        print(f"  text-transition distances:   {text_dists}")
        print(f"  visual-transition distances: {visual_dists}")
        direction = "tracks" if correlation > 0.3 else "does not clearly track" if correlation > -0.3 else "inversely tracks"
        print(f"  correlation: {correlation} -- the video's pacing {direction} the narrative's pacing")

    print("\n-- 6. Narrative coverage --")
    coverage, dropped, relaxed = narrative_coverage(candidates, timeline)
    print(f"  coverage: {coverage} ({len(timeline['shots'])}/{len(candidates['beats'])} beats)")
    print(f"  dropped beats: {dropped or 'none'}")
    print(f"  beats that needed query repair (weaker match): {relaxed or 'none'}")

    print("\n-- 7. Subject fidelity rate (aggregated from local item 3) --")
    if checked_count:
        rate = round(verified_count / checked_count, 4)
        print(f"  {verified_count}/{checked_count} beats had their stated subject "
              f"confidently detected in the chosen shot ({rate})")
    else:
        print("  no beats had extractable subject words")

    print("\nNo single composite score -- weighting across dimensions is an")
    print("open question (see docs/notes/what_makes_a_good_video.md), not something")
    print("to guess at here.")


if __name__ == "__main__":
    main()
