"""FastAPI backend for the DaVinci-style editing UI (frontend/).

Wraps the same pipeline scripts app.py uses, the same way: each step runs as
its own subprocess (never imported in-process -- build_index.py in particular
pulls in faiss, which segfaults if loaded alongside torch/transformers in the
same process). This also means the API always reflects whatever the actual
CLI scripts do, instead of drifting out of sync with a second copy of the
logic.

Run with: uvicorn src.server:app --reload --port 8000 (from the repo root)
If frontend/dist exists (npm run build), the editor is also served at /, so
the double-click launchers only need this one process.
"""
import difflib
import json
import os
import random
import subprocess
import sys
from pathlib import Path

from dotenv import load_dotenv
from fastapi import FastAPI, HTTPException, UploadFile, Form
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel

sys.path.insert(0, str(Path(__file__).parent))
from build_timeline import (  # noqa: E402 -- needs sys.path set first
    MIN_SHOT_DURATION,
    pick_transition,
    generate_narration,
    get_audio_duration,
    select_and_trim,
)
from renarrate_beats import renarrate  # noqa: E402 -- needs sys.path set first

BASE_DIR = Path(__file__).parent.parent
DATA_DIR = BASE_DIR / "data"
OUTPUT_DIR = BASE_DIR / "output"
OUTPUT_DIR.mkdir(exist_ok=True)
CLIPS_DIR = DATA_DIR / "clips_raw"
AUDIO_TRACKS_DIR = DATA_DIR / "audio_tracks"
AUDIO_TRACKS_DIR.mkdir(parents=True, exist_ok=True)
MAX_AUDIO_TRACKS = 8
VIDEO_TRACKS_DIR = DATA_DIR / "video_tracks"
VIDEO_TRACKS_DIR.mkdir(parents=True, exist_ok=True)
MAX_VIDEO_TRACKS = 8
MIN_OPACITY = 0.0
MAX_OPACITY = 100.0


def resolve_clip_path(filename: str) -> Path:
    """Same fallback as render_video.py's resolve_clip_path, but re-reads
    VSPD_SHOTS_DIR from .env on every call instead of caching it at import
    time -- this server process stays alive across .env edits (the
    subprocess-per-step scripts don't have this problem since each one is a
    fresh process that reloads .env)."""
    local = CLIPS_DIR / filename
    if local.exists():
        return local
    load_dotenv(override=True)
    vspd_dir = os.environ.get("VSPD_SHOTS_DIR")
    if vspd_dir:
        external = Path(vspd_dir) / filename
        if external.exists():
            return external
    return local

BEATS_JSON = DATA_DIR / "beats.json"
CANDIDATES_JSON = DATA_DIR / "candidates.json"
TIMELINE_JSON = DATA_DIR / "timeline.json"
FINAL_VIDEO = OUTPUT_DIR / "final_video.mp4"
EXAMPLE_NARRATIVES_JSON = DATA_DIR / "example_narratives.json"
EXAMPLES_SHOWN = 6  # how many of the saved pool to show per page load -- same
                    # convention as app.py's load_example_narratives()

PYTHON = sys.executable

app = FastAPI(title="Narrative Video Synthesis API")
app.add_middleware(
    CORSMiddleware,
    # "localhost" and "127.0.0.1" are different origins to a browser -- allow
    # both so the UI doesn't silently fail (as a generic "Failed to fetch",
    # with no other detail, by browser design) if the tab ends up on one but
    # the backend only expects the other.
    allow_origins=["http://localhost:5173", "http://127.0.0.1:5173"],
    allow_methods=["*"],
    allow_headers=["*"],
)


def run_step(script_name, arg=None):
    cmd = [PYTHON, str(BASE_DIR / "src" / script_name)]
    if arg is not None:
        cmd.append(arg)
    result = subprocess.run(cmd, cwd=str(BASE_DIR), capture_output=True, text=True)
    return result.stdout, result.stderr, result.returncode


def load_json(path):
    if not path.exists():
        return None
    with open(path) as f:
        return json.load(f)


# In-memory only -- single-user local dev server, no need to persist across
# restarts. Polled by the frontend (GET /api/progress) while a /pipeline/run
# call is in flight, so the UI can show which real stage is running instead
# of a generic spinner. Always reset to None in a finally, so a failed step
# (raises HTTPException mid-pipeline) doesn't leave a stale stage behind for
# the next poll.
_pipeline_progress = {"stage": None}


def set_stage(stage):
    _pipeline_progress["stage"] = stage


