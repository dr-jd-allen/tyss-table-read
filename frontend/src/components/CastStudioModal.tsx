import { useEffect, useRef, useState } from 'react';
import { Check, CheckCircle2, Cpu, Disc3, Mic, Play, Plus, RotateCcw, Save, Sparkles, Upload, Volume2, X } from 'lucide-react';
import { api } from '../api';
import type {
  AuditionGalleryEntry,
  CastProfile,
  ElevenLabsVoiceItem,
  ProviderModelItem,
  QwenGpuStatus,
  ReferenceClip,
  TakeRecord,
} from '../types';
import { ModalDialog } from './ModalDialog';

interface CastStudioModalProps {
  open: boolean;
  onClose: () => void;
  profiles: CastProfile[];
  clipBank: Record<string, ReferenceClip[]>;
  providersConfigured?: Record<string, boolean>;
  qwenGpu?: QwenGpuStatus;
  kokoroVoices: string[];
  geminiVoices: string[];
  openaiVoices: string[];
  elevenlabsVoices?: ElevenLabsVoiceItem[];
  modelCatalogs?: Record<string, ProviderModelItem[]>;
  initialTab?: 'cast' | 'auditions' | 'shootout' | 'bg3_vault';
  sampleLine?: string;
  onProfilesChanged: () => Promise<void>;
  onNotify: (msg: string) => void;
}

interface ShootoutSlot {
  provider: string;
  voice_id: string;
  model_id?: string;
  label: string;
}

const GEMINI_VOICE_NOTES: Record<string, string> = {
  Aoede: 'Breezy, Warm Literary (Female)',
  Sulafat: 'Warm, Rich Storytelling (Female)',
  Despina: 'Smooth, Velvety (Female)',
  Kore: 'Firm, Grounded (Female)',
  Leda: 'Youthful, Nimble (Female)',
  Zephyr: 'Bright, Articulate (Female)',
  Callirrhoe: 'Easy-going, Natural (Female)',
  Autonoe: 'Bright, Crisp (Female)',
  Erinome: 'Clear, Poised (Female)',
  Laomedeia: 'Upbeat, Expressive (Female)',
  Achernar: 'Soft, Gentle (Female)',
  Vindemiatrix: 'Gentle, Mature (Female)',
  Pulcherrima: 'Forward, Dramatic (Female)',
  Charon: 'Deep Gravitas, Measured (Male)',
  Orus: 'Firm, Resonant (Male)',
  Fenrir: 'Fierce, Dynamic (Male)',
  Algenib: 'Gravelly, Weathered Rasp (Male)',
  Gacrux: 'Mature, Authoritative (Male)',
  Schedar: 'Even, Balanced (Male)',
  Sadaltager: 'Knowledgeable, Scholarly (Male)',
  Rasalgethi: 'Measured, Analytical (Male)',
  Iapetus: 'Clear, Steady (Male)',
  Enceladus: 'Breathy, Intimate (Male)',
  Alnilam: 'Firm, Commanding (Male)',
  Algieba: 'Smooth, Cultured (Male)',
  Umbriel: 'Mellow, Low-key (Male)',
  Puck: 'Wry, Trickster Cadence (Male)',
  Achird: 'Friendly, Warm (Male)',
  Zubenelgenubi: 'Grounded, Casual (Male)',
  Sadachbia: 'Lively, Spirited (Male)',
};

const OPENAI_VOICE_NOTES: Record<string, string> = {
  fable: 'British / Storybook Expressive',
  ballad: 'Dramatic, Lyrical British-inflected',
  sage: 'Calm, Measured & Articulate',
  ash: 'Deep, Grounded & Gritty',
  coral: 'Warm, Spirited Contralto',
  shimmer: 'Clear, Light Mezzo',
  verse: 'Dynamic Theatrical Actor',
  onyx: 'Deep Resonant Baritone',
  echo: 'Soft, Reflective Tenor',
  nova: 'Bright, Youthful',
  alloy: 'Balanced, Neutral-Warm',
};

const KOKORO_VOICE_NOTES: Record<string, string> = {
  bf_emma: 'British Female — Warm Literary',
  bf_isabella: 'British Female — Rich Contralto',
  bf_lily: 'British Female — Velvety Actress',
  bf_alice: 'British Female — Crisp Educated',
  bm_fable: 'British Male — Dramatic Storyteller',
  bm_george: 'British Male — Classic Warm',
  bm_lewis: 'British Male — Deep Resonant',
  bm_daniel: 'British Male — Steady Broadcaster',
  af_heart: 'US Female — Expressive Lead',
  af_bella: 'US Female — Warm Soft',
  af_nicole: 'US Female — Husky Whisper',
  af_kore: 'US Female — Firm Grounded',
  af_aoede: 'US Female — Breezy Lyrical',
  af_sarah: 'US Female — Mature',
  af_river: 'Androgynous / Calm Neutral',
  af_sky: 'US Female — Light Youthful',
  af_nova: 'US Female — Crisp Bright',
  af_jessica: 'US Female — Spirited',
  af_alloy: 'US Female — Balanced',
  am_fenrir: 'US Male — Fierce Intense',
  am_onyx: 'US Male — Deep Bass-Baritone',
  am_michael: 'US Male — Grounded',
  am_echo: 'US Male — Soft Measured',
  am_eric: 'US Male — Smooth',
  am_liam: 'US Male — Youthful',
  am_puck: 'US Male — Wry Quick',
  am_adam: 'US Male — Deep Firm',
  am_santa: 'Character — Aged Booming',
};

const ENGINE_DISPLAY_NAMES: Record<string, string> = {
  gemini_tts: 'Gemini TTS Cloud',
  elevenlabs_tts: 'ElevenLabs v4 Cloud',
  openai_tts: 'OpenAI GPT-Audio 1.5 Cloud',
  qwen_clone: 'Qwen3 RTX 5080 Clone ($0 Local)',
  qwen_voicedesign: 'Qwen3 RTX 5080 VoiceDesign ($0 Local)',
  local_kokoro: 'Kokoro-ONNX 24kHz CPU ($0 Local)',
};

