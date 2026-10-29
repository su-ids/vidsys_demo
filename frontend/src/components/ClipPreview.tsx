import { useRef } from 'react';
import type { PreviewClip } from '../types';

interface Props {
  previewClip: PreviewClip | null;
}

export default function ClipPreview({ previewClip }: Props) {
  const videoRef = useRef<HTMLVideoElement>(null);

  if (!previewClip) {
    return (
      <div className="viewer viewer-clip-preview">
        <div className="viewer-label">
          <span className="panel-header">Source Monitor</span>
        </div>
        <div className="viewer-stage viewer-empty">Click a clip in the Bin or Timeline to preview it here.</div>
      </div>
    );
  }

  return (
    <div className="viewer viewer-clip-preview">
      <div className="viewer-label">
        <span className="panel-header">Source Monitor</span>
        <span>{previewClip.label}</span>
      </div>
      <div className="viewer-stage">
        <video
          key={previewClip.src}
          ref={videoRef}
          className="viewer-video"
          src={previewClip.src}
          controls
          autoPlay
          onLoadedMetadata={() => {
            if (videoRef.current) videoRef.current.currentTime = previewClip.sourceIn;
          }}
          onTimeUpdate={() => {
            const v = videoRef.current;
            if (v && v.currentTime >= previewClip.sourceOut) {
              v.currentTime = previewClip.sourceIn;
            }
          }}
        />
      </div>
    </div>
  );
}
