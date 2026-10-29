import {
  DndContext,
  closestCenter,
  PointerSensor,
  useSensor,
  useSensors,
  type DragEndEvent,
} from '@dnd-kit/core';
import { SortableContext, horizontalListSortingStrategy, useSortable, arrayMove } from '@dnd-kit/sortable';
import { CSS } from '@dnd-kit/utilities';
import { useRef, useState, type ChangeEvent, type CSSProperties, type DragEvent, type RefObject, type PointerEvent as ReactPointerEvent } from 'react';
import { CANDIDATE_DRAG_MIME } from '../types';
import type { AudioTrack, CandidateDragPayload, Shot, VideoTrack } from '../types';
import { clipUrl, videoTrackUrl } from '../api';
import Loader from './Loader';

const CALM_MOODS = new Set(['calm', 'peaceful', 'melancholic']);
const ENERGETIC_MOODS = new Set(['energetic', 'busy', 'dramatic']);

function moodColor(mood: string) {
  if (CALM_MOODS.has(mood)) return 'var(--blue)';
  if (ENERGETIC_MOODS.has(mood)) return 'var(--danger)';
  return '#5a5a5f';
}

interface BlockProps {
  shot: Shot;
  widthPct: number;
  active: boolean;
  overridden: boolean;
  busy: boolean;
  onSelect: () => void;
  onContextMenu: (x: number, y: number) => void;
}

function ShotBlock({ shot, widthPct, active, overridden, busy, onSelect, onContextMenu }: BlockProps) {
  const { attributes, listeners, setNodeRef, transform, transition, isDragging } = useSortable({
    id: shot.beat_id,
    disabled: busy,
  });
  const style: CSSProperties = {
    transform: CSS.Transform.toString(transform),
    transition,
    width: `${widthPct}%`,
    borderLeftColor: moodColor(shot.mood),
    opacity: isDragging ? 0.5 : 1,
  };
  return (
    <div
      ref={setNodeRef}
      style={style}
      {...attributes}
      {...listeners}
      className={`shot-block ${active ? 'shot-block-active' : ''} ${overridden ? 'shot-block-override' : ''}`}
      onClick={onSelect}
      onContextMenu={(e) => {
        e.preventDefault();
        onContextMenu(e.clientX, e.clientY);
      }}
    >
      <video
        className="shot-block-thumb"
        src={`${clipUrl(shot.segments[0].clip)}#t=${shot.segments[0].source_in}`}
        muted
        preload="metadata"
      />
      <div className="shot-block-body">
        <div className="shot-block-header">
          <span>Beat {shot.beat_id}</span>
          <span className="shot-block-duration">{shot.duration.toFixed(1)}s</span>
        </div>
        <div className="shot-block-clip">
          {shot.segments[0].clip}
          {shot.segments.length > 1 && (
            <span className="shot-block-spliced-tag" title={shot.segments.map((s) => s.clip).join(' + ')}>
              +{shot.segments.length - 1} spliced
            </span>
          )}
        </div>
        <div className="shot-block-transition">
          {shot.transition}
          {overridden && <span className="shot-block-override-tag">manual</span>}
        </div>
      </div>
    </div>
  );
}

interface NarrationBlockProps {
  shot: Shot;
  widthPct: number;
  active: boolean;
  onSelect: () => void;
}

function NarrationBlock({ shot, widthPct, active, onSelect }: NarrationBlockProps) {
  const speed = shot.narration_speed ?? 1;
  const volumeDb = shot.narration_volume_db ?? 0;
  return (
    <div
      style={{ width: `${widthPct}%` }}
      className={`narration-block ${active ? 'narration-block-active' : ''}`}
      onClick={onSelect}
      title={shot.narrative_excerpt}
    >
      <span className="narration-block-label">{shot.narrative_excerpt || shot.description}</span>
      {(speed !== 1 || volumeDb !== 0) && (
        <span className="narration-block-tuned">
          {speed !== 1 && `${speed.toFixed(2)}x`} {volumeDb !== 0 && `${volumeDb > 0 ? '+' : ''}${volumeDb}dB`}
        </span>
      )}
    </div>
  );
}

interface NarrationTrackRowProps {
  shots: Shot[];
  totalDuration: number;
  selectedBeatId: number | null;
  busy: boolean;
  onSelect: (beatId: number) => void;
  onTuneNarration: (beatId: number, speed: number, volumeDb: number) => void;
}

