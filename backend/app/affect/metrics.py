from __future__ import annotations

import re
from pathlib import Path
from typing import Any

import librosa
import numpy as np
import soundfile as sf
import torch

from app.affect.prototypes import PILOT_PROTOTYPES, get_held_out_calibration_clips
from app.affect.schema import AcousticObservation, CharacterSpeakerCalibration

_WAVLM_FE: Any = None
_WAVLM_MODEL: Any = None
_WHISPER_PIPE: Any = None

# Phonetic spelling equivalences so Whisper's English vocabulary doesn't penalize valid Forgotten Realms proper nouns
FANTASY_ASR_CANONICAL_MAP: list[tuple[str, str]] = [
    (r"\blae['’]?zel\b|\blayzel\b|\blazelle?\b|\blay\s+zel\b", "laezel"),
    (r"\bcazador\b|\bkazador\b|\bcassador\b", "cazador"),
    (r"\bastarion\b|\bastarian\b|\ba\s+starion\b", "astarion"),
    (r"\bshadow\s*heart\b", "shadowheart"),
    (r"\baccretus\b|\ba\s+cretus\b|\bacretus\b", "accretus"),
    (r"\bscornubel\b|\bscornable\b|\bskornubel\b", "scornubel"),
    (r"\bghaik\b|\bgayk\b|\bgike\b|\bgaked?\b", "ghaik"),
    (r"\bghustil\b|\bgustil\b|\bgusto\b", "ghustil"),
    (r"\bfa[eê]r[uû]n\b|\bfayroon\b|\bfaewoon\b", "faerun"),
    (r"\bnautiloid\b|\bnaughtyloid\b|\bnordiloid\b", "nautiloid"),
    (r"\bceremorphosis\b|\bseromorphosis\b", "ceremorphosis"),
    (r"\billithid\b|\bilithid\b|\belicit\b", "illithid"),
    (r"\beleah\b|\belia\b|\baliah\b|\belya\b|\bleah\b", "eleah"),
    (r"\blovari\b|\blovare\b|\blohvahree\b", "lovari"),
    (r"\bamakiir\b|\bamahkeer\b|\barmou?r[, ]+gear\b|\bama\s*keer\b", "amakiir"),
    (r"\bskye\b|\bsky\b", "skye"),
    (r"\bvijka\b|\bvichkar?\b|\bveejkah\b", "vijka"),
    (r"\bcr[eè]che\b|\bkresh\b|\bcrash\b", "creche"),
    (r"\bistik\b|\bistick\b", "istik"),
    (r"\bviconia\b|\bvihkoneeah\b|\bviconea\b", "viconia"),
    (r"\bjenevelle\b|\bjennavel\b|\bgenevelle\b", "jenevelle"),
    (r"\bhallowleaf\b|\bhallow\s+leaf\b", "hallowleaf"),
    (r"\bzevlor\b|\bzevlar\b", "zevlor"),
    (r"\bravengard\b|\braven\s+guard\b", "ravengard"),
    (r"\bkagha\b|\bkaga\b", "kagha"),
]


def _normalize_for_wer(text: str) -> list[str]:
    s = text.lower()
    for pat, repl in FANTASY_ASR_CANONICAL_MAP:
        s = re.sub(pat, repl, s)
    s = re.sub(r"[^a-z0-9'\s]+", " ", s)
    return [w.strip("'") for w in s.split() if w.strip("'")]


def _levenshtein_ratio(ref_seq: list[Any], hyp_seq: list[Any]) -> float:
    if not ref_seq:
        return 0.0 if not hyp_seq else 1.0
    n, m = len(ref_seq), len(hyp_seq)
    dp = list(range(m + 1))
    for i in range(1, n + 1):
        prev = dp[0]
        dp[0] = i
        for j in range(1, m + 1):
            temp = dp[j]
            cost = 0 if ref_seq[i - 1] == hyp_seq[j - 1] else 1
            dp[j] = min(dp[j] + 1, dp[j - 1] + 1, prev + cost)
            prev = temp
    return round(dp[m] / float(n), 4)


def get_wavlm_verifier() -> tuple[Any, Any]:
    global _WAVLM_FE, _WAVLM_MODEL
    if _WAVLM_MODEL is None:
        from transformers import AutoFeatureExtractor, WavLMForXVector

        device = "cuda:0" if torch.cuda.is_available() else "cpu"
        _WAVLM_FE = AutoFeatureExtractor.from_pretrained("microsoft/wavlm-base-plus-sv")
        _WAVLM_MODEL = WavLMForXVector.from_pretrained("microsoft/wavlm-base-plus-sv").to(device).eval()
    return _WAVLM_FE, _WAVLM_MODEL


def get_whisper_asr() -> Any:
    global _WHISPER_PIPE
    if _WHISPER_PIPE is None:
        from transformers import pipeline

        device = "cuda:0" if torch.cuda.is_available() else "cpu"
        _WHISPER_PIPE = pipeline("automatic-speech-recognition", model="openai/whisper-base.en", device=device)
    return _WHISPER_PIPE


