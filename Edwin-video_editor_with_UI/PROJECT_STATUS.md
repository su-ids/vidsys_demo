# What I've done so far (plain-language summary)

This is my own write-up of what I've built over the last couple of days, in simple terms — what it does, what I found broken or limited along the way, and what I think could be improved next.

---

## The quick version

I built a system where you type a story, and it:
1. Splits it into scenes.
2. Finds real video clips that match each scene.
3. Puts them in order.
4. Adds a computer voice reading my story out loud.
5. Combines everything into one video.

Then I get a professional-style video editor (like DaVinci Resolve or Premiere) to fix anything I don't like before the final video gets made.

---

## What I built

### 1. The editor itself
I built a three-panel screen: a **Bin** (library of candidate clips for each scene), a **Sequence** (the timeline — I can drag clips to reorder, right-click for options), and a **Viewer** (the preview screen). I can swap clips, remove scenes, add them back, drag clips straight from the Bin onto the Sequence, and download the finished video.

### 2. Two video libraries searched together
The system I started from only had one library — nature/wildlife documentary footage (~19,600 clips). I added a second, smaller library of everyday human/city footage (~289 clips, from Pexels), because the first library has zero people or cities in it. I set it up so the system automatically checks both libraries for every scene and uses whichever has the better match — I never have to pick manually.

### 3. Smarter voice narration
Originally, the computer voice read a short AI-written summary of each scene. I changed it so it now reads my **actual story, word for word**, split into the exact matching pieces per scene — so the video's soundtrack is a faithful reading of what I actually typed, not a paraphrase.

### 4. A smarter search system (my teammate's work, which I merged in)
My teammate independently upgraded the way the system searches for clips — from "just search for these words" to a more structured system that can also filter by things like time of day, whether it's a close-up or wide shot, and what objects are in frame, and automatically retries with a looser search if the strict version comes up empty. I merged this into my own project.

### 5. Merging two people's work into one project
My teammate and I were independently improving this project's search/video-generation logic at the same time. I went through both versions carefully and combined them into one working copy — see "Constraints" below for what that setup means for me going forward.

---

## Real problems I found and fixed along the way

I didn't plan these — I found them while testing, and I think they're worth writing down because similar issues could come back:

- **Editing the sequence could silently undo my earlier edits.** If I removed a scene, then edited a *different* scene, the removed one would quietly reappear. I fixed this — edits to one scene no longer affect others.
- **The preview screen could get "stuck."** After I rendered a new video, the screen would sometimes keep showing an old preview instead of the finished result, making it look like nothing happened even though the video was actually built correctly. I fixed this.
- **The whole program stopped working after a software update.** The Python environment this runs in was built on top of another program (Anaconda) that I later removed from my computer, which broke everything that runs in the background — even though the main screen still loaded fine, which made it look deceptively OK at first. I fixed it by rebuilding the environment.
- **"Failed to fetch" errors in my browser.** I found this usually means either my browser is pointed at an old/dead web address, or a security setting (CORS) is blocking the connection. I fixed it by loosening that setting to accept a couple of common address variations.
- **Wrong or unrelated clips showing up** (see below — this is a limitation I ran into, not a bug I could just "fix" outright).

---

## Constraints I'm working within right now

- **My second video library (Pexels) is small.** ~289 clips isn't much when a story could be about almost anything involving people. When neither library has a real match for a scene, the system doesn't leave it blank — it picks its *closest available guess*, which can be visibly wrong. Real example I caught while testing: a scene about "a woman glancing at a grey sky in a crowd" had no real match in either library, so the system's best guess was a clip of **penguins** — because the overcast sky and a loosely crowd-like grouping of animals looked similar enough to the AI, even though the actual subject is completely unrelated.
- **There's no "I don't know" option.** The matching AI (CLIP) always returns its top-scoring guess, even when that guess is genuinely bad. I've learned a confident-looking score doesn't necessarily mean a correct match.
- **My two combined project folders share the same underlying video data.** To avoid re-processing ~20,000 videos from scratch (which took several hours the first time), I set up my new combined project folder to *link to* rather than *copy* the original video library and Python setup. This means changes to that shared data affect both of my folders — it saved me a lot of time, but it's worth remembering if I ever expect them to be fully independent.
- **No login or security on my shareable link.** When I share this out via a temporary public link, anyone with that link can use it — including running up real usage costs on my API keys.
- **Only one story can be "in progress" at a time.** I don't currently have a way to save multiple projects and come back to them later — starting a new story replaces whatever was there before (my rendered videos themselves are saved as files, but the editable project state is not).

---

## Possible improvements I'm considering

Roughly in the order I'd tackle them, based on value vs. effort:

1. **Show a warning before rendering when a match is weak.** My system already knows which library each clip came from and roughly how confident the match is — I just haven't surfaced that on screen yet. Adding something like a small "weak match" badge on a scene would let me catch a "penguin" situation before wasting time rendering, instead of discovering it in the finished video.
2. **Grow my second (Pexels) video library**, especially with clips aimed at the kinds of scenes that came up short during my testing (people, everyday settings, specific actions/expressions) — this is the most direct fix for the "no real match available" problem.
3. **Show real thumbnail images** for clips instead of loading the actual video file just to preview it (would make my Bin feel faster).
4. **Show step-by-step progress while generating** ("Reading your story… Finding clips… Checking flow… Building video…") instead of one generic loading spinner — wouldn't make it faster, but would make the wait feel less like it's stuck.
5. **Let me save and reload multiple stories/projects** instead of only ever having one "in progress" at a time.
6. **Add basic login/access control** before I share the tool more widely, so it isn't wide open to anyone with the link.
7. **A permanent web address** instead of a temporary link that stops working whenever my demo server restarts.