def _narrative_coherence(timeline):
    """For each shot currently in the sequence, compares its narrative_excerpt
    (which reorder_timeline's _renarrate_shots may have reworded, see above)
    against the ORIGINAL excerpt plan_beats.py wrote for that beat_id in
    beats.json -- beats.json is never touched after generation, so it's a
    stable baseline. Word-level diff (difflib) gives two bands: beat-level
    (how much of the beat's wording changed, 'level') and word-level (which
    specific words changed, 'words') -- lets the UI show at a glance how far
    a reorder's rewrite drifted from the original wording, per beat."""
    if timeline is None:
        return []

    beats_data = load_json(BEATS_JSON)
    original_by_id = {
        b["beat_id"]: b.get("narrative_excerpt", "") for b in beats_data.get("beats", [])
    } if beats_data else {}

    result = []
    for shot in timeline["shots"]:
        beat_id = shot["beat_id"]
        original = original_by_id.get(beat_id, "")
        current = shot.get("narrative_excerpt", "")

        original_words = original.split()
        current_words = current.split()
        matcher = difflib.SequenceMatcher(None, original_words, current_words)

        words = []
        for tag, _i1, _i2, j1, j2 in matcher.get_opcodes():
            for w in current_words[j1:j2]:
                words.append({"text": w, "changed": tag != "equal"})

        changed_count = sum(1 for w in words if w["changed"])
        divergence = round(changed_count / len(words), 3) if words else 0.0
        level = (
            "none" if divergence == 0
            else "low" if divergence < 0.34
            else "medium" if divergence < 0.67
            else "high"
        )

        result.append({
            "beat_id": beat_id,
            "original_excerpt": original,
            "current_excerpt": current,
            "divergence": divergence,
            "level": level,
            "words": words,
        })
    return result


def build_state():
    video_stale = None
    if TIMELINE_JSON.exists() and FINAL_VIDEO.exists():
        video_stale = TIMELINE_JSON.stat().st_mtime > FINAL_VIDEO.stat().st_mtime
    elif TIMELINE_JSON.exists():
        video_stale = True

    candidates = load_json(CANDIDATES_JSON)
    if candidates is not None:
        for beat in candidates.get("beats", []):
            auto_shot_id = beat.get("auto_shot_id")
            current = beat.get("candidates") or [None]
            current_shot_id = current[0].get("shot_id") if current[0] else None
            beat["is_override"] = auto_shot_id is not None and current_shot_id != auto_shot_id

    timeline = load_json(TIMELINE_JSON)

    return {
        "beats": load_json(BEATS_JSON),
        "candidates": candidates,
        "timeline": timeline,
        "narrativeCoherence": _narrative_coherence(timeline),
        "hasVideo": FINAL_VIDEO.exists(),
        "videoStale": video_stale,
        # Lets the frontend cache-bust the video URL after a re-render --
        # without this, the browser can keep showing the previous render
        # since /api/media/final is otherwise always the same URL.
        "finalVideoVersion": int(FINAL_VIDEO.stat().st_mtime) if FINAL_VIDEO.exists() else None,
    }


@app.get("/api/state")
def get_state():
    return build_state()


@app.get("/api/progress")
def get_progress():
    return {"stage": _pipeline_progress["stage"]}


@app.get("/api/example-narratives")
def get_example_narratives():
    """Static content (on-ramp suggestions, generated once by
    generate_example_narratives.py) -- not part of the per-session pipeline
    state, so this is safe to fetch on page load unlike /api/state.

    generate_example_narratives.py saves a large pool (100 by default); a
    different random EXAMPLES_SHOWN of them is picked on every request, same
    as app.py's load_example_narratives(), so the frontend's on-ramp chips
    don't show the same fixed set (or, without this, ALL 100 of them) on
    every page load."""
    data = load_json(EXAMPLE_NARRATIVES_JSON)
    narratives = data.get("narratives", []) if data else []
    return {"narratives": random.sample(narratives, k=min(EXAMPLES_SHOWN, len(narratives)))}


class RunPipelineRequest(BaseModel):
    narrative: str
    use_rerank: bool = True
    use_owlv2: bool = False


