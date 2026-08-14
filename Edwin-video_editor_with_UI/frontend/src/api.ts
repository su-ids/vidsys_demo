import type { State } from './types';

async function request<T>(path: string, options?: RequestInit): Promise<T> {
  const res = await fetch(path, {
    headers: { 'Content-Type': 'application/json' },
    ...options,
  });
  if (!res.ok) {
    const body = await res.json().catch(() => null);
    throw new Error(body?.detail ?? `${res.status} ${res.statusText}`);
  }
  return res.json();
}

export const getState = () => request<State>('/api/state');

export const runPipeline = (narrative: string, useRerank: boolean, useOwlv2: boolean) =>
  request<State>('/api/pipeline/run', {
    method: 'POST',
    body: JSON.stringify({ narrative, use_rerank: useRerank, use_owlv2: useOwlv2 }),
  });

export const getExampleNarratives = () =>
  request<{ narratives: string[] }>('/api/example-narratives');

export const getProgress = () => request<{ stage: string | null }>('/api/progress');

export const selectClip = (beatId: number, sourceFile: string) =>
  request<State>(`/api/beats/${beatId}/select`, {
    method: 'POST',
    body: JSON.stringify({ source_file: sourceFile }),
  });

export const resetClip = (beatId: number) =>
  request<State>(`/api/beats/${beatId}/reset`, { method: 'POST' });

export const removeFromSequence = (beatId: number) =>
  request<State>(`/api/beats/${beatId}/remove`, { method: 'POST' });

export const addToSequence = (beatId: number) =>
  request<State>(`/api/beats/${beatId}/add`, { method: 'POST' });

export const tuneNarration = (beatId: number, speed: number, volumeDb: number) =>
  request<State>(`/api/beats/${beatId}/narration-tune`, {
    method: 'POST',
    body: JSON.stringify({ speed, volume_db: volumeDb }),
  });

export const reorderTimeline = (order: number[]) =>
  request<State>('/api/timeline/reorder', {
    method: 'POST',
    body: JSON.stringify({ order }),
  });

export const renarrateTimeline = () =>
  request<State>('/api/timeline/renarrate', { method: 'POST' });

export const renderVideo = () => request<State>('/api/render', { method: 'POST' });

// FormData upload -- bypasses request()'s hardcoded JSON content-type, which
// would break the browser's multipart boundary.
export const addAudioTrack = async (file: File, startTime: number, volumeDb: number) => {
  const body = new FormData();
  body.append('file', file);
  body.append('start_time', String(startTime));
  body.append('volume_db', String(volumeDb));
  const res = await fetch('/api/audio-tracks', { method: 'POST', body });
  if (!res.ok) {
    const errBody = await res.json().catch(() => null);
    throw new Error(errBody?.detail ?? `${res.status} ${res.statusText}`);
  }
  return res.json() as Promise<State>;
};

export const updateAudioTrack = (
  trackId: number,
  patch: { start_time?: number; volume_db?: number; muted?: boolean }
) =>
  request<State>(`/api/audio-tracks/${trackId}`, {
    method: 'PATCH',
    body: JSON.stringify(patch),
  });

export const removeAudioTrack = (trackId: number) =>
  request<State>(`/api/audio-tracks/${trackId}`, { method: 'DELETE' });

export const addVideoTrack = async (file: File, startTime: number, opacity: number) => {
  const body = new FormData();
  body.append('file', file);
  body.append('start_time', String(startTime));
  body.append('opacity', String(opacity));
  const res = await fetch('/api/video-tracks', { method: 'POST', body });
  if (!res.ok) {
    const errBody = await res.json().catch(() => null);
    throw new Error(errBody?.detail ?? `${res.status} ${res.statusText}`);
  }
  return res.json() as Promise<State>;
};

export const updateVideoTrack = (
  trackId: number,
  patch: { start_time?: number; opacity?: number; hidden?: boolean }
) =>
  request<State>(`/api/video-tracks/${trackId}`, {
    method: 'PATCH',
    body: JSON.stringify(patch),
  });

export const removeVideoTrack = (trackId: number) =>
  request<State>(`/api/video-tracks/${trackId}`, { method: 'DELETE' });

export const reorderVideoTracks = (order: number[]) =>
  request<State>('/api/video-tracks/reorder', {
    method: 'POST',
    body: JSON.stringify({ order }),
  });

export const clipUrl = (filename: string) => `/api/media/clip/${encodeURIComponent(filename)}`;

export const narrationUrl = (beatId: number) => `/api/media/narration/${beatId}`;

export const audioTrackUrl = (trackId: number) => `/api/media/audio/${trackId}`;

export const videoTrackUrl = (trackId: number) => `/api/media/video-track/${trackId}`;

// version busts the browser's cache after a re-render -- without it the
// URL never changes, so the browser (and React's key-based remount) can
// keep showing whatever was rendered before.
export const finalVideoUrl = (version?: number | null) =>
  version != null ? `/api/media/final?v=${version}` : '/api/media/final';
