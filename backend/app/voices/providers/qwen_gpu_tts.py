from __future__ import annotations

import hashlib
import io
import re
import threading
import time
from pathlib import Path
from typing import Any

import numpy as np
import soundfile as sf

from app.voices.providers.base import TTSResult


QWEN_BASE_REPO = "Qwen/Qwen3-TTS-12Hz-1.7B-Base"
QWEN_VOICEDESIGN_REPO = "Qwen/Qwen3-TTS-12Hz-1.7B-VoiceDesign"

_MODEL_LOCK = threading.Lock()
_BASE_MODEL: Any = None
_VOICEDESIGN_MODEL: Any = None
_PROMPT_CACHE: dict[str, list[Any]] = {}


def is_qwen_gpu_available() -> dict[str, Any]:
    try:
        import torch
        import qwen_tts  # noqa: F401

        cuda_ok = bool(torch.cuda.is_available())
        gpu_name = torch.cuda.get_device_name(0) if cuda_ok else "CPU"
        vram_gb = round(torch.cuda.get_device_properties(0).total_memory / (1024**3), 1) if cuda_ok else 0.0
        return {
            "available": True,
            "cuda": cuda_ok,
            "device_name": gpu_name,
            "vram_gb": vram_gb,
            "base_loaded": _BASE_MODEL is not None,
            "voicedesign_loaded": _VOICEDESIGN_MODEL is not None,
        }
    except Exception as exc:
        return {
            "available": False,
            "cuda": False,
            "device_name": "Unavailable",
            "vram_gb": 0.0,
            "error": str(exc),
        }


def _get_base_model() -> Any:
    global _BASE_MODEL
    if _BASE_MODEL is None:
        import torch
        from qwen_tts import Qwen3TTSModel

        device = "cuda:0" if torch.cuda.is_available() else "cpu"
        dtype = torch.bfloat16 if torch.cuda.is_available() else torch.float32
        _BASE_MODEL = Qwen3TTSModel.from_pretrained(
            QWEN_BASE_REPO,
            device_map=device,
            dtype=dtype,
            attn_implementation="sdpa",
        )
    return _BASE_MODEL


def _get_voicedesign_model() -> Any:
    global _VOICEDESIGN_MODEL
    if _VOICEDESIGN_MODEL is None:
        import torch
        from qwen_tts import Qwen3TTSModel

        device = "cuda:0" if torch.cuda.is_available() else "cpu"
        dtype = torch.bfloat16 if torch.cuda.is_available() else torch.float32
        _VOICEDESIGN_MODEL = Qwen3TTSModel.from_pretrained(
            QWEN_VOICEDESIGN_REPO,
            device_map=device,
            dtype=dtype,
            attn_implementation="sdpa",
        )
    return _VOICEDESIGN_MODEL


def _prepare_trimmed_ref_audio(ref_path: Path, max_sec: float = 10.5) -> tuple[np.ndarray, int, float]:
    """Load reference audio as float32 mono and cap at max_sec so ICL token sequences stay compact and crisp."""
    data, sr = sf.read(str(ref_path), dtype="float32", always_2d=True)
    mono = np.mean(data, axis=1).astype(np.float32)
    abs_m = np.abs(mono)
    active = np.where(abs_m > 0.008)[0]
    if len(active) > 100:
        pad = int(0.08 * sr)
        s0 = max(0, int(active[0]) - pad)
        s1 = min(len(mono), int(active[-1]) + pad)
        mono = mono[s0:s1]
    max_samples = int(max_sec * sr)
    was_clipped = len(mono) > max_samples
    if was_clipped:
        mono = mono[:max_samples]
    dur = len(mono) / float(max(sr, 1))
    return mono, int(sr), (-dur if was_clipped else dur)


