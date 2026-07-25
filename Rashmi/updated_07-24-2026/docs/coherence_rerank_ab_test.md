# Does LLM coherence reranking actually help? An A/B test


## Method

For each narrative: run `plan_beats.py` and `retrieve_clips.py` **once**, producing
one set of candidates. Copy it. Run `rerank_coherence.py` on one copy only. Run
`build_timeline.py` on both copies separately. This holds retrieval identical
between the two conditions and varies only whether coherence reranking ran —
otherwise LLM randomness in beat-splitting/retrieval would contaminate the
comparison.

**Metric**: average CLIP cosine *distance* (`1 - cosine_similarity`) between
consecutive shots in the final timeline. Lower = visually smoother sequence
(a proposed proxy for "cross-shot coherence" from earlier quality-criteria
research, not a previously-validated metric — treat accordingly).

**Also tracked**: how many of the final beats actually differ between conditions
(distinct from how many beats the LLM *said* it changed — duration-fitting in
`build_timeline.py` can override a coherence pick if it doesn't fit the timing,
so the LLM's stated choices don't always survive into the final render).

## Results

| Narrative | Beats | No rerank (avg dist) | With rerank (avg dist) | Δ (negative = improved) | Beats actually changed |
|---|---|---|---|---|---|
| Elephants (dawn savannah) | 6 | 0.2281 | 0.2209 | **-0.0071** (improved) | 1/6 |
| Brook trout | 5 | 0.2069 | 0.2196 | **+0.0127** (worse) | 1/5 |
| Swans (twilight lake) | 5 | 0.2190 | 0.2190 | 0.0000 (no change) | 0/5 |
| Great blue heron | 6 | 0.2090 | 0.2205 | **+0.0116** (worse) | 2/6 |

**3 of 4 tests: reranking either made no difference or made the sequence
measurably less smooth by this metric. Only 1 of 4 improved.**

## Per-narrative detail

### Elephants (dawn savannah)
- No rerank: `11325 → 12135 → 12921 → 17401 → 15816 → 17656`
- With rerank: `11325 → 12135 → 12921 → 4412 → 15816 → 17656`
- Only beat 4 differs: `17401` (dist 0.1745 into it) replaced by `4412` (dist 0.1136 into it) — a real, meaningful local improvement on that one transition, which is the entire source of this narrative's overall improvement.

### Brook trout
- No rerank: `11363 → 14910 → 7657 → 16913 → 13755` (distances: 0.322, 0.278, 0.137, 0.091)
- With rerank: `11363 → 14910 → 12987 → 16913 → 13755` (distances: 0.322, 0.237, 0.228, 0.091)
- Beat 3 changed (`7657` → `12987`). The transition *into* beat 3 improved slightly (0.278 → 0.237), but the transition *out* of it got worse (0.137 → 0.228) — the coherence pick improved local fit on one side while worsening it on the other, a net loss.

### Swans (twilight lake)
- Identical in both conditions — the coherence step either agreed with the raw-score ranking or its alternative choice didn't survive `build_timeline.py`'s duration fit. Zero effect either way here.

### Great blue heron
- No rerank: `266 → 7305 → 19434 → 11781 → 3012 → 17703`
- With rerank: `11325 → 7305 → 19434 → 12050 → 3012 → 17703`
- Two beats changed (beat 1: `266`→`11325`, beat 4: `11781`→`12050`). Beat 1's change made that transition marginally better (0.325 → 0.317); beat 4's change made its neighboring transitions worse on net (0.128+0.148=0.276 vs 0.179+0.162=0.341).

## Honest takeaways

- **Coherence reranking's actual effect on the final video is smaller and less reliable than watching its terminal output suggests.** It reports changing 3-6 of the picks it reasons about per narrative, but `build_timeline.py`'s duration-fitting frequently overrides those choices afterward — actual final-video changes ranged from 0/5 to 2/6 beats across these four tests, not the 3+ beats it verbally committed to each time.
- **When it does change something, the effect on this metric is inconsistent** — sometimes better (elephants), sometimes worse (trout, heron), sometimes nothing (swans). This is a small sample (4 narratives) — not enough to call this metric's verdict conclusive in either direction, but enough to say **"coherence reranking clearly helps" is not currently a supportable claim**.
- **A real, unresolved question this raises**: is the embedding-distance metric itself even measuring what the LLM is optimizing for? The LLM is explicitly told to consider narrative flow and avoid *jarring* jumps, not to minimize raw embedding distance between consecutive shots — those aren't necessarily the same objective. A transition could be semantically/narratively coherent while still being visually distant in embedding space (e.g. a deliberate wide-shot-to-close-up cut), which this metric would penalize as "worse" even if it's a good edit. Worth treating this metric as one data point, not a ground truth.

## Caveats

- Small sample: 4 narratives, single run each (no repeated trials to check run-to-run variance from `plan_beats.py`'s own LLM randomness feeding into retrieval).
- The coherence-distance metric is a proposed proxy from earlier research notes (`docs/what_makes_a_good_video.md`), not a previously validated measure of "good video."
- `rerank_coherence.py`'s own tagging (used inside its prompt) is separate, freshly-computed per run — not the same tags this metric uses (raw CLIP embeddings) — so the LLM and this evaluation aren't strictly looking at "the same information" either.