function NarrationTrackRow({ shots, totalDuration, selectedBeatId, busy, onSelect, onTuneNarration }: NarrationTrackRowProps) {
  const selectedShot = shots.find((s) => s.beat_id === selectedBeatId) ?? null;

  // Local draft state for the sliders, reset whenever the selected beat
  // changes -- the standard React "adjust state to a changing prop" pattern
  // (setState during render, guarded by a ref-of-last-seen-id) rather than
  // useEffect, so the sliders show the newly-selected beat's values on the
  // very same render instead of one tick later.
  const [speed, setSpeed] = useState(selectedShot?.narration_speed ?? 1);
  const [volumeDb, setVolumeDb] = useState(selectedShot?.narration_volume_db ?? 0);
  const [lastBeatId, setLastBeatId] = useState<number | null>(selectedShot?.beat_id ?? null);
  if (selectedShot && selectedShot.beat_id !== lastBeatId) {
    setLastBeatId(selectedShot.beat_id);
    setSpeed(selectedShot.narration_speed ?? 1);
    setVolumeDb(selectedShot.narration_volume_db ?? 0);
  }

  // Range inputs fire onChange continuously while dragging -- update the
  // slider position/label live, but only call the API (which retrims the
  // shot's clip to match, not cheap) once the user actually releases.
  function commit() {
    if (!selectedShot || busy) return;
    onTuneNarration(selectedShot.beat_id, speed, volumeDb);
  }

  return (
    <div className="narration-track-row">
      <div className="narration-track-header">
        <span className="narration-track-label">Narration</span>
        {selectedShot ? (
          <>
            <span className="narration-track-beat">Beat {selectedShot.beat_id}</span>
            <label className="narration-track-control">
              Speed
              <input
                type="range"
                min={0.5}
                max={2}
                step={0.05}
                value={speed}
                disabled={busy}
                onChange={(e) => setSpeed(parseFloat(e.target.value))}
                onPointerUp={commit}
                onKeyUp={commit}
              />
              <span className="narration-track-value">{speed.toFixed(2)}x</span>
            </label>
            <label className="narration-track-control">
              Volume
              <input
                type="range"
                min={-30}
                max={20}
                step={1}
                value={volumeDb}
                disabled={busy}
                onChange={(e) => setVolumeDb(parseFloat(e.target.value))}
                onPointerUp={commit}
                onKeyUp={commit}
              />
              <span className="narration-track-value">{volumeDb > 0 ? '+' : ''}{volumeDb}dB</span>
            </label>
          </>
        ) : (
          <span className="narration-track-hint">Click a beat below to tune its narration</span>
        )}
      </div>
      <div className="narration-track-lane">
        {shots.map((shot) => (
          <NarrationBlock
            key={shot.beat_id}
            shot={shot}
            widthPct={Math.max((shot.duration / totalDuration) * 100, 4)}
            active={shot.beat_id === selectedBeatId}
            onSelect={() => onSelect(shot.beat_id)}
          />
        ))}
      </div>
    </div>
  );
}

// Grab-and-drag like Premiere/Resolve's track lanes -- pointer capture on
// the block itself (not a click-anywhere-on-the-lane teleport), tracking
// the offset between the grab point and the block's left edge so the clip
// doesn't jump under the cursor when the drag starts. Shared between
// AudioTrackRow and VideoTrackRow, whose lanes work identically -- only
// what's rendered inside the block (and what onCommit does with the
// result) differs between the two.
function useDragToReposition(
  laneRef: RefObject<HTMLDivElement | null>,
  currentStart: number,
  totalDuration: number,
  busy: boolean,
  onCommit: (startTime: number) => void
) {
  const [dragStartTime, setDragStartTime] = useState<number | null>(null);

  function handlePointerDown(e: ReactPointerEvent<HTMLDivElement>) {
    if (busy) return;
    const lane = laneRef.current;
    if (!lane || totalDuration <= 0) return;
    e.preventDefault();
    const rect = lane.getBoundingClientRect();
    const blockLeftPx = (currentStart / totalDuration) * rect.width;
    const grabOffsetPx = e.clientX - rect.left - blockLeftPx;
    const pointerId = e.pointerId;

    function computeStart(clientX: number) {
      const newLeftPx = clientX - rect.left - grabOffsetPx;
      const frac = newLeftPx / rect.width;
      return Math.max(0, Math.round(frac * totalDuration * 100) / 100);
    }

    function handleMove(ev: PointerEvent) {
      setDragStartTime(computeStart(ev.clientX));
    }
    function handleUp(ev: PointerEvent) {
      if (ev.pointerId !== pointerId) return;
      window.removeEventListener('pointermove', handleMove);
      window.removeEventListener('pointerup', handleUp);
      setDragStartTime(null);
      onCommit(computeStart(ev.clientX));
    }
    window.addEventListener('pointermove', handleMove);
    window.addEventListener('pointerup', handleUp);
  }

  return { dragStartTime, handlePointerDown };
}

