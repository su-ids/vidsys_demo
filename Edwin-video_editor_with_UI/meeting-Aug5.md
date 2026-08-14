# Meeting Notes — August 5, 2026

Prep doc for discussion. Three parts: what's new since last time (including merging in your colleague's work), how to actually score whether a generated video is "good," and the concrete path to making this public/open source.

---

## Part 1: What's New Today

### The editor got a lot more alive
- **Loading animations everywhere.** Generating used to look frozen and blank while you waited — the Bin, Timeline, and Program Monitor now show real spinning-loader states instead of empty panels.
- **A live "AI thinking" screen.** Clicking Generate now shows an actual step-by-step checklist — Planning beats → Searching the clip library → Checking coherence → Building the timeline — that lights up in real time as the backend actually works through each stage. Not a fake animation: it's backed by a real `/api/progress` endpoint that reports which pipeline step is genuinely running right now.
- **"Restore last session" button.** If the browser tab ever reloads (or you refresh by accident), your generated project used to just vanish from view — even though it was safe on disk the whole time. One click now pulls it back.
- **Fixed a real layout bug.** The Timeline panel could silently collapse to 6 pixels tall under certain conditions (a leftover panel-ordering issue) — found and fixed while testing the loaders.
- **Fixed the suggested-narrative chips overlapping the search bar** — a simple sizing bug where the row was locked to a height shorter than its actual content.

### Playback — three separate, real bugs found and fixed
This was the biggest chunk of debugging today. The Program Monitor's "Live Preview" would randomly stop before finishing a sequence. Turned out to be three distinct causes, not one:
1. **A loading race condition** — the player assumed the next clip had already finished loading by the time the current one ended. If it hadn't (slow file, network hiccup), it silently gave up forever. Fixed by making it actually wait and recover.
2. **Clips that are a few milliseconds shorter than expected** — the trimming math and the real video file didn't always agree to the millisecond, so the player would wait for a timestamp that could never technically arrive. Added a fallback for "clip actually ended" as its own signal.
3. **A subtle side-effect of fix #2** — fixing that fallback accidentally tripped a different assumption (the browser fires a "paused" event right before a video naturally ends, which the code was treating as if you'd hit pause yourself). Fixed that too.

All three were verified with real clip files and simulated network delays, not just guessed at.

### Generate vs. Update — made them actually consistent
You flagged that "Update" (editing the narrative on an existing project and re-planning) didn't feel like it matched what a fresh "Generate" gives you. Traced it to two real gaps:
- The playback position from your *previous* sequence could carry over into the *new* one after Update, since the two sequences often have the same beat numbering — looked like the timeline was "skipping."
- If you'd manually pinned the viewer to "Final Render," Update would leave you staring at the *old* rendered video, completely out of sync with the newly rebuilt timeline.

Both fixed — Update now behaves exactly like Generate: fresh playback position, fresh live view.

### Merging in your colleague's work
Discovered that a **third copy of the project** (a separate `final_video_synthesis` folder) had a genuinely new feature your combined working copy didn't have yet: when a beat's best-matching clip is too short to fill its narration, instead of just awkwardly freezing on one frame, it **splices in a second clip** to fill the gap — shown in the UI as a "+1 spliced" tag.

This wasn't a small copy-paste — it touched the whole stack:
- `build_timeline.py` and `render_video.py` — ported wholesale (verified byte-identical elsewhere first, so nothing of yours was overwritten)
- `server.py` — hand-merged rather than copied, so your "AI thinking" progress feature wasn't lost in the process
- The frontend (`types.ts`, the Program Monitor, the Timeline) — updated to understand the new per-shot data shape

Net effect: your working copy now has *both* your recent editor work *and* your colleague's splicing feature, without either side's work being clobbered.

---

## Part 2: How to Actually Score "Is This a Good Video"

The honest answer: there's no single number today, but there's a clean way to build one, in three layers.