@app.post("/api/pipeline/run")
def run_pipeline(req: RunPipelineRequest):
    if not req.narrative.strip():
        raise HTTPException(400, "Narrative is required.")

    try:
        set_stage("planning")
        _, err, code = run_step("plan_beats.py", req.narrative)
        if code != 0:
            raise HTTPException(500, f"Plan step failed:\n{err}")

        set_stage("retrieving")
        _, err, code = run_step("retrieve_clips.py")
        if code != 0:
            raise HTTPException(500, f"Retrieve step failed:\n{err}")

        if req.use_rerank:
            set_stage("reranking")
            _, err, code = run_step("rerank_coherence.py")
            if code != 0:
                raise HTTPException(500, f"Rerank step failed:\n{err}")

        set_stage("timeline")
        _, err, code = run_step("build_timeline.py")
        if code != 0:
            raise HTTPException(500, f"Timeline step failed:\n{err}")

        if req.use_owlv2:
            # Slow (~65s/shot) -- off by default, opt-in via the UI checkbox.
            # Doesn't affect the sequence itself, just writes verification.json.
            set_stage("verifying")
            _, err, code = run_step("verify_objects_owlv2.py")
            if code != 0:
                raise HTTPException(500, f"OWLv2 verification failed:\n{err}")

        # Freeze each beat's algorithmic pick as auto_shot_id so later manual
        # overrides (via /select) can be told apart from it and reverted (via
        # /reset). Stamped once here, right after the real pipeline (CLIP
        # retrieval + optional LLM coherence rerank) has made its choice --
        # never touched again for this generation.
        data = load_json(CANDIDATES_JSON)
        if data is not None:
            for beat in data.get("beats", []):
                candidates = beat.get("candidates") or []
                beat["auto_shot_id"] = candidates[0]["shot_id"] if candidates else None
            with open(CANDIDATES_JSON, "w") as f:
                json.dump(data, f, indent=2)

        return build_state()
    finally:
        set_stage(None)


def _recompute_cursors(shots):
    """Walks a shots list in order and sets timeline_in/timeline_out from a
    running cursor. Shared by every mutation below so the sequence's timing
    always stays internally consistent no matter which one changed it."""
    cursor = 0.0
    for shot in shots:
        duration = shot["duration"]
        shot["timeline_in"] = round(cursor, 3)
        shot["timeline_out"] = round(cursor + duration, 3)
        cursor += duration
    return round(cursor, 2)


def _save_timeline(timeline, shots):
    timeline["shots"] = shots
    timeline["shot_count"] = len(shots)
    timeline["total_duration"] = _recompute_cursors(shots)
    with open(TIMELINE_JSON, "w") as f:
        json.dump(timeline, f, indent=2)


def _trim_to_target(start_sec, end_sec, target_duration):
    """Same per-candidate trim rule as build_timeline.py's select_and_trim
    (trim down to the target if there's enough footage, otherwise use
    everything available), applied to a single already-chosen candidate
    instead of searching a candidate list."""
    available = end_sec - start_sec
    duration = min(target_duration, available) if target_duration else available
    return round(start_sec, 3), round(start_sec + duration, 3)


def _make_segment(candidate, source_in, source_out):
    """Same segment shape as build_timeline.py's _segment() helper. Every
    mutation below (manual select/reset, narration tuning, renarrate, add)
    always resolves to exactly ONE segment on the user's chosen/primary
    candidate -- multi-segment shots (a beat spliced across two clips) only
    ever come from build_timeline.py's own tier-3 fallback on a full
    pipeline run or an /add of a beat that still needs it. A manual "Use
    this clip" is a deliberate single choice; re-splicing it against a new
    duration would fight that choice instead of honoring it."""
    return {
        "clip": candidate["source_file"],
        "source_in": source_in,
        "source_out": source_out,
        "duration": round(source_out - source_in, 3),
        "score": candidate["score"],
    }


def _assign_shot(data, beat, candidate):
    """Move `candidate` to the front of beat's candidate list -- build_timeline.py
    (and /add below) always pick the first eligible candidate per beat, same
    convention used by rerank_coherence.py's LLM-choice reordering.

    Does NOT rebuild timeline.json from beats.json -- an earlier version of
    this called build_timeline.py here, which regenerates every beat's shot
    from scratch and silently resurrected any beat previously removed via
    /remove. Instead, if this beat currently has a shot in the sequence,
    update it in place; if it doesn't, leave the sequence alone (a later
    /add will pick up the new front-of-list candidate).

    Reuses the shot's already-known target_duration (set once, from real
    per-beat narration, the first time this beat was added to the sequence)
    rather than generating narration again -- the beat's narration doesn't
    change just because a different clip now fills the same slot, so there's
    no need for a new TTS call on every manual "Use" click."""
    candidates = beat["candidates"]
    match_idx = next((i for i, c in enumerate(candidates) if c["source_file"] == candidate["source_file"]), None)
    chosen = candidates.pop(match_idx)
    candidates.insert(0, chosen)

    with open(CANDIDATES_JSON, "w") as f:
        json.dump(data, f, indent=2)

    timeline = load_json(TIMELINE_JSON)
    if timeline is None:
        return

    shots = timeline["shots"]
    idx = next((i for i, s in enumerate(shots) if s["beat_id"] == beat["beat_id"]), None)
    if idx is None:
        return  # beat isn't in the sequence -- nothing to update here

    target_duration = shots[idx].get("target_duration")
    source_in, source_out = _trim_to_target(chosen["start_sec"], chosen["end_sec"], target_duration)
    segment = _make_segment(chosen, source_in, source_out)
    shots[idx] = {
        **shots[idx],
        "segments": [segment],
        "duration": segment["duration"],
    }
    _save_timeline(timeline, shots)


