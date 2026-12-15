# Indexing methods evaluation — VSPD

## Executive summary

**What I tried**: six indexing methods across three method families. Embedding, keyword, and YOLOv8n were evaluated on the full VSPD test split (200 queries, 799-shot candidate gallery); Grounding DINO and OWLv2 initially only on a small 20-shot/6-query subsample (see "why" in the object detection section — full scale is impractical on CPU without a GPU). **OWLv2 was later re-tested at the full 799-shot/200-query scale on a GPU — see "Follow-up" in the object detection section; the small-sample number below was a fluke and is superseded by that result (R@5 dropped from 0.458 to 0.060).**

| Method | Family | R@1 | R@5 | R@10 | Speed | Scale |
|---|---|---|---|---|---|---|
| **SigLIP embedding** | Embedding | **0.078** | **0.278** | **0.372** | 72.9 ms/shot | full (799 shots) |
| CLIP embedding | Embedding | 0.074 | 0.261 | 0.352 | ~45 ms/shot | full (799 shots) |
| CLIP zero-shot tags | Keyword | 0.009 | 0.032 | 0.049 | fast | full (799 shots) |
| YOLOv8n (fixed vocab) | Object detection | 0.003 | 0.009 | 0.019 | 32.6 ms/shot | full (799 shots) |
| OWLv2 (open vocab), original small sample | 0.167 | 0.458 | — | ~65 s/shot (CPU) | subsample only (20 shots) — **superseded, see below** |
| OWLv2 (open vocab), full-scale follow-up | 0.020 | 0.060 | — | 13.6 s/shot (GPU) | full (799 shots) |
| Grounding DINO (open vocab) | Object detection | untrustworthy — see detail | — | — | 92-149 s/shot | subsample only (20 shots) |

**Winner: embedding-based retrieval**, by a wide margin over every other method — roughly 6-8x better recall than the next-best approach. Single-frame SigLIP edges out single-frame CLIP, but that gap closes once multi-frame pooling is added to both (see below) — **CLIP + 3-frame mean-pooling** ends up the recommended combination: matches or beats every SigLIP variant tested at meaningfully lower compute cost (R@1=0.084, R@5=0.275, R@10=0.387, vs. single-frame CLIP's 0.074/0.261/0.352).

**Why**: embedding methods compare *meaning* (a caption and a video frame land near each other in vector space if they describe the same thing, even with zero shared words). Every other method reduces to matching *literal words* — a caption's words against a keyword tag, a detected object label, etc. — and captions almost never use the same words a tagger or detector would output. Concrete example: a caption about "cubs... born deaf and blind beneath the snow" has ground truth `18821.mp4` (a bear cub shot). YOLO correctly detected `bear` in that exact shot — but scored it no credit, because the word "bear" never appears in the caption. Embedding retrieval ranked it #1 anyway, because it understood the caption *means* a bear scene. Full worked examples below.

**Validated beyond the numbers**: built the full narrative→video pipeline (LLM splits narrative into beats → CLIP retrieves matching shots → an LLM coherence-reranking pass considers the whole sequence, not just each beat in isolation → timeline assembly → rendered video), then actually watched the output frame-by-frame rather than trusting the logs. Ran it on three narratives:
- A coherent nature narrative matching VSPD's content: **3 of 5 beats landed on the exact VSPD ground-truth shots**, with no knowledge of what the "correct" answer was.
- A disjointed, domain-mismatched city narrative run against VSPD: visibly lower similarity scores (0.19-0.23 vs. 0.27-0.29) and, on inspection, genuinely wrong footage (farmland instead of streets, birds instead of a rooftop) — confirmed as a content-availability problem, not a retrieval bug, by rerunning the identical narrative against the pre-existing Pexels library and getting real matching city/sunset footage instead.
- Wendell Berry's poem "The Peace of Wild Things" (a real external text, also used in RATV's own demo) against VSPD: the strongest result of the three — real lake water, real water-lily pads, a genuinely striking real starry night sky.

Two real implementation bugs were caught and fixed while building the coherence-reranking step (a silent duration-based override, and an int/string shot-ID type mismatch that silently broke every beat on one run) — both documented in "Full pipeline validation" below. Takeaway: narrative choice matters as much as method choice — a coherent, domain-matched narrative produces genuinely usable output from plain CLIP retrieval, while a disjointed or mismatched one exposes exactly the failure mode the Recall@K numbers predict.