@torch.inference_mode()
def extract_wavlm_unit_embedding(mono_16k: np.ndarray) -> np.ndarray:
    fe, model = get_wavlm_verifier()
    if len(mono_16k) < 1600:
        mono_16k = np.pad(mono_16k, (0, 1600 - len(mono_16k)))
    inputs = fe(mono_16k, sampling_rate=16000, return_tensors="pt", padding=True)
    inputs = {k: v.to(model.device) for k, v in inputs.items()}
    emb = model(**inputs).embeddings[0].detach().float().cpu().numpy()
    norm = float(np.linalg.norm(emb))
    return emb / max(norm, 1e-8)


def extract_wavlm_from_file(wav_path: Path) -> np.ndarray:
    mono_16k, _ = librosa.load(str(wav_path), sr=16000, mono=True, duration=14.0)
    # Trim leading/trailing silence
    active = np.where(np.abs(mono_16k) > 0.008)[0]
    if len(active) > 800:
        mono_16k = mono_16k[active[0] : active[-1]]
    return extract_wavlm_unit_embedding(mono_16k.astype(np.float32))


def calibrate_held_out_speaker_spaces(
    media_path: Path,
    character_ids: list[str],
) -> tuple[dict[str, CharacterSpeakerCalibration], dict[str, np.ndarray]]:
    """
    Build strictly out-of-sample human vocal variability baselines using held-out BG3 clips
    (excluding all Phase 1 prototype clips) across diverse emotional states.
    Returns (calibration_stats_by_char, held_out_unit_centroid_by_char).
    """
    held_embs_by_char: dict[str, list[np.ndarray]] = {}
    for cid in character_ids:
        clips = get_held_out_calibration_clips(media_path, cid)
        vecs: list[np.ndarray] = []
        for c in clips:
            p = media_path / c["rel_media_path"]
            if p.exists():
                vecs.append(extract_wavlm_from_file(p))
        held_embs_by_char[cid] = vecs

    centroids: dict[str, np.ndarray] = {}
    for cid, vecs in held_embs_by_char.items():
        mat = np.stack(vecs, axis=0)
        mean_v = mat.mean(axis=0)
        centroids[cid] = mean_v / max(float(np.linalg.norm(mean_v)), 1e-8)

    calibrations: dict[str, CharacterSpeakerCalibration] = {}
    for cid in character_ids:
        vecs = held_embs_by_char[cid]
        n = len(vecs)
        # Leave-one-out cosine similarity against held-out centroid
        mat = np.stack(vecs, axis=0)
        sum_all = mat.sum(axis=0)
        within_sims: list[float] = []
        for i in range(n):
            loo = sum_all - mat[i]
            loo_unit = loo / max(float(np.linalg.norm(loo)), 1e-8)
            within_sims.append(float(np.dot(mat[i], loo_unit)))

        other_sims: list[float] = []
        c_unit = centroids[cid]
        for other_cid, other_vecs in held_embs_by_char.items():
            if other_cid == cid:
                continue
            for ov in other_vecs:
                other_sims.append(float(np.dot(ov, c_unit)))

        w_arr = np.array(within_sims, dtype=np.float64)
        b_arr = np.array(other_sims, dtype=np.float64) if other_sims else np.array([0.5], dtype=np.float64)
        w_mean, w_std = float(np.mean(w_arr)), float(np.std(w_arr, ddof=1)) if len(w_arr) > 1 else 0.03
        b_mean, b_std = float(np.mean(b_arr)), float(np.std(b_arr, ddof=1)) if len(b_arr) > 1 else 0.05
        pooled_sd = float(np.sqrt(0.5 * (w_std**2 + b_std**2)))
        dprime = round((w_mean - b_mean) / max(pooled_sd, 1e-4), 2)

        calibrations[cid] = CharacterSpeakerCalibration(
            character_id=cid,
            prototype_clip_count=len(PILOT_PROTOTYPES.get(cid, [])),
            held_out_clip_count=n,
            within_char_mean=round(w_mean, 4),
            within_char_std=round(w_std, 4),
            within_char_p10=round(float(np.percentile(w_arr, 10)), 4),
            within_char_p50=round(float(np.percentile(w_arr, 50)), 4),
            within_char_p90=round(float(np.percentile(w_arr, 90)), 4),
            between_char_mean=round(b_mean, 4),
            between_char_p95=round(float(np.percentile(b_arr, 95)), 4),
            separability_dprime=dprime,
        )

    return calibrations, centroids


