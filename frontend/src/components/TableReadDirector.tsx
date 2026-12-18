import { useCallback, useEffect, useMemo, useRef, useState } from 'react';
import {
  ArrowDown,
  ArrowUp,
  Download,
  GitMerge,
  Headphones,
  Layers,
  Pause,
  Play,
  RefreshCw,
  Save,
  Scissors,
  Sparkles,
  Star,
  Trash2,
  Volume2,
  X,
} from 'lucide-react';
import type {
  CastProfile,
  ElevenLabsVoiceItem,
  LoadedChapter,
  ReferenceClip,
  ScriptTurn,
  TakeRecord,
} from '../types';
import { WaveformBar } from './WaveformBar';

interface TableReadDirectorProps {
  chapter: LoadedChapter;
  castProfiles: CastProfile[];
  clipBank: Record<string, ReferenceClip[]>;
  providersConfigured?: Record<string, boolean>;
  geminiVoices?: string[];
  kokoroVoices?: string[];
  openaiVoices?: string[];
  elevenlabsVoices?: ElevenLabsVoiceItem[];
  castRevision?: number;
  scratchMode: boolean;
  isBatchRendering: boolean;
  focusTurnIndex?: number | null;
  onToggleScratchMode: (scratch: boolean) => void;
  onRenderTurn: (
    turn: ScriptTurn,
    spinCount: number,
    forceNew: boolean,
    overrideProvider?: string,
    overrideVoiceId?: string
  ) => Promise<TakeRecord | null>;
  onDeleteTake: (turn: ScriptTurn, takeKey: string) => Promise<void>;
  onSetCharacterDefaultEngine: (profileId: string, provider: string, voiceId?: string) => Promise<void>;
  onRenderBatch: (startIndex: number, count: number) => Promise<void>;
  onUpdateTurnLocal: (index: number, patch: Partial<ScriptTurn>) => void;
  onPersistTurnOverride: (turn: ScriptTurn, patch: Record<string, unknown>) => Promise<void>;
  onMutateTurns: (
    op: 'insert_above' | 'insert_below' | 'split_turn' | 'merge_next' | 'delete_turn',
    turnIndex: number
  ) => Promise<void>;
  onSaveScriptToVault: () => Promise<void>;
  onOpenExport: () => void;
}

const ALL_TTS_ENGINES = [
  { id: 'gemini_tts', label: 'Gemini TTS Cloud', short: 'Gemini' },
  { id: 'elevenlabs_tts', label: 'ElevenLabs v4 Cloud', short: 'ElevenLabs' },
  { id: 'openai_tts', label: 'OpenAI GPT-Audio 1.5', short: 'OpenAI' },
  { id: 'qwen_clone', label: 'Qwen3 RTX Clone ($0)', short: 'Qwen Clone' },
  { id: 'qwen_voicedesign', label: 'Qwen3 VoiceDesign ($0)', short: 'Qwen Design' },
  { id: 'local_kokoro', label: 'Kokoro CPU ($0)', short: 'Kokoro CPU' },
] as const;

const ENGINE_ORDER: Record<string, number> = Object.fromEntries(
  ALL_TTS_ENGINES.map((e, idx) => [e.id, idx])
);

function formatProviderShort(provider?: string): string {
  const found = ALL_TTS_ENGINES.find((e) => e.id === provider);
  return found ? found.short : provider || 'TTS';
}

