import { useEffect, useRef, useState } from 'react';
import './App.css';
import TopBar from './components/TopBar';
import MediaPool from './components/MediaPool';
import ClipPreview from './components/ClipPreview';
import SequenceViewer, { type SeekRequest } from './components/SequenceViewer';
import Timeline from './components/Timeline';
import BeatContextMenu from './components/BeatContextMenu';
import GenerationProgress from './components/GenerationProgress';
import ExampleNarratives from './components/ExampleNarratives';
import NarrativePanel from './components/NarrativePanel';
import CoherencePanel from './components/CoherencePanel';
import ResizeHandle from './components/ResizeHandle';
import {
  getState,
  getProgress,
  runPipeline,
  selectClip,
  resetClip,
  removeFromSequence,
  addToSequence,
  reorderTimeline,
  renarrateTimeline,
  tuneNarration,
  addAudioTrack,
  updateAudioTrack,
  removeAudioTrack,
  addVideoTrack,
  updateVideoTrack,
  removeVideoTrack,
  reorderVideoTracks,
  renderVideo,
  clipUrl,
  getExampleNarratives,
} from './api';
import type { Candidate, PreviewClip, State } from './types';

const EMPTY_STATE: State = {
  beats: null,
  candidates: null,
  timeline: null,
  narrativeCoherence: [],
  hasVideo: false,
  videoStale: null,
  finalVideoVersion: null,
};

// Mirrors the stage keys server.py's run_pipeline() reports via
// GET /api/progress (set_stage calls bracketing each subprocess step) --
// keeping the copy here rather than on the backend so wording changes don't
// need a server restart.
const STAGE_LABELS: Record<string, string> = {
  planning: 'Planning beats…',
  retrieving: 'Searching the clip library…',
  reranking: 'Checking coherence…',
  timeline: 'Building the timeline…',
  verifying: 'Verifying objects…',
};