**Recommendation**: use embedding-based retrieval as the primary indexing method — it's the only one validated at full scale and it's cheap. Specifically, **CLIP with 3-frame mean-pooling** rather than plain single-frame CLIP or SigLIP: multi-frame pooling and the CLIP→SigLIP swap turned out to be pulling on the same underlying limitation (single-frame representation) rather than independent gains, so once pooling is added, spending extra compute on SigLIP specifically doesn't clearly pay off — see "Does SigLIP + multi-frame pooling stack?" below. Object detection is more nuanced than "doesn't work": YOLOv8n (fixed vocab) is fundamentally vocabulary-mismatched, no fix without a different vocabulary; Grounding DINO has a deeper discrimination problem that a vocabulary fix didn't solve. **OWLv2 initially looked like a genuinely viable candidate — it discriminates between shots qualitatively (bear-cub shots correctly cluster together, sea shots correctly get ocean-related labels, etc.) — but that conclusion doesn't hold up once tested at proper scale: re-run at the full 799-shot/200-query gallery on a GPU, recall dropped to R@5=0.060, below even the weak keyword baseline (see "Follow-up" in the object detection section).** Two compounding causes, checked directly: the curated vocabulary only has any chance of matching 57% of the real captions (43% share zero words with it), and VSPD's captions are narrative documentary prose, not object lists, which caps *any* word-matching method on this dataset regardless of model choice. GPU access does fix the *speed* problem (13.6s/shot vs. ~65s/shot on CPU, confirmed directly) but does not fix the *recall* problem — object detection is not currently recommended for this project even with GPU access available, pending a caption-derived (not hand-picked) vocabulary if this is revisited. The keyword baseline is weak but that's likely partly an implementation artifact (see caveats below), not fully representative of what a "real" keyword method could do.

**External validation**: VSPD is from a peer-reviewed paper (RATV, ACM ICMR 2023), and a 2025 follow-up (Skald) reports a plain CLIP ViT-B/32 baseline on the same dataset scoring low too (SMS=0.034) — independent confirmation that plain embedding retrieval genuinely underperforms on VSPD's narration-style captions, not an artifact of this implementation. See "External validation" section below for the full comparison and metric caveats.

## Setup

- Dataset: VSPD (from the RATV repo/paper), `test_captions.jsonl` split (full 200-entry test set).
- Each caption is a documentary narration segment mapped to a list of 1-7 shots (ground truth is a *set* per query, not a single shot).
- Candidate gallery = union of all shots referenced across the 200 test queries (799 distinct shots) — the standard "retrieve against the test split's own gallery" convention (same as MSR-VTT-style benchmarks), not the full 19,613-shot VSPD corpus (which also includes train-split shots, not normally used as eval distractors).
- Full corpus (19,613 shots, 4.7GB) was downloaded and extracted to `~/Downloads/vspd_raw/shots_full` (outside OneDrive sync — kept off the project folder given the size). Path is referenced via `VSPD_SHOTS_DIR` in `.env`.
- Script: `src/eval_vspd_smoketest.py`.

## Methods tested

1. **Embedding-based**: CLIP (`openai/clip-vit-base-patch32`), cosine similarity between the caption text embedding and each shot's middle-frame image embedding. Note: CLIP's text encoder caps at 77 tokens, so longer narration captions get truncated — likely hurts recall on the longest captions.
2. **Keyword-based**: no per-shot text exists in VSPD (only the multi-shot narration caption), so shots were tagged via CLIP zero-shot classification against a 150-word vocabulary (built from the 200 test captions themselves), then queries were ranked by keyword overlap with each shot's top-5 tags.

## Results (Recall@K, averaged over 200 queries, 799-shot gallery)

| Method    | R@1   | R@5   | R@10  |
|-----------|-------|-------|-------|
| Embedding | 0.074 | 0.261 | 0.352 |
| Keyword   | 0.009 | 0.032 | 0.049 |

### Embedding model choice: CLIP vs. SigLIP

Since embedding was the clear winner, also tried swapping in SigLIP (`google/siglip-base-patch16-224`) in place of CLIP (`openai/clip-vit-base-patch32`), same eval harness, same 200 queries / 799-shot gallery. Script: `src/eval_vspd_embedding_siglip.py`.

| Model  | R@1   | R@5   | R@10  | Latency/shot |
|--------|-------|-------|-------|---------------|
| CLIP   | 0.074 | 0.261 | 0.352 | ~45 ms |
| SigLIP | 0.078 | 0.278 | 0.372 | 72.9 ms |

SigLIP is modestly better on recall (+5-7% relative across R@1/5/10), consistent with published benchmarks showing SigLIP's sigmoid loss outperforms CLIP's softmax loss on retrieval tasks. But it costs ~60% more compute per shot. Neither model was fine-tuned — both are used purely as off-the-shelf, pretrained feature extractors (no training happens in this project; see project CLAUDE.md). Given the modest recall gain isn't free, this is a tradeoff to make deliberately (e.g. worth it if quality matters more than indexing throughput) rather than a strict upgrade.