class SelectClipRequest(BaseModel):
    source_file: str


@app.post("/api/beats/{beat_id}/select")
def select_clip(beat_id: int, req: SelectClipRequest):
    data = load_json(CANDIDATES_JSON)
    if data is None:
        raise HTTPException(400, "Run the pipeline first.")

    beats = data["beats"]
    beat = next((b for b in beats if b["beat_id"] == beat_id), None)
    if beat is None:
        raise HTTPException(404, f"Beat {beat_id} not found.")

    candidates = beat.get("candidates", [])
    match = next((c for c in candidates if c["source_file"] == req.source_file), None)
    if match is None:
        raise HTTPException(404, f"Could not find {req.source_file} in beat {beat_id}'s candidates.")

    _assign_shot(data, beat, match)

    return build_state()


@app.post("/api/beats/{beat_id}/reset")
def reset_clip(beat_id: int):
    data = load_json(CANDIDATES_JSON)
    if data is None:
        raise HTTPException(400, "Run the pipeline first.")

    beats = data["beats"]
    beat = next((b for b in beats if b["beat_id"] == beat_id), None)
    if beat is None:
        raise HTTPException(404, f"Beat {beat_id} not found.")

    auto_shot_id = beat.get("auto_shot_id")
    if auto_shot_id is None:
        raise HTTPException(400, f"Beat {beat_id} has no recorded auto-pick -- regenerate to get one.")

    candidates = beat.get("candidates", [])
    match = next((c for c in candidates if c["shot_id"] == auto_shot_id), None)
    if match is None:
        raise HTTPException(404, f"Beat {beat_id}'s auto-pick ({auto_shot_id}) is no longer in its candidate list.")

    _assign_shot(data, beat, match)

    return build_state()


MIN_NARRATION_SPEED = 0.5
MAX_NARRATION_SPEED = 2.0  # ffmpeg's atempo filter only covers 0.5-2.0 in one pass
MIN_NARRATION_VOLUME_DB = -30.0
MAX_NARRATION_VOLUME_DB = 20.0


class NarrationTuneRequest(BaseModel):
    speed: float = 1.0
    volume_db: float = 0.0


@app.post("/api/beats/{beat_id}/narration-tune")
def tune_narration(beat_id: int, req: NarrationTuneRequest):
    """Sets playback speed/volume for a beat's narration. Doesn't touch the
    underlying TTS audio file -- render_video.py applies atempo/volume as
    ffmpeg audio filters at mux time (see mux_beat). Speed changes how long
    the narration plays for, so the beat's shot gets re-trimmed here to the
    new duration, same as _renarrate_shots does after a reorder."""
    speed = min(max(req.speed, MIN_NARRATION_SPEED), MAX_NARRATION_SPEED)
    volume_db = min(max(req.volume_db, MIN_NARRATION_VOLUME_DB), MAX_NARRATION_VOLUME_DB)

    timeline = load_json(TIMELINE_JSON)
    if timeline is None:
        raise HTTPException(400, "Run the pipeline first.")

    shots = timeline["shots"]
    shot = next((s for s in shots if s["beat_id"] == beat_id), None)
    if shot is None:
        raise HTTPException(404, f"Beat {beat_id} is not in the sequence.")

    narration_path = Path(shot["narration_path"]) if shot.get("narration_path") else None
    if narration_path is None or not narration_path.exists():
        raise HTTPException(400, f"Beat {beat_id} has no narration audio to tune.")

    base_duration = get_audio_duration(narration_path)  # the untouched TTS file's own duration
    target_duration = round(base_duration / speed, 3)

    # Re-tuning always collapses this shot to a single re-trimmed segment on
    # its primary clip (see _make_segment's docstring) -- a speed change
    # means a new target_duration, so it's re-derived from the original
    # candidate rather than trying to rescale an existing splice in place.
    primary_clip = shot["segments"][0]["clip"]
    candidates_data = load_json(CANDIDATES_JSON)
    beat = next((b for b in candidates_data["beats"] if b["beat_id"] == beat_id), None) if candidates_data else None
    candidate = next(
        (c for c in beat.get("candidates", []) if c["source_file"] == primary_clip), None
    ) if beat else None

    if candidate is not None:
        source_in, source_out = _trim_to_target(candidate["start_sec"], candidate["end_sec"], target_duration)
        segment = _make_segment(candidate, source_in, source_out)
    else:
        seg = shot["segments"][0]
        source_in = seg["source_in"]
        source_out = min(source_in + target_duration, seg["source_out"])
        segment = {**seg, "source_out": round(source_out, 3), "duration": round(source_out - source_in, 3)}

    shot["narration_speed"] = round(speed, 3)
    shot["narration_volume_db"] = round(volume_db, 1)
    shot["target_duration"] = target_duration
    shot["segments"] = [segment]
    shot["duration"] = segment["duration"]

    _save_timeline(timeline, shots)

    return build_state()


