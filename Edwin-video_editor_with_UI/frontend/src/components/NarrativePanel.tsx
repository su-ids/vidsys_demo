import { useState } from 'react';

interface Props {
  narrative: string;
  onNarrativeChange: (v: string) => void;
  originalNarrative: string | null;
  onUpdate: () => void;
  busy: string | null;
}

export default function NarrativePanel({ narrative, onNarrativeChange, originalNarrative, onUpdate, busy }: Props) {
  const [expanded, setExpanded] = useState(false);
  const dirty = originalNarrative != null && narrative.trim() !== originalNarrative.trim();

  return (
    <div className="narrative-panel">
      <div className="panel-header-row narrative-panel-header" onClick={() => setExpanded((v) => !v)}>
        <span className="narrative-panel-toggle">{expanded ? '▾' : '▸'}</span>
        <span className="panel-header">Narrative</span>
        <span className="panel-header-sub">
          {originalNarrative == null
            ? 'Full text of what you type above -- generate a project first, then edit and re-plan here.'
            : dirty
              ? 'Edited -- click Update to re-plan beats for this text.'
              : 'Matches the current project.'}
        </span>
      </div>
      {expanded && (
        <div className="narrative-panel-body">
          <textarea
            className="narrative-panel-textarea"
            value={narrative}
            onChange={(e) => onNarrativeChange(e.target.value)}
            disabled={!!busy}
            placeholder="Type a narrative..."
          />
          <div className="narrative-panel-actions">
            <button
              className="primary"
              onClick={onUpdate}
              disabled={!!busy || !narrative.trim() || !dirty}
              title={originalNarrative == null ? 'Generate a project first' : undefined}
            >
              {busy === 'update' ? 'Updating…' : 'Update'}
            </button>
          </div>
        </div>
      )}
    </div>
  );
}