interface AudioTrackRowProps {
  track: AudioTrack;
  totalDuration: number;
  busy: boolean;
  onUpdate: (patch: { start_time?: number; volume_db?: number; muted?: boolean }) => void;
  onRemove: () => void;
}

function AudioTrackRow({ track, totalDuration, busy, onUpdate, onRemove }: AudioTrackRowProps) {
  const laneRef = useRef<HTMLDivElement>(null);
  const { dragStartTime, handlePointerDown } = useDragToReposition(
    laneRef,
    track.start_time,
    totalDuration,
    busy,
    (start_time) => onUpdate({ start_time })
  );

  const effectiveStart = dragStartTime ?? track.start_time;
  const leftPct = totalDuration > 0 ? Math.min((effectiveStart / totalDuration) * 100, 100) : 0;
  const widthPct = totalDuration > 0 ? Math.max((track.duration / totalDuration) * 100, 2) : 2;

  return (
    <div className="audio-track-row">
      <div className="audio-track-header">
        <button
          className={`audio-track-mute ${track.muted ? 'audio-track-mute-active' : ''}`}
          disabled={busy}
          title={track.muted ? 'Unmute' : 'Mute'}
          onClick={() => onUpdate({ muted: !track.muted })}
        >
          {track.muted ? '🔇' : '🔊'}
        </button>
        <span className="audio-track-name" title={track.name}>{track.name}</span>
        <input
          type="range"
          min={-30}
          max={20}
          step={1}
          value={track.volume_db}
          disabled={busy}
          onChange={(e) => onUpdate({ volume_db: parseFloat(e.target.value) })}
        />
        <span className="audio-track-db">{track.volume_db > 0 ? '+' : ''}{track.volume_db}dB</span>
        <button className="audio-track-remove" disabled={busy} title="Remove track" onClick={onRemove}>✕</button>
      </div>
      <div className="audio-track-lane" ref={laneRef}>
        <div
          className={`audio-track-block ${track.muted ? 'audio-track-block-muted' : ''} ${dragStartTime !== null ? 'audio-track-block-dragging' : ''}`}
          style={{ left: `${leftPct}%`, width: `${widthPct}%` }}
          title={`${track.name} — starts at ${effectiveStart.toFixed(1)}s, drag to move`}
          onPointerDown={handlePointerDown}
        >
          {track.name} · {effectiveStart.toFixed(1)}s
        </div>
      </div>
    </div>
  );
}

interface VideoTrackRowProps {
  track: VideoTrack;
  totalDuration: number;
  busy: boolean;
  canMoveUp: boolean;
  canMoveDown: boolean;
  onUpdate: (patch: { start_time?: number; opacity?: number; hidden?: boolean }) => void;
  onRemove: () => void;
  onMoveUp: () => void;
  onMoveDown: () => void;
}