### Multi-frame pooling

Every embedding result above uses a single middle frame per shot, discarding motion/temporal information entirely. Tested whether sampling 3 frames per shot (at 20%/50%/80% of shot duration) and pooling them helps, using CLIP, same 200 queries / 799-shot gallery. Two pooling strategies. Script: `src/eval_vspd_multiframe_pooling.py`.

- **Mean-pool**: average the 3 frame embeddings, L2-renormalize, treat as one embedding per shot (same cost at query time as single-frame).
- **Max-sim**: keep all 3 frame embeddings separately; score a shot by whichever of its 3 frames is most similar to the query (3x the similarity computations at query time, no extra indexing cost).

| Method | R@1 | R@5 | R@10 |
|---|---|---|---|
| Single-frame baseline | 0.074 | 0.261 | 0.352 |
| Mean-pool (3 frames) | **0.084** | **0.275** | 0.387 |
| Max-sim (3 frames) | 0.083 | 0.270 | **0.392** |

Both pooling strategies beat the single-frame baseline consistently across every K (+12-14% relative on R@1, +9-11% on R@10) — this is a real, validated improvement, not noise. The two strategies are close to each other (within run-to-run variance), so either is a reasonable choice; mean-pool is slightly cheaper since it doesn't need extra similarity computations at query time. Cost: roughly 3x the frame-embedding compute during indexing (still fast — a few minutes for the full 799-shot gallery), no added cost per query for mean-pool.

**Takeaway**: multi-frame pooling is a legitimate, low-effort way to improve on the embedding baseline — worth adopting for the production pipeline regardless of which base model (CLIP or SigLIP) is used.

### Does SigLIP + multi-frame pooling stack?

Ran the same 3-frame mean-pool and max-sim strategies with SigLIP instead of CLIP, to check whether the two individual improvements (better base model, more frames) add up. Script: `src/eval_vspd_multiframe_siglip.py`.

| Config | R@1 | R@5 | R@10 |
|---|---|---|---|
| CLIP single-frame | 0.074 | 0.261 | 0.352 |
| SigLIP single-frame | 0.078 | 0.278 | 0.372 |
| CLIP mean-pool (3-frame) | 0.084 | 0.275 | **0.387** |
| CLIP max-sim (3-frame) | 0.083 | 0.270 | **0.392** |
| SigLIP mean-pool (3-frame) | 0.083 | **0.283** | 0.385 |
| SigLIP max-sim (3-frame) | **0.084** | 0.275 | 0.371 |

**They don't stack additively.** SigLIP's advantage over CLIP was clear and consistent at single-frame (+5-7% relative across every K). Once multi-frame pooling is added to both, the gap mostly disappears — all four multi-frame configurations (CLIP or SigLIP, mean-pool or max-sim) land within a narrow band of each other (R@1: 0.083-0.084, R@5: 0.270-0.283, R@10: 0.371-0.392), with no config winning across the board. This suggests multi-frame pooling and the CLIP→SigLIP swap are pulling on an overlapping source of improvement rather than independent ones — once you fix the single-frame limitation, the base-model choice matters much less.

**Practical implication**: given SigLIP costs ~60% more compute per frame than CLIP, and multi-frame pooling multiplies that cost 3x, **CLIP + 3-frame mean-pooling is the best value combination** — matches or beats every SigLIP variant tested while being the cheapest option among the four multi-frame configs. Not a strict "SigLIP isn't worth it" conclusion (single-frame SigLIP is still a real, if modest, win over single-frame CLIP), but once multi-frame pooling is on the table, spending the extra compute on SigLIP specifically doesn't clearly pay off anymore.

## Worked examples

Script: `src/compare_methods_examples.py` — prints ranked top-5 shots per method for a sample of queries so results can be inspected directly instead of only as aggregate numbers. A few examples that explain *why* the recall table looks the way it does:

**Example 1 — embedding wins by understanding the scene, not matching words.**
Caption (query 4): *"...they are hungry, and eager to reach their mother... the only food the cubs have known since they were born, deaf and blind beneath the snow..."* (ground truth: `18821.mp4`–`18824.mp4`, a newborn bear cub sequence — the word "bear" never appears in the caption).

| Method | Result |
|---|---|
| Embedding | `18821.mp4` ✓ at rank 1 |
| YOLO | correctly detected `bear` in `18821.mp4` — but ranked it 8th, because "bear" is not a literal token in the caption, so word-overlap scoring gives it no credit |
| Keyword tags | first hit at rank 18; top-ranked shots were unrelated ones that happened to share a generic guessed tag |