**Layer 1 — Local score (per-shot match quality).** This one's free — it already exists. Every candidate clip already has a CLIP similarity score against its beat's description. The "local score" for the whole video is just the average of whichever clip was actually used per beat.

**Layer 2 — Transition score (does shot A flow into shot B).** Compare the last frame of one clip to the first frame of the next using the same CLIP embeddings (or something cheaper like average color/brightness) — a big jump signals a jarring cut. Combine with the beat's mood tag: an abrupt mood swing isn't automatically bad (the story might want it), but an *unplanned* one is a red flag.

**Layer 3 — Global score.** A simple weighted formula:
```
Global Score = (w1 × Local Score) + (w2 × Transition Score)
             − (w3 × Duration-Mismatch Penalty) − (w4 × Repetition Penalty)
```
The weights don't need to be guessed — rate ~20-30 real generated videos by hand, then find the weights that make the formula agree with human ratings. Redo occasionally as the pipeline changes.

**The best signal you're not using yet, and it's already free:** the editor already tracks whether a user kept the AI's auto-pick or manually swapped it for a different candidate. That override rate — "how often did a real person disagree with the AI's choice" — is a better real-world quality signal than any formula, and the data's already sitting there. Worth logging it over time.

**On optimizing this, not just measuring it:** picking the best clip per beat while caring how it flows into its neighbors is the exact same shape of problem as finding the best route on a map (or how speech recognition picks the most likely sentence) — a shortest-path problem. With only ~5 candidates per beat, this is solvable exactly and instantly, and it would double as the scoring engine and a faster, deterministic replacement for (or backup to) the current LLM-based coherence reranker.

**What's already rigorously done:** the retrieval method itself (CLIP vs. keyword-tagging vs. object detection) was already benchmarked properly — CLIP with 3-frame pooling beat the alternatives by 6-8x on recall, documented in `docs/indexing_smoketest_findings.md`. That part doesn't need revisiting.

---

## Part 3: Path to Public / Open Source

Already substantially underway — here's exactly where things stand:

1. **A clean public-ready copy exists**: `narrative-video-studio/`, stripped of `venv/`, `node_modules/`, `data/`, `output/`, `.env` — none of which belong in a public repo (too large, regenerable, or secret).
2. **`.gitignore` and `LICENSE` (MIT)** are written and in place.
3. **`.env.example`** exists, so a stranger cloning the repo knows exactly which keys they need (`OPENROUTER_API_KEY`, `VSPD_SHOTS_DIR`, optional `PEXELS_API_KEY`) without ever seeing a real one.
4. **README rewritten for a stranger**, not for you — a real numbered "clone → get your own API key → build the index → run it" walkthrough, plus an explicit note on *why* nothing is bundled (so no one runs up charges on your key, and no one needs to download gigabytes of video just to try the app).
5. **Internal working notes kept out of the public repo** on purpose: `WHATS_NEW.md`, `PROJECT_STATUS.md`, and this kind of meeting doc are useful to keep for yourselves but read as rough personal notes, not documentation — they're gitignored, not deleted.
6. **`git init` done, everything staged — nothing committed yet.** That last step is deliberately still yours to trigger.

**Still ahead:**
- Make the first commit, push to a real GitHub repo.
- **Desktop app, without any hosting cost to you:** wrap the frontend in Tauri (lighter than Electron), bundle the Python backend as a background process users never see, and — critically — keep the LLM calls exactly as they are today but have each user supply *their own* OpenRouter key (bring-your-own-key). That's the one thing that keeps this genuinely free to publish: hosting costs $0 because it all runs on the user's machine, and API costs are never yours to pay for someone else's usage.
- **Distribution**: GitHub Releases (free hosting for the built installers) + GitHub Actions (free, automated builds for Mac/Windows/Linux from one trigger) — no infrastructure to manage.
- One honest trade-off to accept: without paying for a code-signing certificate, users will see a one-time "unknown developer" warning on install. Totally normal for free open-source apps, not a sign anything's broken.
