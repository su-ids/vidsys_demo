interface Props {
  narrative: string;
  onNarrativeChange: (v: string) => void;
  useRerank: boolean;
  onUseRerankChange: (v: boolean) => void;
  useOwlv2: boolean;
  onUseOwlv2Change: (v: boolean) => void;
  onNewProject: () => void;
  onGenerate: () => void;
  onRender: () => void;
  onRestore: () => void;
  canRestore: boolean;
  busy: string | null;
  stageLabel: string | null;
  error: string | null;
  hasTimeline: boolean;
  hasVideo: boolean;
  videoStale: boolean | null;
}

export default function TopBar({
  narrative,
  onNarrativeChange,
  useRerank,
  onUseRerankChange,
  useOwlv2,
  onUseOwlv2Change,
  onNewProject,
  onGenerate,
  onRender,
  onRestore,
  canRestore,
  busy,
  stageLabel,
  error,
  hasTimeline,
  hasVideo,
  videoStale,
}: Props) {
  return (
    <div className="topbar">
      <button
        className="topbar-brand"
        onClick={onNewProject}
        disabled={!!busy}
        title="Start a new project (clears the narrative, media pool, and timeline)"
      >
        Narrative Video Synthesis
      </button>
      {canRestore && (
        <button
          onClick={onRestore}
          disabled={!!busy}
          title="Reload the last generated project from the server (e.g. after a page refresh) instead of starting over"
        >
          {busy === 'restore' ? (
            <>
              <span className="spinner-inline" />
              Restoring…
            </>
          ) : (
            'Restore last session'
          )}
        </button>
      )}
      <input
        type="text"
        className="topbar-narrative"
        placeholder="Type a narrative..."
        value={narrative}
        onChange={(e) => onNarrativeChange(e.target.value)}
        onKeyDown={(e) => {
          if (e.key === 'Enter' && !busy && narrative.trim()) onGenerate();
        }}
        disabled={!!busy}
      />
      <label className="topbar-checkbox">
        <input
          type="checkbox"
          checked={useRerank}
          onChange={(e) => onUseRerankChange(e.target.checked)}
          disabled={!!busy}
        />
        Coherence rerank
      </label>
      <label className="topbar-checkbox" title="Independently verifies each shot with a real object detector -- slow (~65s/shot), off by default">
        <input
          type="checkbox"
          checked={useOwlv2}
          onChange={(e) => onUseOwlv2Change(e.target.checked)}
          disabled={!!busy}
        />
        OWLv2 verification (slow)
      </label>
      <button className="primary" onClick={onGenerate} disabled={!!busy || !narrative.trim()}>
        {busy === 'generate' ? (
          <>
            <span className="spinner-inline" />
            Generating…
          </>
        ) : (
          'Generate'
        )}
      </button>
      <button
        onClick={onRender}
        disabled={!!busy || !hasTimeline}
        title={hasVideo && videoStale ? 'Timeline has changed since last render' : undefined}
      >
        {busy === 'render' ? (
          <>
            <span className="spinner-inline" />
            Rendering…
          </>
        ) : hasVideo && videoStale ? (
          'Render*'
        ) : (
          'Render'
        )}
      </button>
      <div className="topbar-status">
        {error ? (
          <span className="status-error">{error}</span>
        ) : busy ? (
          <span className="status-busy">
            <span className="spinner-inline" />
            {stageLabel ?? `${busy}…`}
          </span>
        ) : null}
      </div>
    </div>
  );
}