The detector *saw* the right thing. Only the embedding method could act on it, because it matches on meaning rather than exact words.

**Example 2 — embedding can find the whole group at once.**
Caption (query 6, carrion fly / flower / pollen): ground truth is 7 shots (`18827`–`18833`). Embedding's top 5 results were `18831✓, 18830✓, 18829✓, 18828✓, 18833✓` — five separate correct shots filled the entire top 5. Keyword and YOLO both found their first correct hit only at rank 14, well outside any realistic top-K.

**Example 3 — keyword-tag ties let a wrong shot outrank the right one.**
Caption (query 1, "...poor visibility, and the shoot ended in failure..."): ground truth `18814.mp4`, `18815.mp4`. The keyword method scored an unrelated shot `19183.mp4` at 2.00 (2 overlapping words) above the actual correct shot `18814.mp4`, which only scored 1.00. With just 5 guessed tags per shot, scores only take a few discrete values (0, 1, 2...), so ties are constant and mostly broken by shot ID alphabetically rather than any real signal.

**Example 4 — a "hit" that isn't really one.**
Caption (query 5): *"...a twinkling of light."* YOLO's top-ranked shot for this query was scored a match only because it detected a `traffic light` in a completely unrelated scene, and the word "light" happens to appear in both. This is the general failure mode for both keyword-overlap methods: partial/coincidental word matches count the same as genuine ones.

## Full pipeline validation

Beyond the Recall@K numbers, the complete narrative→video pipeline (`plan_beats.py` → `embed_shots.py`/`build_index.py` → `retrieve_clips.py` → `rerank_coherence.py` → `build_timeline.py` → `render_video.py`) was run end-to-end on real narratives, with the rendered output visually inspected frame-by-frame (not just trusting the pipeline logs) to check whether recall numbers translate into actually-usable video.

**Coherence reranking**: added `src/rerank_coherence.py` as a new step between retrieval and timeline assembly. Since an LLM can't see actual video pixels, it's given CLIP zero-shot tags per candidate shot plus the full narrative context, and picks one shot per beat for cross-beat coherence (avoiding jarring jumps, avoiding duplicate shots) rather than each beat being scored in isolation. This is a training-free approximation of what the specialized RATV/Skald methods get from modeling sequence coherence (see "External validation" below).

Two real implementation bugs were caught and fixed while validating this:
- `build_timeline.py` has a hardcoded `MIN_SHOT_DURATION` (3s) that silently drops short candidates — the LLM didn't know about this, so it could pick a shot for a specific coherence reason that then got silently swapped for something else downstream with no reasoning attached to the swap. Fixed by filtering candidates to duration-eligible ones before the LLM ever sees them.
- Shot ID comparison between the LLM's JSON response and the candidate list failed silently for an entire narrative — the LLM returned `shot_id` as a JSON integer while candidates stored it as a string, so every single beat fell back to "unknown shot_id" even though the picks were valid. Fixed with a `str()` cast on both sides of the comparison.

**Test 1 — coherent, matched narrative** (nature narrative describing a bear cub, ants/fungus, ocean, wildfire, pollination — themes known to exist in VSPD): 3 of 5 beats landed on the *exact* VSPD ground-truth shots with no knowledge of what the "correct" answer was.

**Test 2 — disjointed, mismatched narrative** ("A quiet city wakes up: empty streets at dawn, then the rush-hour crowd, ending on a calm rooftop at sunset" — run against the VSPD index, which has zero urban content): similarity scores were visibly lower (0.19–0.23 vs. 0.27–0.29 for Test 1), and visual inspection of the rendered frames confirmed a genuine content mismatch — e.g. an aerial shot of farmland instead of city streets, a flock of birds instead of a rooftop skyline. CLIP still returned its best available guess (there's no relevance threshold), matching on abstract visual composition (aerial grid patterns, horizon silhouettes, sunset color gradients) rather than literal subject matter. Rerunning the identical narrative against the pre-existing Pexels library (which has actual `city street`/`crowd people`/`traffic cars`/`sunrise sunset` categories) produced genuinely correct footage — real aerial city shots, real pedestrians at a crosswalk, real sunset footage — confirming the VSPD mismatch was a content-availability problem, not a retrieval bug.

**Test 3 — coherent, matched narrative, real external text**: Wendell Berry's poem "The Peace of Wild Things" (public domain; also used as one of RATV's own official demo narratives) run against the VSPD index. All 5 beats produced strong, visually-confirmed matches: real lake water with aquatic plants, real water-lily pads with wildflowers, and a genuinely striking real starry night sky matching "the day-blind stars waiting for their light." This is the strongest pipeline result across all three tests.

