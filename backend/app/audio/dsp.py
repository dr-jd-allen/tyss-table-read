from __future__ import annotations

import io
import math
import subprocess
from pathlib import Path
from typing import Any

import numpy as np
import soundfile as sf


TARGET_SR = 24000
TARGET_LUFS = -18.0
TRUE_PEAK_DBTP = -1.5


def resample_audio(samples: np.ndarray, orig_sr: int, target_sr: int = TARGET_SR) -> np.ndarray:
    """Resample 1D mono or 2D (N, C) audio cleanly to target_sr."""
    if orig_sr == target_sr or len(samples) == 0:
        return samples.astype(np.float32)
    try:
        import librosa

        if samples.ndim == 1:
            return librosa.resample(samples.astype(np.float32), orig_sr=orig_sr, target_sr=target_sr).astype(np.float32)
        chans = [
            librosa.resample(samples[:, c].astype(np.float32), orig_sr=orig_sr, target_sr=target_sr)
            for c in range(samples.shape[1])
        ]
        min_len = min(len(ch) for ch in chans)
        return np.stack([ch[:min_len] for ch in chans], axis=1).astype(np.float32)
    except Exception:
        if samples.ndim == 1:
            duration = len(samples) / float(orig_sr)
            target_len = max(1, int(round(duration * target_sr)))
            x_old = np.linspace(0.0, 1.0, num=len(samples), endpoint=False)
            x_new = np.linspace(0.0, 1.0, num=target_len, endpoint=False)
            return np.interp(x_new, x_old, samples).astype(np.float32)
        chans = [resample_audio(samples[:, c], orig_sr, target_sr) for c in range(samples.shape[1])]
        return np.stack(chans, axis=1).astype(np.float32)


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
    from Local RTX 5080 Qwen3-TTS, Kokoro, Gemini, and OpenAI match seamlessly.
    """
    if len(samples) == 0:
        return samples, -70.0

    frame_len = max(1, int(0.050 * sr))
    n_frames = max(1, len(samples) // frame_len)
    trimmed_for_rms = samples[: n_frames * frame_len].reshape(n_frames, frame_len)
    frame_energies = np.mean(trimmed_for_rms ** 2, axis=1)
    gate_thresh = 10.0 ** (-45.0 / 10.0)
    gated = frame_energies[frame_energies > gate_thresh]

    mean_sq = float(np.mean(gated)) if len(gated) > 0 else float(np.mean(samples ** 2))
    if mean_sq <= 1e-10:
        return samples, -70.0

    measured_lufs = -0.691 + 10.0 * math.log10(mean_sq)
    gain_db = max(-18.0, min(20.0, target_lufs - measured_lufs))
    gain_lin = 10.0 ** (gain_db / 20.0)
    out = samples * gain_lin

    ceiling = 10.0 ** (peak_ceiling_db / 20.0)
    peak = float(np.max(np.abs(out)))
    if peak > ceiling:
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


def apply_pitch_shift_formant_preserved(
    samples: np.ndarray,
    sr: int = TARGET_SR,
    pitch_semitones: float = 0.0,
    tempo_multiplier: float = 1.0,
) -> np.ndarray:
    """Shift vocal pitch in semitones (-6..+6) and/or tempo (0.75..1.35x) while preserving human vowel formants."""
    st = max(-6.0, min(6.0, float(pitch_semitones or 0.0)))
    tempo = max(0.75, min(1.35, float(tempo_multiplier or 1.0)))
    if abs(st) < 0.05 and abs(tempo - 1.0) < 0.025 or len(samples) == 0:
        return samples.astype(np.float32)
    if abs(tempo - 1.0) < 0.025:
        tempo = 1.0

    ratio = 2.0 ** (st / 12.0)
    try:
        in_buf = io.BytesIO()
        sf.write(in_buf, samples.astype(np.float32), sr, format="WAV", subtype="PCM_16")
        proc = subprocess.run(
            [
                "ffmpeg",
                "-hide_banner",
                "-loglevel",
                "error",
                "-f",
                "wav",
                "-i",
                "pipe:0",
                "-af",
                f"rubberband=tempo={tempo:.4f}:pitch={ratio:.6f}:formant=preserved",
                "-ar",
                str(sr),
                "-ac",
                "1",
                "-f",
                "wav",
                "pipe:1",
            ],
            input=in_buf.getvalue(),
            capture_output=True,
            check=True,
        )
        shifted, _ = sf.read(io.BytesIO(proc.stdout), dtype="float32", always_2d=True)
        return np.mean(shifted, axis=1).astype(np.float32)
    except Exception:
        import librosa

        out = samples.astype(np.float32)
        if abs(tempo - 1.0) >= 0.015:
            out = librosa.effects.time_stretch(out, rate=tempo).astype(np.float32)
        if abs(st) >= 0.05:
            out = librosa.effects.pitch_shift(out, sr=sr, n_steps=st).astype(np.float32)
        return out


def apply_youth_anti_chipmunk_filter(
    samples: np.ndarray,
    sr: int = TARGET_SR,
    speaker: str = "",
) -> tuple[np.ndarray, dict[str, Any]]:
    """
    Anti-chipmunk vocal warmth & F0 ceiling filter for youthful character variants
    (e.g., JENEVELLE (YOUNG), WYLL (AGE 10), WYLL (AGE 17), SKYE (CHILD), SKYE (AGE 16), KAGHA (YOUNG)).
    Prevents inhumanly tiny 'Minnie Mouse' harmonics via:
      1) Natural human age/sex F0 ceiling enforcement (formant-preserved downward shift if exceeded)
      2) Warm 2nd-order zero-phase Butterworth low-pass filter (5.8-6.4 kHz)
      3) Gentle -3.0 dB high-mid presence taming above 3.4 kHz
    """
    spk = (speaker or "").upper().strip()
    is_youth = any(tok in spk for tok in ("(YOUNG)", "(CHILD)", "(AGE ", "YOUNG ", "CHILD "))
    if not is_youth or len(samples) < int(0.15 * sr):
        return samples.astype(np.float32), {"youth_filter_applied": False}

    # Determine realistic human fundamental frequency ceiling & warm low-pass cutoff
    if "AGE 17" in spk or ("WYLL" in spk and "10" not in spk and "CHILD" not in spk):
        f0_ceiling_hz = 154.0
        f0_target_hz = 138.0
        lp_cutoff_hz = 6200.0
    elif "WYLL" in spk or "AGE 10" in spk:
        f0_ceiling_hz = 226.0
        f0_target_hz = 214.0
        lp_cutoff_hz = 5800.0
    elif "AGE 16" in spk:
        f0_ceiling_hz = 228.0
        f0_target_hz = 216.0
        lp_cutoff_hz = 6400.0
    else:
        # Pre-teen / 12yo girls & children (e.g. JENEVELLE (YOUNG), SKYE (CHILD), KAGHA (YOUNG))
        f0_ceiling_hz = 246.0
        f0_target_hz = 232.0
        lp_cutoff_hz = 5900.0

    out = samples.astype(np.float32)
    measured_f0 = 0.0
    auto_shift_st = 0.0
    try:
        import librosa

        f0 = librosa.yin(out, fmin=75.0, fmax=520.0, sr=sr, frame_length=1024, hop_length=256)
        rms = librosa.feature.rms(y=out, frame_length=1024, hop_length=256)[0]
        n_f = min(len(f0), len(rms))
        if n_f > 6:
            thr = max(float(np.percentile(rms[:n_f], 35)), 0.008)
            voiced = f0[:n_f][(rms[:n_f] >= thr) & (f0[:n_f] > 80.0) & (f0[:n_f] < 500.0)]
            if len(voiced) >= 6:
                measured_f0 = float(np.median(voiced))
                if measured_f0 > f0_ceiling_hz:
                    # Shift down into natural human youth F0 range without collapsing vocal tract size
                    raw_st = 12.0 * math.log2(f0_target_hz / measured_f0)
                    auto_shift_st = max(-9.0, min(-0.4, raw_st))
                    out = apply_pitch_shift_formant_preserved(out, sr=sr, pitch_semitones=auto_shift_st)
    except Exception:
        pass

    # Apply warm zero-phase Butterworth low-pass + gentle high-mid presence softening (>3.4 kHz)
    try:
        from scipy.signal import butter, sosfiltfilt

        sos_lp = butter(2, lp_cutoff_hz, btype="low", fs=sr, output="sos")
        lp_sig = sosfiltfilt(sos_lp, out).astype(np.float32)
        # Tame brittle 3.4-6.0 kHz 'tiny voice' pinch by blending a 3.3 kHz warm body layer (28% wet)
        sos_warm = butter(2, 3300.0, btype="low", fs=sr, output="sos")
        warm_body = sosfiltfilt(sos_warm, lp_sig).astype(np.float32)
        out = (0.72 * lp_sig + 0.28 * warm_body).astype(np.float32)
    except Exception:
        pass

    return out, {
        "youth_filter_applied": True,
        "pre_filter_f0_hz": round(measured_f0, 1),
        "auto_pitch_clamp_semitones": round(auto_shift_st, 2),
        "lowpass_cutoff_hz": lp_cutoff_hz,
    }


def process_raw_tts_wav(
    raw_wav_bytes: bytes,
    output_wav_path: Path,
    pitch_semitones: float = 0.0,
    tempo_multiplier: float = 1.0,
    speaker: str = "",
) -> dict[str, Any]:
    """Decode raw provider WAV, trim dead air, resample to 24kHz mono, apply optional formant-preserved pitch/tempo, youth anti-chipmunk low-pass filter, normalize to -18 LUFS, and write PCM_16 WAV."""
    data, sr = sf.read(io.BytesIO(raw_wav_bytes), dtype="float32", always_2d=True)
    mono = np.mean(data, axis=1).astype(np.float32)
    resampled = resample_audio(mono, sr, TARGET_SR)
    trimmed = trim_silence_and_fade(resampled, TARGET_SR)
    pitched = apply_pitch_shift_formant_preserved(
        trimmed,
        TARGET_SR,
        pitch_semitones=pitch_semitones,
        tempo_multiplier=tempo_multiplier,
    )
    warmed, youth_meta = apply_youth_anti_chipmunk_filter(pitched, TARGET_SR, speaker=speaker)
    normalized, lufs = normalize_loudness_lufs(warmed, TARGET_SR)

    output_wav_path.parent.mkdir(parents=True, exist_ok=True)
    sf.write(str(output_wav_path), normalized, TARGET_SR, format="WAV", subtype="PCM_16")
    duration_sec = round(len(normalized) / float(TARGET_SR), 3)

    res: dict[str, Any] = {
        "duration_sec": duration_sec,
        "sample_rate": TARGET_SR,
        "samples_count": int(len(normalized)),
        "lufs": lufs,
        "peaks": compute_waveform_peaks(normalized),
    }
    if youth_meta.get("youth_filter_applied"):
        res["youth_filter"] = youth_meta
    return res


def apply_fx_internal_stereo(stereo: np.ndarray, sr: int = TARGET_SR) -> np.ndarray:
    """
    Warm, intimate 'unspoken thought' DSP for FX_INTERNAL bus:
    Adds a subtle close-chamber early-reflection halo (28ms L / 43ms R / 71ms C) at 20% wet
    so internal thoughts sit distinctly inside the POV's head without losing crispness.
    """
    if len(stereo) == 0:
        return stereo
    tail = int(0.18 * sr)
    padded = np.pad(stereo, ((0, tail), (0, 0)), mode="constant")
    out = padded.copy() * 0.88
    taps = [(int(0.028 * sr), 0.16, 0), (int(0.043 * sr), 0.16, 1), (int(0.071 * sr), 0.09, 0), (int(0.089 * sr), 0.09, 1)]
    for d_samp, gain, ch in taps:
        if d_samp < len(padded):
            out[d_samp:, ch] += padded[:-d_samp, 1 - ch] * gain
    return np.clip(out, -0.98, 0.98).astype(np.float32)


def apply_fx_telepathy_stereo(stereo: np.ndarray, sr: int = TARGET_SR) -> np.ndarray:
    """
    Otherworldly psionic resonance DSP for FX_TELEPATHY bus (Dream Guardian / Illithid / Tadpole):
    Applies a subtle pre-whisper + stereo ping-pong shimmer echo (95ms, 190ms, 310ms) + warm sub-presence.
    """
    if len(stereo) == 0:
        return stereo
    tail = int(0.45 * sr)
    padded = np.pad(stereo, ((0, tail), (0, 0)), mode="constant")
    out = padded.copy() * 0.84
    taps = [
        (int(0.014 * sr), 0.22, 0),
        (int(0.021 * sr), 0.22, 1),
        (int(0.095 * sr), 0.20, 0),
        (int(0.145 * sr), 0.18, 1),
        (int(0.235 * sr), 0.11, 0),
        (int(0.320 * sr), 0.08, 1),
    ]
    for d_samp, gain, ch in taps:
        if d_samp < len(padded):
            out[d_samp:, ch] += padded[:-d_samp, 1 - ch] * gain
    return np.clip(out, -0.98, 0.98).astype(np.float32)


def prepare_clip_stereo(
    raw_samples: np.ndarray,
    orig_sr: int,
    target_sr: int = TARGET_SR,
    trim_start_sec: float = 0.0,
    trim_end_sec: float = 0.0,
    gain_db: float = 0.0,
    fade_in_ms: float = 12.0,
    fade_out_ms: float = 18.0,
    pan: float = 0.0,
) -> np.ndarray:
    """Convert mono/stereo clip to target_sr stereo (N, 2) with sample-accurate trim, fades, clip gain, and equal-power pan."""
    if raw_samples.ndim == 1:
        stereo = np.stack([raw_samples, raw_samples], axis=1).astype(np.float32)
    elif raw_samples.shape[1] == 1:
        stereo = np.repeat(raw_samples, 2, axis=1).astype(np.float32)
    else:
        stereo = raw_samples[:, :2].astype(np.float32)

    stereo = resample_audio(stereo, orig_sr, target_sr)
    s0 = max(0, int(round(trim_start_sec * target_sr)))
    s1 = max(s0 + 1, len(stereo) - int(round(max(0.0, trim_end_sec) * target_sr)))
    stereo = stereo[s0 : min(len(stereo), s1)].copy()
    if len(stereo) == 0:
        return np.zeros((1, 2), dtype=np.float32)

    # Cosine fades
    fi = min(int((max(0.0, fade_in_ms) / 1000.0) * target_sr), len(stereo) // 2)
    if fi > 2:
        ramp_in = (0.5 * (1.0 - np.cos(np.linspace(0.0, math.pi, fi, dtype=np.float32))))[:, None]
        stereo[:fi] *= ramp_in
    fo = min(int((max(0.0, fade_out_ms) / 1000.0) * target_sr), len(stereo) // 2)
    if fo > 2:
        ramp_out = (0.5 * (1.0 + np.cos(np.linspace(0.0, math.pi, fo, dtype=np.float32))))[:, None]
        stereo[-fo:] *= ramp_out

    # Gain + equal-power stereo pan (-1.0 left .. 0.0 center .. +1.0 right)
    gain_lin = 10.0 ** (float(gain_db) / 20.0)
    p_clamped = max(-1.0, min(1.0, float(pan)))
    angle = (p_clamped + 1.0) * (math.pi / 4.0)
    # Normalize center pan (angle=pi/4 -> cos=sin=0.7071) so pan=0.0 is unity 1.0 gain!
    left_g = math.cos(angle) * math.sqrt(2.0) * gain_lin
    right_g = math.sin(angle) * math.sqrt(2.0) * gain_lin
    stereo[:, 0] *= left_g
    stereo[:, 1] *= right_g
    return stereo.astype(np.float32)


def apply_dialogue_ducking_to_score(
    score_stereo: np.ndarray,
    dialogue_stereo: np.ndarray,
    sr: int = TARGET_SR,
    duck_db: float = -7.5,
) -> np.ndarray:
    """Smoothly duck musical score by duck_db whenever active speech is present, swelling naturally in pauses."""
    n = min(len(score_stereo), len(dialogue_stereo))
    if n == 0:
        return score_stereo
    speech_mono = np.mean(np.abs(dialogue_stereo[:n]), axis=1)
    # 220ms smoothing window for gentle musical sidechain
    win = max(1, int(0.220 * sr))
    kernel = np.ones(win, dtype=np.float32) / float(win)
    env = np.convolve(speech_mono, kernel, mode="same")
    # Speech activity ratio 0..1 above -40 dB
    active_ratio = np.clip((env - 0.008) / 0.045, 0.0, 1.0)
    # Extra 350ms release smoothing
    rel_win = max(1, int(0.350 * sr))
    rel_kernel = np.ones(rel_win, dtype=np.float32) / float(rel_win)
    smooth_ratio = np.convolve(active_ratio, rel_kernel, mode="same")

    min_gain = 10.0 ** (duck_db / 20.0)
    gain_curve = (1.0 - smooth_ratio * (1.0 - min_gain)).astype(np.float32)
    out = score_stereo.copy()
    out[:n, 0] *= gain_curve
    out[:n, 1] *= gain_curve
    return out
