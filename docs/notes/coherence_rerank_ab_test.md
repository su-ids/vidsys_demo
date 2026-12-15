# Does LLM coherence reranking actually help? An A/B test

**Update**: extended from 4 to 10 narratives (asked for directly at the
2026-07-31 meeting, after the original 4-narrative result was presented).
The larger sample doesn't change the conclusion — see the updated results
table and takeaways below.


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
| Clownfish (Great Barrier Reef) | 4 | 0.1809 | 0.1809 | 0.0000 (no change) | 0/4 |
| Ducks (dawn pond) | 5 | 0.3202 | 0.3096 | **-0.0106** (improved) | 2/5 |
| Reef fish (coral reef) | 4 | 0.2326 | 0.2547 | **+0.0221** (worse) | 1/4 |
| Bush baby (night) | 5 | 0.1703 | 0.1522 | **-0.0181** (improved) | 2/5 |
| Red fox (riverbank) | 5 | 0.2703 | 0.2770 | **+0.0067** (worse) | 1/5 |
| Frogs (twilight wetland) | 5 | 0.2615 | 0.2615 | 0.0000 (no change) | 0/5 |

**Across all 10 narratives: 3 improved, 4 got worse, 3 had no change at all.**
Roughly as likely to hurt as help, and nearly a third of the time it changes
nothing whatsoever. Only 10 of 50 total beats (20%) actually ended up with a
different clip once reranking ran — most of the video is identical either
way, regardless of what the reasoning behind each pick claims to be doing.

## Per-narrative detail

Full shot-by-shot walkthroughs below cover the original 4 narratives. The 6
added for the 10-narrative expansion aren't broken out shot-by-shot here —
their aggregate numbers (delta, beats changed) are in the results table
above — since the retrieval log for that run only preserved each beat's
top-ranked candidate before `build_timeline.py`'s duration-fit logic, not the
final post-timeline sequence each condition actually rendered, and writing
a shot-by-shot narrative from an incomplete source isn't worth the risk of
getting a specific ID wrong.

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

- **Coherence reranking rarely changes much of the final video.** Only 10 of 50 total beats (20%) across all 10 narratives ended up with a different clip than plain retrieval alone would have picked — `build_timeline.py`'s duration-fitting frequently overrides its choices before they ever reach the render.
- **When it does change something, the effect is inconsistent, not just occasionally negative.** Across 10 narratives: 3 improved, 4 got worse, 3 had zero effect. That's close to an even split between helping and hurting, with "no effect at all" being nearly as common as either. **At 10 narratives, this is no longer a small-sample fluke — "coherence reranking clearly helps" is not a supportable claim**, and there's now a real, data-backed case for making it optional or off by default to save the ~20 seconds/narrative it costs (see the 2026-07-31 meeting notes on speed).
- **A real, still-unresolved question**: is the embedding-distance metric itself even measuring what the LLM is optimizing for? The LLM is explicitly told to consider narrative flow and avoid *jarring* jumps, not to minimize raw embedding distance between consecutive shots — those aren't necessarily the same objective. A transition could be semantically/narratively coherent while still being visually distant in embedding space (e.g. a deliberate wide-shot-to-close-up cut), which this metric would penalize as "worse" even if it's a good edit. Worth treating this metric as one data point, not a ground truth — this caveat doesn't go away just because the sample got bigger.

## Caveats

- Sample size: 10 narratives now (up from 4), single run each — still no repeated trials to check run-to-run variance from `plan_beats.py`'s own LLM randomness feeding into retrieval. A genuinely rigorous test would rerun each narrative multiple times.
- The coherence-distance metric is a proposed proxy from earlier research notes (`docs/notes/what_makes_a_good_video.md`), not a previously validated measure of "good video."
- `rerank_coherence.py`'s own tagging (used inside its prompt) is separate, freshly-computed per run — not the same tags this metric uses (raw CLIP embeddings) — so the LLM and this evaluation aren't strictly looking at "the same information" either.