class ReorderRequest(BaseModel):
    order: list[int]


def _renarrate_shots(shots):
    """After a manual reorder, each shot's narration is still the original
    verbatim excerpt written for its old position (see plan_beats.py) -- read
    back-to-back in the new order it would narrate the story out of sequence.
    Ask the LLM to lightly re-word each excerpt so they read as one coherent
    narration in this new order, then regenerate any changed excerpt's TTS
    audio and re-trim its shot to the new narration length (reusing the same
    candidate clip, same convention as _assign_shot)."""
    excerpts = [s.get("narrative_excerpt", s.get("description", "")) for s in shots]
    rewritten = renarrate(excerpts)

    candidates_data = load_json(CANDIDATES_JSON)
    beats_by_id = {b["beat_id"]: b for b in candidates_data["beats"]} if candidates_data else {}

    for shot, new_excerpt in zip(shots, rewritten):
        if new_excerpt == shot.get("narrative_excerpt"):
            continue

        shot["narrative_excerpt"] = new_excerpt
        narration_path = generate_narration(new_excerpt, shot["beat_id"])
        target_duration = get_audio_duration(narration_path)
        shot["narration_path"] = str(narration_path)
        shot["target_duration"] = round(target_duration, 3)

        # Same collapse-to-single-segment reasoning as tune_narration above.
        primary_clip = shot["segments"][0]["clip"]
        beat = beats_by_id.get(shot["beat_id"])
        candidate = next(
            (c for c in beat.get("candidates", []) if c["source_file"] == primary_clip),
            None,
        ) if beat else None

        if candidate is not None:
            source_in, source_out = _trim_to_target(candidate["start_sec"], candidate["end_sec"], target_duration)
            segment = _make_segment(candidate, source_in, source_out)
        else:
            # Original candidate list unavailable (or this clip is no longer
            # in it) -- best effort: keep the existing source_in and just cap
            # to whatever footage was already trimmed for this shot rather
            # than growing past footage we haven't verified exists.
            seg = shot["segments"][0]
            source_in = seg["source_in"]
            source_out = min(seg["source_out"], source_in + target_duration)
            segment = {**seg, "source_out": round(source_out, 3), "duration": round(source_out - source_in, 3)}

        shot["segments"] = [segment]
        shot["duration"] = segment["duration"]


@app.post("/api/timeline/reorder")
def reorder_timeline(req: ReorderRequest):
    """Reorders shots only -- clip, narration text, narration audio, and
    trim all move together as a unit, unchanged. Does NOT reword narration
    for the new order; that's a deliberate, separate action a user opts
    into via /api/timeline/renarrate, not a side effect of moving a clip."""
    timeline = load_json(TIMELINE_JSON)
    if timeline is None:
        raise HTTPException(400, "Run the pipeline first.")

    shots_by_beat = {s["beat_id"]: s for s in timeline["shots"]}
    if set(req.order) != set(shots_by_beat.keys()):
        raise HTTPException(400, "Reorder list must contain exactly the current timeline's beat_ids.")

    reordered = [shots_by_beat[beat_id] for beat_id in req.order]
    _save_timeline(timeline, reordered)

    return build_state()


@app.post("/api/timeline/renarrate")
def renarrate_timeline():
    """Rewords narration to flow for the sequence's CURRENT order -- the
    same _renarrate_shots pass /api/timeline/reorder used to run
    automatically on every reorder. Now a standalone, explicitly-triggered
    action (the Timeline's "Smooth narration" button) instead of a hidden
    side effect of dragging a clip."""
    timeline = load_json(TIMELINE_JSON)
    if timeline is None:
        raise HTTPException(400, "Run the pipeline first.")

    shots = timeline["shots"]
    _renarrate_shots(shots)
    _save_timeline(timeline, shots)

    return build_state()