function VideoTrackRow({
  track, totalDuration, busy, canMoveUp, canMoveDown, onUpdate, onRemove, onMoveUp, onMoveDown,
}: VideoTrackRowProps) {
  const laneRef = useRef<HTMLDivElement>(null);
  const { dragStartTime, handlePointerDown } = useDragToReposition(
    laneRef,
    track.start_time,
    totalDuration,
    busy,
    (start_time) => onUpdate({ start_time })
  );

  const effectiveStart = dragStartTime ?? track.start_time;
  const leftPct = totalDuration > 0 ? Math.min((effectiveStart / totalDuration) * 100, 100) : 0;
  const widthPct = totalDuration > 0 ? Math.max((track.duration / totalDuration) * 100, 2) : 2;

  return (
    <div className="video-track-row">
      <div className="video-track-header">
        <button className="video-track-move" disabled={busy || !canMoveUp} title="Move up (in front)" onClick={onMoveUp}>▲</button>
        <button className="video-track-move" disabled={busy || !canMoveDown} title="Move down (behind)" onClick={onMoveDown}>▼</button>
        <button
          className={`video-track-hide ${track.hidden ? 'video-track-hide-active' : ''}`}
          disabled={busy}
          title={track.hidden ? 'Show' : 'Hide'}
          onClick={() => onUpdate({ hidden: !track.hidden })}
        >
          {track.hidden ? '🚫' : '👁'}
        </button>
        <span className="video-track-name" title={track.name}>{track.name}</span>
        <input
          type="range"
          min={0}
          max={100}
          step={1}
          value={track.opacity}
          disabled={busy}
          onChange={(e) => onUpdate({ opacity: parseFloat(e.target.value) })}
        />
        <span className="video-track-opacity">{Math.round(track.opacity)}%</span>
        <button className="video-track-remove" disabled={busy} title="Remove track" onClick={onRemove}>✕</button>
      </div>
      <div className="video-track-lane" ref={laneRef}>
        <div
          className={`video-track-block ${track.hidden ? 'video-track-block-hidden' : ''} ${dragStartTime !== null ? 'video-track-block-dragging' : ''}`}
          style={{ left: `${leftPct}%`, width: `${widthPct}%` }}
          title={`${track.name} — starts at ${effectiveStart.toFixed(1)}s, drag to move`}
          onPointerDown={handlePointerDown}
        >
          <video className="video-track-thumb" src={videoTrackUrl(track.id)} muted preload="metadata" />
          <span className="video-track-block-label">{track.name} · {effectiveStart.toFixed(1)}s</span>
        </div>
      </div>
    </div>
  );
}

interface Props {
  shots: Shot[];
  totalDuration: number;
  selectedBeatId: number | null;
  overrideBeatIds: Set<number>;
  busy: string | null;
  stageLabel: string | null;
  onSelect: (beatId: number) => void;
  onReorder: (order: number[]) => void;
  onContextMenu: (beatId: number, x: number, y: number) => void;
  onDropCandidate: (beatId: number, sourceFile: string) => void;
  onTuneNarration: (beatId: number, speed: number, volumeDb: number) => void;
  audioTracks: AudioTrack[];
  onAddAudioTrack: (file: File) => void;
  onUpdateAudioTrack: (trackId: number, patch: { start_time?: number; volume_db?: number; muted?: boolean }) => void;
  onRemoveAudioTrack: (trackId: number) => void;
  videoTracks: VideoTrack[];
  onAddVideoTrack: (file: File) => void;
  onUpdateVideoTrack: (trackId: number, patch: { start_time?: number; opacity?: number; hidden?: boolean }) => void;
  onRemoveVideoTrack: (trackId: number) => void;
  onReorderVideoTracks: (order: number[]) => void;
  playheadPosition: number;
  onSeek: (time: number) => void;
  onRenarrate: () => void;
  orderChanged: boolean;
}

