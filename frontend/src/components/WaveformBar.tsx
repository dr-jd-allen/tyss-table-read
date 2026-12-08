import { Play, Square } from 'lucide-react';
import type { TakeRecord } from '../types';

interface WaveformBarProps {
  take: TakeRecord;
  isPlaying: boolean;
  onTogglePlay: () => void;
}

export function WaveformBar({ take, isPlaying, onTogglePlay }: WaveformBarProps) {
  const peaks = take.peaks?.length ? take.peaks : Array(40).fill(0.25);

  return (
    <div
      className={`waveform-box ${isPlaying ? 'is-active' : ''}`}
      onClick={onTogglePlay}
      role="button"
      tabIndex={0}
      aria-label={`Play take (${take.duration_sec}s, ${take.lufs} LUFS)`}
      onKeyDown={(e) => {
        if (e.key === 'Enter' || e.key === ' ') {
          e.preventDefault();
          onTogglePlay();
        }
      }}
    >
      {isPlaying ? <Square size={13} /> : <Play size={13} />}
      <div className="waveform-bars" aria-hidden="true">
        {peaks.slice(0, 44).map((p, idx) => (
          <span
            key={idx}
            className="waveform-bar"
            style={{ height: `${Math.max(12, Math.round(p * 100))}%` }}
          />
        ))}
      </div>
      <span style={{ fontFamily: 'var(--font-mono)', fontSize: '0.69rem', color: 'var(--text-muted)' }}>
        {take.duration_sec.toFixed(1)}s · {take.lufs.toFixed(1)}dB
      </span>
    </div>
  );
}