@app.post("/api/beats/{beat_id}/remove")
def remove_from_sequence(beat_id: int):
    timeline = load_json(TIMELINE_JSON)
    if timeline is None:
        raise HTTPException(400, "Run the pipeline first.")

    shots = [s for s in timeline["shots"] if s["beat_id"] != beat_id]
    if len(shots) == len(timeline["shots"]):
        raise HTTPException(404, f"Beat {beat_id} is not in the sequence.")

    _save_timeline(timeline, shots)

    return build_state()


@app.post("/api/beats/{beat_id}/add")
def add_to_sequence(beat_id: int):
    candidates_data = load_json(CANDIDATES_JSON)
    timeline = load_json(TIMELINE_JSON)
    if candidates_data is None or timeline is None:
        raise HTTPException(400, "Run the pipeline first.")

    beat = next((b for b in candidates_data["beats"] if b["beat_id"] == beat_id), None)
    if beat is None:
        raise HTTPException(404, f"Beat {beat_id} not found.")

    if any(s["beat_id"] == beat_id for s in timeline["shots"]):
        raise HTTPException(400, f"Beat {beat_id} is already in the sequence.")

    # This beat has no shot yet, so (unlike _assign_shot) there's no
    # existing target_duration to reuse -- generate its real narration and
    # measure it, exactly like a normal Generate run does for every beat.
    excerpt = beat.get("narrative_excerpt", beat["description"])
    narration_path = generate_narration(excerpt, beat_id)
    target_duration = get_audio_duration(narration_path)

    # Same three-tier selection build_timeline.py's main() runs for every
    # beat on a full pipeline run -- may return 2 segments if this beat's
    # best candidate is short enough to need a spliced-in filler clip.
    segments = select_and_trim(beat.get("candidates", []), target_duration)
    if not segments:
        raise HTTPException(400, f"Beat {beat_id} has no candidate long enough to add (>= {MIN_SHOT_DURATION}s).")

    duration = round(sum(s["duration"] for s in segments), 3)
    mood = beat.get("mood", "neutral")
    transition = pick_transition(mood)
    if duration < target_duration - 0.05:
        # Same freeze-extend-will-follow override build_timeline.py's main()
        # applies -- a hard cut out of a held-still frame reads as stuck.
        transition = "dissolve:0.5"

    shot = {
        "beat_id": beat_id,
        "description": beat["description"],
        "narrative_excerpt": excerpt,
        "mood": mood,
        "segments": segments,
        "duration": duration,
        "target_duration": round(target_duration, 3),
        "narration_path": str(narration_path),
        "transition": transition,
    }

    _save_timeline(timeline, timeline["shots"] + [shot])

    return build_state()


@app.post("/api/audio-tracks")
async def add_audio_track(file: UploadFile, start_time: float = Form(0.0), volume_db: float = Form(-15.0)):
    """Adds a background audio track (music/SFX) mixed under the narration
    at render time -- see render_video.py's mix_audio_tracks. Stored inside
    timeline.json's "audio_tracks" list rather than a separate file so
    _save_timeline's read-modify-write (used by every other timeline
    endpoint) carries it along automatically without extra plumbing."""
    timeline = load_json(TIMELINE_JSON)
    if timeline is None:
        raise HTTPException(400, "Run the pipeline first.")

    tracks = timeline.setdefault("audio_tracks", [])
    if len(tracks) >= MAX_AUDIO_TRACKS:
        raise HTTPException(400, f"Max {MAX_AUDIO_TRACKS} audio tracks per project.")

    track_id = max((t["id"] for t in tracks), default=0) + 1
    ext = Path(file.filename or "track.mp3").suffix or ".mp3"
    AUDIO_TRACKS_DIR.mkdir(parents=True, exist_ok=True)  # re-create if removed after startup
    dest = AUDIO_TRACKS_DIR / f"track_{track_id:03d}{ext}"
    with open(dest, "wb") as f:
        f.write(await file.read())

    tracks.append({
        "id": track_id,
        "name": file.filename or dest.name,
        "path": str(dest),
        "duration": round(get_audio_duration(dest), 3),
        "start_time": max(start_time, 0.0),
        "volume_db": min(max(volume_db, MIN_NARRATION_VOLUME_DB), MAX_NARRATION_VOLUME_DB),
        "muted": False,
    })

    with open(TIMELINE_JSON, "w") as f:
        json.dump(timeline, f, indent=2)

    return build_state()


class AudioTrackUpdateRequest(BaseModel):
    start_time: float | None = None
    volume_db: float | None = None
    muted: bool | None = None