export default function Timeline({
  shots,
  totalDuration,
  selectedBeatId,
  overrideBeatIds,
  busy,
  stageLabel,
  onSelect,
  onReorder,
  onContextMenu,
  onDropCandidate,
  onTuneNarration,
  audioTracks,
  onAddAudioTrack,
  onUpdateAudioTrack,
  onRemoveAudioTrack,
  videoTracks,
  onAddVideoTrack,
  onUpdateVideoTrack,
  onRemoveVideoTrack,
  onReorderVideoTracks,
  playheadPosition,
  onSeek,
  onRenarrate,
  orderChanged,
}: Props) {
  const sensors = useSensors(useSensor(PointerSensor, { activationConstraint: { distance: 4 } }));
  const [dragOver, setDragOver] = useState(false);
  const audioFileInputRef = useRef<HTMLInputElement>(null);
  const videoFileInputRef = useRef<HTMLInputElement>(null);
  const scrubAreaRef = useRef<HTMLDivElement>(null);

  // Drag surface is deliberately just the ruler strip, not the whole
  // scrub area -- the shots row already has its own pointer handling for
  // drag-to-reorder (dnd-kit) and the narration row has click-to-select;
  // catching pointerdown on the full area would fight both of those every
  // time you tried to grab a shot block or pick a beat.
  function handleRulerPointerDown(e: ReactPointerEvent<HTMLDivElement>) {
    const area = scrubAreaRef.current;
    if (!area || totalDuration <= 0) return;
    const rect = area.getBoundingClientRect();
    const pointerId = e.pointerId;

    function computeTime(clientX: number) {
      const frac = Math.max(0, Math.min(1, (clientX - rect.left) / rect.width));
      return frac * totalDuration;
    }

    onSeek(computeTime(e.clientX));

    function handleMove(ev: PointerEvent) {
      onSeek(computeTime(ev.clientX));
    }
    function handleUp(ev: PointerEvent) {
      if (ev.pointerId !== pointerId) return;
      window.removeEventListener('pointermove', handleMove);
      window.removeEventListener('pointerup', handleUp);
    }
    window.addEventListener('pointermove', handleMove);
    window.addEventListener('pointerup', handleUp);
  }

  const playheadPct = totalDuration > 0 ? Math.min((playheadPosition / totalDuration) * 100, 100) : 0;

  function handleAudioFileChosen(e: ChangeEvent<HTMLInputElement>) {
    const file = e.target.files?.[0];
    e.target.value = '';
    if (file) onAddAudioTrack(file);
  }

  function handleVideoFileChosen(e: ChangeEvent<HTMLInputElement>) {
    const file = e.target.files?.[0];
    e.target.value = '';
    if (file) onAddVideoTrack(file);
  }

  const addTrackControl = (
    <>
      <input
        ref={audioFileInputRef}
        type="file"
        accept="audio/*"
        className="audio-track-file-input"
        onChange={handleAudioFileChosen}
      />
      <button
        className="audio-track-add"
        disabled={!!busy || audioTracks.length >= 8}
        title={audioTracks.length >= 8 ? 'Max 8 audio tracks' : 'Add a background audio track (music/SFX)'}
        onClick={() => audioFileInputRef.current?.click()}
      >
        + Audio Track
      </button>
    </>
  );

  const addVideoTrackControl = (
    <>
      <input
        ref={videoFileInputRef}
        type="file"
        accept="video/*"
        className="video-track-file-input"
        onChange={handleVideoFileChosen}
      />
      <button
        className="video-track-add"
        disabled={!!busy || videoTracks.length >= 8}
        title={videoTracks.length >= 8 ? 'Max 8 video tracks' : 'Add an overlay video track (composited on top of the base sequence)'}
        onClick={() => videoFileInputRef.current?.click()}
      >
        + Video Track
      </button>
    </>
  );

  // videoTracks list order IS z-order (index 0 = bottom, last = top). The
  // panel displays it reversed -- topmost row = topmost z-order, matching
  // the layer-panel convention every NLE uses -- so "move up" (visually
  // higher row, more on top) must move the *underlying* array entry toward
  // the END (higher index), not the start. Get this backwards and every
  // up/down click will feel inverted.
  function moveVideoTrack(id: number, direction: 'up' | 'down') {
    const ids = videoTracks.map((t) => t.id);
    const idx = ids.indexOf(id);
    const targetIdx = direction === 'up' ? idx + 1 : idx - 1;
    if (targetIdx < 0 || targetIdx >= ids.length) return;
    onReorderVideoTracks(arrayMove(ids, idx, targetIdx));
  }

  function handleDragOver(e: DragEvent) {
    if (!e.dataTransfer.types.includes(CANDIDATE_DRAG_MIME)) return;
    e.preventDefault();
    e.dataTransfer.dropEffect = 'copy';
    setDragOver(true);
  }

  function handleDrop(e: DragEvent) {
    const raw = e.dataTransfer.getData(CANDIDATE_DRAG_MIME);
    setDragOver(false);
    if (!raw) return;
    e.preventDefault();
    const payload: CandidateDragPayload = JSON.parse(raw);
    onDropCandidate(payload.beatId, payload.sourceFile);
  }

  const dropZoneProps = {
    onDragOver: handleDragOver,
    onDragLeave: () => setDragOver(false),
    onDrop: handleDrop,
  };

  if (shots.length === 0) {
    const isGenerating = busy === 'generate' || busy === 'update';
    return (
      <div className="timeline">
        <div className="panel-header-row">
          <span className="panel-header">Timeline</span>
        </div>
        <div className={`timeline-empty ${dragOver ? 'timeline-drag-over' : ''}`} {...dropZoneProps}>
          {isGenerating ? (
            <Loader label={stageLabel ?? 'Arranging the sequence…'} />
          ) : (
            'No timeline yet — generate a video first, or drag a bin candidate here.'
          )}
        </div>
      </div>
    );
  }

  function handleDragEnd(event: DragEndEvent) {
    const { active, over } = event;
    if (!over || active.id === over.id) return;
    const ids = shots.map((s) => s.beat_id);
    const oldIndex = ids.indexOf(active.id as number);
    const newIndex = ids.indexOf(over.id as number);
    onReorder(arrayMove(ids, oldIndex, newIndex));
  }

  return (
    <div className="timeline">
      <div className="panel-header-row">
        <span className="panel-header">Timeline</span>
        <span className="panel-header-sub">Timecode — {shots.length} shots · {totalDuration.toFixed(1)}s total</span>
        <span className="timeline-header-spacer" />
        {orderChanged && (
          <div className="timeline-renarrate-wrap">
            <button
              className="timeline-renarrate-active"
              disabled={!!busy}
              onClick={onRenarrate}
            >
              Smooth narration
            </button>
            <div className="timeline-renarrate-hint">
              You reordered beats — the video clips moved, but the spoken words didn't. Click
              to have the narration reworded (transitions like "then"/"meanwhile", pronouns)
              so it reads smoothly in this new order. Only changes wording, never which clips
              are used.
            </div>
          </div>
        )}
        {addVideoTrackControl}
        {addTrackControl}
      </div>
      <div className="timeline-scrub-area" ref={scrubAreaRef}>
        <div className="timeline-ruler" onPointerDown={handleRulerPointerDown} title="Drag to scrub the Program Monitor">
          <div className="timeline-ruler-handle" style={{ left: `${playheadPct}%` }} />
        </div>
        <div className="timeline-playhead-line" style={{ left: `${playheadPct}%` }} />
        <DndContext sensors={sensors} collisionDetection={closestCenter} onDragEnd={handleDragEnd}>
          <SortableContext items={shots.map((s) => s.beat_id)} strategy={horizontalListSortingStrategy}>
            <div className={`timeline-track ${dragOver ? 'timeline-drag-over' : ''}`} {...dropZoneProps}>
              {shots.map((shot) => (
                <ShotBlock
                  key={shot.beat_id}
                  shot={shot}
                  widthPct={Math.max((shot.duration / totalDuration) * 100, 4)}
                  active={shot.beat_id === selectedBeatId}
                  overridden={overrideBeatIds.has(shot.beat_id)}
                  busy={!!busy}
                  onSelect={() => onSelect(shot.beat_id)}
                  onContextMenu={(x, y) => onContextMenu(shot.beat_id, x, y)}
                />
              ))}
            </div>
          </SortableContext>
        </DndContext>
        <NarrationTrackRow
          shots={shots}
          totalDuration={totalDuration}
          selectedBeatId={selectedBeatId}
          busy={!!busy}
          onSelect={onSelect}
          onTuneNarration={onTuneNarration}
        />
      </div>
      {[...videoTracks].reverse().map((track) => {
        const idx = videoTracks.indexOf(track);
        return (
          <VideoTrackRow
            key={track.id}
            track={track}
            totalDuration={totalDuration}
            busy={!!busy}
            canMoveUp={idx < videoTracks.length - 1}
            canMoveDown={idx > 0}
            onUpdate={(patch) => onUpdateVideoTrack(track.id, patch)}
            onRemove={() => onRemoveVideoTrack(track.id)}
            onMoveUp={() => moveVideoTrack(track.id, 'up')}
            onMoveDown={() => moveVideoTrack(track.id, 'down')}
          />
        );
      })}
      {audioTracks.map((track) => (
        <AudioTrackRow
          key={track.id}
          track={track}
          totalDuration={totalDuration}
          busy={!!busy}
          onUpdate={(patch) => onUpdateAudioTrack(track.id, patch)}
          onRemove={() => onRemoveAudioTrack(track.id)}
        />
      ))}
    </div>
  );
}