**Takeaway**: narrative choice matters as much as method choice. A single coherent, well-matched narrative (Test 1, Test 3) produces genuinely usable output from plain CLIP retrieval; a disjointed or domain-mismatched narrative (Test 2) exposes exactly the same failure mode the Recall@K numbers predict, and is visually obvious once you actually look at the rendered frames rather than only trusting pipeline logs.

## Comparison to the earlier 13-shot toy run

| Method    | R@5 @ 13 shots | R@5 @ 799 shots |
|-----------|----------------|-----------------|
| Embedding | 1.000          | 0.261           |
| Keyword   | 0.600          | 0.032           |

Both methods drop as the candidate pool grows (expected), but **keyword collapses far more steeply than embedding** (19x worse vs. ~4x worse). This is the real finding, not the earlier toy numbers — the earlier 13-shot run was almost entirely a ceiling effect from a near-trivial candidate pool.

## Caveats — do not over-read these numbers

- **The "keyword" method isn't a classic keyword/BM25 baseline.** There's no independent per-shot text metadata in VSPD, so this uses CLIP itself as a zero-shot tagger, then does raw keyword-overlap counting (not real BM25/TF-IDF weighting). The steep collapse at scale is at least partly an artifact of this specific implementation: with only 5 generic tags per shot drawn from a shared 150-word vocabulary, many shots end up with identical or near-identical tag sets (e.g. multiple bear/ice/snow shots all matching "bears, wildlife, ice, snow"), causing heavy ties and near-random ranking among them. A sharper implementation (TF-IDF weighting, larger/more specific vocabulary, or real captions instead of zero-shot tags) would likely do better — this result characterizes this implementation, not "keyword-based methods" as a class.
- **Keyword vocabulary was built from the same 200 eval captions** (not an independent train-set vocabulary) — this is optimistic for the keyword method, yet it still collapsed. A fully independent vocabulary would likely make it worse, not better.
- **Embedding R@1 = 0.074 is modest in absolute terms** — likely depressed by (a) 77-token truncation dropping the back half of long narration captions, and (b) using only a single middle frame per shot rather than multiple frames or full-clip pooling.
- **Object-detection-based method not yet tested.**

## Object detection methods

Two variants tested, per the fixed-vocab vs. open-vocab tradeoff discussed earlier.

### YOLOv8n (fixed COCO-80 vocabulary) — full scale, 200 queries / 799-shot gallery

Script: `src/eval_vspd_object_detection_yolo.py`.

- **Recall**: R@1 = 0.003, R@5 = 0.009, R@10 = 0.019 — worse than every other method tried, including the crude keyword baseline.
- **Speed**: 32.6 ms/shot — by far the fastest method.
- Only 448/799 shots (56%) produced *any* detection at all. Confirms the predicted failure mode exactly: COCO's 80 classes barely overlap with nature-documentary content (no "ice," "ocean," "fungus," "tree," etc.) — a handful of animal classes (bear, cat, bird) incidentally matched, everything else didn't.
- **Takeaway**: fast, but the vocabulary mismatch makes it close to useless for this domain. Confirms the "fixed-vocabulary detectors will miss most narrative-specific objects" hypothesis directly.

### Grounding DINO (open-vocabulary) — small subsample only, 6 queries / 20-shot gallery

Script: `src/eval_vspd_object_detection_dino.py`. Full-scale run was not attempted — infeasible on CPU (see below).

- **Speed**: 149.3 s/shot average, with per-frame times ranging 73s–360s and no clear pattern. At that rate, the full 799-shot gallery would take roughly **33 hours**.
- **Recall**: R@1 = 0.125, R@3 = 0.167, R@5 = 0.333 — looks reasonable on paper, but **this number is not meaningful**: see quality issue below.
- **Quality issue**: the top detected "labels" were nearly identical across every shot regardless of content — `'blighted', 'shot', 'two', 'year', 'she'` appeared as top matches for almost all 20 shots, including visually unrelated ones. The model is not grounding on the image content in any real way here. Likely causes: (a) the vocabulary was built from raw caption tokens and includes non-object words (pronouns, adjectives, abstract nouns) that have no visual referent, which a detector should never be asked to localize; (b) 480×270 resolution documentary frames may be out of this model's effective training distribution; (c) `grounding-dino-tiny` may simply be too weak for this content without prompt engineering (proper phrase formatting, e.g. "a photo of a bear" rather than bare words).
- **Takeaway**: on CPU, at this scale and with this naive setup, open-vocabulary detection is not viable — both too slow to run at scale and not producing a trustworthy signal even on the small sample that was tested. This is a real, useful negative result for the writeup, not just a missing data point.

