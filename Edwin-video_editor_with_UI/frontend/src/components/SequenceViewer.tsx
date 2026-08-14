import { useEffect, useRef, useState } from 'react';
import type { AudioTrack, Shot, VideoTrack } from '../types';
import { clipUrl, narrationUrl, audioTrackUrl, videoTrackUrl, finalVideoUrl } from '../api';
import Loader from './Loader';

export interface SeekRequest {
  time: number;
  token: number;
}

interface Props {
  shots: Shot[];
  audioTracks: AudioTrack[];
  videoTracks: VideoTrack[];
  hasVideo: boolean;
  videoStale: boolean | null;
  finalVideoVersion: number | null;
  busy: string | null;
  stageLabel: string | null;
  timelineGeneration: number;
  onPositionChange: (globalPos: number) => void;
  seekRequest: SeekRequest | null;
}

type Mode = 'final' | 'live';
type Slot = 'A' | 'B';

// Same identity string each <video> slot already uses for its `key` prop
// (forces a DOM remount, and a fresh unfired onLoadedMetadata, whenever a
// slot is repointed at a different shot) -- reused as the single source of
// truth for slot-readiness tracking too, so there's no separate boolean to
// remember to reset at every place slotAIndex/slotBIndex changes.
function slotKeyFor(slot: Slot, index: number | null, shots: Shot[]) {
  const s = index !== null ? shots[index] : null;
  return `${slot}-${index}-${s?.segments[0]?.clip ?? 'empty'}`;
}

// HTML5 <audio>.volume tops out at 1.0, so a positive dB boost can't be
// reproduced live -- it just clamps to full volume here. The authoritative
// mix (ffmpeg, at Render) has no such ceiling; this is a preview only.
function dbToLinear(db: number) {
  return Math.min(1, Math.max(0, Math.pow(10, db / 20)));
}