@app.patch("/api/audio-tracks/{track_id}")
def update_audio_track(track_id: int, req: AudioTrackUpdateRequest):
    timeline = load_json(TIMELINE_JSON)
    if timeline is None:
        raise HTTPException(400, "Run the pipeline first.")

    tracks = timeline.get("audio_tracks", [])
    track = next((t for t in tracks if t["id"] == track_id), None)
    if track is None:
        raise HTTPException(404, f"Audio track {track_id} not found.")

    if req.start_time is not None:
        track["start_time"] = max(req.start_time, 0.0)
    if req.volume_db is not None:
        track["volume_db"] = min(max(req.volume_db, MIN_NARRATION_VOLUME_DB), MAX_NARRATION_VOLUME_DB)
    if req.muted is not None:
        track["muted"] = req.muted

    with open(TIMELINE_JSON, "w") as f:
        json.dump(timeline, f, indent=2)

    return build_state()


@app.delete("/api/audio-tracks/{track_id}")
def remove_audio_track(track_id: int):
    timeline = load_json(TIMELINE_JSON)
    if timeline is None:
        raise HTTPException(400, "Run the pipeline first.")

    tracks = timeline.get("audio_tracks", [])
    track = next((t for t in tracks if t["id"] == track_id), None)
    if track is None:
        raise HTTPException(404, f"Audio track {track_id} not found.")

    tracks.remove(track)
    path = Path(track["path"])
    if path.exists():
        path.unlink()

    with open(TIMELINE_JSON, "w") as f:
        json.dump(timeline, f, indent=2)

    return build_state()


@app.get("/api/media/audio/{track_id}")
def media_audio(track_id: int):
    timeline = load_json(TIMELINE_JSON)
    if timeline is None:
        raise HTTPException(404, "No timeline.")
    track = next((t for t in timeline.get("audio_tracks", []) if t["id"] == track_id), None)
    if track is None:
        raise HTTPException(404, f"Audio track {track_id} not found.")
    path = Path(track["path"])
    if not path.exists():
        raise HTTPException(404, f"Audio track {track_id}'s file is missing on disk.")
    return FileResponse(path)


@app.post("/api/video-tracks")
async def add_video_track(file: UploadFile, start_time: float = Form(0.0), opacity: float = Form(100.0)):
    """Adds an overlay video track (V2+) composited on top of the base
    beat-driven track at render time -- see render_video.py's
    composite_video_tracks. List order in timeline["video_tracks"] is
    z-order (later = on top); a new track is appended to the end, so it
    defaults to being on top of whatever's already there. Stored inside
    timeline.json for the same reason audio_tracks is: _save_timeline's
    read-modify-write carries it along automatically."""
    timeline = load_json(TIMELINE_JSON)
    if timeline is None:
        raise HTTPException(400, "Run the pipeline first.")

    tracks = timeline.setdefault("video_tracks", [])
    if len(tracks) >= MAX_VIDEO_TRACKS:
        raise HTTPException(400, f"Max {MAX_VIDEO_TRACKS} video tracks per project.")

    track_id = max((t["id"] for t in tracks), default=0) + 1
    ext = Path(file.filename or "track.mp4").suffix or ".mp4"
    VIDEO_TRACKS_DIR.mkdir(parents=True, exist_ok=True)  # re-create if removed after startup
    dest = VIDEO_TRACKS_DIR / f"track_{track_id:03d}{ext}"
    with open(dest, "wb") as f:
        f.write(await file.read())

    tracks.append({
        "id": track_id,
        "name": file.filename or dest.name,
        "path": str(dest),
        # get_audio_duration (from build_timeline.py) is a plain ffprobe
        # `format=duration` read -- container-level, not audio-specific, so
        # it works fine on video files too.
        "duration": round(get_audio_duration(dest), 3),
        "start_time": max(start_time, 0.0),
        "opacity": min(max(opacity, MIN_OPACITY), MAX_OPACITY),
        "hidden": False,
    })

    with open(TIMELINE_JSON, "w") as f:
        json.dump(timeline, f, indent=2)

    return build_state()


class VideoTrackUpdateRequest(BaseModel):
    start_time: float | None = None
    opacity: float | None = None
    hidden: bool | None = None