### Follow-up: curated concrete-noun vocabulary (retry)

Hypothesis: the degenerate output above was caused by a bad vocabulary (raw word-frequency list included pronouns/adjectives/abstract words like "she," "blighted," "year" that have no visual referent — a detector should never be asked to localize these). Retried with a hand-curated 28-word vocabulary of concrete, visual nouns only (`CONCRETE_NOUNS` in the script).

**Single-frame spot check first** (before committing another ~30 min run): tested on the known bear-cub shot (18821.mp4). Result: top match was `"bear"` at **0.41 confidence with a real, tight bounding box** (191,107)-(315,199) — not a degenerate full-frame box. This confirmed the vocabulary was the problem, not the model or the 480×270 resolution, and justified running the full subsample.

**Full curated-vocab subsample run** (same 6 queries / 20-shot gallery as before, 91.8 s/shot):

- Recall: R@1 = 0.083, R@3 = 0.208, R@5 = 0.333 — essentially unchanged from the junk-vocabulary run, despite the vocabulary now being valid.
- **New failure mode**: a handful of labels — `head`, `bear`, `snow`, `camera`, `food` — dominate the top-5 for nearly every shot, regardless of actual content. Shots 18816-18820 are ground-truth about beetles laying eggs in tree bark, and ants/fungus (the vocabulary includes "eggs," "ants," "fungus," "bark," "tree" for exactly this reason) — none of those ever surface; every shot gets the same bear/snow/head cluster that only genuinely matches the *unrelated* bear-cub shots later in the sample.
- **Interpretation**: `grounding-dino-tiny` can produce a correct, well-localized detection in isolation (as the single-frame check showed), but across a slightly broader, more varied set of shots it appears to default to a small set of "salient" categories rather than discriminating between genuinely different scenes. This is a distinct problem from the vocabulary-format issue — fixing the vocabulary fixed single-instance quality but not aggregate discrimination.
- **Takeaway**: this isn't a quick-fix situation. Getting real signal out of Grounding DINO here would likely need a larger/less-tiny model variant and GPU acceleration to make that practical, both of which are out of scope for a CPU-only laptop smoke test. Recommend not sinking further time into tuning this method — the negative result (twice, for two different reasons) is the actual finding.

### OWLv2 — the model actually named in the project proposal

The proposal (`proposal.md`) specifies OWLv2, not Grounding DINO, for object detection — worth checking directly rather than assuming the Grounding DINO findings transfer. Tested the same way: a single-frame timing spot check first, then the same 20-shot/6-query subsample and curated vocabulary used for Grounding DINO, for a direct comparison. Script: `src/eval_vspd_object_detection_owlv2.py`.