def measure_acoustic_observation(
    wav_path: Path,
    target_text: str,
    held_out_centroid: np.ndarray | None = None,
    calibration: CharacterSpeakerCalibration | None = None,
) -> AcousticObservation:
    """Compute strictly objective Layer 5 acoustic, prosodic, ASR, and calibrated speaker-identity metrics."""
    samples, sr = sf.read(str(wav_path), dtype="float32", always_2d=True)
    mono = np.mean(samples, axis=1).astype(np.float32)
    dur_sec = round(len(mono) / float(max(sr, 1)), 3)

    peak_lin = float(np.max(np.abs(mono))) if len(mono) else 0.0
    peak_db = round(float(20.0 * np.log10(peak_lin + 1e-9)), 2)

    # Active speech intervals (top_db=34 relative to peak)
    intervals = librosa.effects.split(mono, top_db=34, frame_length=1024, hop_length=256)
    if len(intervals) > 0:
        active_audio = np.concatenate([mono[s:e] for s, e in intervals])
    else:
        active_audio = mono
    active_sec = round(len(active_audio) / float(max(sr, 1)), 3)
    rms_lin = float(np.sqrt(np.mean(active_audio**2) + 1e-12)) if len(active_audio) else 1e-6
    rms_db = round(float(20.0 * np.log10(rms_lin + 1e-9)), 2)
    crest_db = round(peak_db - rms_db, 2)

    # Internal pause analysis between speech intervals
    internal_pauses_ms: list[float] = []
    for i in range(1, len(intervals)):
        gap_ms = ((intervals[i][0] - intervals[i - 1][1]) / float(sr)) * 1000.0
        if gap_ms >= 150.0:
            internal_pauses_ms.append(gap_ms)
    max_pause_ms = round(max(internal_pauses_ms), 1) if internal_pauses_ms else 0.0

    # F0 prosody via librosa.yin on active frames
    f0_med: float | None = None
    f0_iqr_st: float | None = None
    f0_rng_st: float | None = None
    if len(active_audio) >= int(0.35 * sr):
        f0 = librosa.yin(active_audio, fmin=65.0, fmax=460.0, sr=sr, frame_length=1024, hop_length=256)
        rms_frames = librosa.feature.rms(y=active_audio, frame_length=1024, hop_length=256)[0]
        voiced = f0[(rms_frames[: len(f0)] > rms_lin * 0.30) & (f0 > 68.0) & (f0 < 440.0)]
        if len(voiced) >= 6:
            f0_med = round(float(np.median(voiced)), 1)
            q25, q75 = np.percentile(voiced, [25, 75])
            p05, p95 = np.percentile(voiced, [5, 95])
            f0_iqr_st = round(float(12.0 * np.log2(max(q75, 1.0) / max(q25, 1.0))), 2)
            f0_rng_st = round(float(12.0 * np.log2(max(p95, 1.0) / max(p05, 1.0))), 2)

    spec_cent = float(np.mean(librosa.feature.spectral_centroid(y=active_audio, sr=sr))) if len(active_audio) > 512 else 0.0

    # Frame-to-frame boundary click / spectral flux check
    diff_env = np.abs(np.diff(mono)) if len(mono) > 2 else np.zeros(1)
    flux_spike = round(float(np.percentile(diff_env, 99.95)), 4)

    # Whisper ASR transcription & normalized WER / CER
    asr = get_whisper_asr()
    mono_16k = librosa.resample(mono, orig_sr=sr, target_sr=16000)
    if dur_sec > 27.0:
        asr_out = asr({"raw": mono_16k, "sampling_rate": 16000}, return_timestamps=True)
    else:
        asr_out = asr({"raw": mono_16k, "sampling_rate": 16000})
    hyp_txt = (asr_out.get("text") or "").strip()

    ref_words = _normalize_for_wer(target_text)
    hyp_words = _normalize_for_wer(hyp_txt)
    wer = _levenshtein_ratio(ref_words, hyp_words)
    cer = _levenshtein_ratio(list(" ".join(ref_words)), list(" ".join(hyp_words)))
    wps = round(len(hyp_words or ref_words) / max(0.35, active_sec), 2)

    wavlm_sim: float | None = None
    wavlm_z: float | None = None
    within_p10: bool | None = None
    if held_out_centroid is not None:
        emb = extract_wavlm_from_file(wav_path)
        wavlm_sim = round(float(np.dot(emb, held_out_centroid)), 4)
        if calibration is not None:
            wavlm_z = round(
                (wavlm_sim - calibration.within_char_mean) / max(calibration.within_char_std, 1e-4),
                2,
            )
            within_p10 = bool(wavlm_sim >= calibration.within_char_p10)

    return AcousticObservation(
        duration_sec=dur_sec,
        active_speech_sec=active_sec,
        rms_active_db=rms_db,
        peak_dbfs=peak_db,
        crest_factor_db=crest_db,
        f0_median_hz=f0_med,
        f0_iqr_semitones=f0_iqr_st,
        f0_range_semitones=f0_rng_st,
        spectral_centroid_hz=round(spec_cent, 1),
        articulation_rate_wps=wps,
        internal_pause_count=len(internal_pauses_ms),
        max_internal_pause_ms=max_pause_ms,
        boundary_flux_spike=flux_spike,
        whisper_transcript=hyp_txt,
        whisper_wer=wer,
        whisper_cer=cer,
        wavlm_cosine_to_centroid=wavlm_sim,
        wavlm_calibrated_zscore=wavlm_z,
        wavlm_within_human_p10=within_p10,
    )
