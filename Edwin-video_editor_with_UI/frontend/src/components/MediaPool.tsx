import { CANDIDATE_DRAG_MIME } from '../types';
import type { Candidate, CandidateBeat, CandidateDragPayload } from '../types';
import { clipUrl } from '../api';
import Loader from './Loader';

interface Props {
  candidateBeats: CandidateBeat[];
  selectedBeatId: number | null;
  inSequenceBeatIds: Set<number>;
  busy: string | null;
  stageLabel: string | null;
  onPreview: (beatId: number, candidate: Candidate) => void;
  onSelect: (beatId: number, candidate: Candidate) => void;
  onReset: (beatId: number) => void;
  onAdd: (beatId: number) => void;
}

export default function MediaPool({
  candidateBeats,
  selectedBeatId,
  inSequenceBeatIds,
  busy,
  stageLabel,
  onPreview,
  onSelect,
  onReset,
  onAdd,
}: Props) {
  if (candidateBeats.length === 0) {
    const isGenerating = busy === 'generate' || busy === 'update';
    return (
      <div className="media-pool">
        <div className="panel-header-row">
          <span className="panel-header">Bin</span>
        </div>
        <div className="media-pool-empty">
          {isGenerating ? <Loader label={stageLabel ?? 'Finding matching clips…'} /> : 'Generate a video to populate the bin.'}
        </div>
      </div>
    );
  }

  return (
    <div className="media-pool">
      <div className="panel-header-row">
        <span className="panel-header">Bin</span>
      </div>
      {candidateBeats.map((beat) => {
        const inSequence = inSequenceBeatIds.has(beat.beat_id);
        return (
        <div key={beat.beat_id} className={`beat-group ${beat.beat_id === selectedBeatId ? 'beat-group-active' : ''}`}>
          <div className="beat-header">
            <span className="beat-id">Beat {beat.beat_id}</span>
            <span className="beat-mood">{beat.mood}</span>
            {inSequence ? (
              <>
                <span className={`pick-badge ${beat.is_override ? 'pick-badge-override' : 'pick-badge-auto'}`}>
                  {beat.is_override ? 'Manual override' : 'Auto pick'}
                </span>
                {beat.is_override && (
                  <button className="reset-btn" disabled={!!busy} onClick={() => onReset(beat.beat_id)}>
                    Reset to auto
                  </button>
                )}
              </>
            ) : (
              <>
                <span className="pick-badge pick-badge-absent">Not in sequence</span>
                <button className="reset-btn" disabled={!!busy} onClick={() => onAdd(beat.beat_id)}>
                  Add to sequence
                </button>
              </>
            )}
          </div>
          <div className="beat-description">{beat.description}</div>
          <div className="candidate-list">
            {(beat.candidates ?? []).map((c, i) => {
              const isChosen = i === 0;
              return (
                <div
                  key={c.source_file + i}
                  className={`candidate-card ${isChosen ? 'candidate-chosen' : ''}`}
                  draggable
                  onDragStart={(e) => {
                    const payload: CandidateDragPayload = { beatId: beat.beat_id, sourceFile: c.source_file };
                    e.dataTransfer.setData(CANDIDATE_DRAG_MIME, JSON.stringify(payload));
                    e.dataTransfer.effectAllowed = 'copy';
                  }}
                >
                  <video
                    className="candidate-thumb"
                    src={`${clipUrl(c.source_file)}#t=${c.start_sec}`}
                    muted
                    preload="metadata"
                    draggable={false}
                    onClick={() => onPreview(beat.beat_id, c)}
                  />
                  <div className="candidate-meta">
                    <span className="candidate-score">{c.score.toFixed(3)}</span>
                    <button
                      className={isChosen ? 'primary' : undefined}
                      disabled={!!busy || isChosen}
                      onClick={() => onSelect(beat.beat_id, c)}
                    >
                      {isChosen ? 'In use' : 'Use'}
                    </button>
                  </div>
                </div>
              );
            })}
          </div>
        </div>
        );
      })}
    </div>
  );
}