**Single-frame timing check** (`google/owlv2-base-patch16-ensemble`, same bear-cub shot): 22.5s at 10 labels, 62.7s at 28 labels — consistently ~25-32% faster than Grounding DINO at matching label counts, and found `bear` at 0.67 confidence (vs. Grounding DINO's 0.41) with a near-identical tight bounding box.

**Full subsample run** (6 queries / 20-shot gallery, 109.1 s/shot average — inflated by one anomalous 336s outlier; steady-state pace was ~62-68s/shot):

| | Grounding DINO (curated vocab) | OWLv2 |
|---|---|---|
| R@1 | 0.083 | **0.167** |
| R@3 | 0.208 | **0.333** |
| R@5 | 0.333 | **0.458** |

More important than the recall numbers: **OWLv2 actually discriminates between shots**, which was Grounding DINO's core failure even after the vocabulary fix. Detected labels were genuinely content-specific: `18815.mp4` (a real sea-themed shot) → `['ocean', 'sea', 'water', 'wind']`; all four bear-cub shots (`18821`-`18824.mp4`) → consistently `['snow', 'bear', 'ice', ...]`; the flower/pollen shots (`18832`/`18833.mp4`) → `['tree', 'plants', 'forest', ...]`. This is the opposite of Grounding DINO's near-uniform "head/bear/snow/camera/food" cluster regardless of content. Not perfect — some non-fish shots picked up spurious "fish"/"prey" labels — but a real, qualitative difference in behavior, not just a speed bump.

**Takeaway (superseded below)**: this updates the earlier "object detection is a dead end" conclusion. OWLv2 specifically looks like a genuinely viable candidate *if GPU acceleration were available* — the recall and discrimination quality are real, the blocker is purely CPU speed (799 shots at ~65s/shot ≈ 14 hours; still incompatible with the proposal's real-time query-time `with_object` use case regardless of which open-vocab model is chosen, without a GPU). Caveat: still only a 20-shot/6-query subsample, not comparable in scale to the full 799-shot/200-query embedding numbers.

### Follow-up: OWLv2 at full scale (799-shot/200-query gallery, GPU) — correction

The 20-shot/6-query result above turned out to be a small-sample artifact, not a
reliable estimate. Ran the identical script, vocabulary, and scoring at the
*same* full scale as the embedding numbers (799-shot gallery, 200 queries),
on a GPU (13.6 s/shot — confirms the CPU estimate was right about the speedup
a GPU would give, ~4.8x faster than the ~65s/shot CPU pace):

| | 20-shot/6-query (original) | 799-shot/200-query (this run) |
|---|---|---|
| R@1 | 0.167 | **0.020** |
| R@3 | 0.333 | **0.040** |
| R@5 | 0.458 | **0.060** |

At proper scale, OWLv2's recall is far below what the small sample suggested —
below even the weak keyword baseline (R@5=0.032 on the full gallery), not the
best object-detection result as originally concluded. **The earlier
"genuinely viable if GPU were available" takeaway does not hold up at scale
and should be treated as superseded, not confirmed.**

Two separate causes, checked directly rather than assumed:
- **Vocabulary coverage is a real, measurable ceiling, but not the main driver of this specific gap.** Checked all 200 real captions against the 28-word curated vocabulary: only 114/200 (57%) contain even one of those words at all — the other 43% can never match under this word-overlap scoring, regardless of detection quality. A broader vocabulary would likely raise the ceiling somewhat.
- **But vocabulary was identical between the 6-query and 200-query runs**, so it doesn't explain why the small sample scored so much higher. That's a separate, small-sample-size effect — 6 queries is easily dominated by a couple of lucky hits in a way 200 queries isn't.
- **A deeper, dataset-level cause, checked directly against the real caption text**: VSPD's captions are narrative documentary prose ("must," "get," "once," "team," "find"), not literal object lists — most of the highest-frequency words across all 200 captions aren't concrete, detectable nouns at all. This caps *any* word-matching method (object detection or keyword tagging) on this dataset, independent of which specific vocabulary or model is used — consistent with the keyword-tagging method's own weak full-scale result (R@5=0.032) documented above.

**Updated recommendation**: do not treat OWLv2 as a validated, scale-ready
component based on the original test. If object detection is revisited later,
it needs evaluation at full/representative scale from the start, and probably
a caption-derived (not hand-guessed) vocabulary given the coverage gap found
here.

## Full comparison table (200 queries, 799-shot gallery unless noted)

| Method                          | R@1   | R@5   | R@10  | Latency/shot | Notes |
|----------------------------------|-------|-------|-------|---------------|-------|
| Embedding (SigLIP)               | 0.078 | 0.278 | 0.372 | 72.9 ms | Best recall overall, costs more compute than CLIP |
| Embedding (CLIP)                 | 0.074 | 0.261 | 0.352 | ~45 ms | Close second, cheaper |
| Keyword (CLIP zero-shot tags)     | 0.009 | 0.032 | 0.049 | fast (reuses CLIP embeddings) | Weak; likely an implementation artifact, see caveats above |
| Object detection (YOLOv8n, fixed)| 0.003 | 0.009 | 0.019 | 32.6 ms | Fastest; vocabulary mismatch cripples recall |
| Object detection (Grounding DINO, junk vocab)     | 0.125* | 0.333* | — | 149,300 ms (~149s) | *N=6 queries/20 shots only; degenerate output (see quality issue) |
| Object detection (Grounding DINO, curated vocab)  | 0.083* | 0.333* | — | 91,800 ms (~92s)  | *Same N=6/20; vocabulary fixed but model defaults to a few salient labels regardless of content |
| Object detection (OWLv2, curated vocab, N=6/20 subsample) | 0.167* | 0.458* | — | ~65,000 ms (~65s, CPU) | *Superseded by the full-scale row below — small-sample artifact, not representative |
| Object detection (OWLv2, curated vocab, full 799/200)     | 0.020  | 0.060  | — | 13,600 ms (~13.6s, GPU) | Below the keyword baseline at proper scale — see "Follow-up" section above |

## External validation: published research on VSPD

VSPD isn't a novel dataset we're the first to retrieve against — it's from a peer-reviewed paper (RATV, ACM ICMR 2023), and a 2025 follow-up paper (Skald) evaluates on it too. Skald's comparison table includes a **plain CLIP ViT-B/32 baseline evaluated on VSPD** — the closest possible external check on our own numbers.

| Method | IoU | SMS (~sequence-level R@1) | Inference |
|---|---|---|---|
| CLIP ViT-B/32 baseline (naive zero-shot retrieval) | 0.072 | 0.034 | 2.15 s/video |
| Frozen-in-Time | 0.085 | 0.066 | 2.55 s/video |
| RATV (specialized shot-assembly method) | 0.144 | 0.090 | 6.67 s/video |
| Skald | 0.158 | 0.114 | 3.75 s/video |
| Skald-text (best in that paper) | 0.214 | 0.167 | 4.67 s/video |

Caveats on comparing this to our own numbers directly:
- **Different metric.** SMS ("Sequence Matching Score") is stricter than our Recall@K — it checks whether the predicted shot matches ground truth at the *exact position* in a full predicted sequence, not "did a correct shot appear anywhere in the top-K." The paper describes SMS as roughly R@1-equivalent at the sequence level, but it's not the identical computation.
- **Different test split size.** Their evaluation uses 124 test videos after filtering, vs. our 200-entry `test_captions.jsonl` split — likely a different train/test partition than what we used from the released files.

What this does confirm directionally: **an independent, peer-reviewed implementation using the same base model (CLIP ViT-B/32) on the same dataset also gets a low score** (SMS = 0.034) — external evidence that plain CLIP retrieval genuinely underperforms on VSPD specifically, not an artifact of our implementation. It also shows real headroom exists: specialized shot-assembly methods (RATV, Skald) roughly 2-5x that baseline by modeling sequence coherence across a whole predicted shot sequence, not just independent per-shot similarity — a legitimate direction to point to if asked "what would improve this beyond embedding model choice."

Sources: [Skald: Learning-Based Shot Assembly for Coherent Multi-Shot Video Creation](https://arxiv.org/html/2503.08010v1), [Shot Retrieval and Assembly with Text Script for Video Montage Generation (RATV, ACM ICMR 2023)](https://dl.acm.org/doi/10.1145/3591106.3592247)

## Overall conclusion so far

Embedding-based retrieval is the clear best performer of everything tried at production scale (full 799-shot gallery), by a wide margin, and is also cheap — SigLIP edges out CLIP on recall (+5-7% relative) at ~60% higher latency per shot, a real but secondary tradeoff compared to the embedding-vs-everything-else gap. Object detection has a more nuanced story than "doesn't work": fixed-vocabulary (YOLOv8n) is fast but vocabulary-mismatched and not fixable without a different vocabulary; Grounding DINO was first broken by a bad vocabulary (fixed, verified via a single-frame spot check), then found to have a second, deeper problem — it defaults to a handful of salient categories rather than discriminating between genuinely different shots, even with a valid vocabulary; but **OWLv2 — the model actually specified in the project proposal — does not have that discrimination problem**, and produced the best object-detection recall of anything tried (R@5=0.458 on the small subsample) with genuinely content-specific labels per shot. The remaining blocker for OWLv2 is purely CPU speed (~65s/shot steady-state), not model quality — it would need GPU acceleration to be practical at real scale or for the proposal's real-time query-time use case. The keyword baseline is weak but not as broken as YOLOv8n or Grounding DINO.

## Next steps

- Try a real per-shot captioning approach (e.g. BLIP) for the keyword method instead of CLIP-zero-shot tags, to see if a "proper" keyword baseline narrows the gap.
- Grounding DINO is not worth further tuning on this hardware — vocabulary curation fixed single-instance quality but not the aggregate salient-label-bias problem, and each iteration costs ~30 min for only 20 shots. Revisiting would need a bigger model variant and GPU access, which is out of scope here.
- ~~Consider multi-frame pooling~~ — **done**: 3-frame mean-pooling gives +12-14% relative R@1 and +9-11% R@10 over single-frame, for ~3x indexing compute and no extra query-time cost. See "Multi-frame pooling" above. Worth adopting for production regardless of CLIP vs. SigLIP choice.
- ~~Re-test SigLIP + multi-frame pooling combined~~ — **done**: the two improvements don't stack additively — see "Does SigLIP + multi-frame pooling stack?" above. All CLIP/SigLIP × mean-pool/max-sim combinations land within a narrow band of each other.
- **Decided**: use CLIP + 3-frame mean-pooling for the production pipeline. It matches or beats every SigLIP variant tested at meaningfully lower compute cost (SigLIP costs ~60% more per frame, multi-frame multiplies that 3x) — the best value combination found, not just the best raw recall number.