def _get_or_build_clone_prompt(
    base_model: Any,
    ref_path: Path,
    ref_text: str | None = None,
    prefer_icl: bool = True,
) -> tuple[list[Any], str]:
    mtime = int(ref_path.stat().st_mtime_ns) if ref_path.exists() else 0
    clean_rt = (ref_text or "").strip()
    cache_id = hashlib.sha256(f"{ref_path}|{mtime}|{clean_rt}|{prefer_icl}".encode("utf-8")).hexdigest()[:20]
    if cache_id in _PROMPT_CACHE:
        mode_tag = "icl" if (prefer_icl and clean_rt and not _PROMPT_CACHE[cache_id][0].x_vector_only_mode) else "xvec"
        return _PROMPT_CACHE[cache_id], mode_tag

    mono, sr, signed_dur = _prepare_trimmed_ref_audio(ref_path, max_sec=10.5)
    was_clipped = signed_dur < 0
    dur = abs(signed_dur)

    use_icl = bool(prefer_icl and clean_rt and len(clean_rt) >= 6 and not was_clipped and 2.2 <= dur <= 10.6)
    items = base_model.create_voice_clone_prompt(
        ref_audio=(mono, sr),
        ref_text=clean_rt if use_icl else None,
        x_vector_only_mode=not use_icl,
    )
    _PROMPT_CACHE[cache_id] = items
    return items, ("icl" if use_icl else "xvec")


def _normalize_chunk_for_eos(text: str, is_continuation: bool = False) -> str:
    """
    Ensure speech chunks passed to Qwen3-TTS end cleanly so eos_token_id: 2150 triggers reliably.
    Crucially, mid-sentence continuation clauses (`is_continuation=True`) keep a comma ',' rather than
    forcing a period '.', preventing false sentence-final falling intonation mid-thought!
    """
    s = re.sub(r"\s+", " ", text).strip()
    if is_continuation:
        s = s.rstrip("—–;:,")
        if s and s[-1] not in ",.!?":
            s = s + ","
        return s
    s = s.rstrip("—–,;:")
    if s.endswith("…") or s.endswith("..."):
        s = s.rstrip(".…") + "."
    if s and s[-1] not in ".!?":
        s = s + "."
    return s


def _estimate_12hz_max_tokens(text: str) -> int:
    """
    Qwen3-TTS-12Hz emits ~12.5 audio tokens per second (~0.9 tokens per character at normal speech rate).
    Bounding max_new_tokens at ~1.55 tokens/char + 36 buffer prevents runaway tails while fitting 340-char sentences.
    """
    return max(38, min(580, int(len(text) * 1.55) + 36))


def _split_spoken_segments_legacy_165(spoken_with_tags: str, max_chars: int = 165) -> list[tuple[str, str]]:
    """
    Preserved pre-audit 165-char splitter (forces period '.' onto mid-sentence ';' / '—' splits).
    Retained strictly as the Control condition for Phase 1 Experiment 1A.
    """
    s_norm = re.sub(r"\s*<short pause>\s*", ", ", spoken_with_tags, flags=re.IGNORECASE)
    s_norm = re.sub(r"<(?!(?:long )?pause>)[^>]+>", " ", s_norm, flags=re.IGNORECASE)
    tokens = re.split(r"(<(?:long )?pause>)", s_norm, flags=re.IGNORECASE)

    merged_blocks: list[tuple[str, str]] = []
    idx = 0
    while idx < len(tokens):
        tok = tokens[idx].strip()
        if not tok:
            idx += 1
            continue
        if tok.lower() in ("<pause>", "<long pause>"):
            p_kind = "long" if "long" in tok.lower() else "medium"
            merged_blocks.append(("pause", p_kind))
            idx += 1
            continue
        cur_text = tok
        while (
            idx + 2 < len(tokens)
            and tokens[idx + 1].strip().lower() in ("<pause>", "<long pause>")
            and cur_text[-1:] not in ".!?"
        ):
            cur_text = f"{cur_text.rstrip(' ,;')} — {tokens[idx + 2].strip()}"
            idx += 2
        merged_blocks.append(("speech_raw", cur_text))
        idx += 1

    out: list[tuple[str, str]] = []
    for kind, val in merged_blocks:
        if kind == "pause":
            out.append(("pause", val))
            continue
        sentences = re.split(r"(?<=[.!?])\s+", val)
        buf = ""
        for sent in sentences:
            s = sent.strip()
            if not s:
                continue
            sub_clauses = [s]
            if len(s) > max_chars:
                sub_clauses = [c.strip() for c in re.split(r"(?:\s+—\s+|;\s+)", s) if c.strip()]
            for cl in sub_clauses:
                if not buf:
                    buf = cl
                elif len(buf) + 1 + len(cl) <= max_chars:
                    buf = f"{buf} {cl}"
                else:
                    out.append(("speech", _normalize_chunk_for_eos(buf, is_continuation=False)))
                    out.append(("pause", "sentence"))
                    buf = cl
        if buf:
            out.append(("speech", _normalize_chunk_for_eos(buf, is_continuation=False)))
    return out


