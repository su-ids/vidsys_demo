import { useState } from 'react';
import type { BeatCoherence } from '../types';

interface Props {
  coherence: BeatCoherence[];
}

const LEVEL_LABEL: Record<BeatCoherence['level'], string> = {
  none: 'Unchanged',
  low: 'Lightly reworded',
  medium: 'Moderately reworded',
  high: 'Heavily reworded',
};

export default function CoherencePanel({ coherence }: Props) {
  const [expanded, setExpanded] = useState(false);
  if (coherence.length === 0) return null;

  return (
    <div className="coherence-panel">
      <div className="panel-header-row coherence-panel-header" onClick={() => setExpanded((v) => !v)}>
        <span className="narrative-panel-toggle">{expanded ? '▾' : '▸'}</span>
        <span className="panel-header">Narrative coherence</span>
        <span className="panel-header-sub">
          How much each beat's narration wording drifted from what was originally written for
          it — reordering the sequence rewords transitions to fit the new order.
        </span>
      </div>
      {expanded && (
        <div className="coherence-list">
          {coherence.map((c) => (
            <div key={c.beat_id} className={`coherence-row coherence-level-${c.level}`}>
              <div className="coherence-row-header">
                <span className="coherence-beat-id">Beat {c.beat_id}</span>
                <span className="coherence-level-label">
                  {LEVEL_LABEL[c.level]} · {(c.divergence * 100).toFixed(0)}% words changed
                </span>
              </div>
              <div className="coherence-band" style={{ width: `${Math.max(c.divergence * 100, c.divergence > 0 ? 4 : 0)}%` }} />
              <div className="coherence-text">
                {c.words.length === 0 ? (
                  <span className="coherence-word">(no narration text)</span>
                ) : (
                  c.words.map((w, i) => (
                    <span key={i} className={w.changed ? 'coherence-word-changed' : 'coherence-word'}>
                      {w.text}{' '}
                    </span>
                  ))
                )}
              </div>
            </div>
          ))}
        </div>
      )}
    </div>
  );
}
