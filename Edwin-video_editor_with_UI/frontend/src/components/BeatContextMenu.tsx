import { useEffect, useRef, useState } from 'react';
import type { Candidate, CandidateBeat, Shot } from '../types';

interface Props {
  beat: CandidateBeat;
  shot?: Shot;
  x: number;
  y: number;
  busy: boolean;
  onClose: () => void;
  onPreview: (beatId: number, candidate: Candidate) => void;
  onSelectCandidate: (beatId: number, candidate: Candidate) => void;
  onReset: (beatId: number) => void;
  onRemove: (beatId: number) => void;
  onTuneNarration: (beatId: number, speed: number, volumeDb: number) => void;
}

const MENU_WIDTH = 220;

export default function BeatContextMenu({
  beat, shot, x, y, busy, onClose, onPreview, onSelectCandidate, onReset, onRemove, onTuneNarration,
}: Props) {
  const ref = useRef<HTMLDivElement>(null);
  const [speed, setSpeed] = useState(shot?.narration_speed ?? 1);
  const [volumeDb, setVolumeDb] = useState(shot?.narration_volume_db ?? 0);

  useEffect(() => {
    function handlePointerDown(e: MouseEvent) {
      if (ref.current && !ref.current.contains(e.target as Node)) onClose();
    }
    function handleKeyDown(e: KeyboardEvent) {
      if (e.key === 'Escape') onClose();
    }
    document.addEventListener('mousedown', handlePointerDown);
    document.addEventListener('keydown', handleKeyDown);
    return () => {
      document.removeEventListener('mousedown', handlePointerDown);
      document.removeEventListener('keydown', handleKeyDown);
    };
  }, [onClose]);

  const left = Math.min(x, window.innerWidth - MENU_WIDTH - 8);
  const top = Math.min(y, window.innerHeight - 200);

  function run(action: () => void) {
    action();
    onClose();
  }

  const topCandidate = beat.candidates?.[0];

  return (
    <div ref={ref} className="context-menu" style={{ left, top, width: MENU_WIDTH }}>
      <div className="context-menu-header">
        Beat {beat.beat_id} <span className="context-menu-mood">{beat.mood}</span>
      </div>
      <div className="context-menu-divider" />
      <button
        className="context-menu-item"
        disabled={!topCandidate}
        onClick={() => topCandidate && run(() => onPreview(beat.beat_id, topCandidate))}
      >
        Preview
      </button>
      <div className="context-menu-item context-menu-submenu-trigger">
        Use candidate
        <span className="context-menu-arrow">▸</span>
        <div className="context-menu-submenu">
          {(beat.candidates ?? []).map((c, i) => (
            <button
              key={c.source_file + i}
              className="context-menu-item"
              disabled={busy}
              onClick={() => run(() => onSelectCandidate(beat.beat_id, c))}
            >
              {c.source_file} <span className="context-menu-score">{c.score.toFixed(3)}</span>
            </button>
          ))}
        </div>
      </div>
      <button
        className="context-menu-item"
        disabled={busy || !beat.is_override}
        onClick={() => run(() => onReset(beat.beat_id))}
      >
        Reset to auto
      </button>
      <div className={`context-menu-item context-menu-submenu-trigger ${!shot ? 'context-menu-item-disabled' : ''}`}>
        Voiceover…
        {shot && <span className="context-menu-arrow">▸</span>}
        {shot && (
          <div className="context-menu-submenu context-menu-tune-submenu">
            <label className="context-menu-tune-row">
              <span>Speed</span>
              <input
                type="range"
                min={0.5}
                max={2}
                step={0.05}
                value={speed}
                disabled={busy}
                onChange={(e) => setSpeed(parseFloat(e.target.value))}
              />
              <span className="context-menu-tune-value">{speed.toFixed(2)}x</span>
            </label>
            <label className="context-menu-tune-row">
              <span>Volume</span>
              <input
                type="range"
                min={-30}
                max={20}
                step={1}
                value={volumeDb}
                disabled={busy}
                onChange={(e) => setVolumeDb(parseFloat(e.target.value))}
              />
              <span className="context-menu-tune-value">{volumeDb > 0 ? '+' : ''}{volumeDb}dB</span>
            </label>
            <button
              className="context-menu-item context-menu-tune-apply"
              disabled={busy}
              onClick={() => run(() => onTuneNarration(beat.beat_id, speed, volumeDb))}
            >
              Apply
            </button>
          </div>
        )}
      </div>
      <div className="context-menu-divider" />
      <button
        className="context-menu-item context-menu-danger"
        disabled={busy}
        onClick={() => run(() => onRemove(beat.beat_id))}
      >
        Remove from sequence
      </button>
    </div>
  );
}