def _split_spoken_segments(spoken_with_tags: str, max_chars: int = 340) -> list[tuple[str, str]]:
    """
    Sentence-Intact Prosodic Segmenter:
    - Preserves whole grammatical sentences up to `max_chars` (340 chars) so clauses separated by commas,
      em-dashes, or semicolons retain unified syntactic & intonational arcs.
    - If an unusually long literary sentence (>340 chars) must split at '; ' or ' — ', marks non-final clauses
      with `speech_cont` (comma continuation, shorter 140ms breath) instead of forcing sentence-final periods!
    """
    s_norm = re.sub(r"\s*<short pause>\s*", ", ", spoken_with_tags, flags=re.IGNORECASE)
    s_norm = re.sub(r"<(?!(?:long )?pause>)[^>]+>", " ", s_norm, flags=re.IGNORECASE)
    tokens = re.split(r"(<(?:long )?pause>)", s_norm, flags=re.IGNORECASE)

    merged_blocks: list[tuple[str, str]] = []
    idx = 0
    while idx < len(tokens):
        tok = tokens[idx].strip()
        if not tok:
            idx += 1
            continue
        if tok.lower() in ("<pause>", "<long pause>"):
            p_kind = "long" if "long" in tok.lower() else "medium"
            merged_blocks.append(("pause", p_kind))
            idx += 1
            continue
        cur_text = tok
        while (
            idx + 2 < len(tokens)
            and tokens[idx + 1].strip().lower() in ("<pause>", "<long pause>")
            and cur_text[-1:] not in ".!?"
        ):
            cur_text = f"{cur_text.rstrip(' ,;')} — {tokens[idx + 2].strip()}"
            idx += 2
        merged_blocks.append(("speech_raw", cur_text))
        idx += 1

    out: list[tuple[str, str]] = []
    for kind, val in merged_blocks:
        if kind == "pause":
            out.append(("pause", val))
            continue

        sentences = [s.strip() for s in re.split(r"(?<=[.!?])\s+", val) if s.strip()]
        buf = ""
        for sent in sentences:
            if len(sent) <= max_chars:
                if not buf:
                    buf = sent
                elif len(buf) + 1 + len(sent) <= max_chars:
                    buf = f"{buf} {sent}"
                else:
                    out.append(("speech", _normalize_chunk_for_eos(buf, is_continuation=False)))
                    out.append(("pause", "sentence"))
                    buf = sent
            else:
                if buf:
                    out.append(("speech", _normalize_chunk_for_eos(buf, is_continuation=False)))
                    out.append(("pause", "sentence"))
                    buf = ""
                clauses = [c.strip() for c in re.split(r"(?:\s+—\s+|;\s+)", sent) if c.strip()]
                for c_idx, cl in enumerate(clauses):
                    is_last_cl = c_idx == len(clauses) - 1
                    out.append(("speech", _normalize_chunk_for_eos(cl, is_continuation=not is_last_cl)))
                    if not is_last_cl:
                        out.append(("pause", "clause_breath"))
        if buf:
            out.append(("speech", _normalize_chunk_for_eos(buf, is_continuation=False)))

    return out


