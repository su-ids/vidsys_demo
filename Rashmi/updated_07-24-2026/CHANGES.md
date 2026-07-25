# What's new since updated_2026-07-21

## Code changes

- **`build_timeline.py`** — `select_and_trim()` rewritten to a three-tier
  selection: check the top 3-5 ranked candidates for a duration fit first
  (per earlier top-3/5 guidance), fall back to a capped freeze-hold (≤1.5s)
  with a forced dissolve transition if nothing fits, only reach further down
  the candidate list as a last resort. Fixes a real bug: deliberately chosen
  shots (from coherence reranking or manual "Improve a Shot" picks) were
  being silently discarded downstream purely because of duration.
- **`plan_beats.py`** — subject-continuity mechanism redesigned. Previously
  asked the LLM to independently repeat an identical `with_object` filter
  inside each relevant beat's own query — unreliable in testing (applied
  inconsistently, or with different values per beat). Now the LLM makes one
  flat decision (`continuous_subject: {category, beat_ids}`), applied
  deterministically in code. Also fixed a beat-splitting-granularity
  regression (prompt bloat was collapsing narratives into fewer, coarser
  beats than intended).
- **`eval_vspd_object_detection_owlv2.py`** — unchanged, but re-run at a
  new scale (see docs below) — included here since it's the script actually
  used for that result.

## New data included

- `data/trajectory.jsonl` — per-beat retrieval log (query, repair attempts,
  coverage status, top choice) accumulated across this session's runs.
- `data/embeddings/shot_tags.json` — the CLIP zero-shot object/attribute
  tags for all 19,613 shots (referenced directly in the tagging-accuracy
  findings below).
- `data/beats.json`, `candidates.json`, `timeline.json`,
  `example_narratives.json` — snapshots from this session's testing, useful
  as real examples alongside the docs below.

## New docs

- **`docs/coherence_rerank_ab_test.md`** — tested whether LLM coherence
  reranking actually helps (asked directly at the 2026-07-22 meeting,
  hadn't been tested before). Result: no clear benefit across 4 test
  narratives — 3 of 4 unchanged or worse by the coherence metric used, only
  1 of 4 improved.
- **`docs/followup_from_meeting_07-22-2026.md`** — status against each
  2026-07-22 action item, plus what's still pending (a scoped design for
  splicing a second clip into a beat when one shot can't cover the full
  narration — not yet implemented, this doc lays out why it's a real
  schema/architecture change, not a small tweak).
- **`docs/indexing_smoketest_findings.md`** (updated, not new) — corrected
  an earlier conclusion about OWLv2. The original finding was based on a
  6-query subsample and didn't hold up: re-tested at the full 799-shot/200-
  query gallery on GPU, recall dropped from R@5=0.458 to R@5=0.060 — below
  the keyword baseline. Root causes measured directly: the curated
  vocabulary only has any chance of matching 57% of the real captions, and
  VSPD's captions are narrative prose, not object lists, which caps any
  word-matching method on this dataset regardless of vocabulary or model.
  The old conclusion is marked superseded in place, not deleted.
