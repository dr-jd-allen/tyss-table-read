import { Play, Square } from 'lucide-react';
import type { TakeRecord } from '../types';

interface WaveformBarProps {
  take: TakeRecord;
  isPlaying: boolean;
  onTogglePlay: () => void;
}

function shortEngineLabel(provider: string): string {
  switch (provider) {
    case 'qwen_clone':
      return 'Qwen Clone';
    case 'qwen_voicedesign':
      return 'Qwen Design';
    case 'local_kokoro':
      return 'Kokoro CPU';
    case 'elevenlabs_tts':
      return 'ElevenLabs';
    case 'openai_tts':
      return 'OpenAI';
    case 'gemini_tts':
      return 'Gemini';
    default:
      return provider;
  }
}

export function WaveformBar({ take, isPlaying, onTogglePlay }: WaveformBarProps) {
  const peaks = take.peaks?.length ? take.peaks : Array(40).fill(0.25);
  const voiceShort = (take.voice_id || '')
    .replace(/^(clip:|wav:|vd:)/, '')
    .replace(/\.(wav|mp3)$/i, '')
    .slice(0, 14);

  return (
    <div
      className={`waveform-box ${isPlaying ? 'is-active' : ''}`}
      onClick={onTogglePlay}
      role="button"
      tabIndex={0}
      title={`${shortEngineLabel(take.provider)} · Voice: ${take.voice_id} · ${take.duration_sec}s (${take.lufs} LUFS)`}
      aria-label={`Play ${shortEngineLabel(take.provider)} take (${take.duration_sec}s)`}
      onKeyDown={(e) => {
        if (e.key === 'Enter' || e.key === ' ') {
          e.preventDefault();
          onTogglePlay();
        }
      }}
    >
      {isPlaying ? <Square size={13} /> : <Play size={13} />}
      <div className="waveform-bars" aria-hidden="true">
        {peaks.slice(0, 36).map((p, idx) => (
          <span
            key={idx}
            className="waveform-bar"
            style={{ height: `${Math.max(12, Math.round(p * 100))}%` }}
          />
        ))}
      </div>
      <span
        style={{
          fontFamily: 'var(--font-mono)',
          fontSize: '0.67rem',
          color: 'var(--accent)',
          whiteSpace: 'nowrap',
          fontWeight: 600,
        }}
      >
        {shortEngineLabel(take.provider)}
        {voiceShort ? `·${voiceShort}` : ''} · {take.duration_sec.toFixed(1)}s
      </span>
    </div>
  );
}