export function CastStudioModal({
  open,
  onClose,
  profiles,
  clipBank,
  providersConfigured,
  qwenGpu,
  kokoroVoices,
  geminiVoices,
  openaiVoices,
  elevenlabsVoices = [],
  modelCatalogs = {},
  initialTab = 'cast',
  sampleLine,
  onProfilesChanged,
  onNotify,
}: CastStudioModalProps) {
  const [tab, setTab] = useState<'cast' | 'shootout' | 'auditions' | 'bg3_vault'>(
    initialTab === 'auditions' ? 'shootout' : initialTab
  );
  const [selectedId, setSelectedId] = useState<string>(profiles[0]?.id || 'skye');
  const [auditionGallery, setAuditionGallery] = useState<AuditionGalleryEntry[]>([]);

  const [bg3Status, setBg3Status] = useState<{
    available: boolean;
    presets?: string[];
    characters: Array<{ character_id: string; display_name: string; gender: string }>;
  } | null>(null);
  const [bg3CharId, setBg3CharId] = useState<string>('astarion');
  const [bg3Preset, setBg3Preset] = useState<string>('poised_conversational');
  const [bg3Query, setBg3Query] = useState<string>('');
  const [bg3Busy, setBg3Busy] = useState<boolean>(false);
  const [bg3ImportingWem, setBg3ImportingWem] = useState<string | null>(null);
  const [bg3Lines, setBg3Lines] = useState<
    Array<{
      uuid: string;
      transcript: string;
      wem_filename: string;
      larian_context: string;
      word_count: number;
      score: number;
    }>
  >([]);

  const [previewText, setPreviewText] = useState<string>('');
  const [previewStyle, setPreviewStyle] = useState<string>('in-character, expressive dark-fantasy delivery');
  const [previewBusy, setPreviewBusy] = useState<boolean>(false);
  const [previewTake, setPreviewTake] = useState<TakeRecord | null>(null);
  const [draftSpeed, setDraftSpeed] = useState<number | null>(null);
  const [draftPitch, setDraftPitch] = useState<number | null>(null);
  const [justSavedAt, setJustSavedAt] = useState<string | null>(null);
  const previewAudioRef = useRef<HTMLAudioElement | null>(null);

  const [shootoutLine, setShootoutLine] = useState<string>(
    sampleLine ||
      'We’ll show all those pompous-assed pricks at the Academy that a half-breed and a lowborn can master the Art.'
  );
  const [shootoutStyle, setShootoutStyle] = useState<string>('convicted, defiant, dark-fantasy drama');
  const [customSlots, setCustomSlots] = useState<ShootoutSlot[]>([]);
  const [addEngine, setAddEngine] = useState<string>('gemini_tts');
  const [addVoice, setAddVoice] = useState<string>('Leda');
  const [addModel, setAddModel] = useState<string>('');
  const [shootoutRunning, setShootoutRunning] = useState<boolean>(false);
  const [shootoutResults, setShootoutResults] = useState<
    Array<{ status: 'ok' | 'error'; label: string; take?: TakeRecord; error?: string }>
  >([]);
  const [busyDesign, setBusyDesign] = useState<boolean>(false);

  const activeProfile = profiles.find((p) => p.id === selectedId) || profiles[0];
  const charClips = activeProfile ? clipBank[activeProfile.id] || [] : [];

  const geminiModels = modelCatalogs.gemini_tts || [
    { id: 'gemini-3.8-flash-tts', label: 'Gemini 3.8 Flash TTS (Latest Frontier)' },
    { id: 'gemini-2.5-pro-preview-tts', label: 'Gemini 2.5 Pro TTS (High-Depth Studio Pro)' },
    { id: 'gemini-3.1-flash-tts-preview', label: 'Gemini 3.1 Flash TTS' },
    { id: 'gemini-3.8-flash-lite-tts', label: 'Gemini 3.8 Flash Lite TTS' },
  ];
  const elevenModels = modelCatalogs.elevenlabs_tts || [
    { id: 'eleven_v4', label: 'Eleven v4 (Latest Frontier · Expressive Tags)' },
    { id: 'eleven_v4_turbo', label: 'Eleven v4 Turbo' },
    { id: 'eleven_v3', label: 'Eleven v3 (Audio Tags)' },
    { id: 'eleven_multilingual_v2', label: 'Eleven Multilingual v2' },
  ];
  const openaiModels = modelCatalogs.openai_tts || [
    { id: 'gpt-audio-1.5', label: 'GPT-Audio 1.5 (Latest Flagship Audio)' },
    { id: 'gpt-4o-mini-tts-2025-12-15', label: 'gpt-4o-mini-tts (2025-12-15)' },
    { id: 'tts-1-hd', label: 'tts-1-hd' },
  ];

  const buildDefault6Slots = (prof: CastProfile): ShootoutSlot[] => {
    const mv = prof.master_voice;
    const pClips = clipBank[prof.id] || [];
    const slots: ShootoutSlot[] = [];
    const activeProv = mv.provider;

    const pushEngine = (prov: string) => {
      const star = prov === activeProv ? ' ★' : '';
      if (prov === 'gemini_tts' && providersConfigured?.gemini_tts !== false) {
        const gv = mv.gemini_voice || 'Aoede';
        const gm = mv.gemini_model || 'gemini-3.8-flash-tts';
        slots.push({ provider: 'gemini_tts', voice_id: gv, model_id: gm, label: `Gemini (${gm.replace('gemini-', '').replace('-preview-tts', '').replace('-tts', '')}) · ${gv}${star}` });
      } else if (prov === 'elevenlabs_tts' && providersConfigured?.elevenlabs_tts !== false) {
        const elId = mv.elevenlabs_voice_id || elevenlabsVoices[0]?.voice_id || '';
        const elm = mv.elevenlabs_model || 'eleven_v4';
        if (elId) {
          const elName = elevenlabsVoices.find((v) => v.voice_id === elId)?.name.split(' - ')[0] || elId.slice(0, 10);
          slots.push({ provider: 'elevenlabs_tts', voice_id: elId, model_id: elm, label: `ElevenLabs (${elm.replace('eleven_', '')}) · ${elName}${star}` });
        }
      } else if (prov === 'openai_tts' && providersConfigured?.openai_tts !== false) {
        const ov = mv.openai_voice || 'fable';
        const om = mv.openai_model || 'gpt-audio-1.5';
        slots.push({ provider: 'openai_tts', voice_id: ov, model_id: om, label: `OpenAI (${om}) · ${ov}${star}` });
      } else if (prov === 'qwen_clone') {
        const pinned = pClips.find((c) => c.clip_id === mv.preferred_clip_id) || pClips[0];
        if (pinned) {
          slots.push({ provider: 'qwen_clone', voice_id: `clip:${pinned.clip_id}`, label: `Qwen3 RTX Clone · ${pinned.label.slice(0, 24)}${star}` });
        } else if (prof.reference_wav) {
          slots.push({ provider: 'qwen_clone', voice_id: prof.reference_wav, label: `Qwen3 RTX Clone · ${prof.reference_wav}${star}` });
        }
      } else if (prov === 'qwen_voicedesign') {
        slots.push({ provider: 'qwen_voicedesign', voice_id: prof.id, label: `Qwen3 VoiceDesign Prompt${star}` });
      } else if (prov === 'local_kokoro') {
        const kv = mv.voice_id || 'bf_emma';
        slots.push({ provider: 'local_kokoro', voice_id: kv, label: `Kokoro CPU · ${kv}${star}` });
      }
    };

    pushEngine(activeProv);
    for (const p of ['gemini_tts', 'elevenlabs_tts', 'openai_tts', 'qwen_clone', 'qwen_voicedesign', 'local_kokoro']) {
      if (p !== activeProv) pushEngine(p);
    }
    return slots;
  };

  useEffect(() => {
    if (open) {
      setTab(initialTab === 'auditions' ? 'shootout' : initialTab);
      void api.getAuditions().then((res) => setAuditionGallery(res.entries || []));
      void api
        .getBg3Status()
        .then((st) => setBg3Status(st))
        .catch(() => setBg3Status({ available: false, characters: [] }));
    }
  }, [open, initialTab]);

  const runBg3Search = async (overrideChar?: string, overridePreset?: string, overrideQ?: string) => {
    const cid = overrideChar ?? bg3CharId;
    const pr = overridePreset ?? bg3Preset;
    const q = overrideQ ?? bg3Query;
    setBg3Busy(true);
    try {
      const res = await api.searchBg3Lines({
        character_id: cid,
        affect_preset: pr,
        query: q,
        min_words: 6,
        max_words: 32,
        limit: 36,
      });
      setBg3Lines(res.lines || []);
    } catch (err) {
      onNotify(`BG3 search failed: ${(err as Error).message}`);
    } finally {
      setBg3Busy(false);
    }
  };

  useEffect(() => {
    if (activeProfile) {
      setPreviewText(
        activeProfile.sample_quote ||
          'Careful where you step in the dark. Not everything down here has forgotten its name.'
      );
      if (activeProfile.sample_quote) {
        setShootoutLine(activeProfile.sample_quote);
      }
      setPreviewTake(null);
      setDraftSpeed(null);
      setDraftPitch(null);
      setCustomSlots(buildDefault6Slots(activeProfile));
      setShootoutResults([]);
    }
  }, [activeProfile?.id, elevenlabsVoices.length]); // eslint-disable-line react-hooks/exhaustive-deps

  const playWavUrl = (url: string) => {
    const a = new Audio(url);
    void a.play();
  };

  const handleUpdateMaster = async (patch: Partial<CastProfile['master_voice']>, targetProfile?: CastProfile) => {
    const prof = targetProfile || activeProfile;
    if (!prof) return;
    await api.updateCast(prof.id, {
      master_voice: { ...prof.master_voice, ...patch },
    });
    setJustSavedAt(new Date().toLocaleTimeString([], { hour: '2-digit', minute: '2-digit', second: '2-digit' }));
    await onProfilesChanged();
  };

  const handlePreviewActiveVoice = async (forceNew = false) => {
    if (!activeProfile) return;
    setPreviewBusy(true);
    try {
      const res = await api.previewCastVoice(activeProfile.id, {
        text: previewText,
        style: previewStyle,
        force_new: forceNew,
      });
      setPreviewTake(res.take);
      window.setTimeout(() => {
        if (previewAudioRef.current) {
          previewAudioRef.current.currentTime = 0;
          void previewAudioRef.current.play().catch(() => {});
        }
      }, 60);
    } catch (err) {
      onNotify(`Preview error: ${(err as Error).message}`);
    } finally {
      setPreviewBusy(false);
    }
  };

  const handleRunShootout = async () => {
    if (!activeProfile || customSlots.length === 0) return;
    setShootoutRunning(true);
    try {
      const res = await api.runShootout({
        speaker: activeProfile.speaker,
        text: shootoutLine,
        style: shootoutStyle,
        candidates: customSlots,
      });
      setShootoutResults(res.results);
    } catch (err) {
      onNotify(`Shootout error: ${(err as Error).message}`);
    } finally {
      setShootoutRunning(false);
    }
  };

  const rawKokoro = activeProfile?.master_voice.voice_id || 'bf_emma';
  const [kokoroPrimary, kokoroBlend = ''] = rawKokoro.split('+');
  const allGeminiOptions = Array.from(
    new Set([
      ...(activeProfile?.master_voice.gemini_voice ? [activeProfile.master_voice.gemini_voice] : []),
      ...geminiVoices,
      ...Object.keys(GEMINI_VOICE_NOTES),
    ])
  );
  const activeProv = activeProfile?.master_voice.provider || 'qwen_clone';
  const curSpeed = draftSpeed ?? Number(activeProfile?.master_voice.speed ?? 1.0);
  const curPitch = draftPitch ?? Number(activeProfile?.master_voice.pitch_semitones ?? 0.0);

  return (
    <ModalDialog
      open={open}
      title="Character Cast, Latest Cloud Models, Voice Picker & Multi-Voice Shootout"
      onClose={onClose}
      maxWidth="1080px"
    >
      {/* Top Bar: Mode Tabs + Character Picker */}
      <div
        className="control-row"
        style={{ justifyContent: 'space-between', borderBottom: '1px solid var(--border-hairline)', paddingBottom: 10 }}
      >
        <div className="mode-switch">
          <button type="button" className={tab === 'cast' ? 'is-selected' : ''} onClick={() => setTab('cast')}>
            1. Voice, Model, Speed &amp; Pitch ({profiles.length})
          </button>
          <button type="button" className={tab === 'shootout' ? 'is-selected' : ''} onClick={() => setTab('shootout')}>
            2. Multi-Voice / Engine Shootout ({customSlots.length})
          </button>
          <button
            type="button"
            className={tab === 'auditions' ? 'is-selected' : ''}
            onClick={() => setTab('auditions')}
          >
            3. Local GPU Reference Pack ({auditionGallery.length})
          </button>
          <button
            type="button"
            className={tab === 'bg3_vault' ? 'is-selected' : ''}
            onClick={() => {
              setTab('bg3_vault');
              const matchBg3 = bg3Status?.characters.find((c) => c.character_id === activeProfile?.id);
              const nextCid = matchBg3 ? matchBg3.character_id : bg3CharId;
              if (matchBg3 && nextCid !== bg3CharId) setBg3CharId(nextCid);
              if (bg3Lines.length === 0 && bg3Status?.available) {
                void runBg3Search(nextCid, bg3Preset, bg3Query);
              }
            }}
          >
            4. BG3 Game Audio Vault (128k Lines)
          </button>
        </div>

        <div className="control-row">
          {qwenGpu?.available && (
            <span className="bus-chip fx_internal" title="Local RTX 5080 available ($0 local synthesis)">
              <Cpu size={11} style={{ verticalAlign: 'middle', marginRight: 4 }} />
              {qwenGpu.device_name.replace('NVIDIA GeForce ', '')}
            </span>
          )}
          {tab !== 'auditions' && (
            <select
              className="select-input"
              aria-label="Select character profile"
              style={{ fontWeight: 600, minWidth: 260 }}
              value={activeProfile?.id || ''}
              onChange={(e) => setSelectedId(e.target.value)}
            >
              {profiles.map((p) => (
                <option key={p.id} value={p.id}>
                  {p.display_name} — [{ENGINE_DISPLAY_NAMES[p.master_voice.provider]?.split(' ')[0] || p.master_voice.provider}]
                </option>
              ))}
            </select>
          )}
        </div>
      </div>

      {/* TAB 1: FOCUSED, MUTUALLY-EXCLUSIVE VOICE + MODEL + SPEED + PITCH + LIVE PREVIEW */}
      {activeProfile && tab === 'cast' && (
        <div style={{ display: 'flex', flexDirection: 'column', gap: 14 }}>
          <div
            style={{
              background: 'var(--bg-elevated)',
              border: '1px solid var(--border-strong)',
              borderRadius: 'var(--radius-md)',
              padding: '14px 16px',
              display: 'flex',
              flexDirection: 'column',
              gap: 12,
            }}
          >
            <div style={{ fontSize: '0.78rem', color: 'var(--text-secondary)' }}>
              <strong>Step 1 — Choose Engine, Latest Model &amp; Voice for {activeProfile.display_name}:</strong> Only
              the model &amp; voice controls belonging to your active engine are displayed below.
            </div>

            <div className="field-grid">
              <label className="field-label">
                <span>Active Primary TTS Engine</span>
                <select
                  className="select-input"
                  style={{ fontWeight: 600 }}
                  value={activeProv}
                  onChange={async (e) => {
                    const nextProv = e.target.value;
                    await handleUpdateMaster({ provider: nextProv });
                    onNotify(
                      `Switched ${activeProfile.display_name} primary engine to ${ENGINE_DISPLAY_NAMES[nextProv] || nextProv}`
                    );
                  }}
                >
                  <option value="gemini_tts">Gemini TTS Cloud (3.8 Flash / 2.5 Pro · 30 Voices)</option>
                  <option value="elevenlabs_tts">ElevenLabs Cloud (Eleven v4 / v3 · {elevenlabsVoices.length || 216} Voices)</option>
                  <option value="openai_tts">OpenAI Cloud (GPT-Audio 1.5 · 11 Voices)</option>
                  <option value="qwen_clone">Qwen3 RTX 5080 Zero-Shot Clone ($0 · BG3 / Anchor WAVs)</option>
                  <option value="qwen_voicedesign">Qwen3 RTX 5080 VoiceDesign ($0 · Text Persona Prompt)</option>
                  <option value="local_kokoro">Kokoro-ONNX 24kHz CPU ($0 · 28 Voices + Blends)</option>
                </select>
              </label>

              {activeProv === 'gemini_tts' && (
                <div className="field-label">
                  <span>Gemini Model &amp; Studio Voice (30 Voices)</span>
                  <div style={{ display: 'grid', gridTemplateColumns: '1fr 1.2fr', gap: 8 }}>
                    <select
                      className="select-input"
                      aria-label="Gemini TTS Model"
                      value={activeProfile.master_voice.gemini_model || 'gemini-3.8-flash-tts'}
                      onChange={(e) => void handleUpdateMaster({ gemini_model: e.target.value })}
                    >
                      {geminiModels.map((m) => (
                        <option key={m.id} value={m.id}>
                          {m.label}
                        </option>
                      ))}
                    </select>
                    <select
                      className="select-input"
                      aria-label="Gemini TTS Voice"
                      value={activeProfile.master_voice.gemini_voice || 'Aoede'}
                      onChange={async (e) => {
                        await handleUpdateMaster({ gemini_voice: e.target.value });
                        onNotify(`Selected Gemini voice '${e.target.value}' for ${activeProfile.display_name}`);
                      }}
                    >
                      {allGeminiOptions.map((v) => (
                        <option key={v} value={v}>
                          {v} — {GEMINI_VOICE_NOTES[v] || 'Studio Voice'}
                        </option>
                      ))}
                    </select>
                  </div>
                </div>
              )}

              {activeProv === 'elevenlabs_tts' && (
                <div className="field-label">
                  <span>ElevenLabs Model &amp; Library Voice ({elevenlabsVoices.length} Voices)</span>
                  <div style={{ display: 'grid', gridTemplateColumns: '1fr 1.25fr', gap: 8 }}>
                    <select
                      className="select-input"
                      aria-label="ElevenLabs Model"
                      value={activeProfile.master_voice.elevenlabs_model || 'eleven_v4'}
                      onChange={(e) => void handleUpdateMaster({ elevenlabs_model: e.target.value })}
                    >
                      {elevenModels.map((m) => (
                        <option key={m.id} value={m.id}>
                          {m.label}
                        </option>
                      ))}
                    </select>
                    {elevenlabsVoices.length > 0 ? (
                      <select
                        className="select-input"
                        aria-label="ElevenLabs Voice"
                        value={activeProfile.master_voice.elevenlabs_voice_id || ''}
                        onChange={async (e) => {
                          await handleUpdateMaster({ elevenlabs_voice_id: e.target.value });
                          const vName =
                            elevenlabsVoices.find((x) => x.voice_id === e.target.value)?.name || e.target.value;
                          onNotify(`Selected ElevenLabs voice '${vName}' for ${activeProfile.display_name}`);
                        }}
                      >
                        <option value="">Select an ElevenLabs voice…</option>
                        {elevenlabsVoices.map((ev) => (
                          <option key={ev.voice_id} value={ev.voice_id}>
                            [{ev.category}] {ev.name}
                          </option>
                        ))}
                      </select>
                    ) : (
                      <input
                        type="text"
                        className="text-input mono-input"
                        placeholder="Paste ElevenLabs voice_id…"
                        value={activeProfile.master_voice.elevenlabs_voice_id || ''}
                        onChange={(e) => void handleUpdateMaster({ elevenlabs_voice_id: e.target.value })}
                      />
                    )}
                  </div>
                </div>
              )}

              {activeProv === 'openai_tts' && (
                <div className="field-label">
                  <span>OpenAI Audio Model &amp; Voice (Default upgraded to GPT-Audio 1.5!)</span>
                  <div style={{ display: 'grid', gridTemplateColumns: '1fr 1.15fr', gap: 8 }}>
                    <select
                      className="select-input"
                      aria-label="OpenAI Audio Model"
                      value={activeProfile.master_voice.openai_model || 'gpt-audio-1.5'}
                      onChange={(e) => void handleUpdateMaster({ openai_model: e.target.value })}
                    >
                      {openaiModels.map((m) => (
                        <option key={m.id} value={m.id}>
                          {m.label}
                        </option>
                      ))}
                    </select>
                    <select
                      className="select-input"
                      aria-label="OpenAI Voice"
                      value={activeProfile.master_voice.openai_voice || 'fable'}
                      onChange={async (e) => {
                        await handleUpdateMaster({ openai_voice: e.target.value });
                        onNotify(`Selected OpenAI voice '${e.target.value}' for ${activeProfile.display_name}`);
                      }}
                    >
                      {openaiVoices.map((v) => (
                        <option key={v} value={v}>
                          {v} — {OPENAI_VOICE_NOTES[v] || v}
                        </option>
                      ))}
                    </select>
                  </div>
                </div>
              )}

              {activeProv === 'local_kokoro' && (
                <div className="field-label">
                  <span>Kokoro 24kHz Voice (Primary + Optional 50/50 Blend)</span>
                  <div style={{ display: 'grid', gridTemplateColumns: '1fr 1fr', gap: 8 }}>
                    <select
                      className="select-input"
                      aria-label="Kokoro Primary Voice"
                      value={kokoroPrimary}
                      onChange={(e) => {
                        const nextSpec = kokoroBlend ? `${e.target.value}+${kokoroBlend}` : e.target.value;
                        void handleUpdateMaster({ voice_id: nextSpec });
                      }}
                    >
                      {kokoroVoices.map((v) => (
                        <option key={v} value={v}>
                          {v} ({KOKORO_VOICE_NOTES[v] || 'Neural'})
                        </option>
                      ))}
                    </select>
                    <select
                      className="select-input"
                      aria-label="Kokoro Optional Second Blend Voice"
                      value={kokoroBlend}
                      onChange={(e) => {
                        const nextSpec = e.target.value ? `${kokoroPrimary}+${e.target.value}` : kokoroPrimary;
                        void handleUpdateMaster({ voice_id: nextSpec });
                      }}
                    >
                      <option value="">+ No 2nd Blend Voice (Pure)</option>
                      {kokoroVoices
                        .filter((v) => v !== kokoroPrimary)
                        .map((v) => (
                          <option key={v} value={v}>
                            + Blend 50% {v} ({KOKORO_VOICE_NOTES[v]?.split('—')[1]?.trim() || v})
                          </option>
                        ))}
                    </select>
                  </div>
                </div>
              )}

              {activeProv === 'qwen_clone' && (
                <label className="field-label">
                  <span>Qwen3 RTX Clone Reference Anchor ({charClips.length} Clips Available)</span>
                  <select
                    className="select-input"
                    value={activeProfile.master_voice.preferred_clip_id || ''}
                    onChange={(e) => void handleUpdateMaster({ preferred_clip_id: e.target.value })}
                  >
                    <option value="">Auto-Match Emotion Clip ({charClips.length} clips)</option>
                    {charClips.map((cl) => (
                      <option key={cl.clip_id} value={cl.clip_id}>
                        [{cl.moods[0]}] {cl.label} ({cl.duration_sec}s)
                      </option>
                    ))}
                  </select>
                </label>
              )}

              {activeProv === 'qwen_voicedesign' && (
                <div className="field-label">
                  <span>Qwen3 VoiceDesign Mode</span>
                  <div style={{ fontSize: '0.78rem', color: 'var(--text-secondary)', paddingTop: 6 }}>
                    Synthesizes directly from the <strong>Character Persona Prompt</strong> below.
                  </div>
                </div>
              )}
            </div>

            {(activeProv === 'qwen_voicedesign' || activeProv === 'openai_tts') && (
              <label className="field-label">
                <span>
                  Character Voice Persona Prompt (steers{' '}
                  {activeProv === 'openai_tts' ? 'OpenAI GPT-Audio 1.5 character acting' : 'Qwen3 VoiceDesign'})
                </span>
                <textarea
                  className="text-input"
                  rows={2}
                  value={activeProfile.persona_prompt}
                  onChange={async (e) => {
                    await api.updateCast(activeProfile.id, { persona_prompt: e.target.value });
                    await onProfilesChanged();
                  }}
                />
              </label>
            )}
          </div>

          {/* Card 2: Universal Cadence Speed + Formant-Preserved Pitch Shift + Stem Tier */}
          <div
            style={{
              background: 'var(--bg-surface)',
              border: '1px solid var(--border-hairline)',
              borderRadius: 'var(--radius-md)',
              padding: '12px 16px',
              display: 'grid',
              gridTemplateColumns: '1fr 1fr 220px',
              gap: 16,
              alignItems: 'center',
            }}
          >
            <div className="field-label">
              <span style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center' }}>
                <span>Cadence Speed (All Engines)</span>
                <span style={{ fontFamily: 'var(--font-mono)', color: 'var(--accent)', fontWeight: 600 }}>
                  {curSpeed.toFixed(2)}x{' '}
                  {Math.abs(curSpeed - 1.0) >= 0.01 && (
                    <button
                      type="button"
                      className="btn btn-sm"
                      style={{ padding: '0 5px', fontSize: '0.65rem', marginLeft: 4 }}
                      onClick={() => {
                        setDraftSpeed(null);
                        void handleUpdateMaster({ speed: 1.0 });
                      }}
                      title="Reset speed to 1.00x"
                    >
                      <RotateCcw size={10} /> 1.0x
                    </button>
                  )}
                </span>
              </span>
              <input
                type="range"
                min={0.82}
                max={1.22}
                step={0.01}
                value={curSpeed}
                onChange={(e) => setDraftSpeed(Number(e.target.value))}
                onPointerUp={() => {
                  if (draftSpeed !== null) {
                    const v = draftSpeed;
                    setDraftSpeed(null);
                    void handleUpdateMaster({ speed: v });
                  }
                }}
                onKeyUp={() => {
                  if (draftSpeed !== null) {
                    const v = draftSpeed;
                    setDraftSpeed(null);
                    void handleUpdateMaster({ speed: v });
                  }
                }}
              />
            </div>

            <div className="field-label">
              <span style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center' }}>
                <span>Vocal Pitch Shift (Formant-Preserved)</span>
                <span style={{ fontFamily: 'var(--font-mono)', color: 'var(--verdigris)', fontWeight: 600 }}>
                  {curPitch > 0 ? `+${curPitch.toFixed(2)}` : curPitch.toFixed(2)} st{' '}
                  {curPitch < -0.05 ? '(Deeper)' : curPitch > 0.05 ? '(Brighter)' : '(Natural)'}
                  {Math.abs(curPitch) >= 0.05 && (
                    <button
                      type="button"
                      className="btn btn-sm"
                      style={{ padding: '0 5px', fontSize: '0.65rem', marginLeft: 4 }}
                      onClick={() => {
                        setDraftPitch(null);
                        void handleUpdateMaster({ pitch_semitones: 0.0 });
                      }}
                      title="Reset pitch shift to 0.00 semitones"
                    >
                      <RotateCcw size={10} /> 0 st
                    </button>
                  )}
                </span>
              </span>
              <input
                type="range"
                min={-4.0}
                max={4.0}
                step={0.25}
                value={curPitch}
                onChange={(e) => setDraftPitch(Number(e.target.value))}
                onPointerUp={() => {
                  if (draftPitch !== null) {
                    const v = draftPitch;
                    setDraftPitch(null);
                    void handleUpdateMaster({ pitch_semitones: v });
                  }
                }}
                onKeyUp={() => {
                  if (draftPitch !== null) {
                    const v = draftPitch;
                    setDraftPitch(null);
                    void handleUpdateMaster({ pitch_semitones: v });
                  }
                }}
              />
            </div>

            <label className="field-label">
              <span>Export Track Tier</span>
              <select
                className="select-input"
                value={activeProfile.tier}
                onChange={async (e) => {
                  await api.updateCast(activeProfile.id, {
                    tier: e.target.value as CastProfile['tier'],
                  });
                  await onProfilesChanged();
                }}
              >
                <option value="narrator">Narrator Dedicated Track</option>
                <option value="principal">Principal Character Track</option>
                <option value="minor_npc">Supporting Cast Track</option>
              </select>
            </label>
          </div>

          {/* Card 3: Instant Live Voice Audition Bar */}
          <div
            style={{
              background: 'var(--bg-elevated)',
              border: '1px solid var(--border-hairline)',
              borderRadius: 'var(--radius-md)',
              padding: '12px 16px',
              display: 'flex',
              flexDirection: 'column',
              gap: 10,
            }}
          >
            <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center', gap: 10, flexWrap: 'wrap' }}>
              <span style={{ fontSize: '0.8rem', fontWeight: 600 }}>
                Step 2 — Audition {activeProfile.display_name} with{' '}
                <span style={{ color: 'var(--accent)' }}>{ENGINE_DISPLAY_NAMES[activeProv] || activeProv}</span>
              </span>
              <div className="control-row">
                <span
                  style={{
                    fontSize: '0.73rem',
                    fontFamily: 'var(--font-mono)',
                    color: 'var(--verdigris)',
                    display: 'inline-flex',
                    alignItems: 'center',
                    gap: 4,
                  }}
                >
                  <CheckCircle2 size={13} />
                  {justSavedAt ? `Auto-saved (${justSavedAt})` : 'Auto-saves on change'}
                </span>
                <button
                  type="button"
                  className="btn btn-sm btn-verdigris"
                  onClick={async () => {
                    await handleUpdateMaster({
                      speed: curSpeed,
                      pitch_semitones: curPitch,
                    });
                    onNotify(`Locked & saved voice settings for ${activeProfile.display_name}`);
                  }}
                >
                  <Save size={13} /> Save {activeProfile.display_name} Voice
                </button>
                <input
                  type="text"
                  className="text-input mono-input"
                  style={{ width: 195, padding: '4px 8px', fontSize: '0.74rem' }}
                  value={previewStyle}
                  onChange={(e) => setPreviewStyle(e.target.value)}
                  placeholder="Acting style cue…"
                />
                <button
                  type="button"
                  className="btn btn-primary"
                  disabled={previewBusy}
                  onClick={() => void handlePreviewActiveVoice(true)}
                >
                  <Volume2 size={14} />{' '}
                  {previewBusy
                    ? `Synthesizing…`
                    : `Test ${ENGINE_DISPLAY_NAMES[activeProv]?.split(' ')[0] || activeProv} Voice`}
                </button>
              </div>
            </div>

            <textarea
              className="text-input"
              rows={2}
              value={previewText}
              onChange={(e) => setPreviewText(e.target.value)}
            />

            {previewTake && (
              <div style={{ display: 'flex', alignItems: 'center', gap: 12, flexWrap: 'wrap' }}>
                <audio
                  ref={previewAudioRef}
                  controls
                  src={`/api/media/cache/${previewTake.wav_filename}`}
                  style={{ flex: 1, height: 34, minWidth: 240 }}
                />
                <span style={{ fontFamily: 'var(--font-mono)', fontSize: '0.73rem', color: 'var(--verdigris)' }}>
                  ✓ {previewTake.model} · Voice: {previewTake.voice_id} · {previewTake.duration_sec}s · Pitch{' '}
                  {(previewTake.pitch_semitones ?? 0) > 0
                    ? `+${previewTake.pitch_semitones}st`
                    : `${previewTake.pitch_semitones ?? 0}st`}
                </span>
              </div>
            )}
          </div>

          {(activeProv === 'qwen_clone' || activeProv === 'qwen_voicedesign') && (
            <div style={{ display: 'flex', flexDirection: 'column', gap: 10 }}>
              <div
                className="control-row"
                style={{
                  justifyContent: 'space-between',
                  background: 'var(--bg-surface)',
                  padding: '10px 14px',
                  borderRadius: 'var(--radius-md)',
                  border: '1px solid var(--border-hairline)',
                }}
              >
                <div>
                  <div style={{ fontSize: '0.82rem', fontWeight: 600 }}>
                    Local RTX 5080 Vocal Reference Bank ({charClips.length} clips for {activeProfile.display_name})
                  </div>
                  <div style={{ fontSize: '0.73rem', color: 'var(--text-muted)' }}>
                    Upload a custom actor WAV/MP3 or mint a new VoiceDesign anchor WAV on your RTX 5080.
                  </div>
                </div>

                <div className="control-row">
                  <label className="btn btn-sm" style={{ cursor: 'pointer' }}>
                    <Upload size={13} /> Upload WAV/MP3
                    <input
                      type="file"
                      accept="audio/*"
                      style={{ display: 'none' }}
                      onChange={async (e) => {
                        const f = e.target.files?.[0];
                        if (!f) return;
                        try {
                          await api.uploadReferenceClip(activeProfile.id, f);
                          await onProfilesChanged();
                          onNotify(`Converted & indexed 24kHz reference WAV for ${activeProfile.display_name}`);
                        } catch (err) {
                          onNotify(`Upload error: ${(err as Error).message}`);
                        }
                      }}
                    />
                  </label>

                  <button
                    type="button"
                    className="btn btn-sm"
                    disabled={busyDesign}
                    onClick={async () => {
                      setBusyDesign(true);
                      try {
                        const res = await api.designQwenVoice(activeProfile.id, {
                          persona_prompt: activeProfile.persona_prompt,
                          anchor_text: activeProfile.sample_quote,
                          candidate_index: charClips.filter((c) => c.filename.startsWith('qwen_designed_')).length + 1,
                        });
                        await onProfilesChanged();
                        onNotify(`Minted RTX 5080 VoiceDesign Anchor: ${res.wav_filename} (${res.latency_ms}ms)`);
                      } catch (err) {
                        onNotify(`Local VoiceDesign error: ${(err as Error).message}`);
                      } finally {
                        setBusyDesign(false);
                      }
                    }}
                  >
                    <Sparkles size={13} /> {busyDesign ? 'Minting…' : 'Mint New Qwen Anchor WAV ($0)'}
                  </button>
                </div>
              </div>

              {charClips.length > 0 && (
                <div
                  style={{
                    maxHeight: 200,
                    overflowY: 'auto',
                    border: '1px solid var(--border-hairline)',
                    borderRadius: 'var(--radius-sm)',
                  }}
                >
                  <table className="data-table">
                    <thead>
                      <tr>
                        <th>Clip / Sample</th>
                        <th>Moods</th>
                        <th>Dur</th>
                        <th>Whisper ICL Transcript</th>
                        <th>Actions</th>
                      </tr>
                    </thead>
                    <tbody>
                      {charClips.map((cl) => {
                        const isPinned = activeProfile.master_voice.preferred_clip_id === cl.clip_id;
                        return (
                          <tr key={cl.clip_id}>
                            <td style={{ fontFamily: 'var(--font-mono)', fontSize: '0.75rem', maxWidth: 230 }}>
                              {cl.label}
                            </td>
                            <td>
                              {cl.moods.map((m) => (
                                <span key={m} className="kind-tag" style={{ marginRight: 4 }}>
                                  {m}
                                </span>
                              ))}
                            </td>
                            <td style={{ fontFamily: 'var(--font-mono)', fontSize: '0.74rem' }}>{cl.duration_sec}s</td>
                            <td style={{ fontSize: '0.75rem', color: 'var(--text-secondary)', maxWidth: 280 }}>
                              {cl.transcript || '—'}
                            </td>
                            <td>
                              <div className="control-row" style={{ flexWrap: 'nowrap' }}>
                                <button
                                  type="button"
                                  className="btn btn-sm"
                                  onClick={() => playWavUrl(`/api/media/clip/${cl.clip_id}`)}
                                >
                                  <Play size={11} /> Play
                                </button>
                                <button
                                  type="button"
                                  className={`btn btn-sm ${isPinned ? 'btn-verdigris' : ''}`}
                                  onClick={() =>
                                    void handleUpdateMaster({
                                      provider: 'qwen_clone',
                                      preferred_clip_id: isPinned ? '' : cl.clip_id,
                                    })
                                  }
                                >
                                  {isPinned ? 'Pinned' : 'Pin Anchor'}
                                </button>
                              </div>
                            </td>
                          </tr>
                        );
                      })}
                    </tbody>
                  </table>
                </div>
              )}
            </div>
          )}
        </div>
      )}

      {/* TAB 2: CUSTOMIZABLE MULTI-VOICE & MULTI-ENGINE SHOOTOUT */}
      {activeProfile && tab === 'shootout' && (
        <div style={{ display: 'flex', flexDirection: 'column', gap: 12 }}>
          <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center', gap: 8, flexWrap: 'wrap' }}>
            <span style={{ fontSize: '0.82rem', color: 'var(--text-secondary)' }}>
              Build any lineup of <strong>engines, latest models, or specific voices</strong> (e.g.{' '}
              <code>Aoede</code> vs <code>Leda</code> vs <code>Eleven v4</code> vs <code>GPT-Audio 1.5</code>) for{' '}
              <strong>{activeProfile.display_name}</strong>:
            </span>
            <div className="control-row">
              <button
                type="button"
                className="btn btn-sm"
                onClick={() => setCustomSlots(buildDefault6Slots(activeProfile))}
              >
                Preset: All 6 Engines (Latest Models)
              </button>
              <button
                type="button"
                className="btn btn-sm"
                onClick={() => {
                  const isMale = activeProfile.gender === 'male';
                  const vList = isMale
                    ? ['Charon', 'Orus', 'Fenrir', 'Algenib', 'Sadaltager']
                    : ['Aoede', 'Leda', 'Sulafat', 'Despina', 'Kore'];
                  const gm = activeProfile.master_voice.gemini_model || 'gemini-3.8-flash-tts';
                  setCustomSlots(
                    vList.map((v) => ({
                      provider: 'gemini_tts',
                      voice_id: v,
                      model_id: gm,
                      label: `Gemini (${gm.replace('gemini-', '').replace('-tts', '')}) · ${v} (${GEMINI_VOICE_NOTES[v]?.split(',')[0] || v})`,
                    }))
                  );
                }}
              >
                Preset: Compare 5 Gemini Voices
              </button>
              <button
                type="button"
                className="btn btn-sm"
                onClick={() => {
                  const elId = activeProfile.master_voice.elevenlabs_voice_id || elevenlabsVoices[0]?.voice_id || '';
                  const elName = elevenlabsVoices.find((v) => v.voice_id === elId)?.name.split(' - ')[0] || 'Voice';
                  if (elId) {
                    setCustomSlots([
                      { provider: 'elevenlabs_tts', voice_id: elId, model_id: 'eleven_v4', label: `ElevenLabs v4 · ${elName}` },
                      { provider: 'elevenlabs_tts', voice_id: elId, model_id: 'eleven_v3', label: `ElevenLabs v3 · ${elName}` },
                      { provider: 'elevenlabs_tts', voice_id: elId, model_id: 'eleven_multilingual_v2', label: `ElevenLabs Multilingual v2 · ${elName}` },
                    ]);
                  }
                }}
              >
                Preset: ElevenLabs v4 vs v3 vs v2
              </button>
            </div>
          </div>

          {/* Add Specific Voice / Model Slot Bar */}
          <div
            style={{
              display: 'flex',
              gap: 8,
              alignItems: 'center',
              flexWrap: 'wrap',
              padding: '8px 12px',
              background: 'var(--bg-surface)',
              border: '1px solid var(--border-hairline)',
              borderRadius: 'var(--radius-sm)',
            }}
          >
            <select
              className="select-input"
              style={{ width: 180, fontSize: '0.76rem' }}
              value={addEngine}
              onChange={(e) => {
                const p = e.target.value;
                setAddEngine(p);
                if (p === 'gemini_tts') {
                  setAddVoice('Leda');
                  setAddModel('gemini-3.8-flash-tts');
                } else if (p === 'elevenlabs_tts') {
                  setAddVoice(activeProfile.master_voice.elevenlabs_voice_id || elevenlabsVoices[0]?.voice_id || '');
                  setAddModel('eleven_v4');
                } else if (p === 'openai_tts') {
                  setAddVoice('ballad');
                  setAddModel('gpt-audio-1.5');
                } else if (p === 'local_kokoro') {
                  setAddVoice('bf_lily');
                  setAddModel('');
                } else {
                  setAddVoice(activeProfile.id);
                  setAddModel('');
                }
              }}
            >
              <option value="gemini_tts">Gemini TTS</option>
              <option value="elevenlabs_tts">ElevenLabs</option>
              <option value="openai_tts">OpenAI Audio</option>
              <option value="local_kokoro">Kokoro CPU</option>
              <option value="qwen_clone">Qwen3 RTX Clone</option>
              <option value="qwen_voicedesign">Qwen3 VoiceDesign</option>
            </select>

            {addEngine === 'gemini_tts' && (
              <>
                <select
                  className="select-input"
                  style={{ width: 210, fontSize: '0.76rem' }}
                  value={addVoice}
                  onChange={(e) => setAddVoice(e.target.value)}
                >
                  {allGeminiOptions.map((v) => (
                    <option key={v} value={v}>
                      {v} — {GEMINI_VOICE_NOTES[v] || v}
                    </option>
                  ))}
                </select>
                <select
                  className="select-input"
                  style={{ width: 190, fontSize: '0.76rem' }}
                  value={addModel || 'gemini-3.8-flash-tts'}
                  onChange={(e) => setAddModel(e.target.value)}
                >
                  {geminiModels.map((m) => (
                    <option key={m.id} value={m.id}>
                      {m.id}
                    </option>
                  ))}
                </select>
              </>
            )}

            {addEngine === 'elevenlabs_tts' && (
              <>
                <select
                  className="select-input"
                  style={{ width: 230, fontSize: '0.76rem' }}
                  value={addVoice}
                  onChange={(e) => setAddVoice(e.target.value)}
                >
                  {elevenlabsVoices.map((ev) => (
                    <option key={ev.voice_id} value={ev.voice_id}>
                      [{ev.category}] {ev.name}
                    </option>
                  ))}
                </select>
                <select
                  className="select-input"
                  style={{ width: 160, fontSize: '0.76rem' }}
                  value={addModel || 'eleven_v4'}
                  onChange={(e) => setAddModel(e.target.value)}
                >
                  {elevenModels.map((m) => (
                    <option key={m.id} value={m.id}>
                      {m.id}
                    </option>
                  ))}
                </select>
              </>
            )}

            {addEngine === 'openai_tts' && (
              <>
                <select
                  className="select-input"
                  style={{ width: 200, fontSize: '0.76rem' }}
                  value={addVoice}
                  onChange={(e) => setAddVoice(e.target.value)}
                >
                  {openaiVoices.map((v) => (
                    <option key={v} value={v}>
                      {v} — {OPENAI_VOICE_NOTES[v] || v}
                    </option>
                  ))}
                </select>
                <select
                  className="select-input"
                  style={{ width: 175, fontSize: '0.76rem' }}
                  value={addModel || 'gpt-audio-1.5'}
                  onChange={(e) => setAddModel(e.target.value)}
                >
                  {openaiModels.map((m) => (
                    <option key={m.id} value={m.id}>
                      {m.id}
                    </option>
                  ))}
                </select>
              </>
            )}

            {addEngine === 'local_kokoro' && (
              <select
                className="select-input"
                style={{ width: 220, fontSize: '0.76rem' }}
                value={addVoice}
                onChange={(e) => setAddVoice(e.target.value)}
              >
                {kokoroVoices.map((v) => (
                  <option key={v} value={v}>
                    {v} ({KOKORO_VOICE_NOTES[v] || v})
                  </option>
                ))}
              </select>
            )}

            {addEngine === 'qwen_clone' && (
              <select
                className="select-input"
                style={{ width: 250, fontSize: '0.76rem' }}
                value={addVoice}
                onChange={(e) => setAddVoice(e.target.value)}
              >
                {charClips.map((cl) => (
                  <option key={cl.clip_id} value={`clip:${cl.clip_id}`}>
                    {cl.label.slice(0, 34)} ({cl.duration_sec}s)
                  </option>
                ))}
              </select>
            )}

            <button
              type="button"
              className="btn btn-sm"
              onClick={() => {
                const vName =
                  addEngine === 'elevenlabs_tts'
                    ? elevenlabsVoices.find((x) => x.voice_id === addVoice)?.name.split(' - ')[0] || addVoice
                    : addVoice;
                const lbl = `${addEngine.replace('_tts', '')}${addModel ? ` (${addModel})` : ''} · ${vName}`;
                setCustomSlots((prev) => [
                  ...prev,
                  { provider: addEngine, voice_id: addVoice, model_id: addModel || undefined, label: lbl },
                ]);
              }}
            >
              <Plus size={13} /> Add Candidate
            </button>
          </div>

          {/* Active Candidate Chips (removable with ×) */}
          <div style={{ display: 'flex', flexWrap: 'wrap', gap: 6 }}>
            {customSlots.map((sl, idx) => (
              <span
                key={`${sl.provider}-${sl.voice_id}-${sl.model_id || ''}-${idx}`}
                className="take-pill is-selected"
                style={{ display: 'inline-flex', alignItems: 'center', gap: 6, padding: '3px 8px' }}
              >
                <span>{sl.label}</span>
                <button
                  type="button"
                  style={{ all: 'unset', cursor: 'pointer', display: 'inline-flex' }}
                  title="Remove from shootout"
                  onClick={() => setCustomSlots((prev) => prev.filter((_, j) => j !== idx))}
                >
                  <X size={11} />
                </button>
              </span>
            ))}
          </div>

          <label className="field-label">
            <span>Audition Line (Pronunciation Lexicon automatically applied)</span>
            <textarea
              className="text-input"
              rows={2}
              value={shootoutLine}
              onChange={(e) => setShootoutLine(e.target.value)}
            />
          </label>

          <div style={{ display: 'flex', gap: 10, alignItems: 'flex-end', flexWrap: 'wrap' }}>
            <label className="field-label" style={{ flex: 1, minWidth: 240 }}>
              <span>Acting Direction (`[Style]`)</span>
              <input
                type="text"
                className="text-input mono-input"
                value={shootoutStyle}
                onChange={(e) => setShootoutStyle(e.target.value)}
              />
            </label>

            <button
              type="button"
              className="btn btn-primary"
              disabled={shootoutRunning || customSlots.length === 0}
              onClick={() => void handleRunShootout()}
            >
              <Mic size={14} />{' '}
              {shootoutRunning ? `Synthesizing ${customSlots.length} Candidates…` : `Run Shootout (${customSlots.length})`}
            </button>
          </div>

          {shootoutResults.length > 0 && (
            <div style={{ display: 'flex', flexDirection: 'column', gap: 8 }}>
              {shootoutResults.map((r, i) => {
                const isCurrentPrimary =
                  r.take &&
                  activeProfile.master_voice.provider === r.take.provider &&
                  (r.take.provider !== 'gemini_tts' || activeProfile.master_voice.gemini_voice === r.take.voice_id) &&
                  (r.take.provider !== 'elevenlabs_tts' ||
                    activeProfile.master_voice.elevenlabs_voice_id === r.take.voice_id);
                return (
                  <div
                    key={i}
                    style={{
                      display: 'flex',
                      alignItems: 'center',
                      justifyContent: 'space-between',
                      gap: 12,
                      padding: '10px 14px',
                      background: 'var(--bg-elevated)',
                      borderRadius: 'var(--radius-sm)',
                      border: isCurrentPrimary ? '1px solid var(--verdigris)' : '1px solid var(--border-hairline)',
                    }}
                  >
                    <div>
                      <div style={{ fontWeight: 600, fontSize: '0.84rem' }}>{r.label}</div>
                      {r.status === 'ok' && r.take ? (
                        <div style={{ fontSize: '0.73rem', color: 'var(--text-muted)', fontFamily: 'var(--font-mono)' }}>
                          {r.take.model} · Voice: {r.take.voice_id} · {r.take.duration_sec}s · {r.take.lufs} LUFS
                        </div>
                      ) : (
                        <div style={{ fontSize: '0.74rem', color: 'var(--cinnabar)' }}>{r.error}</div>
                      )}
                    </div>

                    {r.status === 'ok' && r.take && (
                      <div className="control-row">
                        <button
                          type="button"
                          className="btn btn-sm"
                          onClick={() => playWavUrl(`/api/media/cache/${r.take!.wav_filename}`)}
                        >
                          <Play size={13} /> Play
                        </button>
                        <button
                          type="button"
                          className={`btn btn-sm ${isCurrentPrimary ? 'btn-verdigris' : ''}`}
                          onClick={async () => {
                            const tk = r.take!;
                            const patch: Partial<CastProfile['master_voice']> = { provider: tk.provider };
                            if (tk.provider === 'gemini_tts') {
                              patch.gemini_voice = tk.voice_id;
                              patch.gemini_model = tk.model;
                            } else if (tk.provider === 'openai_tts') {
                              patch.openai_voice = tk.voice_id;
                              patch.openai_model = tk.model;
                            } else if (tk.provider === 'elevenlabs_tts') {
                              patch.elevenlabs_voice_id = tk.voice_id;
                              patch.elevenlabs_model = tk.model;
                            } else if (tk.provider === 'local_kokoro') {
                              patch.voice_id = tk.voice_id;
                            } else if (tk.provider === 'qwen_clone' && tk.voice_id.startsWith('clip:')) {
                              patch.preferred_clip_id = tk.voice_id.split(':')[1];
                            }
                            await handleUpdateMaster(patch);
                            onNotify(
                              `Locked ${tk.model} (${tk.voice_id}) as Primary for ${activeProfile.display_name}`
                            );
                          }}
                        >
                          <Check size={13} /> {isCurrentPrimary ? 'Locked Primary' : 'Lock Voice & Model'}
                        </button>
                      </div>
                    )}
                  </div>
                );
              })}
            </div>
          )}
        </div>
      )}

      {/* TAB 3: PRE-RENDERED LOCAL GPU REFERENCE GALLERY */}
      {tab === 'auditions' && (
        <div style={{ display: 'flex', flexDirection: 'column', gap: 12 }}>
          <p style={{ margin: 0, fontSize: '0.83rem', color: 'var(--text-secondary)' }}>
            Static pre-rendered <strong>Local RTX 5080</strong> reference pack (<code>$0.00</code> baseline).
          </p>

          {auditionGallery.map((entry) => {
            const prof = profiles.find((p) => p.id === entry.profile_id);
            return (
              <div
                key={entry.profile_id}
                style={{
                  background: 'var(--bg-elevated)',
                  border: '1px solid var(--border-hairline)',
                  borderRadius: 'var(--radius-md)',
                  padding: '12px 15px',
                  display: 'flex',
                  flexDirection: 'column',
                  gap: 8,
                }}
              >
                <div style={{ display: 'flex', alignItems: 'center', gap: 8 }}>
                  <Disc3 size={15} style={{ color: prof?.color || 'var(--accent)' }} />
                  <strong style={{ fontFamily: 'var(--font-serif)', fontSize: '1.03rem' }}>{entry.display_name}</strong>
                  <span className="kind-tag">
                    {entry.source_kind === 'bg3_clip_clone' ? 'BG3 / EL Source Clone' : 'Qwen3 VoiceDesign Anchor'}
                  </span>
                </div>
                <div style={{ fontFamily: 'var(--font-serif)', fontSize: '0.92rem', color: 'var(--text-secondary)' }}>
                  &ldquo;{entry.sample_line}&rdquo;
                </div>

                <div style={{ display: 'flex', flexWrap: 'wrap', gap: 8 }}>
                  {entry.candidates.map((cand, cIdx) => {
                    const isLocked =
                      prof &&
                      prof.master_voice.provider === cand.provider &&
                      (cand.clip_id
                        ? prof.master_voice.preferred_clip_id === cand.clip_id
                        : prof.master_voice.voice_id === cand.voice_id);
                    return (
                      <div
                        key={cIdx}
                        style={{
                          display: 'flex',
                          alignItems: 'center',
                          gap: 8,
                          padding: '6px 10px',
                          background: 'var(--bg-surface)',
                          border: '1px solid var(--border-hairline)',
                          borderRadius: 'var(--radius-sm)',
                        }}
                      >
                        <button
                          type="button"
                          className="btn btn-sm"
                          onClick={() => playWavUrl(`/api/media/cache/${cand.take.wav_filename}`)}
                        >
                          <Play size={11} /> Play
                        </button>
                        <span style={{ fontSize: '0.76rem' }}>{cand.label}</span>
                        {prof && (
                          <button
                            type="button"
                            className={`btn btn-sm ${isLocked ? 'btn-verdigris' : ''}`}
                            onClick={() =>
                              void handleUpdateMaster(
                                {
                                  provider: cand.provider,
                                  ...(cand.clip_id
                                    ? { preferred_clip_id: cand.clip_id }
                                    : { voice_id: cand.voice_id }),
                                },
                                prof
                              )
                            }
                          >
                            <Check size={11} /> {isLocked ? 'Active' : 'Lock'}
                          </button>
                        )}
                      </div>
                    );
                  })}
                </div>
              </div>
            );
          })}
        </div>
      )}

      {/* TAB 4: BALDUR'S GATE 3 GAME AUDIO VAULT DISCOVERY & LOSSLESS IMPORT */}
      {tab === 'bg3_vault' && (
        <div style={{ display: 'flex', flexDirection: 'column', gap: 12 }}>
          <div
            style={{
              background: 'var(--bg-elevated)',
              border: '1px solid var(--border-strong)',
              borderRadius: 'var(--radius-md)',
              padding: '12px 14px',
              display: 'flex',
              flexDirection: 'column',
              gap: 10,
            }}
          >
            <div style={{ fontSize: '0.8rem', color: 'var(--text-secondary)' }}>
              <strong>BG3 Dialogue Reader + Voice.pak Direct Studio Extractor:</strong> Search 128,207 voiced Larian
              studio recordings across 28 characters by affective state or keyword, audition lossless 24 kHz WAVs in
              &lt;50 ms, and import into <strong>{activeProfile?.display_name || bg3CharId}</strong>&rsquo;s ClipBank.
            </div>
            {bg3Status && !bg3Status.available ? (
              <div style={{ color: 'var(--cinnabar)', fontSize: '0.8rem' }}>
                BG3 Voice.pak / bg3dialogreader not detected on this host. Set BG3_DATA_PATH if installed in a custom
                directory.
              </div>
            ) : (
              <div style={{ display: 'grid', gridTemplateColumns: '1.2fr 1.1fr 1.4fr auto', gap: 8, alignItems: 'end' }}>
                <label className="field-label">
                  <span>BG3 Source Speaker</span>
                  <select
                    className="select-input"
                    value={bg3CharId}
                    onChange={(e) => {
                      setBg3CharId(e.target.value);
                      void runBg3Search(e.target.value, bg3Preset, bg3Query);
                    }}
                  >
                    {(bg3Status?.characters || []).map((c) => (
                      <option key={c.character_id} value={c.character_id}>
                        {c.display_name}
                      </option>
                    ))}
                  </select>
                </label>
                <label className="field-label">
                  <span>Affective State Preset</span>
                  <select
                    className="select-input"
                    value={bg3Preset}
                    onChange={(e) => {
                      setBg3Preset(e.target.value);
                      void runBg3Search(bg3CharId, e.target.value, bg3Query);
                    }}
                  >
                    <option value="">All Lines (Any Affect)</option>
                    {(bg3Status?.presets || []).map((pr) => (
                      <option key={pr} value={pr}>
                        {pr.replace(/_/g, ' ')}
                      </option>
                    ))}
                  </select>
                </label>
                <label className="field-label">
                  <span>Dialogue / Context Keyword</span>
                  <input
                    type="text"
                    className="text-input"
                    placeholder="e.g., Cazador, nights, afraid, darling..."
                    value={bg3Query}
                    onChange={(e) => setBg3Query(e.target.value)}
                    onKeyDown={(e) => {
                      if (e.key === 'Enter') void runBg3Search();
                    }}
                  />
                </label>
                <button type="button" className="btn btn-primary" disabled={bg3Busy} onClick={() => void runBg3Search()}>
                  {bg3Busy ? 'Searching…' : 'Search Vault'}
                </button>
              </div>
            )}
          </div>

          <div style={{ display: 'flex', flexDirection: 'column', gap: 8, maxHeight: 440, overflowY: 'auto' }}>
            {bg3Lines.map((ln) => (
              <div
                key={ln.wem_filename}
                style={{
                  display: 'flex',
                  alignItems: 'center',
                  justifyContent: 'space-between',
                  gap: 12,
                  padding: '10px 12px',
                  background: 'var(--bg-elevated)',
                  border: '1px solid var(--border-hairline)',
                  borderRadius: 'var(--radius-sm)',
                }}
              >
                <div style={{ flex: 1 }}>
                  <div style={{ fontFamily: 'var(--font-serif)', fontSize: '0.92rem' }}>&ldquo;{ln.transcript}&rdquo;</div>
                  <div style={{ fontSize: '0.72rem', color: 'var(--text-muted)', marginTop: 3 }}>
                    <code>{ln.wem_filename.slice(-20)}</code> · {ln.word_count} words
                    {ln.larian_context ? ` · Larian Note: ${ln.larian_context}` : ''}
                  </div>
                </div>
                <div className="control-row">
                  <button
                    type="button"
                    className="btn btn-sm"
                    onClick={() => playWavUrl(`/api/bg3/preview?wem_filename=${encodeURIComponent(ln.wem_filename)}`)}
                  >
                    <Play size={12} /> Audition
                  </button>
                  <button
                    type="button"
                    className="btn btn-sm btn-verdigris"
                    disabled={bg3ImportingWem === ln.wem_filename}
                    onClick={async () => {
                      setBg3ImportingWem(ln.wem_filename);
                      try {
                        const destId = activeProfile?.id || bg3CharId;
                        const res = await api.importBg3Clip({
                          character_id: bg3CharId,
                          target_profile_id: destId,
                          wem_filename: ln.wem_filename,
                          transcript: ln.transcript,
                          mood_tags: bg3Preset ? [bg3Preset] : ['conversational'],
                        });
                        await onProfilesChanged();
                        onNotify(`Imported "${res.clip.label}" into ${destId} ClipBank!`);
                      } catch (err) {
                        onNotify(`Import failed: ${(err as Error).message}`);
                      } finally {
                        setBg3ImportingWem(null);
                      }
                    }}
                  >
                    <Plus size={12} /> Import to {activeProfile?.display_name || bg3CharId}
                  </button>
                </div>
              </div>
            ))}
            {!bg3Busy && bg3Lines.length === 0 && bg3Status?.available && (
              <div style={{ padding: 18, textAlign: 'center', color: 'var(--text-muted)', fontSize: '0.82rem' }}>
                Click <strong>Search Vault</strong> above to browse voiced Larian studio lines.
              </div>
            )}
          </div>
        </div>
      )}
    </ModalDialog>
  );
}