export default function App() {
  // Deliberately does not fetch /api/state on mount -- opening the UI (or
  // clicking the brand/logo, see handleNewProject) always starts from a
  // clean slate, regardless of whatever a previous session left on disk.
  const [state, setState] = useState<State>(EMPTY_STATE);
  const [narrative, setNarrative] = useState('');
  const [useRerank, setUseRerank] = useState(true);
  const [useOwlv2, setUseOwlv2] = useState(false);
  const [busy, setBusy] = useState<string | null>(null);
  const [stage, setStage] = useState<string | null>(null);
  // Bumped only when a fresh full pipeline run (Generate/Update) completes --
  // lets SequenceViewer reset its Live Preview playhead even in the common
  // case where the new timeline happens to have the exact same beat-ID
  // sequence as the old one (same beat count), which its own sequenceSignature
  // (just the beat-ID list) can't detect on its own.
  const [timelineGeneration, setTimelineGeneration] = useState(0);
  const [error, setError] = useState<string | null>(null);
  const [selectedBeatId, setSelectedBeatId] = useState<number | null>(null);
  const [previewClip, setPreviewClip] = useState<PreviewClip | null>(null);
  const [contextMenu, setContextMenu] = useState<{ beatId: number; x: number; y: number } | null>(null);
  const [exampleNarratives, setExampleNarratives] = useState<string[]>([]);
  const [playheadPosition, setPlayheadPosition] = useState(0);
  const [seekRequest, setSeekRequest] = useState<SeekRequest | null>(null);
  const seekTokenRef = useRef(0);

  // Resizable Bin / Source Monitor / Program Monitor columns -- Program
  // Monitor always takes whatever's left (1fr) so it's the one that grows
  // biggest by default, matching Premiere's layout emphasis on the program
  // output over the source clip preview.
  const MIN_PANEL_WIDTH = 220;
  const [binWidth, setBinWidth] = useState(300);
  const [clipPreviewWidth, setClipPreviewWidth] = useState(360);

  // Resizable Timeline row height, bigger default than before.
  const MIN_TIMELINE_HEIGHT = 140;
  const [timelineHeight, setTimelineHeight] = useState(320);

  useEffect(() => {
    // Static on-ramp content, not per-session pipeline state -- safe to
    // fetch on load unlike /api/state, which is deliberately never
    // auto-fetched (see handleNewProject).
    getExampleNarratives()
      .then((r) => setExampleNarratives(r.narratives))
      .catch(() => setExampleNarratives([]));
  }, []);

  // Only 'generate'/'update' hit /api/pipeline/run, the multi-stage endpoint
  // server.py reports real progress for -- other busy labels (select,
  // render, reorder, ...) are one-shot and have nothing to poll.
  useEffect(() => {
    if (busy !== 'generate' && busy !== 'update') {
      setStage(null);
      return;
    }
    let cancelled = false;
    const poll = () => {
      getProgress()
        .then((r) => { if (!cancelled) setStage(r.stage); })
        .catch(() => {}); // a missed poll isn't worth surfacing as an error
    };
    poll();
    const id = setInterval(poll, 600);
    return () => {
      cancelled = true;
      clearInterval(id);
    };
  }, [busy]);

  const stageLabel = stage ? (STAGE_LABELS[stage] ?? 'Working…') : null;

  async function withBusy(label: string, action: () => Promise<State>, opts?: { resetPlayback?: boolean }) {
    setBusy(label);
    setError(null);
    try {
      const next = await action();
      setState(next);
      if (opts?.resetPlayback) setTimelineGeneration((g) => g + 1);
    } catch (e) {
      setError(e instanceof Error ? e.message : String(e));
    } finally {
      setBusy(null);
    }
  }

  const handleNewProject = () => {
    if (busy) return; // don't reset out from under an in-flight request
    setState(EMPTY_STATE);
    setNarrative('');
    setSelectedBeatId(null);
    setPreviewClip(null);
    setError(null);
  };

  const handleRestore = () => {
    setPreviewClip(null);
    setSelectedBeatId(null);
    void withBusy('restore', () => getState());
  };

  const handleGenerate = () => {
    setPreviewClip(null);
    setSelectedBeatId(null);
    void withBusy('generate', () => runPipeline(narrative, useRerank, useOwlv2), { resetPlayback: true });
  };

  const handleRender = () => void withBusy('render', () => renderVideo());

  const handleUpdateNarrative = () => {
    setPreviewClip(null);
    setSelectedBeatId(null);
    void withBusy('update', () => runPipeline(narrative, useRerank, useOwlv2), { resetPlayback: true });
  };

  const handleUseExample = (example: string) => {
    if (busy) return;
    setNarrative(example);
  };

  const handleSelect = (beatId: number, candidate: Candidate) => {
    setSelectedBeatId(beatId);
    void withBusy('select', () => selectClip(beatId, candidate.source_file));
  };

  const handleReset = (beatId: number) => {
    setSelectedBeatId(beatId);
    void withBusy('reset', () => resetClip(beatId));
  };

  const handleRemove = (beatId: number) => {
    if (selectedBeatId === beatId) setSelectedBeatId(null);
    void withBusy('remove', () => removeFromSequence(beatId));
  };

  const handleAdd = (beatId: number) => {
    setSelectedBeatId(beatId);
    void withBusy('add', () => addToSequence(beatId));
  };

  const handleReorder = (order: number[]) => void withBusy('reorder', () => reorderTimeline(order));

  const handleRenarrate = () => void withBusy('renarrate', () => renarrateTimeline());

  const handleTuneNarration = (beatId: number, speed: number, volumeDb: number) => {
    setSelectedBeatId(beatId);
    void withBusy('tune', () => tuneNarration(beatId, speed, volumeDb));
  };

  const handleAddAudioTrack = (file: File) =>
    void withBusy('add-audio', () => addAudioTrack(file, 0, -15));

  const handleUpdateAudioTrack = (
    trackId: number,
    patch: { start_time?: number; volume_db?: number; muted?: boolean }
  ) => void withBusy('tune-audio', () => updateAudioTrack(trackId, patch));

  const handleRemoveAudioTrack = (trackId: number) =>
    void withBusy('remove-audio', () => removeAudioTrack(trackId));

  const handleAddVideoTrack = (file: File) =>
    void withBusy('add-video', () => addVideoTrack(file, 0, 100));

  const handleUpdateVideoTrack = (
    trackId: number,
    patch: { start_time?: number; opacity?: number; hidden?: boolean }
  ) => void withBusy('tune-video', () => updateVideoTrack(trackId, patch));

  const handleRemoveVideoTrack = (trackId: number) =>
    void withBusy('remove-video', () => removeVideoTrack(trackId));

  const handleReorderVideoTracks = (order: number[]) =>
    void withBusy('reorder-video', () => reorderVideoTracks(order));

  const handleSeek = (time: number) => {
    seekTokenRef.current += 1;
    setSeekRequest({ time, token: seekTokenRef.current });
  };

  const handleDropCandidate = (beatId: number, sourceFile: string) => {
    setSelectedBeatId(beatId);
    const wasInSequence = inSequenceBeatIds.has(beatId);
    void withBusy('assign', async () => {
      const afterSelect = await selectClip(beatId, sourceFile);
      // select() updates the beat's existing shot in place if it's already
      // in the sequence; only beats that weren't there yet need an /add.
      if (wasInSequence) return afterSelect;
      return addToSequence(beatId);
    });
  };

  const handleShowContextMenu = (beatId: number, x: number, y: number) => {
    setSelectedBeatId(beatId);
    setContextMenu({ beatId, x, y });
  };

  const overrideBeatIds = new Set(
    (state.candidates?.beats ?? []).filter((b) => b.is_override).map((b) => b.beat_id)
  );

  const inSequenceBeatIds = new Set((state.timeline?.shots ?? []).map((s) => s.beat_id));

  // Smooth narration only does anything once the sequence's order actually
  // differs from the original plan (beats.json, never touched by a reorder)
  // -- comparing the two tells the button whether there's anything to do
  // yet, instead of leaving "before or after reordering?" up to a tooltip.
  const originalOrder = (state.beats?.beats ?? []).map((b) => b.beat_id).join(',');
  const currentOrder = (state.timeline?.shots ?? []).map((s) => s.beat_id).join(',');
  const orderChanged = currentOrder.length > 0 && currentOrder !== originalOrder;

  const contextMenuBeat = contextMenu
    ? (state.candidates?.beats ?? []).find((b) => b.beat_id === contextMenu.beatId)
    : undefined;

  const handlePreviewCandidate = (beatId: number, candidate: Candidate) => {
    setSelectedBeatId(beatId);
    setPreviewClip({
      label: `Beat ${beatId} candidate — ${candidate.source_file}`,
      src: clipUrl(candidate.source_file),
      sourceIn: candidate.start_sec,
      sourceOut: candidate.end_sec,
    });
  };

  const handlePreviewShot = (beatId: number) => {
    setSelectedBeatId(beatId);
    const shot = state.timeline?.shots.find((s) => s.beat_id === beatId);
    if (!shot) return;
    const primary = shot.segments[0];
    setPreviewClip({
      label: `Beat ${beatId} on timeline — ${primary.clip}`,
      src: clipUrl(primary.clip),
      sourceIn: primary.source_in,
      sourceOut: primary.source_out,
    });
    // The whole sequence plays as one continuous video in the Program
    // Monitor -- clicking a beat anywhere in the Timeline (its shot block,
    // or a narration block) should move that playhead too, not just load
    // the beat's clip into the separate Source Monitor.
    handleSeek(shot.timeline_in);
  };

  return (
    <div className="app" style={{ gridTemplateRows: `auto auto auto auto 1fr 6px ${timelineHeight}px` }}>
      <TopBar
        narrative={narrative}
        onNarrativeChange={setNarrative}
        useRerank={useRerank}
        onUseRerankChange={setUseRerank}
        useOwlv2={useOwlv2}
        onUseOwlv2Change={setUseOwlv2}
        onNewProject={handleNewProject}
        onGenerate={handleGenerate}
        onRender={handleRender}
        onRestore={handleRestore}
        canRestore={!state.beats}
        busy={busy}
        stageLabel={stageLabel}
        error={error}
        hasTimeline={!!state.timeline && state.timeline.shot_count > 0}
        hasVideo={state.hasVideo}
        videoStale={state.videoStale}
      />
      <ExampleNarratives narratives={exampleNarratives} disabled={!!busy} onSelect={handleUseExample} />
      <NarrativePanel
        narrative={narrative}
        onNarrativeChange={setNarrative}
        originalNarrative={state.timeline?.narrative ?? state.beats?.narrative ?? null}
        onUpdate={handleUpdateNarrative}
        busy={busy}
      />
      <CoherencePanel coherence={state.narrativeCoherence} />
      <div
        className="main"
        style={{ gridTemplateColumns: `${binWidth}px 6px ${clipPreviewWidth}px 6px 1fr` }}
      >
        <MediaPool
          candidateBeats={state.candidates?.beats ?? []}
          selectedBeatId={selectedBeatId}
          inSequenceBeatIds={inSequenceBeatIds}
          busy={busy}
          stageLabel={stageLabel}
          onPreview={handlePreviewCandidate}
          onSelect={handleSelect}
          onReset={handleReset}
          onAdd={handleAdd}
        />
        <ResizeHandle onResize={(dx) => setBinWidth((w) => Math.max(MIN_PANEL_WIDTH, w + dx))} />
        <ClipPreview previewClip={previewClip} />
        <ResizeHandle onResize={(dx) => setClipPreviewWidth((w) => Math.max(MIN_PANEL_WIDTH, w + dx))} />
        <SequenceViewer
          shots={state.timeline?.shots ?? []}
          audioTracks={state.timeline?.audio_tracks ?? []}
          videoTracks={state.timeline?.video_tracks ?? []}
          hasVideo={state.hasVideo}
          videoStale={state.videoStale}
          finalVideoVersion={state.finalVideoVersion}
          busy={busy}
          stageLabel={stageLabel}
          timelineGeneration={timelineGeneration}
          onPositionChange={setPlayheadPosition}
          seekRequest={seekRequest}
        />
      </div>
      <ResizeHandle
        axis="y"
        onResize={(dy) => setTimelineHeight((h) => Math.max(MIN_TIMELINE_HEIGHT, h - dy))}
      />
      <Timeline
        shots={state.timeline?.shots ?? []}
        totalDuration={state.timeline?.total_duration ?? 0}
        selectedBeatId={selectedBeatId}
        overrideBeatIds={overrideBeatIds}
        busy={busy}
        stageLabel={stageLabel}
        onSelect={handlePreviewShot}
        onReorder={handleReorder}
        onContextMenu={handleShowContextMenu}
        onDropCandidate={handleDropCandidate}
        onTuneNarration={handleTuneNarration}
        audioTracks={state.timeline?.audio_tracks ?? []}
        onAddAudioTrack={handleAddAudioTrack}
        onUpdateAudioTrack={handleUpdateAudioTrack}
        onRemoveAudioTrack={handleRemoveAudioTrack}
        videoTracks={state.timeline?.video_tracks ?? []}
        onAddVideoTrack={handleAddVideoTrack}
        onUpdateVideoTrack={handleUpdateVideoTrack}
        onRemoveVideoTrack={handleRemoveVideoTrack}
        onReorderVideoTracks={handleReorderVideoTracks}
        playheadPosition={playheadPosition}
        onSeek={handleSeek}
        onRenarrate={handleRenarrate}
        orderChanged={orderChanged}
      />
      {contextMenu && contextMenuBeat && (
        <BeatContextMenu
          beat={contextMenuBeat}
          shot={state.timeline?.shots.find((s) => s.beat_id === contextMenu.beatId)}
          x={contextMenu.x}
          y={contextMenu.y}
          busy={!!busy}
          onClose={() => setContextMenu(null)}
          onPreview={handlePreviewCandidate}
          onSelectCandidate={handleSelect}
          onReset={handleReset}
          onRemove={handleRemove}
          onTuneNarration={handleTuneNarration}
        />
      )}
      {(busy === 'generate' || busy === 'update') && (
        <GenerationProgress stage={stage} useRerank={useRerank} useOwlv2={useOwlv2} />
      )}
    </div>
  );
}
