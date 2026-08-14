# Follow-up from the 2026-07-22 meeting

What's been done against each action item since the meeting, plus what came up
along the way, plus what's still pending.

## Original action items — status

### 1. Investigate the JSON tags behind mismatched shots (kingfisher vs. chameleon)
**Done.** Root cause has two separate parts, both confirmed directly, not assumed:
- The tagging (`tag_shots_clip.py`) is CLIP zero-shot similarity, not real detection —
  it can genuinely mistag something. Confirmed example: a lizard's bright,
  fan-shaped throat display scored close enough to "bird" to make the tagger's
  top-5 list, alongside the correct "reptile" tag.
- The object vocabulary (`vocab.py`) only has broad categories (`animal`,
  `mammal`, `predator`) — no species-level words at all. Confirmed with a
  second example: in a polar bear narrative, a lion and a small white weasel
  both got picked instead of a bear, because all three satisfy the same
  broad-category tags equally.
- Went further than the original ask: tested whether the *real* detector
  (OWLv2) would catch the kingfisher/lizard case. It didn't — OWLv2 itself
  reported 0.631 confidence for "bird" on that same lizard shot. This ruled
  out a fix I'd proposed (verifying `with_object()` picks against real OWLv2
  before finalizing them) before building it, since it wouldn't have solved
  the case it was meant to catch.

### 2. Handle duration mismatches between shots and narrative beats
**Partially done** — fixed the version of this problem that was already live,
but not the specific "secondary video" approach the meeting suggested. See
"Pending" below — this is the main open item.

What was built: `build_timeline.py`'s `select_and_trim()` now checks the top
3-5 ranked candidates for a duration fit (matching the earlier top-3/5
guidance), falls back to a capped freeze-hold (≤1.5s) with a forced dissolve
transition if nothing fits naturally, and only reaches further down the list
as a last resort. This fixed a real, separate bug found in testing: shot
selections that had been deliberately chosen (by coherence reranking or
manually via "Improve a Shot") were being silently discarded downstream
purely because of duration, with no visibility into it happening.

This uses **freeze-extending the same shot**, not **splicing in a second
clip** — see "Pending" for why that's a different, bigger piece of work.

### 3. Research/propose local + global video-quality metrics
**Partially started**, not a finished proposal. Marked optional in the
meeting notes. What actually happened: built and used one candidate metric
(average CLIP embedding distance between consecutive shots, as a
cross-shot-coherence proxy) as part of testing item 5 below — a real,
applied first step, not the research/proposal task itself.

### 4. Extend the algorithm for composing final videos from multiple matches
**Unclear whether this is already covered or not** — the phrasing in the
meeting notes was vague. Worth a direct follow-up on what this
specifically means, since nothing done since maps cleanly onto it. (This may
turn out to be the same thing as the "secondary video" pending item below —
worth clarifying rather than assuming.)


### Does LLM coherence reranking actually help? 
Tested properly: same retrieval held fixed, only toggled whether
`rerank_coherence.py` ran, across 4 different narratives, measured with the
embedding-distance metric. Full writeup: `docs/coherence_rerank_ab_test.md`.