function LivePlayer({
  shots, audioTracks, videoTracks, busy, stageLabel, timelineGeneration, onPositionChange, seekRequest,
}: {
  shots: Shot[];
  audioTracks: AudioTrack[];
  videoTracks: VideoTrack[];
  busy: string | null;
  stageLabel: string | null;
  timelineGeneration: number;
  onPositionChange: (globalPos: number) => void;
  seekRequest: SeekRequest | null;
}) {
  // Double-buffered playback: two <video> elements, A and B. The active one
  // plays and is visible; the inactive one silently preloads and seeks to
  // the *next* shot ahead of time. Reaching the end of a shot just flips
  // which slot is active and calls .play() -- no src change, no reload, no
  // network wait -- instead of the old single-<video>-remounted-per-shot
  // approach, which caused a visible stutter/black-frame at every cut since
  // the browser had to fetch+decode the next clip from a cold start right
  // at the transition. Manual prev/next (transport buttons) still do a hard
  // reset of both slots, since an arbitrary jump can't be preloaded ahead.
  // Scrubbing (seekRequest, driven by the Timeline's playhead) reuses
  // whichever slot already happens to hold the target shot when possible,
  // same idea.
  const videoRefA = useRef<HTMLVideoElement>(null);
  const videoRefB = useRef<HTMLVideoElement>(null);
  const narrationRef = useRef<HTMLAudioElement>(null);
  const trackRefs = useRef<Record<number, HTMLAudioElement | null>>({});
  const overlayVideoRefs = useRef<Record<number, HTMLVideoElement | null>>({});
  // A seek to a shot that isn't already loaded in either slot forces that
  // slot to reload (src/key changes), so onLoadedMetadata -- not the seek
  // function itself -- has to be the one to actually set currentTime once
  // the new source is ready. This carries the target time across that gap.
  const pendingSeekRef = useRef<{ slot: Slot; time: number } | null>(null);
  // Playback-stall fix: advance() used to assume the preloading slot was
  // always ready by the time the playing shot ended, which silently failed
  // (a swallowed play() rejection) whenever the next clip was slower to load
  // than the current shot was long -- freezing playback forever on a
  // different shot each time depending on load timing. These track whether
  // each slot is actually ready (slotReadyKeyRef, keyed the same way as the
  // <video> key prop), whether a slot's clip failed to load entirely
  // (slotErrorKeyRef, so advance() can skip it instead of waiting forever),
  // whether advance() is currently waiting on one of them
  // (pendingAdvanceRef), and whether the current pause was our own
  // freeze-and-wait rather than a real user pause (freezePauseRef).
  const slotReadyKeyRef = useRef<{ A: string | null; B: string | null }>({ A: null, B: null });
  const slotErrorKeyRef = useRef<{ A: string | null; B: string | null }>({ A: null, B: null });
  const pendingAdvanceRef = useRef(false);
  const freezePauseRef = useRef(false);

  const [currentIndex, setCurrentIndex] = useState(0);
  const [activeSlot, setActiveSlot] = useState<Slot>('A');
  const [slotAIndex, setSlotAIndex] = useState<number | null>(0);
  const [slotBIndex, setSlotBIndex] = useState<number | null>(shots.length > 1 ? 1 : null);
  // Starts true: this player has always auto-played as soon as it mounts
  // (see renderVideoSlot's onLoadedMetadata). Starting the state at false
  // while the video was actually about to play made the transport button
  // briefly show the wrong icon, and -- more importantly for scrubbing --
  // any seek logic that keys off isPlaying needs it to reflect reality from
  // frame one, not lag a tick behind the real autoplay.
  const [isPlaying, setIsPlaying] = useState(true);

  // Jump back to the start whenever the sequence itself changes (reorder,
  // add/remove, or a fresh Generate/Update) rather than continuing to play a
  // shot list that no longer matches what's on screen elsewhere.
  //
  // sequenceSignature alone isn't enough: it's just the beat-ID list, and
  // build_timeline.py always numbers beats sequentially from beats.json
  // regardless of content, so an Update that keeps the same beat count
  // produces an identical signature even though every beat's actual clip is
  // now different -- this effect would never re-fire, leaving currentIndex
  // stranded wherever playback happened to be in the OLD sequence, which
  // looked like the new one "skipping" straight to a stale mid-sequence
  // shot. timelineGeneration (bumped in App.tsx only on a real Generate/
  // Update completion, not on manual edits like a candidate swap) closes
  // that gap without touching the beat-ID-based reset reorder/add/remove
  // already rely on.
  const sequenceSignature = shots.map((s) => s.beat_id).join(',');
  useEffect(() => {
    setCurrentIndex(0);
    setActiveSlot('A');
    setSlotAIndex(0);
    setSlotBIndex(shots.length > 1 ? 1 : null);
  }, [sequenceSignature, timelineGeneration]);

  const safeIndex = Math.min(currentIndex, shots.length - 1);

  // Whenever the active slot changes (a cut happened, a manual jump, or a
  // scrub reset both slots), resume/pause according to isPlaying -- for a
  // swap during normal auto-advance, the active video's metadata was
  // already loaded and seeked during its stint as the preloading slot, so
  // play() here resumes essentially instantly. Pausing here (rather than
  // unconditionally playing) matters for scrubbing while paused: moving the
  // playhead shouldn't kick off playback on its own.
  useEffect(() => {
    const activeRef = activeSlot === 'A' ? videoRefA : videoRefB;
    const inactiveRef = activeSlot === 'A' ? videoRefB : videoRefA;
    if (isPlaying) {
      activeRef.current?.play().catch(() => {});
    } else {
      activeRef.current?.pause();
    }
    inactiveRef.current?.pause();
  }, [activeSlot, currentIndex, isPlaying]);

  // Driven by the Timeline's playhead -- jumps to an arbitrary point on the
  // whole-sequence timeline rather than just the next/previous shot.
  function seekToGlobalTime(targetGlobalPos: number) {
    if (shots.length === 0) return;
    // A manual jump supersedes any in-flight auto-advance wait -- without
    // this, a late-resolving wait from before the jump could fire advance()
    // again against a now-stale intent.
    pendingAdvanceRef.current = false;
    freezePauseRef.current = false;
    const totalDuration = shots[shots.length - 1].timeline_out;
    const clamped = Math.max(0, Math.min(totalDuration - 0.001, targetGlobalPos));
    let targetIndex = shots.findIndex((s) => clamped >= s.timeline_in && clamped < s.timeline_out);
    if (targetIndex === -1) targetIndex = shots.length - 1;
    const targetShot = shots[targetIndex];
    // Live Preview always plays segments[0] (the shot's primary/best-matched
    // clip) -- a splice into a filler clip only ever matters at render time
    // (see types.ts's Shot.segments).
    const targetPrimary = targetShot.segments[0];
    const localTime = Math.max(
      targetPrimary.source_in,
      Math.min(targetPrimary.source_out, targetPrimary.source_in + (clamped - targetShot.timeline_in))
    );

    // Reuse whichever slot already holds the target shot (common case: the
    // other slot was already preloading it) rather than always forcing slot
    // A, so a forward scrub within what's already buffered doesn't reload.
    const useSlot: Slot = slotAIndex === targetIndex ? 'A' : slotBIndex === targetIndex ? 'B' : activeSlot;
    const preloadIndex = targetIndex + 1 < shots.length ? targetIndex + 1 : null;
    const targetRef = useSlot === 'A' ? videoRefA : videoRefB;

    pendingSeekRef.current = { slot: useSlot, time: localTime };
    if (targetRef.current && targetRef.current.readyState >= 1) {
      // Metadata's already there (this slot already had the right shot
      // loaded) -- seek immediately, since onLoadedMetadata won't fire
      // again for a src that isn't changing.
      targetRef.current.currentTime = localTime;
      pendingSeekRef.current = null;
    }

    setCurrentIndex(targetIndex);
    setActiveSlot(useSlot);
    if (useSlot === 'A') {
      setSlotAIndex(targetIndex);
      setSlotBIndex(preloadIndex);
    } else {
      setSlotBIndex(targetIndex);
      setSlotAIndex(preloadIndex);
    }

    const localElapsed = localTime - targetPrimary.source_in;
    syncLayers(targetShot.timeline_in + localElapsed, localElapsed, isPlaying, targetShot);
    if (isPlaying) targetRef.current?.play().catch(() => {});
    else targetRef.current?.pause();
  }

  useEffect(() => {
    if (seekRequest) seekToGlobalTime(seekRequest.time);
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [seekRequest?.token]);

  if (shots.length === 0) {
    const isGenerating = busy === 'generate' || busy === 'update';
    return (
      <div className="viewer-stage viewer-empty">
        {isGenerating ? <Loader label={stageLabel ?? 'Waiting on the sequence…'} /> : 'No sequence yet — generate a video first.'}
      </div>
    );
  }

  const shot = shots[safeIndex];

  function goTo(i: number) {
    pendingAdvanceRef.current = false;
    freezePauseRef.current = false;
    const target = Math.max(0, Math.min(shots.length - 1, i));
    setCurrentIndex(target);
    setActiveSlot('A');
    setSlotAIndex(target);
    setSlotBIndex(target + 1 < shots.length ? target + 1 : null);
  }

  // Called when the active slot's video reaches its shot's source_out (or
  // errors out early -- see renderVideoSlot's onError). Flips which slot is
  // active (the other one should already hold the next shot, preloaded
  // ahead of time) and repurposes the slot that just finished playing to
  // start preloading the shot after that.
  //
  // Doesn't just assume the other slot is ready: if its onLoadedMetadata
  // hasn't fired yet (slower clip than the current shot was long), freezes
  // on the current frame and waits -- onLoadedMetadata resolves the wait by
  // calling advance() again once the target is actually ready. This closes
  // the race that used to silently stall playback forever on a different
  // shot each time, depending on load timing (a swallowed play() rejection
  // on a not-ready <video>, with no recovery path).
  function advance() {
    const newActiveSlot: Slot = activeSlot === 'A' ? 'B' : 'A';
    let nextIndex = currentIndex + 1;

    // Skip any shot(s) already known unplayable (their preload errored) --
    // bounded by shots.length so a broken tail can't loop forever.
    while (
      nextIndex < shots.length &&
      slotErrorKeyRef.current[newActiveSlot] === slotKeyFor(newActiveSlot, nextIndex, shots)
    ) {
      nextIndex += 1;
    }

    if (nextIndex >= shots.length) {
      // End of sequence -- no next shot to swap in, so just stop instead of
      // letting the active slot keep playing past its shot's source_out
      // into whatever footage follows in the underlying clip file.
      const ref = activeSlot === 'A' ? videoRefA : videoRefB;
      ref.current?.pause();
      return;
    }

    if (nextIndex !== currentIndex + 1) {
      // Skipped a broken shot -- the slot was only ever asked to preload
      // currentIndex+1, so retarget it to force a fresh load attempt.
      if (newActiveSlot === 'A') setSlotAIndex(nextIndex);
      else setSlotBIndex(nextIndex);
    }

    const targetKey = slotKeyFor(newActiveSlot, nextIndex, shots);
    if (slotReadyKeyRef.current[newActiveSlot] !== targetKey) {
      // Not ready yet -- freeze on the current slot's last valid frame (an
      // honest, recoverable stutter) instead of flipping to a not-ready
      // video, which is what used to fail silently and stall forever.
      if (!pendingAdvanceRef.current) {
        pendingAdvanceRef.current = true;
        freezePauseRef.current = true;
        (activeSlot === 'A' ? videoRefA : videoRefB).current?.pause();
      }
      return;
    }

    pendingAdvanceRef.current = false;
    const preloadIndex = nextIndex + 1 < shots.length ? nextIndex + 1 : null;

    if (activeSlot === 'A') {
      setSlotAIndex(preloadIndex);
    } else {
      setSlotBIndex(preloadIndex);
    }
    setCurrentIndex(nextIndex);
    setActiveSlot(newActiveSlot);
  }

  // Pauses/resumes every layer together: video, this shot's narration, and
  // whichever background tracks currently fall inside their [start_time,
  // start_time+duration) window. Sync here is "good enough for scrubbing a
  // rough cut" -- separately-loading <video>/<audio> elements can't be
  // frame-locked from the browser without Web Audio API scheduling. The
  // Render button's ffmpeg mux/mix is the accurate, authoritative version.
  //
  // localElapsed is real seconds elapsed since this shot's video started
  // (v.currentTime - shot.source_in). Measured in a real browser: the
  // narration mp3 is much smaller than the clip video, so it reliably
  // reaches `playing` well before the video does -- without resyncing here,
  // narration free-runs ahead by however long the video took to catch up
  // (observed ~1.5s) and never corrects, since play()/pause() alone only
  // fixes transport state, not position. forShot defaults to the render's
  // current shot, but seekToGlobalTime calls this before that re-render
  // lands, so it passes the target shot explicitly.
  function syncLayers(globalPos: number, localElapsed: number, playing: boolean, forShot: Shot = shot) {
    onPositionChange(globalPos);

    const narration = narrationRef.current;
    if (narration) {
      const targetNarrationTime = Math.max(0, localElapsed * (forShot.narration_speed ?? 1));
      if (Math.abs(narration.currentTime - targetNarrationTime) > 0.35) {
        narration.currentTime = targetNarrationTime;
      }
      if (playing) {
        if (narration.paused) narration.play().catch(() => {});
      } else if (!narration.paused) {
        narration.pause();
      }
    }

    audioTracks.forEach((track) => {
      const el = trackRefs.current[track.id];
      if (!el) return;
      const active = playing && !track.muted && globalPos >= track.start_time && globalPos < track.start_time + track.duration;
      el.volume = dbToLinear(track.volume_db);
      if (active) {
        const target = globalPos - track.start_time;
        if (Math.abs(el.currentTime - target) > 0.35) el.currentTime = target;
        if (el.paused) el.play().catch(() => {});
      } else if (!el.paused) {
        el.pause();
      }
    });

    // Overlay video tracks: unlike audio, pause() alone doesn't hide a
    // video -- a paused <video> keeps painting its last decoded frame, so
    // outside the active window it would visibly "stick" showing a frozen
    // frame. Toggling opacity is load-bearing here, not cosmetic, and is
    // set imperatively (like volume/currentTime above) to avoid a
    // re-render on every timeupdate tick.
    videoTracks.forEach((track) => {
      const el = overlayVideoRefs.current[track.id];
      if (!el) return;
      const active = playing && !track.hidden && globalPos >= track.start_time && globalPos < track.start_time + track.duration;
      el.style.opacity = active ? String(track.opacity / 100) : '0';
      if (active) {
        const target = globalPos - track.start_time;
        if (Math.abs(el.currentTime - target) > 0.35) el.currentTime = target;
        if (el.paused) el.play().catch(() => {});
      } else if (!el.paused) {
        el.pause();
      }
    });
  }

  function togglePlay() {
    if (pendingAdvanceRef.current) {
      // Mid-freeze, waiting on the next shot to finish loading -- nothing
      // meaningful to resume yet. Just flip the intent; the eventual
      // resolved advance() (or its cut-swap effect) honors isPlaying.
      setIsPlaying((p) => !p);
      return;
    }
    const ref = activeSlot === 'A' ? videoRefA : videoRefB;
    const v = ref.current;
    if (!v) return;
    if (v.paused) v.play().catch(() => {});
    else v.pause();
  }

  function renderVideoSlot(slot: Slot, slotIndex: number | null) {
    const ref = slot === 'A' ? videoRefA : videoRefB;
    const slotShot = slotIndex !== null ? shots[slotIndex] : null;
    // Live Preview always plays segments[0] -- see the comment on
    // seekToGlobalTime's targetPrimary above.
    const slotPrimary = slotShot?.segments[0] ?? null;
    const isActive = slot === activeSlot;
    return (
      <video
        key={slotKeyFor(slot, slotIndex, shots)}
        ref={ref}
        className="viewer-video"
        style={{ position: 'absolute', inset: 0, opacity: isActive ? 1 : 0, pointerEvents: isActive ? 'auto' : 'none' }}
        src={slotPrimary ? clipUrl(slotPrimary.clip) : undefined}
        muted
        preload="auto"
        onLoadedMetadata={() => {
          const v = ref.current;
          if (!v || !slotShot || !slotPrimary) return;
          const pending = pendingSeekRef.current;
          if (pending && pending.slot === slot) {
            v.currentTime = pending.time;
            pendingSeekRef.current = null;
          } else {
            v.currentTime = slotPrimary.source_in;
          }
          slotReadyKeyRef.current[slot] = slotKeyFor(slot, slotIndex, shots);
          if (isActive && isPlaying) v.play().catch(() => {});
          if (pendingAdvanceRef.current && slot !== activeSlot) {
            // A stalled cut was waiting on exactly this slot -- re-run
            // advance() now that it's ready; the readiness check inside it
            // passes this time, performing the actual swap.
            pendingAdvanceRef.current = false;
            advance();
          }
        }}
        onError={() => {
          if (!slotShot || !slotPrimary) return;
          console.warn(`SequenceViewer: failed to load clip "${slotPrimary.clip}" for beat ${slotShot.beat_id} (slot ${slot}) -- skipping.`);
          slotErrorKeyRef.current[slot] = slotKeyFor(slot, slotIndex, shots);
          if (isActive) {
            // The clip currently on screen died mid-playback -- treat it
            // like it reached source_out.
            advance();
          } else if (pendingAdvanceRef.current && slot !== activeSlot) {
            // A stalled cut was waiting on exactly this slot, and it's
            // never going to load -- stop waiting; advance()'s skip-loop
            // will route around this now-marked-broken shot.
            pendingAdvanceRef.current = false;
            advance();
          }
        }}
        onPlay={() => {
          if (isActive) setIsPlaying(true);
        }}
        onPause={() => {
          if (isActive) {
            if (freezePauseRef.current) {
              // Our own programmatic freeze-and-wait, not a user pause --
              // consume the flag rather than flipping isPlaying, so
              // playback auto-resumes once the wait resolves.
              freezePauseRef.current = false;
            } else if (ref.current?.ended) {
              // The browser fires `pause` immediately before `ended` when
              // a clip reaches its natural end (standard HTML5 behavior) --
              // not a real user pause. onEnded's advance() handles the
              // shot transition; isPlaying must stay true here so the cut-
              // swap effect actually plays the next shot instead of
              // pausing it the instant it becomes active.
            } else {
              setIsPlaying(false);
            }
          }
        }}
        onTimeUpdate={() => {
          if (!isActive || !slotShot || !slotPrimary) return;
          const v = ref.current;
          if (!v) return;
          const localElapsed = v.currentTime - slotPrimary.source_in;
          syncLayers(slotShot.timeline_in + localElapsed, localElapsed, !v.paused, slotShot);
          if (v.currentTime >= slotPrimary.source_out) advance();
        }}
        onEnded={() => {
          // Safety net for when the real file is a hair shorter than its
          // requested source_out (e.g. build_timeline.py's trim math rounds
          // to milliseconds, but the container's actual encoded duration
          // can fall a few ms under that) -- currentTime then caps at the
          // real duration and can never satisfy onTimeUpdate's
          // `>= source_out` check, so without this the player silently
          // stalls forever on that shot with no error and no recovery.
          // Natural end-of-file is exactly equivalent to reaching
          // source_out, so just advance the same way.
          if (isActive) advance();
        }}
      />
    );
  }

  return (
    <div className="viewer-stage">
      <div className="live-player-wrap">
        {/* live-player-stage scopes the absolutely-positioned overlay videos
            to just the video area -- if they were positioned relative to
            live-player-wrap instead, they'd also cover the transport bar
            below, since that's a sibling in the same flex column. */}
        <div className="live-player-stage">
          {/* No native `controls` -- this is a custom Premiere-style transport
              bar below instead (prev shot / play-pause / next shot), since
              scrubbing within one shot matters less here than moving between
              shot boundaries. */}
          {renderVideoSlot('A', slotAIndex)}
          {renderVideoSlot('B', slotBIndex)}
          {/* Narration layer: video itself is muted (its own clip audio is
              stock-footage ambience, not the voiceover) -- this is the actual
              audio track. Remounts per shot like before -- narration files
              are small and load fast (confirmed: reach `playing` well ahead
              of the video), so double-buffering only pays off for video. */}
          <audio
            key={`narration-${shot.beat_id}`}
            ref={narrationRef}
            src={narrationUrl(shot.beat_id)}
            autoPlay={isPlaying}
            onLoadedMetadata={() => {
              const a = narrationRef.current;
              if (!a) return;
              a.playbackRate = shot.narration_speed ?? 1;
              a.volume = dbToLinear(shot.narration_volume_db ?? 0);
            }}
            onError={() => {
              // Beat has no narration yet (e.g. mid-generation) -- silent skip.
            }}
          />
          {/* Background track layers: persist across shot changes (they're
              positioned on the whole-sequence timeline, not per-shot), started
              and stopped by syncLayers based on the sequence's global elapsed
              time vs. each track's [start_time, start_time+duration) window. */}
          {audioTracks.map((track) => (
            <audio
              key={track.id}
              ref={(el) => {
                trackRefs.current[track.id] = el;
              }}
              src={audioTrackUrl(track.id)}
              preload="auto"
            />
          ))}
          {/* Overlay video layers: stacked over the base video via CSS,
              visible only inside their own active window (opacity + play/pause
              driven by syncLayers above). Rendered in list order (index 0 =
              bottom, last = top) with an explicit zIndex matching that order --
              server.py's video_tracks list order IS z-order, same convention
              the render-time ffmpeg overlay chain uses. */}
          {videoTracks.map((track, i) => (
            <video
              key={track.id}
              ref={(el) => {
                overlayVideoRefs.current[track.id] = el;
              }}
              className="live-player-overlay"
              style={{ zIndex: i + 2, opacity: 0 }}
              src={videoTrackUrl(track.id)}
              muted
              playsInline
              preload="auto"
            />
          ))}
        </div>
        <div className="transport-bar">
          <button
            className="transport-btn"
            disabled={safeIndex === 0}
            title="Previous shot"
            onClick={() => goTo(safeIndex - 1)}
          >
            ⏮
          </button>
          <button className="transport-btn transport-btn-play" title={isPlaying ? 'Pause' : 'Play'} onClick={togglePlay}>
            {isPlaying ? '⏸' : '▶'}
          </button>
          <button
            className="transport-btn"
            disabled={safeIndex === shots.length - 1}
            title="Next shot"
            onClick={() => goTo(safeIndex + 1)}
          >
            ⏭
          </button>
          <span className="live-player-status">
            Shot {safeIndex + 1} of {shots.length} — Beat {shot.beat_id} ({shot.segments[0].clip}
            {shot.segments.length > 1 ? ` +${shot.segments.length - 1} spliced` : ''})
          </span>
        </div>
      </div>
    </div>
  );
}

export default function SequenceViewer({
  shots, audioTracks, videoTracks, hasVideo, videoStale, finalVideoVersion, busy, stageLabel, timelineGeneration, onPositionChange, seekRequest,
}: Props) {
  const [manualMode, setManualMode] = useState<Mode | null>(null);
  // A manual Final Render/Live Preview pin should only last for the project
  // as it existed when it was set -- otherwise a user who pins "Final
  // Render", then edits the narrative and clicks Update, keeps staring at
  // the OLD rendered video while the timeline underneath has completely
  // changed. Generate can never expose this (it always starts from
  // EMPTY_STATE, no video yet), which is exactly why it looked like Update
  // wasn't "the same" as Generate. Clearing the pin on every fresh
  // Generate/Update re-derives `mode` from autoMode below, which already
  // correctly falls back to 'live' whenever the render is stale.
  useEffect(() => {
    setManualMode(null);
  }, [timelineGeneration]);
  const autoMode: Mode = hasVideo && !videoStale ? 'final' : 'live';
  const mode = manualMode ?? autoMode;

  return (
    <div className="viewer">
      <div className="viewer-label">
        <span className="panel-header">Program Monitor</span>
        <div className="mode-toggle">
          <button
            className={mode === 'final' ? 'mode-toggle-active' : undefined}
            onClick={() => setManualMode('final')}
          >
            Final Render
          </button>
          <button
            className={mode === 'live' ? 'mode-toggle-active' : undefined}
            onClick={() => setManualMode('live')}
          >
            Live Preview
          </button>
        </div>
        {mode === 'final' && hasVideo && (
          <a className="download-link" href={finalVideoUrl(finalVideoVersion)} download>
            Download
          </a>
        )}
      </div>

      {mode === 'final' ? (
        hasVideo ? (
          <div className="viewer-stage">
            <video
              key={finalVideoUrl(finalVideoVersion)}
              className="viewer-video"
              src={finalVideoUrl(finalVideoVersion)}
              controls
            />
          </div>
        ) : (
          <div className="viewer-stage viewer-empty">No video rendered yet. Click Render, or switch to Live Preview.</div>
        )
      ) : (
        <LivePlayer
          shots={shots}
          audioTracks={audioTracks}
          videoTracks={videoTracks}
          busy={busy}
          stageLabel={stageLabel}
          timelineGeneration={timelineGeneration}
          onPositionChange={onPositionChange}
          seekRequest={seekRequest}
        />
      )}
    </div>
  );
}