export function TableReadDirector({
  chapter,
  castProfiles,
  clipBank,
  providersConfigured,
  geminiVoices = [],
  kokoroVoices = [],
  openaiVoices = [],
  elevenlabsVoices = [],
  castRevision = 0,
  scratchMode,
  isBatchRendering,
  focusTurnIndex,
  onToggleScratchMode,
  onRenderTurn,
  onDeleteTake,
  onSetCharacterDefaultEngine,
  onRenderBatch,
  onUpdateTurnLocal,
  onPersistTurnOverride,
  onMutateTurns,
  onSaveScriptToVault,
  onOpenExport,
}: TableReadDirectorProps) {
  const turns = chapter.turns || [];
  const [playingIndex, setPlayingIndex] = useState<number | null>(null);
  const [isContinuousPlay, setIsContinuousPlay] = useState<boolean>(false);
  const [renderingHash, setRenderingHash] = useState<string | null>(null);
  const [selectedIndex, setSelectedIndex] = useState<number>(0);
  const [speakerFilter, setSpeakerFilter] = useState<string>('ALL');
  const [searchQuery, setSearchQuery] = useState<string>('');
  const [showLegacyRef, setShowLegacyRef] = useState<boolean>(false);
  const [turnEngineMap, setTurnEngineMap] = useState<Record<string, string>>({});
  const [turnVoiceMap, setTurnVoiceMap] = useState<Record<string, string>>({});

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

  useEffect(() => {
    if (focusTurnIndex !== null && focusTurnIndex !== undefined) {
      setSelectedIndex(focusTurnIndex);
      window.setTimeout(() => {
        rowRefs.current[focusTurnIndex]?.scrollIntoView({ behavior: 'smooth', block: 'center' });
      }, 80);
    }
  }, [focusTurnIndex]);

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
    setTurnEngineMap({});
    setTurnVoiceMap({});
  }, [castRevision]);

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

  const uniqueSpeakersInScript = useMemo(
    () => Array.from(new Set(turns.map((t) => t.canonical_speaker || t.speaker))),
    [turns]
  );

  const runnableEngines = useMemo(
    () => ALL_TTS_ENGINES.filter((eng) => providersConfigured?.[eng.id] !== false),
    [providersConfigured]
  );

  const resolveVoiceShortName = useCallback(
    (provider: string, voiceId?: string) => {
      if (!voiceId) return '';
      const clean = voiceId.split('@')[0];
      if (provider === 'elevenlabs_tts') {
        const found = elevenlabsVoices.find((v) => v.voice_id === clean);
        return found ? found.name.split(' - ')[0].split(' – ')[0].slice(0, 14) : clean.slice(0, 8);
      }
      return clean
        .replace(/^(clip:|wav:|vd:)/, '')
        .replace(/\.(wav|mp3)$/i, '')
        .slice(0, 14);
    },
    [elevenlabsVoices]
  );

  const visibleTurns = useMemo(() => {
    return turns.filter((t) => {
      const spk = t.canonical_speaker || t.speaker;
      if (speakerFilter !== 'ALL' && spk !== speakerFilter) return false;
      if (searchQuery.trim()) {
        const q = searchQuery.toLowerCase();
        if (
          !t.clean_text.toLowerCase().includes(q) &&
          !t.style.toLowerCase().includes(q) &&
          !spk.toLowerCase().includes(q)
        ) {
          return false;
        }
      }
      return true;
    });
  }, [turns, speakerFilter, searchQuery]);

  const playSingleTakePreview = useCallback(
    (turnIdx: number, take: TakeRecord) => {
      if (nextTimerRef.current !== null) {
        window.clearTimeout(nextTimerRef.current);
        nextTimerRef.current = null;
      }
      setIsContinuousPlay(false);
      setPlayingIndex(turnIdx);
      setSelectedIndex(turnIdx);

      const chan: 0 | 1 = activeChannelRef.current === 0 ? 1 : 0;
      activeChannelRef.current = chan;
      if (!audioPoolRef.current[chan]) {
        audioPoolRef.current[chan] = new Audio();
      }
      const audio = audioPoolRef.current[chan]!;
      const other = audioPoolRef.current[chan === 0 ? 1 : 0];
      if (other) {
        other.pause();
        other.currentTime = 0;
      }
      audio.src = `/api/media/cache/${take.wav_filename}`;
      audio.onended = () => {
        setPlayingIndex((curr) => (curr === turnIdx ? null : curr));
      };
      audio.play().catch(() => stopPlayback());
    },
    [stopPlayback]
  );

  const handleSelectTake = async (turn: ScriptTurn, take: TakeRecord, autoPlay = true) => {
    setTurnEngineMap((prev) => ({ ...prev, [turn.content_hash]: take.provider }));
    setTurnVoiceMap((prev) => ({ ...prev, [turn.content_hash]: take.voice_id.split('@')[0] }));
    onUpdateTurnLocal(turn.index, { active_take: take });
    await onPersistTurnOverride(turn, { active_take_key: take.take_key, user_pinned_take: true });
    if (autoPlay) {
      playSingleTakePreview(turn.index, take);
    }
  };

  const legacyMixes = chapter.chapter_assets?.legacy_full_cast || [];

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
          </div>
        </div>

        <div className="control-row">
          <div className="mode-switch" role="group" aria-label="Synthesis quality mode">
            <button
              type="button"
              className={!scratchMode ? 'is-selected' : ''}
              onClick={() => onToggleScratchMode(false)}
              title="RTX 5080 Qwen3-TTS Cloned Master Cast"
            >
              RTX 5080 Master Cast
            </button>
            <button
              type="button"
              className={scratchMode ? 'is-selected' : ''}
              onClick={() => onToggleScratchMode(true)}
              title="Fast Kokoro CPU ear-edit pass"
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
        {/* Filter, Search & Legacy Reference Bar */}
        <div
          style={{
            display: 'flex',
            justifyContent: 'space-between',
            alignItems: 'center',
            gap: 10,
            flexWrap: 'wrap',
            background: 'var(--bg-surface)',
            border: '1px solid var(--border-hairline)',
            borderRadius: 'var(--radius-md)',
            padding: '9px 14px',
          }}
        >
          <div className="control-row">
            <select
              className="select-input"
              style={{ width: 175, padding: '4px 8px', fontSize: '0.77rem' }}
              aria-label="Filter turns by speaker"
              value={speakerFilter}
              onChange={(e) => setSpeakerFilter(e.target.value)}
            >
              <option value="ALL">All Speakers ({turns.length})</option>
              {uniqueSpeakersInScript.map((s) => (
                <option key={s} value={s}>
                  {s}
                </option>
              ))}
            </select>

            <input
              type="search"
              className="text-input"
              style={{ width: 230, padding: '4px 10px', fontSize: '0.78rem' }}
              placeholder="Search dialogue or [Style]…"
              aria-label="Search script lines"
              value={searchQuery}
              onChange={(e) => setSearchQuery(e.target.value)}
            />

            <span style={{ fontSize: '0.72rem', color: 'var(--text-muted)', fontFamily: 'var(--font-mono)' }}>
              [Space] Play · [J/K] Line · [ / ] ±50ms · [R] Retake
            </span>
          </div>

          {legacyMixes.length > 0 && (
            <button
              type="button"
              className={`btn btn-sm ${showLegacyRef ? 'btn-primary' : ''}`}
              onClick={() => setShowLegacyRef((v) => !v)}
            >
              <Headphones size={13} /> Legacy ElevenLabs Reference ({legacyMixes.length})
            </button>
          )}
        </div>

        {showLegacyRef && legacyMixes.length > 0 && (
          <div
            style={{
              background: 'var(--bg-elevated)',
              border: '1px solid var(--border-hairline)',
              borderRadius: 'var(--radius-md)',
              padding: '10px 14px',
              display: 'flex',
              flexDirection: 'column',
              gap: 8,
            }}
          >
            {legacyMixes.map((lm) => (
              <div key={lm.asset_id} style={{ display: 'flex', alignItems: 'center', gap: 12, flexWrap: 'wrap' }}>
                <span style={{ fontSize: '0.76rem', fontFamily: 'var(--font-mono)', minWidth: 220 }}>
                  {lm.label} ({lm.duration_sec}s)
                </span>
                <audio controls src={lm.stream_url} style={{ flex: 1, height: 32 }} />
              </div>
            ))}
          </div>
        )}

        {visibleTurns.map((turn) => {
          const isPlaying = playingIndex === turn.index;
          const isSelected = selectedIndex === turn.index;
          const isBusy = renderingHash === turn.content_hash;
          const pauseMs = turn.post_pause_ms ?? 420;
          const charClips = clipBank[turn.clip_character_id || ''] || [];
          const matchedProfile = castProfiles.find(
            (cp) => cp.id === turn.profile_id || cp.speaker === (turn.canonical_speaker || turn.speaker)
          );
          const charDefaultProvider = scratchMode
            ? 'local_kokoro'
            : matchedProfile?.master_voice.provider || 'qwen_clone';
          const selectedEngine = turnEngineMap[turn.content_hash] || charDefaultProvider;
          const getCharVoiceForEngine = (prov: string): string => {
            if (prov === 'gemini_tts') return matchedProfile?.master_voice.gemini_voice || 'Aoede';
            if (prov === 'elevenlabs_tts') return matchedProfile?.master_voice.elevenlabs_voice_id || '';
            if (prov === 'local_kokoro') return matchedProfile?.master_voice.voice_id || 'bf_emma';
            if (prov === 'openai_tts') return matchedProfile?.master_voice.openai_voice || 'fable';
            if (prov === 'qwen_clone') return turn.preferred_clip_id || matchedProfile?.master_voice.preferred_clip_id || '';
            return '';
          };
          const charDefaultVoiceForSelected = getCharVoiceForEngine(selectedEngine);
          const selectedVoice =
            turnVoiceMap[turn.content_hash] !== undefined
              ? turnVoiceMap[turn.content_hash]
              : turn.active_take?.provider === selectedEngine
                ? turn.active_take.voice_id.split('@')[0]
                : charDefaultVoiceForSelected;
          const activeMatchesSelected =
            turn.active_take?.provider === selectedEngine &&
            (!selectedVoice || turn.active_take.voice_id.split('@')[0].includes(selectedVoice));
          const sortedTakes = [...(turn.takes || [])].sort(
            (a, b) => (ENGINE_ORDER[a.provider] ?? 99) - (ENGINE_ORDER[b.provider] ?? 99)
          );
          const providerCounts: Record<string, number> = {};
          for (const tk of sortedTakes) {
            providerCounts[tk.provider] = (providerCounts[tk.provider] || 0) + 1;
          }
          const providerSeen: Record<string, number> = {};

          return (
            <div
              key={turn.turn_id}
              ref={(el) => {
                rowRefs.current[turn.index] = el;
              }}
              className={`turn-row ${isPlaying ? 'is-playing' : ''}`}
              style={isSelected ? { outline: '1px solid var(--accent)' } : undefined}
              onClick={() => setSelectedIndex(turn.index)}
            >
              {/* Left Speaker, Stem Bus & Clip Emotion Picker Column */}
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
                  {castProfiles.flatMap((cp) => [
                    <option key={cp.id} value={cp.speaker}>
                      {cp.display_name} ({cp.speaker})
                    </option>,
                    ...(cp.variants || []).map((v) => (
                      <option key={v.id} value={v.speaker_tag}>
                        ↳ {v.label} ({v.speaker_tag})
                      </option>
                    )),
                  ])}
                </select>

                {charClips.length > 1 && (
                  <select
                    aria-label={`Reference vocal clip mood for line ${turn.index + 1}`}
                    className="select-input mono-input"
                    style={{ fontSize: '0.68rem', padding: '3px 5px' }}
                    value={turn.preferred_clip_id || ''}
                    onChange={(e) => {
                      const nextClip = e.target.value;
                      onUpdateTurnLocal(turn.index, { preferred_clip_id: nextClip });
                      void onPersistTurnOverride(turn, { preferred_clip_id: nextClip });
                    }}
                    title="Select which actor reference sample Qwen3-TTS clones from on your next Retake"
                  >
                    <option value="">Ref Sample: Auto Mood ({charClips.length})</option>
                    {charClips.slice(0, 24).map((cl) => (
                      <option key={cl.clip_id} value={cl.clip_id}>
                        Ref [{cl.moods[0]}] {cl.label.slice(0, 26)} ({cl.duration_sec}s)
                      </option>
                    ))}
                  </select>
                )}

                <div style={{ display: 'flex', alignItems: 'center', gap: 6, flexWrap: 'wrap' }}>
                  <select
                    aria-label={`Timeline mix track bus for line ${turn.index + 1}`}
                    className={`bus-chip ${turn.bus}`}
                    style={{ border: '1px solid var(--border-hairline)', cursor: 'pointer' }}
                    title="Routes this line onto the dry Dialogue track, Internal Thought reverb track, or Tadpole Telepathy FX track in Stage 3 & Master Export"
                    value={turn.bus}
                    onChange={(e) => {
                      const nextBus = e.target.value as ScriptTurn['bus'];
                      onUpdateTurnLocal(turn.index, { bus: nextBus });
                      void onPersistTurnOverride(turn, { bus: nextBus });
                    }}
                  >
                    <option value="dialogue">Track: Spoken (Dry)</option>
                    <option value="fx_internal">Track: Thought FX</option>
                    <option value="fx_telepathy">Track: Telepathy FX</option>
                  </select>
                  <span style={{ fontFamily: 'var(--font-mono)', fontSize: '0.68rem', color: 'var(--text-muted)' }}>
                    #{turn.index + 1}
                  </span>
                </div>
              </div>

              {/* Center Acting Cue, Spoken Text & Editorial Row Actions */}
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

                {isSelected && (
                  <div className="turn-inline-toolbar">
                    <button
                      type="button"
                      className="btn btn-sm"
                      onClick={(e) => {
                        e.stopPropagation();
                        void onMutateTurns('insert_above', turn.index);
                      }}
                      title="Insert turn above"
                    >
                      <ArrowUp size={11} /> +Above
                    </button>
                    <button
                      type="button"
                      className="btn btn-sm"
                      onClick={(e) => {
                        e.stopPropagation();
                        void onMutateTurns('insert_below', turn.index);
                      }}
                      title="Insert turn below"
                    >
                      <ArrowDown size={11} /> +Below
                    </button>
                    <button
                      type="button"
                      className="btn btn-sm"
                      onClick={(e) => {
                        e.stopPropagation();
                        void onMutateTurns('split_turn', turn.index);
                      }}
                      title="Split turn at midpoint sentence boundary"
                    >
                      <Scissors size={11} /> Split
                    </button>
                    {turn.index + 1 < turns.length && (
                      <button
                        type="button"
                        className="btn btn-sm"
                        onClick={(e) => {
                          e.stopPropagation();
                          void onMutateTurns('merge_next', turn.index);
                        }}
                        title="Merge with next turn"
                      >
                        <GitMerge size={11} /> Merge Next
                      </button>
                    )}
                    {turns.length > 1 && (
                      <button
                        type="button"
                        className="btn btn-sm"
                        style={{ color: 'var(--cinnabar)', marginLeft: 'auto' }}
                        onClick={(e) => {
                          e.stopPropagation();
                          void onMutateTurns('delete_turn', turn.index);
                        }}
                        title="Delete turn"
                      >
                        <Trash2 size={11} />
                      </button>
                    )}
                  </div>
                )}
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

                <div style={{ display: 'flex', alignItems: 'center', gap: 5, flexWrap: 'wrap' }}>
                  <select
                    aria-label={`Active voice engine for line ${turn.index + 1}`}
                    className="select-input mono-input"
                    style={{ fontSize: '0.68rem', padding: '3px 6px', flex: 1, minWidth: 122 }}
                    disabled={isBusy}
                    value={selectedEngine}
                    onClick={(e) => e.stopPropagation()}
                    onChange={async (e) => {
                      const nextProv = e.target.value;
                      const nextDefVoice = getCharVoiceForEngine(nextProv);
                      setTurnEngineMap((prev) => ({ ...prev, [turn.content_hash]: nextProv }));
                      setTurnVoiceMap((prev) => ({ ...prev, [turn.content_hash]: nextDefVoice }));
                      const existing = [...(turn.takes || [])]
                        .reverse()
                        .find((tk) => tk.provider === nextProv);
                      if (existing) {
                        await handleSelectTake(turn, existing, true);
                      } else {
                        setRenderingHash(turn.content_hash);
                        try {
                          const created = await onRenderTurn(turn, 1, false, nextProv, nextDefVoice || undefined);
                          if (created) {
                            playSingleTakePreview(turn.index, created);
                          }
                        } finally {
                          setRenderingHash(null);
                        }
                      }
                    }}
                    title="Switch active engine immediately"
                  >
                    {ALL_TTS_ENGINES.map((eng) => {
                      const hasRendered = (turn.takes || []).some((tk) => tk.provider === eng.id);
                      const isCharDef = eng.id === charDefaultProvider;
                      const isReady = providersConfigured?.[eng.id] !== false;
                      const lockHint = !isReady
                        ? eng.id === 'openai_tts' && providersConfigured?.openai_key_is_admin
                          ? ' (Key rejected 401)'
                          : ' (Configure in Settings)'
                        : '';
                      return (
                        <option key={eng.id} value={eng.id} disabled={!isReady && !hasRendered}>
                          {!isReady && !hasRendered ? '🔒 ' : hasRendered ? '✓ ' : '○ '}
                          {eng.label}
                          {isCharDef ? ' ★' : ''}
                          {lockHint}
                        </option>
                      );
                    })}
                  </select>

                  {/* Per-Line Specific Voice Picker (e.g. Aoede vs Leda on Gemini, or specific ElevenLabs/Kokoro voice!) */}
                  {(selectedEngine === 'gemini_tts' ||
                    selectedEngine === 'elevenlabs_tts' ||
                    selectedEngine === 'local_kokoro' ||
                    selectedEngine === 'openai_tts') && (
                    <select
                      aria-label={`Specific voice for line ${turn.index + 1}`}
                      className="select-input mono-input"
                      style={{ fontSize: '0.68rem', padding: '3px 6px', maxWidth: 132 }}
                      disabled={isBusy}
                      value={selectedVoice}
                      onClick={(e) => e.stopPropagation()}
                      onChange={async (e) => {
                        const nextVoice = e.target.value;
                        setTurnVoiceMap((prev) => ({ ...prev, [turn.content_hash]: nextVoice }));
                        const existing = [...(turn.takes || [])]
                          .reverse()
                          .find(
                            (tk) =>
                              tk.provider === selectedEngine && tk.voice_id.split('@')[0] === nextVoice
                          );
                        if (existing) {
                          await handleSelectTake(turn, existing, true);
                        } else if (nextVoice) {
                          setRenderingHash(turn.content_hash);
                          try {
                            const created = await onRenderTurn(turn, 1, false, selectedEngine, nextVoice);
                            if (created) {
                              playSingleTakePreview(turn.index, created);
                            }
                          } finally {
                            setRenderingHash(null);
                          }
                        }
                      }}
                      title="Pick a specific voice (e.g. Aoede vs Leda) to render & compare side-by-side on this line!"
                    >
                      {selectedEngine === 'gemini_tts' &&
                        geminiVoices.map((v) => (
                          <option key={v} value={v}>
                            {v}
                            {v === matchedProfile?.master_voice.gemini_voice ? ' ★' : ''}
                          </option>
                        ))}
                      {selectedEngine === 'elevenlabs_tts' &&
                        elevenlabsVoices.map((ev) => (
                          <option key={ev.voice_id} value={ev.voice_id}>
                            {ev.name.slice(0, 24)}
                            {ev.voice_id === matchedProfile?.master_voice.elevenlabs_voice_id ? ' ★' : ''}
                          </option>
                        ))}
                      {selectedEngine === 'local_kokoro' &&
                        kokoroVoices.map((v) => (
                          <option key={v} value={v}>
                            {v}
                          </option>
                        ))}
                      {selectedEngine === 'openai_tts' &&
                        openaiVoices.map((v) => (
                          <option key={v} value={v}>
                            {v}
                          </option>
                        ))}
                    </select>
                  )}

                  <button
                    type="button"
                    className="btn btn-sm"
                    disabled={isBusy}
                    onClick={async (e) => {
                      e.stopPropagation();
                      setRenderingHash(turn.content_hash);
                      try {
                        const created = await onRenderTurn(
                          turn,
                          1,
                          true,
                          selectedEngine,
                          selectedVoice || undefined
                        );
                        if (created) {
                          playSingleTakePreview(turn.index, created);
                        }
                      } finally {
                        setRenderingHash(null);
                      }
                    }}
                    title={`Generate ${formatProviderShort(selectedEngine)} take`}
                  >
                    <RefreshCw size={12} />
                    {isBusy
                      ? 'Working…'
                      : !turn.active_take || !activeMatchesSelected
                        ? 'Render'
                        : 'Retake'}
                  </button>

                  <button
                    type="button"
                    className="btn btn-sm"
                    disabled={isBusy}
                    title={`Compare ${runnableEngines.length} top engines side-by-side (OpenAI excluded by default)`}
                    onClick={async (e) => {
                      e.stopPropagation();
                      setRenderingHash(turn.content_hash);
                      try {
                        const existingProviders = new Set((turn.takes || []).map((tk) => tk.provider));
                        for (const eng of runnableEngines) {
                          if (!existingProviders.has(eng.id)) {
                            await onRenderTurn(turn, 1, false, eng.id);
                          }
                        }
                      } finally {
                        setRenderingHash(null);
                      }
                    }}
                  >
                    <Layers size={12} /> Compare {runnableEngines.length}
                  </button>
                </div>

                {matchedProfile &&
                  !scratchMode &&
                  turn.active_take &&
                  (turn.active_take.provider !== matchedProfile.master_voice.provider ||
                    (turn.active_take.provider === 'gemini_tts' &&
                      turn.active_take.voice_id.split('@')[0] !== matchedProfile.master_voice.gemini_voice) ||
                    (turn.active_take.provider === 'elevenlabs_tts' &&
                      turn.active_take.voice_id.split('@')[0] !== matchedProfile.master_voice.elevenlabs_voice_id) ||
                    (turn.active_take.provider === 'local_kokoro' &&
                      turn.active_take.voice_id.split('@')[0] !== matchedProfile.master_voice.voice_id)) && (
                    <button
                      type="button"
                      className="btn btn-sm"
                      style={{
                        fontSize: '0.67rem',
                        padding: '2px 7px',
                        justifyContent: 'center',
                        borderColor: 'var(--verdigris)',
                        color: 'var(--verdigris)',
                      }}
                      onClick={(e) => {
                        e.stopPropagation();
                        void onSetCharacterDefaultEngine(
                          matchedProfile.id,
                          turn.active_take!.provider,
                          turn.active_take!.voice_id.split('@')[0]
                        );
                      }}
                      title={`Lock ${formatProviderShort(turn.active_take.provider)} (${resolveVoiceShortName(turn.active_take.provider, turn.active_take.voice_id)}) as default for all ${matchedProfile.display_name} lines`}
                    >
                      <Star size={11} /> Use {formatProviderShort(turn.active_take.provider)}·
                      {resolveVoiceShortName(turn.active_take.provider, turn.active_take.voice_id)} as{' '}
                      {turn.canonical_speaker} Default
                    </button>
                  )}

                {sortedTakes.length > 0 && (
                  <div className="take-carousel" aria-label="Available engine takes" style={{ display: 'flex', flexWrap: 'wrap', gap: 4 }}>
                    {sortedTakes.map((tk) => {
                      providerSeen[tk.provider] = (providerSeen[tk.provider] || 0) + 1;
                      const vShort = resolveVoiceShortName(tk.provider, tk.voice_id);
                      const showVoiceSuffix = providerCounts[tk.provider] > 1 && vShort ? `·${vShort}` : '';
                      const isCurr = turn.active_take?.take_key === tk.take_key;
                      return (
                        <span
                          key={tk.take_key}
                          className={`take-pill ${isCurr ? 'is-selected' : ''}`}
                          style={{ display: 'inline-flex', alignItems: 'center', gap: 4, paddingRight: 4 }}
                          title={`${formatProviderShort(tk.provider)} · ${tk.model} · Voice: ${tk.voice_id} · ${tk.duration_sec}s (${tk.lufs} LUFS)`}
                        >
                          <button
                            type="button"
                            style={{
                              all: 'unset',
                              cursor: 'pointer',
                              fontSize: '0.67rem',
                              fontFamily: 'var(--font-mono)',
                            }}
                            onClick={(e) => {
                              e.stopPropagation();
                              void handleSelectTake(turn, tk, true);
                            }}
                          >
                            {formatProviderShort(tk.provider)}
                            {showVoiceSuffix} ({tk.duration_sec.toFixed(1)}s)
                          </button>
                          {sortedTakes.length > 1 && (
                            <button
                              type="button"
                              aria-label={`Remove ${formatProviderShort(tk.provider)} take`}
                              title="Remove this take"
                              style={{
                                all: 'unset',
                                cursor: 'pointer',
                                opacity: 0.65,
                                display: 'inline-flex',
                                alignItems: 'center',
                              }}
                              onClick={(e) => {
                                e.stopPropagation();
                                void onDeleteTake(turn, tk.take_key);
                              }}
                            >
                              <X size={10} />
                            </button>
                          )}
                        </span>
                      );
                    })}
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
