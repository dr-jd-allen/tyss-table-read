import React, { useCallback, useEffect, useMemo, useRef, useState } from 'react';
import {
  Download,
  Magnet,
  Music,
  Pause,
  Play,
  Plus,
  RotateCcw,
  Save,
  SkipBack,
  Sliders,
  Trash2,
  Volume2,
  VolumeX,
  ZoomIn,
} from 'lucide-react';
import type {
  ChapterAssetsBundle,
  ChapterTimeline,
  SceneAudioAsset,
  TimelineClip,
  TimelineTrack,
} from '../types';

interface MultiTrackTimelineProps {
  timeline: ChapterTimeline;
  assets?: ChapterAssetsBundle;
  onSaveTimeline: (nextTimeline: ChapterTimeline) => Promise<void>;
  onRepackFromScript: () => Promise<void>;
  onAddSceneAsset: (asset: SceneAudioAsset, trackId: string, startSec: number) => Promise<void>;
  onJumpToTurn: (turnIndex: number) => void;
  onOpenExport: () => void;
  onNotify: (msg: string) => void;
}

function formatTimecode(sec: number): string {
  const clamped = Math.max(0, sec);
  const mins = Math.floor(clamped / 60);
  const rem = clamped - mins * 60;
  return `${String(mins).padStart(2, '0')}:${rem.toFixed(1).padStart(4, '0')}`;
}

