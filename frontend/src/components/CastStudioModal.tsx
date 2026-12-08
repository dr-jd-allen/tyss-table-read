import { useState } from 'react';
import { Check, Mic, Play, Sparkles, Upload } from 'lucide-react';
import { api } from '../api';
import type { CastProfile, TakeRecord } from '../types';
import { ModalDialog } from './ModalDialog';

interface CastStudioModalProps {
  open: boolean;
  onClose: () => void;
  profiles: CastProfile[];
  kokoroVoices: string[];
  geminiVoices: string[];
  openaiVoices: string[];
  sampleLine?: string;
  onProfilesChanged: () => Promise<void>;
  onNotify: (msg: string) => void;
}

export function CastStudioModal({
  open,
  onClose,
  profiles,
  kokoroVoices,
  geminiVoices,
  openaiVoices,
  sampleLine,
  onProfilesChanged,
  onNotify,
}: CastStudioModalProps) {
  const [tab, setTab] = useState<'cast' | 'shootout'>('cast');
  const [selectedId, setSelectedId] = useState<string>(profiles[0]?.id || 'skye');
  const [shootoutLine, setShootoutLine] = useState<string>(
    sampleLine ||
      'We’ll show all those pompous-assed pricks at the Academy that a half-breed and a lowborn can master the Art.'
  );
  const [shootoutStyle, setShootoutStyle] = useState<string>('convicted, defiant, dark-fantasy drama');
  const [shootoutRunning, setShootoutRunning] = useState<boolean>(false);
  const [shootoutResults, setShootoutResults] = useState<
    Array<{ status: 'ok' | 'error'; label: string; take?: TakeRecord; error?: string }>
  >([]);
  const [busyDesign, setBusyDesign] = useState<boolean>(false);

  const activeProfile = profiles.find((p) => p.id === selectedId) || profiles[0];

  const playWavUrl = (url: string) => {
    const a = new Audio(url);
    void a.play();
  };

  const handleUpdateMaster = async (patch: Partial<CastProfile['master_voice']>) => {
    if (!activeProfile) return;
    await api.updateCast(activeProfile.id, {
      master_voice: { ...activeProfile.master_voice, ...patch },
    });
    await onProfilesChanged();
    onNotify(`Updated voice binding for ${activeProfile.display_name}`);
  };

  const handleRunShootout = async () => {
    if (!activeProfile) return;
    setShootoutRunning(true);
    try {
      const candidates = [
        {
          provider: 'local_kokoro',
          voice_id: activeProfile.master_voice.voice_id || 'bf_emma',
          label: `Local Kokoro Blend (${activeProfile.master_voice.voice_id})`,
        },
        {
          provider: 'local_kokoro',
          voice_id: activeProfile.gender === 'male' ? 'bm_fable' : 'bf_isabella',
          label: `Local Kokoro Alt (${activeProfile.gender === 'male' ? 'bm_fable' : 'bf_isabella'})`,
        },
        {
          provider: 'gemini_tts',
          voice_id: activeProfile.master_voice.gemini_voice || 'Kore',
          label: `Gemini 3.8 Flash TTS (${activeProfile.master_voice.gemini_voice || 'Kore'})`,
        },
        {
          provider: 'openai_tts',
          voice_id: activeProfile.master_voice.openai_voice || 'fable',
          label: `OpenAI Steerable (${activeProfile.master_voice.openai_voice || 'fable'})`,
        },
      ];
      const res = await api.runShootout({
        speaker: activeProfile.speaker,
        text: shootoutLine,
        style: shootoutStyle,
        candidates,
      });
      setShootoutResults(res.results);
    } catch (err) {
      onNotify(`Shootout error: ${(err as Error).message}`);
    } finally {
      setShootoutRunning(false);
    }
  };

  return (
    <ModalDialog open={open} title="Hybrid Cast Registry & Side-by-Side Voice Shootout" onClose={onClose} maxWidth="980px">
      <div className="control-row" style={{ justifyContent: 'space-between', borderBottom: '1px solid var(--border-hairline)', paddingBottom: 10 }}>
        <div className="mode-switch">
          <button type="button" className={tab === 'cast' ? 'is-selected' : ''} onClick={() => setTab('cast')}>
            Cast & Variants ({profiles.length})
          </button>
          <button type="button" className={tab === 'shootout' ? 'is-selected' : ''} onClick={() => setTab('shootout')}>
            Side-by-Side Voice Shootout
          </button>
        </div>

        <select
          className="select-input"
          aria-label="Select character profile"
          value={activeProfile?.id || ''}
          onChange={(e) => setSelectedId(e.target.value)}
        >
          {profiles.map((p) => (
            <option key={p.id} value={p.id}>
              {p.display_name} [{p.tier.toUpperCase()}]
            </option>
          ))}
        </select>
      </div>

      {activeProfile && tab === 'cast' && (
        <div style={{ display: 'flex', flexDirection: 'column', gap: 16 }}>
          <div className="field-grid">
            <label className="field-label">
              <span>Primary TTS Engine</span>
              <select
                className="select-input"
                value={activeProfile.master_voice.provider}
                onChange={(e) => void handleUpdateMaster({ provider: e.target.value })}
              >
                <option value="local_kokoro">Local Kokoro-ONNX 24kHz Neural (Built-in / Free)</option>
                <option value="gemini_tts">Gemini 3.8 Flash TTS (Voice Design & speech_metadata)</option>
                <option value="openai_tts">OpenAI gpt-4o-mini-tts (Steerable Instructions)</option>
                <option value="local_gpu_http">Local GPU Server / Reference-WAV Clone (Chatterbox / F5)</option>
                <option value="elevenlabs_tts">ElevenLabs API (Legacy Voice ID)</option>
              </select>
            </label>

            <label className="field-label">
              <span>Local Kokoro Voice or 2-Voice Blend (e.g. `bf_lily+af_river`)</span>
              <input
                type="text"
                list="kokoro-voices-datalist"
                className="text-input mono-input"
                value={activeProfile.master_voice.voice_id}
                onChange={(e) => void handleUpdateMaster({ voice_id: e.target.value })}
              />
              <datalist id="kokoro-voices-datalist">
                {kokoroVoices.map((v) => (
                  <option key={v} value={v} />
                ))}
              </datalist>
            </label>

            <label className="field-label">
              <span>Gemini 3.8 Voice / Designed `voice_...` ID</span>
              <input
                type="text"
                list="gemini-voices-datalist"
                className="text-input mono-input"
                value={activeProfile.master_voice.gemini_voice || ''}
                onChange={(e) => void handleUpdateMaster({ gemini_voice: e.target.value })}
              />
              <datalist id="gemini-voices-datalist">
                {geminiVoices.map((v) => (
                  <option key={v} value={v} />
                ))}
              </datalist>
            </label>

            <div className="field-label">
              <span>OpenAI Voice &amp; BandLab Stem Tier</span>
              <div style={{ display: 'grid', gridTemplateColumns: '1fr 1fr', gap: 8 }}>
                <select
                  className="select-input"
                  aria-label="OpenAI Voice"
                  value={activeProfile.master_voice.openai_voice || 'fable'}
                  onChange={(e) => void handleUpdateMaster({ openai_voice: e.target.value })}
                >
                  {openaiVoices.map((v) => (
                    <option key={v} value={v}>
                      {v}
                    </option>
                  ))}
                </select>
                <select
                  className="select-input"
                  aria-label="BandLab Stem Tier"
                  value={activeProfile.tier}
                  onChange={async (e) => {
                    await api.updateCast(activeProfile.id, {
                      tier: e.target.value as CastProfile['tier'],
                    });
                    await onProfilesChanged();
                  }}
                >
                  <option value="narrator">Narrator Stem</option>
                  <option value="principal">Principal Stem</option>
                  <option value="minor_npc">Grouped Minor NPC</option>
                </select>
              </div>
            </div>
          </div>

          <label className="field-label">
            <span>Character Voice Design Persona Prompt (auto-seeded from `02_Characters/`)</span>
            <textarea
              className="text-input"
              rows={3}
              value={activeProfile.persona_prompt}
              onChange={async (e) => {
                await api.updateCast(activeProfile.id, { persona_prompt: e.target.value });
                await onProfilesChanged();
              }}
            />
          </label>

          <div className="control-row" style={{ justifyContent: 'space-between', background: 'var(--bg-elevated)', padding: 12, borderRadius: 'var(--radius-md)' }}>
            <div>
              <div style={{ fontSize: '0.82rem', fontWeight: 600 }}>
                Reference WAV Clip (`spinwheel-pc` Local GPU Cloning) & Cloud Voice Design
              </div>
              <div style={{ fontSize: '0.75rem', color: 'var(--text-muted)' }}>
                {activeProfile.reference_wav
                  ? `Attached 24kHz mono clip: ${activeProfile.reference_wav} (stored safely in MEDIA_PATH/voices/)`
                  : 'Drop a 10–25s dry vocal snippet to format as 24kHz mono WAV in MEDIA_PATH/voices/ for Chatterbox/F5-TTS.'}
              </div>
            </div>

            <div className="control-row">
              {activeProfile.reference_wav && (
                <button
                  type="button"
                  className="btn btn-sm"
                  onClick={() => playWavUrl(`/api/media/voices/${activeProfile.reference_wav}`)}
                >
                  <Play size={13} /> Play Ref WAV
                </button>
              )}

              <label className="btn btn-sm" style={{ cursor: 'pointer' }}>
                <Upload size={13} /> Upload Ref Clip(s)
                <input
                  type="file"
                  accept="audio/*"
                  multiple
                  style={{ display: 'none' }}
                  onChange={async (e) => {
                    const fl = e.target.files;
                    if (!fl || fl.length === 0) return;
                    try {
                      await api.uploadReferenceClip(activeProfile.id, fl);
                      await onProfilesChanged();
                      onNotify(
                        `Stitched & formatted ${fl.length} clip(s) into 24kHz mono WAV for ${activeProfile.display_name}`
                      );
                    } catch (err) {
                      onNotify(`Upload error: ${(err as Error).message}`);
                    }
                  }}
                />
              </label>

              <button
                type="button"
                className="btn btn-sm btn-primary"
                disabled={busyDesign}
                onClick={async () => {
                  setBusyDesign(true);
                  try {
                    const res = await api.designGeminiVoice(activeProfile.id, {
                      display_name: activeProfile.display_name,
                      persona_prompt: activeProfile.persona_prompt,
                      gender: activeProfile.gender,
                      language_code: activeProfile.language_code,
                    });
                    await onProfilesChanged();
                    onNotify(`Created Gemini 3.8 Designed Voice: ${res.voice_id}`);
                  } catch (err) {
                    onNotify(`Gemini Voice Design: ${(err as Error).message}`);
                  } finally {
                    setBusyDesign(false);
                  }
                }}
              >
                <Sparkles size={13} /> {busyDesign ? 'Designing…' : 'Generate Gemini Designed Voice'}
              </button>
            </div>
          </div>

          {activeProfile.variants?.length > 0 && (
            <div>
              <div style={{ fontSize: '0.78rem', fontWeight: 600, color: 'var(--text-secondary)', marginBottom: 6 }}>
                Flashback & Sub-Persona Variants (Aliases: {activeProfile.aliases.join(', ') || 'None'})
              </div>
              <table className="data-table">
                <thead>
                  <tr>
                    <th>Script Speaker Tag</th>
                    <th>Variant Role</th>
                    <th>Kokoro Voice</th>
                    <th>Gemini Voice</th>
                  </tr>
                </thead>
                <tbody>
                  {activeProfile.variants.map((v) => (
                    <tr key={v.id}>
                      <td style={{ fontFamily: 'var(--font-mono)' }}>{v.speaker_tag}</td>
                      <td>{v.label}</td>
                      <td style={{ fontFamily: 'var(--font-mono)' }}>{v.voice_id}</td>
                      <td style={{ fontFamily: 'var(--font-mono)' }}>{v.gemini_voice || '—'}</td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          )}
        </div>
      )}

      {activeProfile && tab === 'shootout' && (
        <div style={{ display: 'flex', flexDirection: 'column', gap: 14 }}>
          <p style={{ margin: 0, fontSize: '0.83rem', color: 'var(--text-secondary)' }}>
            Audition <strong>{activeProfile.display_name}</strong> side-by-side across Local Neural Kokoro-ONNX, Gemini
            3.8 Flash TTS, and OpenAI Steerable TTS on any line from the novel, normalized to <code>-18.0 LUFS</code>.
          </p>

          <label className="field-label">
            <span>Audition Line (Pronunciation Lexicon automatically applied)</span>
            <textarea
              className="text-input"
              rows={2}
              value={shootoutLine}
              onChange={(e) => setShootoutLine(e.target.value)}
            />
          </label>

          <div style={{ display: 'flex', gap: 10, alignItems: 'flex-end' }}>
            <label className="field-label" style={{ flex: 1 }}>
              <span>Acting Direction (`speech_metadata.style`)</span>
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
              disabled={shootoutRunning}
              onClick={() => void handleRunShootout()}
            >
              <Mic size={14} /> {shootoutRunning ? 'Rendering Candidates…' : 'Run 4-Way Shootout'}
            </button>
          </div>

          {shootoutResults.length > 0 && (
            <div style={{ display: 'flex', flexDirection: 'column', gap: 8 }}>
              {shootoutResults.map((r, i) => (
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
                    border: '1px solid var(--border-hairline)',
                  }}
                >
                  <div>
                    <div style={{ fontWeight: 600, fontSize: '0.84rem' }}>{r.label}</div>
                    {r.status === 'ok' && r.take ? (
                      <div style={{ fontSize: '0.73rem', color: 'var(--text-muted)', fontFamily: 'var(--font-mono)' }}>
                        {r.take.duration_sec}s · {r.take.lufs} LUFS · {r.take.latency_ms}ms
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
                        <Play size={13} /> Audition
                      </button>
                      <button
                        type="button"
                        className="btn btn-sm btn-verdigris"
                        onClick={() => {
                          const tk = r.take!;
                          const patch: Partial<CastProfile['master_voice']> = { provider: tk.provider };
                          if (tk.provider === 'gemini_tts') patch.gemini_voice = tk.voice_id;
                          else if (tk.provider === 'openai_tts') patch.openai_voice = tk.voice_id;
                          else patch.voice_id = tk.voice_id;
                          void handleUpdateMaster(patch);
                        }}
                      >
                        <Check size={13} /> Lock Voice
                      </button>
                    </div>
                  )}
                </div>
              ))}
            </div>
          )}
        </div>
      )}
    </ModalDialog>
  );
}
