import { useCallback, useEffect, useRef, useState } from 'react';
import {
  Download,
  Layers,
  Pause,
  Play,
  RefreshCw,
  Save,
  Sparkles,
  Volume2,
} from 'lucide-react';
import type { CastProfile, LoadedChapter, ScriptTurn, TakeRecord } from '../types';
import { WaveformBar } from './WaveformBar';

interface TableReadDirectorProps {
  chapter: LoadedChapter;
  castProfiles: CastProfile[];
  scratchMode: boolean;
  isBatchRendering: boolean;
  onToggleScratchMode: (scratch: boolean) => void;
  onRenderTurn: (turn: ScriptTurn, spinCount: number, forceNew: boolean) => Promise<void>;
  onRenderBatch: (startIndex: number, count: number) => Promise<void>;
  onUpdateTurnLocal: (index: number, patch: Partial<ScriptTurn>) => void;
  onPersistTurnOverride: (turn: ScriptTurn, patch: Record<string, unknown>) => Promise<void>;
  onSaveScriptToVault: () => Promise<void>;
  onOpenExport: () => void;
}

export function TableReadDirector({
  chapter,
  castProfiles,
  scratchMode,
  isBatchRendering,
  onToggleScratchMode,
  onRenderTurn,
  onRenderBatch,
  onUpdateTurnLocal,
  onPersistTurnOverride,
  onSaveScriptToVault,
  onOpenExport,
}: TableReadDirectorProps) {
  const turns = chapter.turns || [];
  const [playingIndex, setPlayingIndex] = useState<number | null>(null);
  const [isContinuousPlay, setIsContinuousPlay] = useState<boolean>(false);
  const [renderingHash, setRenderingHash] = useState<string | null>(null);
  const [selectedIndex, setSelectedIndex] = useState<number>(0);

  // Dual overlapping HTMLAudioElements so negative interruption overlaps (-180ms) cross-cut naturally!
  const audioPoolRef = useRef<[HTMLAudioElement | null, HTMLAudioElement | null]>([null, null]);
  const activeChannelRef = useRef<0 | 1>(0);
  const nextTimerRef = useRef<number | null>(null);
  const rowRefs = useRef<Record<number, HTMLDivElement | null>>({});
  const continuousRef = useRef<boolean>(false);
  const turnsRef = useRef<ScriptTurn[]>(turns);

  useEffect(() => {
    turnsRef.current = turns;
  }, [turns]);

  useEffect(() => {
    continuousRef.current = isContinuousPlay;
  }, [isContinuousPlay]);

  const stopPlayback = useCallback(() => {
    if (nextTimerRef.current !== null) {
      window.clearTimeout(nextTimerRef.current);
      nextTimerRef.current = null;
    }
    for (const a of audioPoolRef.current) {
      if (a) {
        a.pause();
        a.currentTime = 0;
      }
    }
    setIsContinuousPlay(false);
    setPlayingIndex(null);
  }, []);

  useEffect(() => {
    return () => stopPlayback();
  }, [chapter.filename, stopPlayback]);

  const playFromIndex = useCallback(
    (startIdx: number, continuous: boolean) => {
      if (nextTimerRef.current !== null) {
        window.clearTimeout(nextTimerRef.current);
        nextTimerRef.current = null;
      }

      const list = turnsRef.current;
      let targetIdx = startIdx;
      while (targetIdx < list.length && !list[targetIdx]?.active_take) {
        if (!continuous) return;
        targetIdx += 1;
      }
      if (targetIdx >= list.length) {
        stopPlayback();
        return;
      }

      const turn = list[targetIdx];
      const take = turn.active_take!;
      setPlayingIndex(targetIdx);
      setSelectedIndex(targetIdx);
      setIsContinuousPlay(continuous);

      const el = rowRefs.current[targetIdx];
      if (el) {
        el.scrollIntoView({ behavior: 'smooth', block: 'center' });
      }

      const chan: 0 | 1 = activeChannelRef.current === 0 ? 1 : 0;
      activeChannelRef.current = chan;
      if (!audioPoolRef.current[chan]) {
        audioPoolRef.current[chan] = new Audio();
      }
      const audio = audioPoolRef.current[chan]!;
      audio.src = `/api/media/cache/${take.wav_filename}`;

      const scheduleNext = () => {
        if (!continuousRef.current) {
          setPlayingIndex((curr) => (curr === targetIdx ? null : curr));
          return;
        }
        playFromIndex(targetIdx + 1, true);
      };

      const durMs = Math.max(200, take.duration_sec * 1000);
      const gapMs = turn.post_pause_ms ?? 420;
      const fireAfterMs = Math.max(120, durMs + gapMs);

      audio.onended = () => {
        if (!continuousRef.current && playingIndex === targetIdx) {
          setPlayingIndex(null);
        }
      };

      audio
        .play()
        .then(() => {
          if (continuous) {
            nextTimerRef.current = window.setTimeout(scheduleNext, fireAfterMs);
          }
        })
        .catch(() => stopPlayback());
    },
    [playingIndex, stopPlayback]
  );

  // Keyboard shortcuts (Space: play/pause, J/K: navigate, [/]: +/-50ms overlap/pause, R: retake)
  useEffect(() => {
    const onKey = (e: KeyboardEvent) => {
      const tag = (e.target as HTMLElement)?.tagName;
      if (tag === 'INPUT' || tag === 'TEXTAREA' || tag === 'SELECT') return;
      if ((e.target as HTMLElement)?.closest('dialog')) return;

      if (e.code === 'Space') {
        e.preventDefault();
        if (playingIndex !== null) {
          stopPlayback();
        } else {
          playFromIndex(selectedIndex, true);
        }
      } else if (e.key === 'j' || e.key === 'ArrowDown') {
        e.preventDefault();
        setSelectedIndex((i) => Math.min(turns.length - 1, i + 1));
      } else if (e.key === 'k' || e.key === 'ArrowUp') {
        e.preventDefault();
        setSelectedIndex((i) => Math.max(0, i - 1));
      } else if (e.key === '[' || e.key === ']') {
        e.preventDefault();
        const t = turns[selectedIndex];
        if (!t) return;
        const delta = e.key === '[' ? -50 : 50;
        const nextPause = Math.max(-350, Math.min(2500, (t.post_pause_ms ?? 420) + delta));
        onUpdateTurnLocal(selectedIndex, { post_pause_ms: nextPause });
        void onPersistTurnOverride(t, { post_pause_ms: nextPause });
      } else if (e.key === 'r') {
        e.preventDefault();
        const t = turns[selectedIndex];
        if (t) {
          setRenderingHash(t.content_hash);
          void onRenderTurn(t, 1, true).finally(() => setRenderingHash(null));
        }
      }
    };
    window.addEventListener('keydown', onKey);
    return () => window.removeEventListener('keydown', onKey);
  }, [
    turns,
    selectedIndex,
    playingIndex,
    playFromIndex,
    stopPlayback,
    onUpdateTurnLocal,
    onPersistTurnOverride,
    onRenderTurn,
  ]);

  const renderedCount = chapter.rendered_count || 0;
  const firstUnrendered = Math.max(
    0,
    turns.findIndex((t) => !t.active_take)
  );

  const handleSelectTake = async (turn: ScriptTurn, take: TakeRecord) => {
    onUpdateTurnLocal(turn.index, { active_take: take });
    await onPersistTurnOverride(turn, { active_take_key: take.take_key });
  };

  return (
    <div>
      <div className="director-topbar">
        <div className="chapter-heading-group">
          <h2>{chapter.title}</h2>
          <div className="chapter-submeta">
            <span>
              {renderedCount} / {turns.length} turns rendered
            </span>
            <span>Est. runtime: {(chapter.estimated_duration_sec || 0).toFixed(1)}s</span>
            {chapter.pov && <span>POV: {chapter.pov}</span>}
            {chapter.llm_fallback_notice && (
              <span style={{ color: 'var(--accent)' }}>{chapter.llm_fallback_notice}</span>
            )}
          </div>
        </div>

        <div className="control-row">
          <div className="mode-switch" role="group" aria-label="Synthesis quality mode">
            <button
              type="button"
              className={!scratchMode ? 'is-selected' : ''}
              onClick={() => onToggleScratchMode(false)}
              title="Full Master Cast voices"
            >
              Master Cast
            </button>
            <button
              type="button"
              className={scratchMode ? 'is-selected' : ''}
              onClick={() => onToggleScratchMode(true)}
              title="Fast ear-edit pass for WIP draft chapters"
            >
              Scratch Ear-Edit
            </button>
          </div>

          <button
            id="btn-play-table-read"
            type="button"
            className="btn btn-primary"
            disabled={renderedCount === 0}
            onClick={() => {
              if (playingIndex !== null) {
                stopPlayback();
              } else {
                const startAt = turns[selectedIndex]?.active_take
                  ? selectedIndex
                  : Math.max(
                      0,
                      turns.findIndex((t) => Boolean(t.active_take))
                    );
                playFromIndex(startAt, true);
              }
            }}
          >
            {playingIndex !== null ? <Pause size={15} /> : <Play size={15} />}
            {playingIndex !== null ? 'Stop Table Read' : 'Play Table Read'}
          </button>

          <button
            id="btn-render-next-12"
            type="button"
            className="btn"
            disabled={isBatchRendering}
            onClick={() => void onRenderBatch(firstUnrendered, 12)}
          >
            <Volume2 size={15} />
            {isBatchRendering ? 'Synthesizing…' : 'Render Next 12'}
          </button>

          <button
            id="btn-render-all"
            type="button"
            className="btn"
            disabled={isBatchRendering}
            onClick={() => void onRenderBatch(0, turns.length)}
          >
            <Sparkles size={15} />
            Render All ({turns.length})
          </button>

          <button type="button" className="btn" onClick={() => void onSaveScriptToVault()} title="Write script .md to Vault">
            <Save size={15} /> Save `.md`
          </button>

          <button
            id="btn-open-export"
            type="button"
            className="btn btn-verdigris"
            disabled={renderedCount === 0}
            onClick={onOpenExport}
          >
            <Download size={15} /> Export Stems
          </button>
        </div>
      </div>

      <div className="turns-container">
        <div
          style={{
            fontSize: '0.75rem',
            color: 'var(--text-muted)',
            fontFamily: 'var(--font-mono)',
            display: 'flex',
            justifyContent: 'space-between',
            flexWrap: 'wrap',
            gap: 8,
          }}
        >
          <span>Hotkeys: [Space] Play/Stop · [J/K] Next/Prev Line · [ / ] Nudge Gap/Overlap ±50ms · [R] Retake</span>
          <span>Negative gap (-350ms to -50ms) creates snappy interruption cross-cuts across BandLab/Audacity tracks.</span>
        </div>

        {turns.map((turn) => {
          const isPlaying = playingIndex === turn.index;
          const isSelected = selectedIndex === turn.index;
          const isBusy = renderingHash === turn.content_hash;
          const pauseMs = turn.post_pause_ms ?? 420;

          return (
            <div
              key={turn.turn_id}
              ref={(el) => {
                rowRefs.current[turn.index] = el;
              }}
              className={`turn-row ${isPlaying ? 'is-playing' : ''}`}
              style={isSelected ? { outline: '1px solid var(--border-hairline)' } : undefined}
              onClick={() => setSelectedIndex(turn.index)}
            >
              {/* Left Speaker & Routing Column */}
              <div className="turn-speaker-col">
                <div className="speaker-badge">
                  <span className="speaker-dot" style={{ background: turn.speaker_color || 'var(--accent)' }} />
                  <span>{turn.canonical_speaker || turn.speaker}</span>
                </div>

                <select
                  aria-label={`Speaker for line ${turn.index + 1}`}
                  className="select-input"
                  style={{ fontSize: '0.74rem', padding: '4px 6px' }}
                  value={turn.canonical_speaker || turn.speaker}
                  onChange={(e) => {
                    const nextSpk = e.target.value;
                    onUpdateTurnLocal(turn.index, { speaker: nextSpk, canonical_speaker: nextSpk });
                    void onPersistTurnOverride(turn, { speaker: nextSpk });
                  }}
                >
                  <option value={turn.canonical_speaker || turn.speaker}>
                    {turn.display_speaker || turn.speaker}
                  </option>
                  {castProfiles.map((cp) => (
                    <option key={cp.id} value={cp.speaker}>
                      {cp.display_name} ({cp.speaker})
                    </option>
                  ))}
                </select>

                <div style={{ display: 'flex', alignItems: 'center', gap: 6, flexWrap: 'wrap' }}>
                  <select
                    aria-label={`Audio stem bus for line ${turn.index + 1}`}
                    className={`bus-chip ${turn.bus}`}
                    style={{ border: '1px solid var(--border-hairline)', cursor: 'pointer' }}
                    value={turn.bus}
                    onChange={(e) => {
                      const nextBus = e.target.value as ScriptTurn['bus'];
                      onUpdateTurnLocal(turn.index, { bus: nextBus });
                      void onPersistTurnOverride(turn, { bus: nextBus });
                    }}
                  >
                    <option value="dialogue">STEM: DIALOGUE</option>
                    <option value="fx_internal">STEM: FX_INTERNAL</option>
                    <option value="fx_telepathy">STEM: FX_TELEPATHY</option>
                  </select>
                  <span style={{ fontFamily: 'var(--font-mono)', fontSize: '0.68rem', color: 'var(--text-muted)' }}>
                    #{turn.index + 1}
                  </span>
                </div>
              </div>

              {/* Center Acting Cue & Spoken Text Column */}
              <div className="turn-content-col">
                <input
                  type="text"
                  className="style-input"
                  aria-label={`Acting style direction for line ${turn.index + 1}`}
                  value={turn.style}
                  placeholder="Acting style / delivery subtext…"
                  onChange={(e) => {
                    onUpdateTurnLocal(turn.index, { style: e.target.value });
                  }}
                  onBlur={() => void onPersistTurnOverride(turn, { style: turn.style })}
                />
                <textarea
                  className="spoken-textarea"
                  aria-label={`Spoken dialogue or narration for line ${turn.index + 1}`}
                  rows={Math.max(2, Math.min(6, Math.ceil(turn.clean_text.length / 88)))}
                  value={turn.clean_text}
                  onChange={(e) =>
                    onUpdateTurnLocal(turn.index, {
                      clean_text: e.target.value,
                      spoken_with_tags: e.target.value,
                    })
                  }
                />
              </div>

              {/* Right Waveform, Retakes & Non-Destructive Timing Column */}
              <div className="turn-audio-col">
                {turn.active_take ? (
                  <WaveformBar
                    take={turn.active_take}
                    isPlaying={isPlaying}
                    onTogglePlay={() => {
                      if (isPlaying) {
                        stopPlayback();
                      } else {
                        playFromIndex(turn.index, false);
                      }
                    }}
                  />
                ) : (
                  <div
                    style={{
                      padding: '8px 10px',
                      borderRadius: 'var(--radius-sm)',
                      border: '1px dashed var(--border-hairline)',
                      fontSize: '0.75rem',
                      color: 'var(--text-muted)',
                      textAlign: 'center',
                    }}
                  >
                    Unrendered turn
                  </div>
                )}

                <div className="pause-control">
                  <span className={pauseMs < 0 ? 'overlap-label' : ''}>
                    {pauseMs < 0 ? `OVERLAP ${pauseMs}ms` : `Gap +${pauseMs}ms`}
                  </span>
                  <input
                    type="range"
                    min={-350}
                    max={2200}
                    step={30}
                    aria-label={`Post-line pause or overlap in milliseconds for line ${turn.index + 1}`}
                    value={pauseMs}
                    onChange={(e) => {
                      const val = Number(e.target.value);
                      onUpdateTurnLocal(turn.index, { post_pause_ms: val });
                    }}
                    onMouseUp={() => void onPersistTurnOverride(turn, { post_pause_ms: pauseMs })}
                    onTouchEnd={() => void onPersistTurnOverride(turn, { post_pause_ms: pauseMs })}
                  />
                </div>

                <div style={{ display: 'flex', alignItems: 'center', justifyContent: 'space-between', gap: 6 }}>
                  <button
                    type="button"
                    className="btn btn-sm"
                    disabled={isBusy}
                    onClick={async (e) => {
                      e.stopPropagation();
                      setRenderingHash(turn.content_hash);
                      try {
                        await onRenderTurn(turn, 1, Boolean(turn.active_take));
                      } finally {
                        setRenderingHash(null);
                      }
                    }}
                  >
                    <RefreshCw size={12} />
                    {isBusy ? 'Working…' : turn.active_take ? 'Retake' : 'Render'}
                  </button>

                  <button
                    type="button"
                    className="btn btn-sm"
                    disabled={isBusy}
                    title="Spin 3 alternative acting/cadence takes into history drawer"
                    onClick={async (e) => {
                      e.stopPropagation();
                      setRenderingHash(turn.content_hash);
                      try {
                        await onRenderTurn(turn, 3, true);
                      } finally {
                        setRenderingHash(null);
                      }
                    }}
                  >
                    <Layers size={12} /> Spin 3 Alts
                  </button>
                </div>

                {turn.takes && turn.takes.length > 1 && (
                  <div className="take-carousel" aria-label="Archived takes">
                    {turn.takes.map((tk, idx) => (
                      <button
                        key={tk.take_key}
                        type="button"
                        className={`take-pill ${turn.active_take?.take_key === tk.take_key ? 'is-selected' : ''}`}
                        onClick={(e) => {
                          e.stopPropagation();
                          void handleSelectTake(turn, tk);
                        }}
                        title={`${tk.label} — ${tk.provider} (${tk.voice_id})`}
                      >
                        T{idx + 1}
                      </button>
                    ))}
                  </div>
                )}
              </div>
            </div>
          );
        })}
      </div>
    </div>
  );
}