export function MultiTrackTimeline({
  timeline,
  assets,
  onSaveTimeline,
  onRepackFromScript,
  onAddSceneAsset,
  onJumpToTurn,
  onOpenExport,
  onNotify,
}: MultiTrackTimelineProps) {
  const [localTl, setLocalTl] = useState<ChapterTimeline>(timeline);
  const [pxPerSec, setPxPerSec] = useState<number>(58);
  const [editMode, setEditMode] = useState<'slip' | 'ripple'>('slip');
  const [snapEnabled, setSnapEnabled] = useState<boolean>(true);
  const [selectedClipId, setSelectedClipId] = useState<string | null>(timeline.clips[0]?.id || null);
  const [playheadSec, setPlayheadSec] = useState<number>(0);
  const [isPlaying, setIsPlaying] = useState<boolean>(false);
  const [assetDrawerOpen, setAssetDrawerOpen] = useState<boolean>(false);
  const [dirty, setDirty] = useState<boolean>(false);

  // Sync incoming timeline updates when chapter changes or new takes render
  useEffect(() => {
    setLocalTl(timeline);
    setDirty(false);
    if (!selectedClipId || !timeline.clips.some((c) => c.id === selectedClipId)) {
      setSelectedClipId(timeline.clips[0]?.id || null);
    }
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [timeline]);

  // Web Audio API real-time multi-track engine refs
  const audioCtxRef = useRef<AudioContext | null>(null);
  const bufferCacheRef = useRef<Map<string, AudioBuffer>>(new Map());
  const activeSourcesRef = useRef<AudioBufferSourceNode[]>([]);
  const trackGainNodesRef = useRef<Map<string, GainNode>>(new Map());
  const trackPanNodesRef = useRef<Map<string, StereoPannerNode>>(new Map());
  const rafRef = useRef<number | null>(null);
  const playStartWallRef = useRef<number>(0);
  const playStartOffsetRef = useRef<number>(0);

  // Drag state ref
  const scrollWrapRef = useRef<HTMLDivElement | null>(null);
  const dragRef = useRef<{
    clipId: string;
    origStartSec: number;
    origTrackIdx: number;
    pointerStartX: number;
    pointerStartY: number;
    snapshotClips: TimelineClip[];
  } | null>(null);

  const stopEngine = useCallback(() => {
    if (rafRef.current !== null) {
      window.cancelAnimationFrame(rafRef.current);
      rafRef.current = null;
    }
    for (const src of activeSourcesRef.current) {
      try {
        src.stop();
        src.disconnect();
      } catch {
        // already stopped
      }
    }
    activeSourcesRef.current = [];
    setIsPlaying(false);
  }, []);

  useEffect(() => {
    return () => {
      stopEngine();
      if (audioCtxRef.current && audioCtxRef.current.state !== 'closed') {
        void audioCtxRef.current.close();
      }
    };
  }, [stopEngine]);

  const anySolo = useMemo(() => localTl.tracks.some((t) => t.solo), [localTl.tracks]);

  const computeEffectiveTrackGain = useCallback(
    (tr: TimelineTrack): number => {
      if (tr.mute) return 0;
      if (anySolo && !tr.solo) return 0;
      return Math.pow(10, tr.volume_db / 20);
    },
    [anySolo]
  );

  // Live update Web Audio track faders & pans while playing!
  useEffect(() => {
    const ctx = audioCtxRef.current;
    if (!ctx) return;
    for (const tr of localTl.tracks) {
      const gNode = trackGainNodesRef.current.get(tr.id);
      if (gNode) {
        gNode.gain.setTargetAtTime(computeEffectiveTrackGain(tr), ctx.currentTime, 0.02);
      }
      const pNode = trackPanNodesRef.current.get(tr.id);
      if (pNode) {
        pNode.pan.setTargetAtTime(Math.max(-1, Math.min(1, tr.pan)), ctx.currentTime, 0.02);
      }
    }
  }, [localTl.tracks, computeEffectiveTrackGain]);

  const ensureAudioContext = (): AudioContext => {
    if (!audioCtxRef.current || audioCtxRef.current.state === 'closed') {
      audioCtxRef.current = new AudioContext();
    }
    if (audioCtxRef.current.state === 'suspended') {
      void audioCtxRef.current.resume();
    }
    return audioCtxRef.current;
  };

  const loadClipBuffer = async (ctx: AudioContext, url: string): Promise<AudioBuffer | null> => {
    const cached = bufferCacheRef.current.get(url);
    if (cached) return cached;
    try {
      const res = await fetch(url);
      if (!res.ok) return null;
      const arr = await res.arrayBuffer();
      const decoded = await ctx.decodeAudioData(arr);
      bufferCacheRef.current.set(url, decoded);
      return decoded;
    } catch {
      return null;
    }
  };

  const startPlayback = async (fromSec: number, soloClipOnly?: TimelineClip) => {
    stopEngine();
    const ctx = ensureAudioContext();
    const clipsToSchedule = soloClipOnly
      ? [soloClipOnly]
      : localTl.clips.filter((c) => c.start_sec + c.duration_sec > fromSec + 0.01);

    if (clipsToSchedule.length === 0) {
      setPlayheadSec(0);
      return;
    }

    // Pre-decode buffers in parallel
    const uniqueUrls = Array.from(new Set(clipsToSchedule.map((c) => c.stream_url)));
    await Promise.all(uniqueUrls.map((u) => loadClipBuffer(ctx, u)));

    // Build per-track gain -> pan -> wet FX -> destination chains
    trackGainNodesRef.current.clear();
    trackPanNodesRef.current.clear();

    for (const tr of localTl.tracks) {
      const gNode = ctx.createGain();
      gNode.gain.value = soloClipOnly ? 1.0 : computeEffectiveTrackGain(tr);
      const pNode = ctx.createStereoPanner();
      pNode.pan.value = Math.max(-1, Math.min(1, tr.pan));

      gNode.connect(pNode);

      if (tr.fx_preset === 'internal_thought') {
        // Subtle close-room stereo reflections
        const dry = ctx.createGain();
        dry.gain.value = 0.86;
        const delayL = ctx.createDelay(0.2);
        delayL.delayTime.value = 0.032;
        const wetG = ctx.createGain();
        wetG.gain.value = 0.22;
        pNode.connect(dry);
        dry.connect(ctx.destination);
        pNode.connect(delayL);
        delayL.connect(wetG);
        wetG.connect(ctx.destination);
      } else if (tr.fx_preset === 'telepathy_psychic') {
        // Illithid / Dream Guardian stereo psionic shimmer delay
        const dry = ctx.createGain();
        dry.gain.value = 0.82;
        const d1 = ctx.createDelay(0.5);
        d1.delayTime.value = 0.105;
        const fb = ctx.createGain();
        fb.gain.value = 0.28;
        const wet = ctx.createGain();
        wet.gain.value = 0.28;
        pNode.connect(dry);
        dry.connect(ctx.destination);
        pNode.connect(d1);
        d1.connect(fb);
        fb.connect(d1);
        d1.connect(wet);
        wet.connect(ctx.destination);
      } else {
        pNode.connect(ctx.destination);
      }

      trackGainNodesRef.current.set(tr.id, gNode);
      trackPanNodesRef.current.set(tr.id, pNode);
    }

    const now = ctx.currentTime + 0.04;
    playStartWallRef.current = now;
    playStartOffsetRef.current = soloClipOnly ? soloClipOnly.start_sec : fromSec;

    for (const clip of clipsToSchedule) {
      const buf = bufferCacheRef.current.get(clip.stream_url);
      const destTrackNode = trackGainNodesRef.current.get(clip.track_id);
      if (!buf || !destTrackNode) continue;

      const src = ctx.createBufferSource();
      src.buffer = buf;

      const clipGain = ctx.createGain();
      const linGain = Math.pow(10, (clip.gain_db || 0) / 20);

      const relStart = soloClipOnly ? 0 : clip.start_sec - fromSec;
      const when = now + Math.max(0, relStart);
      const intoClip = relStart < 0 ? -relStart : 0;
      const bufOffset = Math.min(buf.duration - 0.02, (clip.trim_start_sec || 0) + intoClip);
      const playDur = Math.max(0.03, clip.duration_sec - intoClip);

      // Envelope fades
      const fadeInSec = Math.min(playDur * 0.4, Math.max(0.005, (clip.fade_in_ms || 10) / 1000));
      const fadeOutSec = Math.min(playDur * 0.4, Math.max(0.005, (clip.fade_out_ms || 14) / 1000));
      if (intoClip <= 0.01 && fadeInSec > 0.006) {
        clipGain.gain.setValueAtTime(0.001, when);
        clipGain.gain.linearRampToValueAtTime(linGain, when + fadeInSec);
      } else {
        clipGain.gain.setValueAtTime(linGain, when);
      }
      if (fadeOutSec > 0.006) {
        clipGain.gain.setValueAtTime(linGain, when + playDur - fadeOutSec);
        clipGain.gain.linearRampToValueAtTime(0.0001, when + playDur);
      }

      src.connect(clipGain);
      clipGain.connect(destTrackNode);
      src.start(when, Math.max(0, bufOffset), playDur);
      activeSourcesRef.current.push(src);
    }

    setIsPlaying(true);
    const maxSec = soloClipOnly
      ? soloClipOnly.start_sec + soloClipOnly.duration_sec
      : localTl.total_duration_sec;

    const tick = () => {
      if (!audioCtxRef.current) return;
      const elapsed = audioCtxRef.current.currentTime - playStartWallRef.current;
      const cur = playStartOffsetRef.current + Math.max(0, elapsed);
      if (cur >= maxSec) {
        setPlayheadSec(soloClipOnly ? soloClipOnly.start_sec : 0);
        stopEngine();
        return;
      }
      setPlayheadSec(cur);
      rafRef.current = window.requestAnimationFrame(tick);
    };
    rafRef.current = window.requestAnimationFrame(tick);
  };

  // Spacebar play/pause inside timeline view
  useEffect(() => {
    const onKey = (e: KeyboardEvent) => {
      const tag = (e.target as HTMLElement)?.tagName;
      if (tag === 'INPUT' || tag === 'TEXTAREA' || tag === 'SELECT') return;
      if ((e.target as HTMLElement)?.closest('dialog')) return;
      if (e.code === 'Space') {
        e.preventDefault();
        if (isPlaying) stopEngine();
        else void startPlayback(playheadSec);
      }
    };
    window.addEventListener('keydown', onKey);
    return () => window.removeEventListener('keydown', onKey);
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [isPlaying, playheadSec, localTl]);

  const commitTimeline = useCallback(
    async (nextTl: ChapterTimeline) => {
      setLocalTl(nextTl);
      setDirty(false);
      try {
        const saved = await onSaveTimeline(nextTl);
        void saved;
      } catch (err) {
        onNotify(`Timeline save failed: ${(err as Error).message}`);
      }
    },
    [onSaveTimeline, onNotify]
  );

  // Pointer drag-and-drop repositioning on tracks (Free/Slip + Ripple + Snap!)
  const handleClipPointerDown = (e: React.PointerEvent, clip: TimelineClip, trackIdx: number) => {
    if (e.button !== 0) return;
    e.stopPropagation();
    (e.currentTarget as HTMLElement).setPointerCapture(e.pointerId);
    setSelectedClipId(clip.id);
    dragRef.current = {
      clipId: clip.id,
      origStartSec: clip.start_sec,
      origTrackIdx: trackIdx,
      pointerStartX: e.clientX,
      pointerStartY: e.clientY,
      snapshotClips: localTl.clips.map((c) => ({ ...c })),
    };
  };

  const handleClipPointerMove = (e: React.PointerEvent) => {
    const st = dragRef.current;
    if (!st) return;
    const dx = e.clientX - st.pointerStartX;
    const dy = e.clientY - st.pointerStartY;
    const deltaSec = dx / pxPerSec;
    let candidateStart = Math.max(0, st.origStartSec + deltaSec);

    if (snapEnabled) {
      // Snap to 0.05s grid or nearby clip start/end edges within 9px
      const snapTolSec = 9 / pxPerSec;
      let snapped = Math.round(candidateStart * 20) / 20;
      for (const other of st.snapshotClips) {
        if (other.id === st.clipId) continue;
        const edges = [other.start_sec, other.start_sec + other.duration_sec];
        for (const edge of edges) {
          if (Math.abs(candidateStart - edge) <= snapTolSec) {
            snapped = edge;
            break;
          }
        }
      }
      candidateStart = Math.max(0, Number(snapped.toFixed(3)));
    } else {
      candidateStart = Math.max(0, Number(candidateStart.toFixed(3)));
    }

    const rowShift = Math.round(dy / 64);
    const nextTrackIdx = Math.max(0, Math.min(localTl.tracks.length - 1, st.origTrackIdx + rowShift));
    const targetTrack = localTl.tracks[nextTrackIdx];
    const actualDelta = candidateStart - st.origStartSec;

    const nextClips = st.snapshotClips.map((c) => {
      if (c.id === st.clipId) {
        // Keep voice clips on dialogue/fx tracks and sfx/score on sfx/score unless explicitly dropped
        const allowTrackChange =
          (c.kind === 'voice' && (targetTrack.kind === 'dialogue' || targetTrack.kind === 'fx')) ||
          (c.kind !== 'voice' && (targetTrack.kind === 'sfx' || targetTrack.kind === 'score'));
        return {
          ...c,
          start_sec: candidateStart,
          track_id: allowTrackChange ? targetTrack.id : c.track_id,
          user_positioned: true,
        };
      }
      if (editMode === 'ripple' && c.kind === 'voice' && c.start_sec >= st.origStartSec + 0.02) {
        return {
          ...c,
          start_sec: Math.max(0, Number((c.start_sec + actualDelta).toFixed(3))),
          user_positioned: true,
        };
      }
      return c;
    });

    const maxEnd = nextClips.reduce((m, c) => Math.max(m, c.start_sec + c.duration_sec), 5);
    setLocalTl((prev) => ({
      ...prev,
      total_duration_sec: Number((maxEnd + 0.8).toFixed(2)),
      clips: nextClips,
    }));
    setDirty(true);
  };

  const handleClipPointerUp = (e: React.PointerEvent) => {
    if (!dragRef.current) return;
    try {
      (e.currentTarget as HTMLElement).releasePointerCapture(e.pointerId);
    } catch {
      // ignore
    }
    dragRef.current = null;
    void commitTimeline(localTl);
  };

  const updateTrack = (trackId: string, patch: Partial<TimelineTrack>, persist = false) => {
    const nextTracks = localTl.tracks.map((t) => (t.id === trackId ? { ...t, ...patch } : t));
    const nextTl = { ...localTl, tracks: nextTracks };
    setLocalTl(nextTl);
    setDirty(true);
    if (persist) {
      void commitTimeline(nextTl);
    }
  };

  const updateSelectedClip = (clipId: string, patch: Partial<TimelineClip>, persist = false) => {
    const nextClips = localTl.clips.map((c) => {
      if (c.id !== clipId) return c;
      const merged = { ...c, ...patch, user_positioned: true };
      merged.duration_sec = Number(
        Math.max(0.05, merged.source_duration_sec - merged.trim_start_sec - merged.trim_end_sec).toFixed(3)
      );
      return merged;
    });
    const maxEnd = nextClips.reduce((m, c) => Math.max(m, c.start_sec + c.duration_sec), 5);
    const nextTl = { ...localTl, clips: nextClips, total_duration_sec: Number((maxEnd + 0.8).toFixed(2)) };
    setLocalTl(nextTl);
    setDirty(true);
    if (persist) {
      void commitTimeline(nextTl);
    }
  };

  const removeClip = (clipId: string) => {
    const nextClips = localTl.clips.filter((c) => c.id !== clipId);
    const nextTl = { ...localTl, clips: nextClips };
    setSelectedClipId(nextClips[0]?.id || null);
    void commitTimeline(nextTl);
  };

  const selectedClip = localTl.clips.find((c) => c.id === selectedClipId) || null;
  const canvasWidthPx = Math.max(920, Math.ceil((localTl.total_duration_sec + 4) * pxPerSec));

  // Generate ruler ticks every 1s / 5s depending on zoom
  const tickStepSec = pxPerSec >= 90 ? 1 : pxPerSec >= 45 ? 2 : 5;
  const ticks: number[] = [];
  for (let t = 0; t <= localTl.total_duration_sec + 4; t += tickStepSec) {
    ticks.push(t);
  }

  const totalAssetsCount = (assets?.sfx.length || 0) + (assets?.musical_score.length || 0);

  return (
    <div className="daw-shell">
      {/* Top Studio Transport & Tool Strip */}
      <div className="daw-transport-bar">
        <div className="control-row">
          <button
            id="btn-daw-play"
            type="button"
            className="btn btn-primary"
            onClick={() => {
              if (isPlaying) stopEngine();
              else void startPlayback(playheadSec);
            }}
          >
            {isPlaying ? <Pause size={15} /> : <Play size={15} />}
            {isPlaying ? 'Pause Mix' : 'Play Multi-Track'}
          </button>

          <button
            type="button"
            className="btn btn-sm"
            title="Return playhead to 00:00.0"
            onClick={() => {
              stopEngine();
              setPlayheadSec(0);
            }}
          >
            <SkipBack size={14} />
          </button>

          <div className="daw-timecode" aria-label="Playhead timecode">
            <span>{formatTimecode(playheadSec)}</span>
            <span style={{ opacity: 0.48 }}> / {formatTimecode(localTl.total_duration_sec)}</span>
          </div>

          <div className="mode-switch" role="group" aria-label="Snippet drag mode">
            <button
              type="button"
              className={editMode === 'slip' ? 'is-selected' : ''}
              onClick={() => setEditMode('slip')}
              title="Move individual snippet freely without shifting later lines"
            >
              Free / Slip
            </button>
            <button
              type="button"
              className={editMode === 'ripple' ? 'is-selected' : ''}
              onClick={() => setEditMode('ripple')}
              title="Ripple-shift all subsequent dialogue snippets together when dragging"
            >
              Ripple Shift
            </button>
          </div>

          <button
            type="button"
            className={`btn btn-sm ${snapEnabled ? 'btn-verdigris' : ''}`}
            onClick={() => setSnapEnabled((v) => !v)}
            title="Magnetic snap to clip boundaries & 50ms grid"
          >
            <Magnet size={13} /> Snap
          </button>
        </div>

        <div className="control-row">
          <label className="control-row" style={{ fontSize: '0.74rem', color: 'var(--text-muted)', fontFamily: 'var(--font-mono)' }}>
            <ZoomIn size={13} />
            <input
              type="range"
              min={22}
              max={160}
              step={4}
              aria-label="Timeline horizontal zoom"
              value={pxPerSec}
              onChange={(e) => setPxPerSec(Number(e.target.value))}
              style={{ width: 92 }}
            />
          </label>

          <button
            id="btn-toggle-scene-assets"
            type="button"
            className={`btn btn-sm ${assetDrawerOpen ? 'btn-primary' : ''}`}
            onClick={() => setAssetDrawerOpen((v) => !v)}
          >
            <Music size={13} /> SFX &amp; Score ({totalAssetsCount})
          </button>

          <button
            type="button"
            className="btn btn-sm"
            title="Re-align voice clips from script gap/overlap sliders (preserves SFX & Score)"
            onClick={() => void onRepackFromScript()}
          >
            <RotateCcw size={13} /> Re-Pack Voice Gaps
          </button>

          {dirty && (
            <button type="button" className="btn btn-sm" onClick={() => void commitTimeline(localTl)}>
              <Save size={13} /> Save Layout
            </button>
          )}

          <button
            id="btn-daw-export"
            type="button"
            className="btn btn-verdigris"
            onClick={onOpenExport}
          >
            <Download size={14} /> Bounce Master &amp; Stems
          </button>
        </div>
      </div>

      {/* Collapsible Chapter SFX & Musical Score Asset Shelf */}
      {assetDrawerOpen && (
        <div className="daw-asset-shelf">
          <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center', marginBottom: 8 }}>
            <div style={{ fontSize: '0.8rem', fontWeight: 600 }}>
              Chapter Audio Assets (`{assets?.chapter_folder || 'MEDIA_PATH'}`) — Click <code>+ Drop @ Playhead</code> to
              place at {formatTimecode(playheadSec)}
            </div>
          </div>
          <div className="daw-asset-grid">
            {(assets?.musical_score || []).map((sc) => (
              <div key={sc.asset_id} className="daw-asset-chip is-score">
                <div style={{ minWidth: 0 }}>
                  <div className="daw-asset-title">{sc.label}</div>
                  <div className="daw-asset-sub">SCORE · {sc.duration_sec}s</div>
                </div>
                <div className="control-row">
                  <button
                    type="button"
                    className="btn btn-sm"
                    onClick={() => {
                      const a = new Audio(sc.stream_url);
                      void a.play();
                    }}
                  >
                    <Play size={11} />
                  </button>
                  <button
                    type="button"
                    className="btn btn-sm btn-primary"
                    onClick={() => void onAddSceneAsset(sc, 'SCORE', playheadSec)}
                  >
                    <Plus size={11} /> Drop @ Playhead
                  </button>
                </div>
              </div>
            ))}
            {(assets?.sfx || []).map((fx) => (
              <div key={fx.asset_id} className="daw-asset-chip is-sfx">
                <div style={{ minWidth: 0 }}>
                  <div className="daw-asset-title">{fx.label}</div>
                  <div className="daw-asset-sub">SFX · {fx.duration_sec}s</div>
                </div>
                <div className="control-row">
                  <button
                    type="button"
                    className="btn btn-sm"
                    onClick={() => {
                      const a = new Audio(fx.stream_url);
                      void a.play();
                    }}
                  >
                    <Play size={11} />
                  </button>
                  <button
                    type="button"
                    className="btn btn-sm btn-verdigris"
                    onClick={() => void onAddSceneAsset(fx, 'SFX', playheadSec)}
                  >
                    <Plus size={11} /> Drop @ Playhead
                  </button>
                </div>
              </div>
            ))}
            {totalAssetsCount === 0 && (
              <div style={{ fontSize: '0.78rem', color: 'var(--text-muted)' }}>
                No `EL-SFX` or `EL-musicalScore` files found in this chapter&apos;s media folder yet.
              </div>
            )}
          </div>
        </div>
      )}

      {/* Multi-Track Arrangement Matrix (Sticky Left Mixer Strips + Scrollable Right Canvas) */}
      <div className="daw-matrix-scroll" ref={scrollWrapRef}>
        <div className="daw-matrix-inner" style={{ width: 244 + canvasWidthPx }}>
          {/* Ruler Row */}
          <div className="daw-ruler-row">
            <div className="daw-corner-cell">
              <Sliders size={12} /> TRACK MIXER ({localTl.tracks.length})
            </div>
            <div
              className="daw-ruler-canvas"
              style={{ width: canvasWidthPx }}
              onClick={(e) => {
                const rect = e.currentTarget.getBoundingClientRect();
                const clickedSec = Math.max(0, (e.clientX - rect.left) / pxPerSec);
                setPlayheadSec(clickedSec);
                if (isPlaying) {
                  void startPlayback(clickedSec);
                }
              }}
            >
              {ticks.map((t) => (
                <div key={t} className="daw-ruler-tick" style={{ left: t * pxPerSec }}>
                  <span>{formatTimecode(t)}</span>
                </div>
              ))}
              <div className="daw-playhead-cap" style={{ left: playheadSec * pxPerSec }} />
            </div>
          </div>

          {/* Track Rows */}
          {localTl.tracks.map((track, trackIdx) => {
            const trackClips = localTl.clips.filter((c) => c.track_id === track.id);
            const isDimmed = track.mute || (anySolo && !track.solo);

            return (
              <div key={track.id} className={`daw-track-row ${isDimmed ? 'is-muted' : ''}`}>
                {/* Sticky Left Track Mixer Header */}
                <div className="daw-track-header" style={{ borderLeft: `4px solid ${track.color}` }}>
                  <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center', gap: 6 }}>
                    <span className="daw-track-name" title={track.name}>
                      {track.name}
                    </span>
                    <div style={{ display: 'flex', gap: 4 }}>
                      <button
                        type="button"
                        className={`daw-ms-btn ${track.mute ? 'is-mute-on' : ''}`}
                        onClick={() => updateTrack(track.id, { mute: !track.mute }, true)}
                        title="Mute track"
                      >
                        M
                      </button>
                      <button
                        type="button"
                        className={`daw-ms-btn ${track.solo ? 'is-solo-on' : ''}`}
                        onClick={() => updateTrack(track.id, { solo: !track.solo }, true)}
                        title="Solo track"
                      >
                        S
                      </button>
                    </div>
                  </div>

                  <div className="daw-fader-line">
                    {track.mute ? <VolumeX size={11} /> : <Volume2 size={11} />}
                    <input
                      type="range"
                      min={-28}
                      max={6}
                      step={0.5}
                      aria-label={`Volume dB for ${track.name}`}
                      value={track.volume_db}
                      onChange={(e) => updateTrack(track.id, { volume_db: Number(e.target.value) }, false)}
                      onMouseUp={() => void commitTimeline(localTl)}
                    />
                    <span className="daw-fader-readout">
                      {track.volume_db > 0 ? `+${track.volume_db.toFixed(1)}` : track.volume_db.toFixed(1)}dB
                    </span>
                  </div>

                  <div className="daw-fader-line">
                    <span style={{ fontSize: '0.64rem', opacity: 0.7 }}>PAN</span>
                    <input
                      type="range"
                      min={-1}
                      max={1}
                      step={0.05}
                      aria-label={`Stereo pan for ${track.name}`}
                      value={track.pan}
                      onChange={(e) => updateTrack(track.id, { pan: Number(e.target.value) }, false)}
                      onMouseUp={() => void commitTimeline(localTl)}
                    />
                    <span className="daw-fader-readout">
                      {Math.abs(track.pan) < 0.04
                        ? 'C'
                        : track.pan < 0
                          ? `L${Math.round(Math.abs(track.pan) * 100)}`
                          : `R${Math.round(track.pan * 100)}`}
                    </span>
                  </div>
                </div>

                {/* Right Track Arrangement Lane */}
                <div
                  className="daw-track-lane"
                  style={{ width: canvasWidthPx }}
                  onDoubleClick={(e) => {
                    const rect = e.currentTarget.getBoundingClientRect();
                    setPlayheadSec(Math.max(0, (e.clientX - rect.left) / pxPerSec));
                  }}
                >
                  {trackClips.map((clip) => {
                    const leftPx = clip.start_sec * pxPerSec;
                    const widthPx = Math.max(18, clip.duration_sec * pxPerSec);
                    const isSel = clip.id === selectedClipId;
                    const peaks = clip.peaks?.length ? clip.peaks : Array(32).fill(0.25);

                    return (
                      <div
                        key={clip.id}
                        data-clip-id={clip.id}
                        className={`daw-clip ${isSel ? 'is-selected' : ''} kind-${clip.kind}`}
                        style={{
                          left: leftPx,
                          width: widthPx,
                          borderColor: isSel ? 'var(--accent)' : track.color,
                          background: `color-mix(in srgb, ${track.color} 22%, var(--bg-elevated))`,
                        }}
                        onPointerDown={(e) => handleClipPointerDown(e, clip, trackIdx)}
                        onPointerMove={handleClipPointerMove}
                        onPointerUp={handleClipPointerUp}
                        title={`${clip.label} (${clip.start_sec.toFixed(2)}s – ${(clip.start_sec + clip.duration_sec).toFixed(2)}s)`}
                      >
                        <div className="daw-clip-header">
                          <span className="daw-clip-label">{clip.label}</span>
                          {Math.abs(clip.gain_db) >= 0.1 && (
                            <span className="daw-clip-gain-tag">
                              {clip.gain_db > 0 ? `+${clip.gain_db}` : clip.gain_db}dB
                            </span>
                          )}
                        </div>
                        <div className="daw-clip-wave" aria-hidden="true">
                          {peaks.map((pk, pIdx) => (
                            <span
                              key={pIdx}
                              style={{
                                height: `${Math.max(14, Math.round(pk * 100))}%`,
                                background: track.color,
                              }}
                            />
                          ))}
                        </div>
                      </div>
                    );
                  })}

                  {/* Playhead Hairline */}
                  <div className="daw-playhead-line" style={{ left: playheadSec * pxPerSec }} />
                </div>
              </div>
            );
          })}
        </div>
      </div>

      {/* Bottom Selected Snippet Inspector */}
      {selectedClip && (
        <div className="daw-inspector-bar">
          <div style={{ flex: 1, minWidth: 220 }}>
            <div style={{ fontSize: '0.73rem', fontFamily: 'var(--font-mono)', color: 'var(--accent)' }}>
              SELECTED SNIPPET · {selectedClip.track_id} · {selectedClip.provider}
            </div>
            <div
              style={{
                fontFamily: 'var(--font-serif)',
                fontSize: '0.94rem',
                whiteSpace: 'nowrap',
                overflow: 'hidden',
                textOverflow: 'ellipsis',
              }}
            >
              {selectedClip.clean_text}
            </div>
          </div>

          <div className="control-row" style={{ gap: 12 }}>
            <label className="daw-mini-field">
              <span>Start (s)</span>
              <input
                type="number"
                step={0.05}
                min={0}
                className="text-input mono-input"
                style={{ width: 78, padding: '3px 6px', fontSize: '0.76rem' }}
                value={selectedClip.start_sec}
                onChange={(e) =>
                  updateSelectedClip(selectedClip.id, { start_sec: Math.max(0, Number(e.target.value)) }, true)
                }
              />
            </label>

            <label className="daw-mini-field">
              <span>Clip Gain ({selectedClip.gain_db}dB)</span>
              <input
                type="range"
                min={-18}
                max={9}
                step={0.5}
                style={{ width: 84 }}
                value={selectedClip.gain_db}
                onChange={(e) =>
                  updateSelectedClip(selectedClip.id, { gain_db: Number(e.target.value) }, false)
                }
                onMouseUp={() => void commitTimeline(localTl)}
              />
            </label>

            <label className="daw-mini-field">
              <span>Trim In (s)</span>
              <input
                type="number"
                step={0.05}
                min={0}
                max={Math.max(0, selectedClip.source_duration_sec - 0.1)}
                className="text-input mono-input"
                style={{ width: 68, padding: '3px 6px', fontSize: '0.76rem' }}
                value={selectedClip.trim_start_sec}
                onChange={(e) =>
                  updateSelectedClip(selectedClip.id, { trim_start_sec: Math.max(0, Number(e.target.value)) }, true)
                }
              />
            </label>

            <label className="daw-mini-field">
              <span>Fade Out (ms)</span>
              <input
                type="number"
                step={20}
                min={0}
                max={4000}
                className="text-input mono-input"
                style={{ width: 72, padding: '3px 6px', fontSize: '0.76rem' }}
                value={selectedClip.fade_out_ms}
                onChange={(e) =>
                  updateSelectedClip(selectedClip.id, { fade_out_ms: Math.max(0, Number(e.target.value)) }, true)
                }
              />
            </label>

            <button
              type="button"
              className="btn btn-sm"
              onClick={() => void startPlayback(selectedClip.start_sec, selectedClip)}
            >
              <Play size={12} /> Solo Snippet
            </button>

            {selectedClip.turn_index !== null && selectedClip.turn_index !== undefined ? (
              <button
                type="button"
                className="btn btn-sm"
                onClick={() => onJumpToTurn(selectedClip.turn_index!)}
              >
                Edit Script Line #{selectedClip.turn_index + 1}
              </button>
            ) : (
              <button
                type="button"
                className="btn btn-sm"
                style={{ color: 'var(--cinnabar)' }}
                onClick={() => removeClip(selectedClip.id)}
              >
                <Trash2 size={12} /> Remove Cue
              </button>
            )}
          </div>
        </div>
      )}
    </div>
  );
}
