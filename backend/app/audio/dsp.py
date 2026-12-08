from __future__ import annotations

import io
import math
from pathlib import Path
from typing import Any

import numpy as np
import soundfile as sf


TARGET_SR = 24000
TARGET_LUFS = -18.0
TRUE_PEAK_DBTP = -1.5


def _resample_linear(samples: np.ndarray, orig_sr: int, target_sr: int) -> np.ndarray:
    if orig_sr == target_sr or len(samples) == 0:
        return samples
    duration = len(samples) / float(orig_sr)
    target_len = max(1, int(round(duration * target_sr)))
    x_old = np.linspace(0.0, 1.0, num=len(samples), endpoint=False)
    x_new = np.linspace(0.0, 1.0, num=target_len, endpoint=False)
    return np.interp(x_new, x_old, samples).astype(np.float32)


def trim_silence_and_fade(
    samples: np.ndarray,
    sr: int = TARGET_SR,
    threshold_db: float = -46.0,
    pad_ms: float = 24.0,
    fade_ms: float = 8.0,
) -> np.ndarray:
    """Trim leading/trailing TTS dead air while preserving natural breath attacks and applying 8ms cosine fades."""
    if len(samples) == 0:
        return np.zeros(int(0.1 * sr), dtype=np.float32)

    thresh_lin = 10.0 ** (threshold_db / 20.0)
    # Smooth envelope with 10ms window
    win = max(1, int(0.010 * sr))
    abs_sig = np.abs(samples)
    kernel = np.ones(win, dtype=np.float32) / float(win)
    env = np.convolve(abs_sig, kernel, mode="same")

    active = np.where(env > thresh_lin)[0]
    if len(active) == 0:
        return samples[: min(len(samples), int(0.18 * sr))].astype(np.float32)

    pad_samples = int((pad_ms / 1000.0) * sr)
    start = max(0, int(active[0]) - pad_samples)
    end = min(len(samples), int(active[-1]) + pad_samples)
    trimmed = samples[start:end].astype(np.float32).copy()

    # Apply raised-cosine micro-fade in/out to eliminate clicks at clip boundaries
    fade_len = min(int((fade_ms / 1000.0) * sr), len(trimmed) // 4)
    if fade_len > 2:
        t = np.linspace(0.0, math.pi, fade_len, dtype=np.float32)
        fade_in = 0.5 * (1.0 - np.cos(t))
        fade_out = fade_in[::-1]
        trimmed[:fade_len] *= fade_in
        trimmed[-fade_len:] *= fade_out

    return trimmed


def normalize_loudness_lufs(
    samples: np.ndarray,
    sr: int = TARGET_SR,
    target_lufs: float = TARGET_LUFS,
    peak_ceiling_db: float = TRUE_PEAK_DBTP,
) -> tuple[np.ndarray, float]:
    """
    Normalize active speech loudness to -18.0 LUFS with a soft -1.5 dBTP ceiling so voices
    from Gemini, OpenAI, and Local GPU models match seamlessly in BandLab and Audacity.
    """
    if len(samples) == 0:
        return samples, -70.0

    # Gate out pure pauses (> -45 dBFS active frames) for speech-gated loudness measurement
    frame_len = max(1, int(0.050 * sr))
    n_frames = max(1, len(samples) // frame_len)
    trimmed_for_rms = samples[: n_frames * frame_len].reshape(n_frames, frame_len)
    frame_energies = np.mean(trimmed_for_rms ** 2, axis=1)
    gate_thresh = 10.0 ** (-45.0 / 10.0)
    gated = frame_energies[frame_energies > gate_thresh]

    mean_sq = float(np.mean(gated)) if len(gated) > 0 else float(np.mean(samples ** 2))
    if mean_sq <= 1e-10:
        return samples, -70.0

    # K-weighting speech approximation offset (-0.691 dB ITU-R BS.1770)
    measured_lufs = -0.691 + 10.0 * math.log10(mean_sq)
    gain_db = max(-18.0, min(20.0, target_lufs - measured_lufs))
    gain_lin = 10.0 ** (gain_db / 20.0)
    out = samples * gain_lin

    # Soft true-peak ceiling limiter at -1.5 dBTP
    ceiling = 10.0 ** (peak_ceiling_db / 20.0)
    peak = float(np.max(np.abs(out)))
    if peak > ceiling:
        # Smooth hyperbolic soft-knee limiting above 85% of ceiling
        knee = 0.85 * ceiling
        above = np.abs(out) > knee
        if np.any(above):
            sign = np.sign(out[above])
            mag = np.abs(out[above])
            out[above] = sign * (knee + (ceiling - knee) * np.tanh((mag - knee) / (ceiling - knee)))

    final_mean_sq = float(np.mean(out ** 2))
    final_lufs = -0.691 + 10.0 * math.log10(max(final_mean_sq, 1e-10))
    return out.astype(np.float32), round(final_lufs, 2)


def compute_waveform_peaks(samples: np.ndarray, bars: int = 56) -> list[float]:
    if len(samples) == 0:
        return [0.05] * bars
    splits = np.array_split(np.abs(samples), bars)
    raw = [float(np.percentile(chunk, 92)) if len(chunk) > 0 else 0.0 for chunk in splits]
    mx = max(max(raw), 1e-4)
    return [round(max(0.06, min(1.0, v / mx)), 3) for v in raw]


def process_raw_tts_wav(raw_wav_bytes: bytes, output_wav_path: Path) -> dict[str, Any]:
    """Decode raw provider WAV, trim dead air, resample to 24kHz mono, normalize to -18 LUFS, and write PCM_16 WAV."""
    data, sr = sf.read(io.BytesIO(raw_wav_bytes), dtype="float32", always_2d=True)
    mono = np.mean(data, axis=1).astype(np.float32)
    resampled = _resample_linear(mono, sr, TARGET_SR)
    trimmed = trim_silence_and_fade(resampled, TARGET_SR)
    normalized, lufs = normalize_loudness_lufs(trimmed, TARGET_SR)

    output_wav_path.parent.mkdir(parents=True, exist_ok=True)
    sf.write(str(output_wav_path), normalized, TARGET_SR, format="WAV", subtype="PCM_16")
    duration_sec = round(len(normalized) / float(TARGET_SR), 3)

    return {
        "duration_sec": duration_sec,
        "sample_rate": TARGET_SR,
        "samples_count": int(len(normalized)),
        "lufs": lufs,
        "peaks": compute_waveform_peaks(normalized),
    }