def _build_room_pause(duration_sec: float, sr: int, dither_seed: int = 42) -> np.ndarray:
    """Generate -66 dBFS warm low-passed studio room air instead of hard 0.0 digital dropouts."""
    n = max(1, int(round(duration_sec * sr)))
    rng = np.random.default_rng(dither_seed)
    air = rng.normal(0.0, 0.00045, size=n).astype(np.float32)
    # Simple 3-tap smoothing so room air is warm rather than bright white noise
    if n > 8:
        air[1:-1] = 0.25 * air[:-2] + 0.5 * air[1:-1] + 0.25 * air[2:]
    return air


_CENTROID_CACHE: dict[str, Any] = {}


def compute_character_spk_centroid(wav_paths: list[Path]) -> Any:
    """
    Compute duration-weighted speaker embedding centroid across clean reference WAVs,
    rescaled to preserve the exact native L2 norm of Qwen3's speaker encoder.
    """
    import librosa
    import torch

    valid = [p for p in wav_paths if p.exists()]
    if not valid:
        raise ValueError("No valid WAV paths supplied for speaker centroid.")
    key = hashlib.sha256("|".join(sorted(str(p) for p in valid)).encode("utf-8")).hexdigest()[:20]
    if key in _CENTROID_CACHE:
        return _CENTROID_CACHE[key]

    with _MODEL_LOCK:
        base = _get_base_model()
        target_sr = int(base.model.speaker_encoder_sample_rate)
        embs = []
        weights = []
        norms = []
        for p in valid:
            mono, sr, signed_dur = _prepare_trimmed_ref_audio(p, max_sec=12.0)
            dur = abs(signed_dur)
            if dur < 1.8:
                continue
            if sr != target_sr:
                mono = librosa.resample(y=mono.astype(np.float32), orig_sr=int(sr), target_sr=target_sr)
            emb = base.model.extract_speaker_embedding(audio=mono, sr=target_sr).detach().float()
            nrm = float(torch.linalg.norm(emb).item())
            if nrm > 1e-6:
                embs.append(emb / nrm)
                weights.append(min(10.0, max(2.0, dur)))
                norms.append(nrm)

        if not embs:
            raise ValueError("Could not extract valid speaker embeddings for centroid.")
        w_tensor = torch.tensor(weights, dtype=torch.float32, device=embs[0].device).view(-1, 1)
        stacked = torch.stack(embs, dim=0)
        weighted_sum = (stacked * w_tensor).sum(dim=0)
        unit_dir = weighted_sum / torch.clamp(torch.linalg.norm(weighted_sum), min=1e-8)
        mean_norm = float(np.mean(norms))
        centroid = (unit_dir * mean_norm).to(base.model.talker.dtype)
        _CENTROID_CACHE[key] = centroid
        return centroid


def _match_chunk_active_rms(seg_wav: np.ndarray, target_rms: float) -> tuple[np.ndarray, float]:
    """
    Keep intra-paragraph speech chunks matched in gated active vocal RMS (±2.8 dB clamp)
    so multi-sentence paragraphs never jump in apparent mic distance or loudness mid-thought.
    """
    abs_s = np.abs(seg_wav)
    voiced = seg_wav[abs_s > 0.012]
    cur_rms = float(np.sqrt(np.mean(voiced**2))) if len(voiced) > 200 else float(np.sqrt(np.mean(seg_wav**2)))
    if cur_rms <= 1e-6:
        return seg_wav, target_rms
    if target_rms <= 0.0:
        return seg_wav, cur_rms
    ratio = float(np.clip(target_rms / cur_rms, 0.72, 1.38))
    return np.clip(seg_wav * ratio, -0.98, 0.98).astype(np.float32), target_rms