**Result: no clear benefit.** 3 of 4 narratives were unchanged or measurably
worse by this metric; only 1 of 4 improved, and that improvement came from a
single beat changing. Also found that reranking's actual effect on the final
video is smaller than its own reasoning suggests — duration-fitting
downstream frequently overrides its picks. Caveat: small sample (4
narratives, one run each), and the metric itself may not measure what the
LLM is actually optimizing for (avoiding *jarring* jumps vs. minimizing raw
visual distance aren't necessarily the same thing). Not conclusive enough to
call it "not required," but not enough evidence to call it clearly helpful
either.

### OWLv2 accuracy — corrected a wrong earlier conclusion
The original finding ("OWLv2 genuinely discriminates well, best
object-detection result of anything tried") was based on a 6-query subsample
and turned out not to hold up. Re-tested at the full, standard 799-shot/200-
query gallery on a GPU (Colab): recall dropped from R@5=0.458 (small sample)
to R@5=0.060 (full scale) — below even the weak keyword baseline. Two causes
found and measured directly, not assumed:
- The curated vocabulary only has any chance of matching 57% of the real
  captions (43% share zero words with it) — a real, measurable ceiling.
- VSPD's captions are narrative documentary prose, not object lists — most
  of the highest-frequency words across all 200 captions aren't concrete,
  detectable nouns at all. This caps *any* word-matching method on this
  dataset, independent of vocabulary or model choice.

Fully corrected in `docs/indexing_smoketest_findings.md` (executive summary,
recommendation, and a new "Follow-up" section) — the old conclusion is
marked superseded, not deleted, so the reasoning trail stays visible.

GPU speed itself checked out as expected: 13.6s/shot vs. ~65s/shot on CPU,
~4.8x faster — confirms GPU solves the *speed* problem, just not the
*recall* problem for OWLv2 on this dataset as currently set up.

## Pending — the actual next task: fitting a second clip into a beat

**The problem, precisely**: right now, when a beat's chosen shot is too short
for its narration, the fix holds that *same* shot's last frame still to fill
the gap. What's actually wanted: splice in a *second, different* clip to
cover the remaining time, so the beat shows real continued motion instead of
a freeze-frame.

**Why this is a real piece of work, not a small tweak** — three things need
to change together, not just one function:
1. **`timeline.json`'s schema** currently assumes one clip per beat (`clip`,
   `source_in`, `source_out` as single values). Needs to become a list of
   sub-segments per beat instead.
2. **`build_timeline.py`'s selection logic** needs a new path: when even the
   top candidate's shortfall is too large to freeze gracefully (today's
   Tier 3 trigger, >1.5s gap), instead of falling back to one longest
   available clip, walk the beat's remaining ranked candidates and
   accumulate additional clips until their combined duration reaches the
   target — preferring as few extra clips as possible (2 over 3+) to avoid
   too many rapid cuts inside one beat.
3. **`render_video.py`'s rendering logic** needs a new path: concatenate a
   beat's sub-clips into one continuous segment *first*, then mux with the
   narration audio — different from today's one-clip-then-mux flow.

Secondary, smaller things worth deciding before building, not after:
- Should the second clip have to pass the same `with_object`/coherence
  checks as the first (e.g. if the beat requires "bird", should the filler
  clip also be bird-related)? Recommend yes, for visual consistency.
- `app.py`'s beat display and "Improve a Shot" UI currently assume one clip
  per beat — will need updating to show/handle multiple once this exists.

**Update — implemented.** `timeline.json`'s per-beat shape changed from a
single `clip`/`source_in`/`source_out` to a `segments` list (length 1 in the
common case). `select_and_trim()`'s tier 3 now walks the beat's own ranked
candidates — already filtered by that beat's `with_object`/attribute
constraints, so the "should the filler pass the same checks" question
resolves itself by construction — accumulating up to `MAX_FILLER_CLIPS` (2)
of them until they cover the target duration, trimming only the last one.
`render_video.py` trims each segment and concatenates them (video-only, via
a new `concat_video_only()`) into one continuous silent clip per beat before
the existing freeze-extend/mux logic runs unchanged on top. `app.py`'s
timeline display was updated to show all of a beat's segments;
`eval_beat_coherence.py` and `verify_objects_owlv2.py` were also updated
since they read a beat's clip directly. Tested: unit-level (all three tiers
directly), full pipeline run producing all-single-segment output (verified
ffprobe A/V sync), and a forced 2-segment splice on real footage (also
verified via ffprobe — 13.16s video and audio, matched).

Not done as part of this: `app.py`'s "Improve a Shot" flow itself doesn't
need changes (it edits `candidates.json`, upstream of this schema), but it
still only lets a beat re-pick one clip at a time — choosing which candidate
becomes the *filler* isn't exposed in the UI, only which one is primary.


