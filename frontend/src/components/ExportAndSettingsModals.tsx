import { useEffect, useState } from 'react';
import { CheckCircle2, Download, FolderArchive, Play, Save } from 'lucide-react';
import { api } from '../api';
import type { ExportManifest } from '../types';
import { ModalDialog } from './ModalDialog';

interface ExportModalProps {
  open: boolean;
  onClose: () => void;
  manifest: ExportManifest | null;
  isExporting: boolean;
  onRunExport: () => Promise<void>;
}

export function ExportModal({ open, onClose, manifest, isExporting, onRunExport }: ExportModalProps) {
  return (
    <ModalDialog open={open} title="BandLab Stems + Audacity Non-Destructive Timeline Export" onClose={onClose}>
      <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center', gap: 12, flexWrap: 'wrap' }}>
        <p style={{ margin: 0, fontSize: '0.84rem', color: 'var(--text-secondary)', maxWidth: 590 }}>
          Generates silence-trimmed, <code>-18.0 LUFS</code> loudness-matched <code>00:00.000</code> WAV stems capped
          under BandLab&apos;s 16-track limit (splitting <code>FX_INTERNAL</code> and <code>FX_TELEPATHY</code> onto
          dedicated reverb/echo tracks), plus Audacity <code>.lof</code> &amp; <code>.labels.txt</code> manifests.
        </p>

        <button type="button" className="btn btn-primary" disabled={isExporting} onClick={() => void onRunExport()}>
          <Download size={15} /> {isExporting ? 'Assembling Stems…' : 'Assemble & Write to Media Dir'}
        </button>
      </div>

      {manifest && (
        <div style={{ display: 'flex', flexDirection: 'column', gap: 14 }}>
          <div
            style={{
              background: 'var(--bg-elevated)',
              padding: '12px 16px',
              borderRadius: 'var(--radius-md)',
              border: '1px solid var(--border-hairline)',
              display: 'flex',
              justifyContent: 'space-between',
              alignItems: 'center',
              gap: 12,
              flexWrap: 'wrap',
            }}
          >
            <div>
              <div style={{ display: 'flex', alignItems: 'center', gap: 7, fontWeight: 600, fontSize: '0.88rem' }}>
                <CheckCircle2 size={16} style={{ color: 'var(--verdigris)' }} />
                <span>
                  Exported {manifest.bandlab_stem_count} BandLab tracks ({manifest.total_duration_sec}s) · Logged to
                  `07_References/Media Registry.md`
                </span>
              </div>
              <div style={{ fontFamily: 'var(--font-mono)', fontSize: '0.73rem', color: 'var(--text-muted)', marginTop: 3 }}>
                {manifest.export_dir}
              </div>
            </div>

            <a
              className="btn btn-verdigris"
              href={`/api/export/zip/${encodeURIComponent(manifest.export_folder_name)}`}
              download={`${manifest.export_folder_name}.zip`}
              style={{ textDecoration: 'none' }}
            >
              <FolderArchive size={15} /> Download Full Bundle (.zip)
            </a>
          </div>

          <div>
            <div style={{ fontSize: '0.78rem', fontWeight: 600, marginBottom: 6 }}>
              Dry Reference Composite ({manifest.composite_mp3})
            </div>
            <audio
              controls
              style={{ width: '100%', height: 36 }}
              src={`/api/media/exports/${encodeURIComponent(manifest.export_folder_name)}/${encodeURIComponent(manifest.composite_mp3)}`}
            />
          </div>

          <table className="data-table">
            <thead>
              <tr>
                <th>Track</th>
                <th>Role / Bus</th>
                <th>WAV Stem (`00:00.000` aligned)</th>
                <th>Size</th>
                <th>Audition</th>
              </tr>
            </thead>
            <tbody>
              {manifest.stems.map((st) => (
                <tr key={st.filename}>
                  <td style={{ fontFamily: 'var(--font-mono)' }}>#{st.track_number}</td>
                  <td>
                    <span
                      className={`bus-chip ${
                        st.track_name === 'FX_INTERNAL'
                          ? 'fx_internal'
                          : st.track_name === 'FX_TELEPATHY'
                            ? 'fx_telepathy'
                            : ''
                      }`}
                    >
                      {st.track_name}
                    </span>
                  </td>
                  <td style={{ fontFamily: 'var(--font-mono)', fontSize: '0.78rem' }}>{st.filename}</td>
                  <td style={{ fontFamily: 'var(--font-mono)', fontSize: '0.75rem', color: 'var(--text-muted)' }}>
                    {(st.bytes / 1024).toFixed(0)} KB
                  </td>
                  <td>
                    <button
                      type="button"
                      className="btn btn-sm"
                      onClick={() => {
                        const a = new Audio(
                          `/api/media/exports/${encodeURIComponent(manifest.export_folder_name)}/${st.filename}`
                        );
                        void a.play();
                      }}
                    >
                      <Play size={12} /> Play Stem
                    </button>
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      )}
    </ModalDialog>
  );
}

interface SettingsModalProps {
  open: boolean;
  onClose: () => void;
  onSaved: () => Promise<void>;
  onNotify: (msg: string) => void;
}

export function SettingsModal({ open, onClose, onSaved, onNotify }: SettingsModalProps) {
  const [vaultPath, setVaultPath] = useState('');
  const [mediaPath, setMediaPath] = useState('');
  const [geminiKey, setGeminiKey] = useState('');
  const [anthropicKey, setAnthropicKey] = useState('');
  const [openaiKey, setOpenaiKey] = useState('');
  const [elevenKey, setElevenKey] = useState('');
  const [localTtsUrl, setLocalTtsUrl] = useState('');
  const [localCloneUrl, setLocalCloneUrl] = useState('');
  const [localLlmUrl, setLocalLlmUrl] = useState('');
  const [statusFlags, setStatusFlags] = useState<Record<string, boolean>>({});

  useEffect(() => {
    if (!open) return;
    void api.getSettings().then((s) => {
      setVaultPath(String(s.vault_path || ''));
      setMediaPath(String(s.media_path || ''));
      setLocalTtsUrl(String(s.local_tts_http_url || ''));
      setLocalCloneUrl(String(s.local_clone_http_url || ''));
      setLocalLlmUrl(String(s.local_llm_base_url || ''));
      setStatusFlags({
        gemini: Boolean(s.has_gemini_api_key),
        anthropic: Boolean(s.has_anthropic_api_key),
        openai: Boolean(s.has_openai_api_key),
        eleven: Boolean(s.has_elevenlabs_api_key),
      });
    });
  }, [open]);

  const handleSave = async () => {
    try {
      const payload: Record<string, unknown> = {
        vault_path: vaultPath,
        media_path: mediaPath,
        local_tts_http_url: localTtsUrl,
        local_clone_http_url: localCloneUrl,
        local_llm_base_url: localLlmUrl,
      };
      if (geminiKey.trim()) payload.gemini_api_key = geminiKey.trim();
      if (anthropicKey.trim()) payload.anthropic_api_key = anthropicKey.trim();
      if (openaiKey.trim()) payload.openai_api_key = openaiKey.trim();
      if (elevenKey.trim()) payload.elevenlabs_api_key = elevenKey.trim();

      await api.saveSettings(payload);
      setGeminiKey('');
      setAnthropicKey('');
      setOpenaiKey('');
      setElevenKey('');
      await onSaved();
      onNotify('Saved studio settings (stored in MEDIA_PATH/project/, outside Obsidian Sync)');
      onClose();
    } catch (err) {
      onNotify(`Settings error: ${(err as Error).message}`);
    }
  };

  return (
    <ModalDialog open={open} title="Studio Paths, Local GPU Servers & API Credentials" onClose={onClose}>
      <p style={{ margin: 0, fontSize: '0.82rem', color: 'var(--text-secondary)' }}>
        On <code>spinwheel-pc</code>, point <code>VAULT_PATH</code> to <code>C:\neuroprint\obsidian-tyss</code> and{' '}
        <code>MEDIA_PATH</code> to <code>C:\neuroprint\tyss-media</code>. The backend blocks any path that places audio
        inside your synced Obsidian vault.
      </p>

      <div className="field-grid">
        <label className="field-label">
          <span>Obsidian Vault Path (`VAULT_PATH`)</span>
          <input
            type="text"
            className="text-input mono-input"
            value={vaultPath}
            onChange={(e) => setVaultPath(e.target.value)}
          />
        </label>
        <label className="field-label">
          <span>External Media Directory (`MEDIA_PATH`)</span>
          <input
            type="text"
            className="text-input mono-input"
            value={mediaPath}
            onChange={(e) => setMediaPath(e.target.value)}
          />
        </label>
      </div>

      <div className="field-grid">
        <label className="field-label">
          <span>Gemini API Key {statusFlags.gemini ? '(Configured)' : '(Not set)'}</span>
          <input
            type="password"
            className="text-input mono-input"
            placeholder="Paste AI Studio key to update…"
            value={geminiKey}
            onChange={(e) => setGeminiKey(e.target.value)}
          />
        </label>
        <label className="field-label">
          <span>Anthropic API Key {statusFlags.anthropic ? '(Configured)' : '(Not set)'}</span>
          <input
            type="password"
            className="text-input mono-input"
            placeholder="Paste Claude key to update…"
            value={anthropicKey}
            onChange={(e) => setAnthropicKey(e.target.value)}
          />
        </label>
        <label className="field-label">
          <span>OpenAI Project Key {statusFlags.openai ? '(Configured)' : '(Not set)'}</span>
          <input
            type="password"
            className="text-input mono-input"
            placeholder="sk-proj-… inference key"
            value={openaiKey}
            onChange={(e) => setOpenaiKey(e.target.value)}
          />
        </label>
        <label className="field-label">
          <span>ElevenLabs API Key {statusFlags.eleven ? '(Configured)' : '(Optional)'}</span>
          <input
            type="password"
            className="text-input mono-input"
            placeholder="Optional legacy voice key…"
            value={elevenKey}
            onChange={(e) => setElevenKey(e.target.value)}
          />
        </label>
      </div>

      <div className="field-grid">
        <label className="field-label">
          <span>Local GPU TTS URL (`/v1/audio/speech`)</span>
          <input
            type="text"
            className="text-input mono-input"
            placeholder="http://127.0.0.1:8880/v1/audio/speech"
            value={localTtsUrl}
            onChange={(e) => setLocalTtsUrl(e.target.value)}
          />
        </label>
        <label className="field-label">
          <span>Local Reference-WAV Clone URL (Chatterbox / F5)</span>
          <input
            type="text"
            className="text-input mono-input"
            placeholder="http://127.0.0.1:8000/tts"
            value={localCloneUrl}
            onChange={(e) => setLocalCloneUrl(e.target.value)}
          />
        </label>
        <label className="field-label">
          <span>Local LLM URL (Ollama / LM Studio)</span>
          <input
            type="text"
            className="text-input mono-input"
            placeholder="http://127.0.0.1:11434/v1"
            value={localLlmUrl}
            onChange={(e) => setLocalLlmUrl(e.target.value)}
          />
        </label>
      </div>

      <div style={{ display: 'flex', justifyContent: 'flex-end' }}>
        <button type="button" className="btn btn-primary" onClick={() => void handleSave()}>
          <Save size={15} /> Save Studio Configuration
        </button>
      </div>
    </ModalDialog>
  );
}
