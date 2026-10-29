interface Props {
  stage: string | null;
  useRerank: boolean;
  useOwlv2: boolean;
}

// Order matches server.py's set_stage() call sequence in run_pipeline() --
// keep these in sync if the backend's pipeline order ever changes.
const ALL_STEPS = [
  { key: 'planning', label: 'Planning beats' },
  { key: 'retrieving', label: 'Searching the clip library' },
  { key: 'reranking', label: 'Checking coherence' },
  { key: 'timeline', label: 'Building the timeline' },
  { key: 'verifying', label: 'Verifying objects' },
] as const;

export default function GenerationProgress({ stage, useRerank, useOwlv2 }: Props) {
  // Only list steps that will actually run this generation -- a beat with
  // rerank/OWLv2 off should never show a row that's guaranteed to stay
  // "pending" forever.
  const steps = ALL_STEPS.filter(
    (s) => (s.key !== 'reranking' || useRerank) && (s.key !== 'verifying' || useOwlv2)
  );
  const activeIndex = stage ? steps.findIndex((s) => s.key === stage) : -1;

  return (
    <div className="generation-progress-backdrop">
      <div className="generation-progress">
        <div className="generation-progress-header">
          <span className="generation-progress-header-spinner" />
          Generating your sequence…
        </div>
        <div className="generation-progress-steps">
          {steps.map((step, i) => {
            const status = i < activeIndex ? 'done' : i === activeIndex ? 'active' : 'pending';
            return (
              <div key={step.key} className={`generation-progress-step generation-progress-step-${status}`}>
                <div className="generation-progress-step-marker-col">
                  <span className="generation-progress-step-marker">
                    {status === 'done' ? '✓' : status === 'active' ? <span className="generation-progress-step-spinner" /> : i + 1}
                  </span>
                  {i < steps.length - 1 && <span className="generation-progress-step-connector" />}
                </div>
                <div className="generation-progress-step-body">
                  <span className="generation-progress-step-label">{step.label}</span>
                  {status === 'active' && (
                    <span className="generation-progress-step-bar">
                      <span className="generation-progress-step-bar-fill" />
                    </span>
                  )}
                </div>
              </div>
            );
          })}
        </div>
      </div>
    </div>
  );
}