def synthesize_qwen_clone_experimental(
    spoken_with_tags: str,
    clean_text: str,
    reference_wav_path: Path,
    reference_transcript: str = "",
    override_spk_embedding: Any | None = None,
    segmenter_mode: str = "sentence_intact",
    seed: int | None = None,
    speed: float = 0.98,
    temperature: float = 0.78,
    subtalker_temperature: float = 0.85,
    top_p: float = 0.90,
    repetition_penalty: float = 1.08,
) -> dict[str, Any]:
    """
    Controlled experimental synthesis entry point for Phase 1 evaluation:
    Supports isolated segmenter A/B testing (`legacy_165` vs `sentence_intact`),
    decoupled `override_spk_embedding` + `ref_code`/`ref_text` conditioning,
    and deterministic PyTorch/CUDA RNG seeding across repetitions.
    """
    import torch
    from qwen_tts.inference.qwen3_tts_model import VoiceClonePromptItem

    if not reference_wav_path or not reference_wav_path.exists():
        raise ValueError(f"Reference WAV clip not found: {reference_wav_path}")

    t0 = time.perf_counter()
    if segmenter_mode == "legacy_165":
        segments = _split_spoken_segments_legacy_165(spoken_with_tags or clean_text)
    else:
        segments = _split_spoken_segments(spoken_with_tags or clean_text)

    chunks: list[np.ndarray] = []
    sr = 24000
    speech_chunk_count = 0
    anchor_chunk_rms = 0.0

    with _MODEL_LOCK:
        base = _get_base_model()
        base_items, mode_tag = _get_or_build_clone_prompt(
            base, reference_wav_path, reference_transcript, prefer_icl=True
        )
        if override_spk_embedding is not None:
            it0 = base_items[0]
            prompt_items = [
                VoiceClonePromptItem(
                    ref_code=it0.ref_code,
                    ref_spk_embedding=override_spk_embedding.to(it0.ref_spk_embedding.device).to(
                        it0.ref_spk_embedding.dtype
                    ),
                    x_vector_only_mode=it0.x_vector_only_mode,
                    icl_mode=it0.icl_mode,
                    ref_text=it0.ref_text,
                )
            ]
            mode_tag = f"{mode_tag}+fixed_centroid"
        else:
            prompt_items = base_items

        for seg_idx, (kind, val) in enumerate(segments):
            if kind == "pause":
                dur_map = {"long": 0.60, "medium": 0.36, "short": 0.20, "sentence": 0.22, "clause_breath": 0.14}
                dur_p = dur_map.get(val, 0.25)
                if segmenter_mode == "legacy_165":
                    chunks.append(np.zeros(int(dur_p * sr), dtype=np.float32))
                else:
                    chunks.append(_build_room_pause(dur_p, sr, dither_seed=(seed or 42) + seg_idx))
                continue

            speech_chunk_count += 1
            est_tokens = _estimate_12hz_max_tokens(val)
            if seed is not None:
                chunk_seed = int(seed) + (speech_chunk_count - 1) * 1009
                torch.manual_seed(chunk_seed)
                if torch.cuda.is_available():
                    torch.cuda.manual_seed_all(chunk_seed)

            wavs, sr = base.generate_voice_clone(
                text=val,
                language="English",
                voice_clone_prompt=prompt_items,
                non_streaming_mode=True,
                temperature=temperature,
                subtalker_temperature=subtalker_temperature,
                top_p=top_p,
                repetition_penalty=repetition_penalty,
                max_new_tokens=est_tokens,
            )
            if wavs and len(wavs[0]) > 0:
                seg_wav = np.asarray(wavs[0], dtype=np.float32)
                if segmenter_mode != "legacy_165":
                    seg_wav, anchor_chunk_rms = _match_chunk_active_rms(seg_wav, anchor_chunk_rms)
                fade_ms = 0.006 if segmenter_mode == "legacy_165" else 0.016
                fade_n = min(int(fade_ms * sr), len(seg_wav) // 4)
                if fade_n > 2:
                    ramp = 0.5 * (1.0 - np.cos(np.linspace(0.0, np.pi, fade_n, dtype=np.float32)))
                    seg_wav[:fade_n] *= ramp
                    seg_wav[-fade_n:] *= ramp[::-1]
                chunks.append(seg_wav)

    full_audio = np.concatenate(chunks) if chunks else np.zeros(int(0.25 * sr), dtype=np.float32)
    if abs(speed - 1.0) >= 0.03:
        full_audio = _apply_time_stretch_simple(full_audio, speed)

    buf = io.BytesIO()
    sf.write(buf, full_audio, sr, format="WAV", subtype="PCM_16")
    elapsed_ms = int((time.perf_counter() - t0) * 1000)

    return {
        "wav_bytes": buf.getvalue(),
        "samples": full_audio,
        "sample_rate": sr,
        "mode_tag": mode_tag,
        "segment_count": speech_chunk_count,
        "segments_debug": segments,
        "latency_ms": elapsed_ms,
    }


def _apply_time_stretch_simple(samples: np.ndarray, speed: float) -> np.ndarray:
    if abs(speed - 1.0) < 0.03 or len(samples) < 1200:
        return samples
    try:
        import librosa

        stretched = librosa.effects.time_stretch(samples.astype(np.float32), rate=float(max(0.82, min(1.22, speed))))
        return stretched.astype(np.float32)
    except Exception:
        return samples


def synthesize_qwen_clone(
    spoken_with_tags: str,
    clean_text: str,
    style: str,
    reference_wav_path: Path,
    reference_transcript: str = "",
    prefer_icl: bool = True,
    speed: float = 1.0,
    temperature: float = 0.78,
    lexicon_applied: list[str] | None = None,
) -> TTSResult:
    if not reference_wav_path or not reference_wav_path.exists():
        raise ValueError(f"Reference WAV clip not found for Qwen3-TTS clone: {reference_wav_path}")

    t0 = time.perf_counter()
    segments = _split_spoken_segments(spoken_with_tags or clean_text)
    chunks: list[np.ndarray] = []
    sr = 24000
    mode_tag = "xvec"
    anchor_chunk_rms = 0.0
    is_narr_ref = "narrator" in reference_wav_path.name.lower()
    eff_temp = min(temperature, 0.62) if is_narr_ref else temperature
    eff_top_p = 0.86 if is_narr_ref else 0.90

    with _MODEL_LOCK:
        base = _get_base_model()
        prompt_items, mode_tag = _get_or_build_clone_prompt(
            base, reference_wav_path, reference_transcript, prefer_icl=prefer_icl
        )

        for seg_idx, (kind, val) in enumerate(segments):
            if kind == "pause":
                dur_map = {"long": 0.60, "medium": 0.36, "short": 0.20, "sentence": 0.22, "clause_breath": 0.14}
                chunks.append(_build_room_pause(dur_map.get(val, 0.24), sr, dither_seed=42 + seg_idx))
                continue

            est_tokens = _estimate_12hz_max_tokens(val)
            wavs, sr = base.generate_voice_clone(
                text=val,
                language="English",
                voice_clone_prompt=prompt_items,
                non_streaming_mode=True,
                temperature=eff_temp,
                subtalker_temperature=0.72 if is_narr_ref else 0.84,
                top_p=eff_top_p,
                repetition_penalty=1.08,
                max_new_tokens=est_tokens,
            )
            if wavs and len(wavs[0]) > 0:
                seg_wav = np.asarray(wavs[0], dtype=np.float32)
                seg_wav, anchor_chunk_rms = _match_chunk_active_rms(seg_wav, anchor_chunk_rms)
                fade_n = min(int(0.014 * sr), len(seg_wav) // 4)
                if fade_n > 2:
                    ramp = 0.5 * (1.0 - np.cos(np.linspace(0.0, np.pi, fade_n, dtype=np.float32)))
                    seg_wav[:fade_n] *= ramp
                    seg_wav[-fade_n:] *= ramp[::-1]
                chunks.append(seg_wav)

    full_audio = np.concatenate(chunks) if chunks else np.zeros(int(0.25 * sr), dtype=np.float32)
    if abs(speed - 1.0) >= 0.03:
        full_audio = _apply_time_stretch_simple(full_audio, speed)

    buf = io.BytesIO()
    sf.write(buf, full_audio, sr, format="WAV", subtype="PCM_16")
    elapsed_ms = int((time.perf_counter() - t0) * 1000)

    return TTSResult(
        wav_bytes=buf.getvalue(),
        sample_rate=sr,
        provider="qwen_clone",
        model=f"Qwen3-TTS-1.7B-Base ({mode_tag})",
        voice_id=reference_wav_path.name,
        latency_ms=elapsed_ms,
        lexicon_applied=lexicon_applied or [],
    )


def synthesize_qwen_voicedesign(
    spoken_with_tags: str,
    clean_text: str,
    persona_prompt: str,
    style: str = "",
    speed: float = 1.0,
    temperature: float = 0.80,
    lexicon_applied: list[str] | None = None,
) -> TTSResult:
    t0 = time.perf_counter()
    instruct = persona_prompt.strip()
    if style and style.lower() not in ("natural, expressive", "natural, in-character"):
        instruct = f"{instruct} Delivery style: {style}."

    segments = _split_spoken_segments(spoken_with_tags or clean_text)
    chunks: list[np.ndarray] = []
    sr = 24000

    with _MODEL_LOCK:
        import torch

        vd = _get_voicedesign_model()
        # Seed deterministically from persona_prompt so multi-turn VoiceDesign characters keep one consistent actor voice
        persona_seed = int(hashlib.sha256(persona_prompt.strip().encode("utf-8")).hexdigest()[:8], 16)
        for kind, val in segments:
            if kind == "pause":
                dur_map = {"long": 0.62, "medium": 0.38, "short": 0.20, "sentence": 0.24}
                chunks.append(np.zeros(int(dur_map.get(val, 0.30) * sr), dtype=np.float32))
                continue

            est_tokens = _estimate_12hz_max_tokens(val)
            torch.manual_seed(persona_seed)
            if torch.cuda.is_available():
                torch.cuda.manual_seed_all(persona_seed)
            wavs, sr = vd.generate_voice_design(
                text=val,
                instruct=instruct,
                language="English",
                non_streaming_mode=True,
                temperature=temperature,
                top_p=0.90,
                repetition_penalty=1.08,
                max_new_tokens=est_tokens,
            )
            if wavs and len(wavs[0]) > 0:
                seg_wav = np.asarray(wavs[0], dtype=np.float32)
                fade_n = min(int(0.006 * sr), len(seg_wav) // 4)
                if fade_n > 2:
                    ramp = np.linspace(0.0, 1.0, fade_n, dtype=np.float32)
                    seg_wav[:fade_n] *= ramp
                    seg_wav[-fade_n:] *= ramp[::-1]
                chunks.append(seg_wav)

    full_audio = np.concatenate(chunks) if chunks else np.zeros(int(0.25 * sr), dtype=np.float32)
    if abs(speed - 1.0) >= 0.03:
        full_audio = _apply_time_stretch_simple(full_audio, speed)

    buf = io.BytesIO()
    sf.write(buf, full_audio, sr, format="WAV", subtype="PCM_16")
    elapsed_ms = int((time.perf_counter() - t0) * 1000)

    return TTSResult(
        wav_bytes=buf.getvalue(),
        sample_rate=sr,
        provider="qwen_voicedesign",
        model="Qwen3-TTS-1.7B-VoiceDesign",
        voice_id="voicedesign_prompt",
        latency_ms=elapsed_ms,
        lexicon_applied=lexicon_applied or [],
    )


def create_local_qwen_designed_anchor(
    profile_id: str,
    persona_prompt: str,
    anchor_text: str,
    voices_dir: Path,
    candidate_index: int = 1,
    temperature: float = 0.80,
) -> dict[str, Any]:
    res = synthesize_qwen_voicedesign(
        spoken_with_tags=anchor_text,
        clean_text=anchor_text,
        persona_prompt=persona_prompt,
        style="clear, expressive character anchor take",
        temperature=temperature,
    )
    safe_id = re.sub(r"[^a-z0-9_]+", "_", profile_id.lower()).strip("_")
    out_name = f"qwen_designed_{safe_id}_v{candidate_index}.wav"
    out_path = voices_dir / out_name
    out_path.parent.mkdir(parents=True, exist_ok=True)
    out_path.write_bytes(res.wav_bytes)
    return {
        "wav_filename": out_name,
        "wav_path": str(out_path),
        "anchor_text": anchor_text,
        "latency_ms": res.latency_ms,
    }