@app.patch("/api/video-tracks/{track_id}")
def update_video_track(track_id: int, req: VideoTrackUpdateRequest):
    timeline = load_json(TIMELINE_JSON)
    if timeline is None:
        raise HTTPException(400, "Run the pipeline first.")

    tracks = timeline.get("video_tracks", [])
    track = next((t for t in tracks if t["id"] == track_id), None)
    if track is None:
        raise HTTPException(404, f"Video track {track_id} not found.")

    if req.start_time is not None:
        track["start_time"] = max(req.start_time, 0.0)
    if req.opacity is not None:
        track["opacity"] = min(max(req.opacity, MIN_OPACITY), MAX_OPACITY)
    if req.hidden is not None:
        track["hidden"] = req.hidden

    with open(TIMELINE_JSON, "w") as f:
        json.dump(timeline, f, indent=2)

    return build_state()


@app.delete("/api/video-tracks/{track_id}")
def remove_video_track(track_id: int):
    timeline = load_json(TIMELINE_JSON)
    if timeline is None:
        raise HTTPException(400, "Run the pipeline first.")

    tracks = timeline.get("video_tracks", [])
    track = next((t for t in tracks if t["id"] == track_id), None)
    if track is None:
        raise HTTPException(404, f"Video track {track_id} not found.")

    tracks.remove(track)
    path = Path(track["path"])
    if path.exists():
        path.unlink()

    with open(TIMELINE_JSON, "w") as f:
        json.dump(timeline, f, indent=2)

    return build_state()


class VideoTrackReorderRequest(BaseModel):
    order: list[int]


@app.post("/api/video-tracks/reorder")
def reorder_video_tracks(req: VideoTrackReorderRequest):
    """Sets the full z-order (bottom to top) by video track id -- same
    validation convention as /api/timeline/reorder."""
    timeline = load_json(TIMELINE_JSON)
    if timeline is None:
        raise HTTPException(400, "Run the pipeline first.")

    tracks = timeline.get("video_tracks", [])
    tracks_by_id = {t["id"]: t for t in tracks}
    if set(req.order) != set(tracks_by_id.keys()):
        raise HTTPException(400, "Reorder list must contain exactly the current video tracks' ids.")

    timeline["video_tracks"] = [tracks_by_id[track_id] for track_id in req.order]

    with open(TIMELINE_JSON, "w") as f:
        json.dump(timeline, f, indent=2)

    return build_state()


@app.get("/api/media/video-track/{track_id}")
def media_video_track(track_id: int):
    timeline = load_json(TIMELINE_JSON)
    if timeline is None:
        raise HTTPException(404, "No timeline.")
    track = next((t for t in timeline.get("video_tracks", []) if t["id"] == track_id), None)
    if track is None:
        raise HTTPException(404, f"Video track {track_id} not found.")
    path = Path(track["path"])
    if not path.exists():
        raise HTTPException(404, f"Video track {track_id}'s file is missing on disk.")
    return FileResponse(path)


@app.post("/api/render")
def render():
    if not TIMELINE_JSON.exists():
        raise HTTPException(400, "Run the pipeline first.")

    _, err, code = run_step("render_video.py")
    if code != 0:
        raise HTTPException(500, f"Render failed:\n{err}")

    return build_state()


@app.get("/api/media/clip/{filename}")
def media_clip(filename: str):
    path = resolve_clip_path(filename)
    if not path.exists():
        raise HTTPException(404, f"Clip {filename} not found locally or in VSPD_SHOTS_DIR.")
    return FileResponse(path)


@app.get("/api/media/narration/{beat_id}")
def media_narration(beat_id: int):
    """Serves a beat's raw (untouched) narration TTS file, for Live Preview's
    layered playback in the Program Monitor -- see SequenceViewer.tsx's
    LivePlayer. The frontend applies narration_speed as audio.playbackRate
    itself rather than baking it in here, same division of labor as the
    ffmpeg mux in render_video.py."""
    timeline = load_json(TIMELINE_JSON)
    if timeline is None:
        raise HTTPException(404, "No timeline.")
    shot = next((s for s in timeline["shots"] if s["beat_id"] == beat_id), None)
    if shot is None:
        raise HTTPException(404, f"Beat {beat_id} is not in the sequence.")
    narration_path = Path(shot["narration_path"]) if shot.get("narration_path") else None
    if narration_path is None or not narration_path.exists():
        raise HTTPException(404, f"Beat {beat_id} has no narration audio.")
    return FileResponse(narration_path)


@app.get("/api/media/final")
def media_final():
    if not FINAL_VIDEO.exists():
        raise HTTPException(404, "No rendered video yet.")
    return FileResponse(FINAL_VIDEO)


# Serve the built editor (frontend/dist) at / so a single process runs the
# whole app. Mounted last so the /api routes above take precedence.
FRONTEND_DIST = BASE_DIR / "frontend" / "dist"
if FRONTEND_DIST.exists():
    app.mount("/", StaticFiles(directory=FRONTEND_DIST, html=True), name="frontend")
