# What Makes a Good Video

Research notes on defining video quality criteria, ahead of official criteria being provided. Not final — a starting point to bring into that discussion, not a finished answer.

## Existing metrics from published work on this exact dataset

**RATV (ICMR 2023) / Skald (2025)** — evaluate on VSPD directly:
- **IoU**: overlap between predicted and ground-truth shot sequences.
- **SMS (Sequence Matching Score)**: fraction of shots matching ground truth at the *exact same position* in the sequence — stricter than simple recall.
- Their result: specialized sequence-aware methods score 2-5x higher than plain per-shot similarity matching, because they model the *whole sequence* together instead of picking each shot independently.

## Related published work (not this dataset, but same problem shape)

**["Shot Sequence Ordering for Video Editing"](https://arxiv.org/html/2503.17975)** (2025):
- **Kendall's Tau Distance (KTD)**: measures how far a predicted shot *order* deviates from ground-truth order (0 = perfect). Tied specifically to sequence-*ordering* tasks.
- Not directly usable here — shots in this pipeline are already ordered by construction (beats come from a narrative read top to bottom), so there's no ordering problem to solve, unlike their benchmark. Their actual method (trained model, KTD-CE loss) is also off-limits regardless — requires training, which this project doesn't do.
- **Cinematology Embedding** (the one genuinely borrowable idea): they feed the model explicit shot-language attributes — camera scale, angle, motion, shot type — not just raw visual similarity. Their finding: shot-type labels helped more than film-genre labels. Doesn't need their trained setup to use the *idea* — see rubric item 6 below.

**["From Shots to Stories: LLM-Assisted Video Editing"](https://arxiv.org/abs/2505.12237)** (2025):
- **L-Storyboard**: represents each shot as structured text (visual description, camera scale/angle/motion, audio/subtitle transcription, timestamp) so an LLM can reason over it without seeing pixels — same idea as using CLIP zero-shot tags as an LLM-readable proxy, just richer (adds camera-language attributes and audio info).
- **StoryFlow**: constrains an LLM's reasoning into one convergent decision instead of letting it reason multiple inconsistent ways — measurably improved accuracy (20.98% → 29.82% top-1 on their ordering task).
- Even their best result: ~30% accuracy on ordering, ~48-52% on next-shot selection. Useful context — this whole problem is genuinely hard across the field, not just here.
- Task framing worth reusing: **convergent tasks** (single correct answer, e.g. picking the best-fitting shot) vs. **divergent tasks** (many valid answers, e.g. open-ended creative choices) — helps decide when a stabilizing strategy is needed vs. a single clean scoring pass.

## A starting rubric, buildable from what already exists in this pipeline

No new infrastructure needed to start scoring against these — all the raw numbers already exist in `candidates.json` / `timeline.json`:

1. **Per-shot relevance** — already computed (CLIP similarity score per beat).
2. **Cross-shot coherence** — how visually consistent are *consecutive* shots (scene, subject, action, spatial continuity)? Not computed yet; a first pass could use CLIP embedding distance between adjacent shots.
3. **Sequence alignment** — do shots appear in narrative order? Trivially yes by construction here, but worth stating explicitly as a criterion since it's not always true in general video-editing tasks.
4. **Voiceover-visual timing fit** — already computed (`target_duration` vs. actual `duration` per beat) — how often a shot falls short of its narration's natural length, and by how much.
5. **Narrative coverage** — are all beats represented in the final video, or were some dropped for lack of a usable candidate?
6. **Camera-language consistency** (new — borrowed from Cinematology Embedding, without the training) — tag each candidate shot's camera style (wide shot, close-up, static, tracking/motion, aerial, etc.) using the same CLIP-zero-shot-tagging trick already used elsewhere in this pipeline (`rerank_coherence.py`'s tagging step, the original keyword-tagging eval), just pointed at a small camera-language vocabulary instead of content words. No training needed — reuses existing off-the-shelf infrastructure. Two uses: (a) flag jarring back-to-back camera-style cuts between consecutive shots, (b) check whether a beat's mood (e.g. "energetic," "dramatic") actually got a shot with matching camera energy (motion vs. static), not just matching content.

## Open questions (waiting on official criteria)

- What weighting, if any, across these dimensions?
- Is a single aggregate score wanted, or a per-dimension breakdown?
- Should "good video" evaluation be reference-based (compared against a ground-truth ideal) or reference-free (judged on its own merits, since most real narratives won't have a "correct answer" video to compare against)?
