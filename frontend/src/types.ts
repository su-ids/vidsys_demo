export interface Beat {
  beat_id: number;
  description: string;
  mood?: string;
  keywords?: string[];
}

export interface Candidate {
  source_file: string;
  score: number;
  start_sec: number;
  end_sec: number;
}

export interface CandidateBeat {
  beat_id: number;
  description: string;
  mood?: string;
  candidates: Candidate[];
  auto_shot_id: string | null;
  is_override: boolean;
}

export interface ShotSegment {
  clip: string;
  source_in: number;
  source_out: number;
  duration: number;
  score: number;
}

export interface Shot {
  beat_id: number;
  description: string;
  narrative_excerpt: string;
  mood: string;
  // Normally one segment. More than one means build_timeline.py spliced in
  // a filler clip because the primary candidate was too short even for a
  // freeze-extend (see build_timeline.py's select_and_trim) -- segments[0]
  // is always the primary/best-matched clip, used for Live Preview and the
  // Timeline thumbnail; the final render stitches all of them together.
  segments: ShotSegment[];
  duration: number;
  target_duration?: number;
  narration_speed?: number;
  narration_volume_db?: number;
  timeline_in: number;
  timeline_out: number;
  transition: string;
}

export interface CoherenceWord {
  text: string;
  changed: boolean;
}

export interface BeatCoherence {
  beat_id: number;
  original_excerpt: string;
  current_excerpt: string;
  divergence: number;
  level: 'none' | 'low' | 'medium' | 'high';
  words: CoherenceWord[];
}

export interface AudioTrack {
  id: number;
  name: string;
  duration: number;
  start_time: number;
  volume_db: number;
  muted: boolean;
}

export interface VideoTrack {
  id: number;
  name: string;
  duration: number;
  start_time: number;
  opacity: number;
  hidden: boolean;
}

export interface State {
  beats: { narrative: string; beats: Beat[] } | null;
  candidates: { narrative: string; beats: CandidateBeat[] } | null;
  timeline: {
    narrative: string;
    total_duration: number;
    shot_count: number;
    shots: Shot[];
    audio_tracks?: AudioTrack[];
    video_tracks?: VideoTrack[];
  } | null;
  narrativeCoherence: BeatCoherence[];
  hasVideo: boolean;
  videoStale: boolean | null;
  finalVideoVersion: number | null;
}

export interface PreviewClip {
  label: string;
  src: string;
  sourceIn: number;
  sourceOut: number;
}

// Drag-and-drop payload for dragging a Bin candidate onto the Sequence.
export const CANDIDATE_DRAG_MIME = 'application/x-candidate';

export interface CandidateDragPayload {
  beatId: number;
  sourceFile: string;
}
