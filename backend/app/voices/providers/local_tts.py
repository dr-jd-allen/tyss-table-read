from __future__ import annotations

import io
import re
import time
import urllib.request
from pathlib import Path
from typing import Any

import httpx
import numpy as np
import soundfile as sf

from app.voices.providers.base import TTSResult


KOKORO_MODEL_URL = "https://github.com/thewh1teagle/kokoro-onnx/releases/download/model-files-v1.0/kokoro-v1.0.int8.onnx"
KOKORO_VOICES_URL = "https://github.com/thewh1teagle/kokoro-onnx/releases/download/model-files-v1.0/voices-v1.0.bin"

_KOKORO_INSTANCE: Any = None
_KOKORO_MODEL_DIR: Path | None = None


def ensure_kokoro_loaded(media_path: Path) -> Any:
    """Lazy-load Kokoro-ONNX 24kHz neural TTS, auto-downloading model files into MEDIA_PATH/models/ on first run."""
    global _KOKORO_INSTANCE, _KOKORO_MODEL_DIR
    models_dir = media_path / "models"
    models_dir.mkdir(parents=True, exist_ok=True)
    onnx_file = models_dir / "kokoro-v1.0.int8.onnx"
    voices_file = models_dir / "voices-v1.0.bin"

    if not onnx_file.exists():
        urllib.request.urlretrieve(KOKORO_MODEL_URL, str(onnx_file))
    if not voices_file.exists():
        urllib.request.urlretrieve(KOKORO_VOICES_URL, str(voices_file))

    if _KOKORO_INSTANCE is None or _KOKORO_MODEL_DIR != models_dir:
        from kokoro_onnx import Kokoro

        _KOKORO_INSTANCE = Kokoro(str(onnx_file), str(voices_file))
        _KOKORO_MODEL_DIR = models_dir
    return _KOKORO_INSTANCE


def list_kokoro_voices(media_path: Path) -> list[str]:
    try:
        k = ensure_kokoro_loaded(media_path)
        return sorted(v for v in k.get_voices() if v.startswith(("b", "a")))
    except Exception:
        return [
            "bf_emma",
            "bf_isabella",
            "bf_alice",
            "bf_lily",
            "bm_daniel",
            "bm_fable",
            "bm_george",
            "bm_lewis",
            "af_river",
            "af_nicole",
            "af_kore",
            "af_aoede",
            "am_fenrir",
            "am_onyx",
            "am_puck",
        ]


def _resolve_kokoro_voice_arg(kokoro: Any, voice_spec: str) -> Any:
    """Support single voices ('bf_emma') AND blended 2-voice vectors ('bf_lily+af_river')."""
    available = set(kokoro.get_voices())
    if "+" in voice_spec:
        parts = [p.strip() for p in voice_spec.split("+") if p.strip()]
        if len(parts) == 2 and parts[0] in available and parts[1] in available:
            v1 = kokoro.get_voice_style(parts[0])
            v2 = kokoro.get_voice_style(parts[1])
            return (0.62 * v1 + 0.38 * v2).astype(np.float32)
    if voice_spec in available:
        return voice_spec
    return "bf_emma"


def _adjust_speed_for_style(base_speed: float, style: str) -> float:
    low = (style or "").lower()
    spd = float(base_speed or 1.0)
    if any(w in low for w in ("quick", "perfunctory", "rapid", "breathless", "interrupt", "overeager", "animated")):
        spd *= 1.09
    elif any(w in low for w in ("slow", "weighty", "deliberate", "ominous", "measured", "unhurried", "reverent", "telepathic")):
        spd *= 0.91
    return max(0.75, min(1.30, spd))


def synthesize_local_kokoro(
    spoken_with_tags: str,
    style: str,
    voice_spec: str,
    media_path: Path,
    base_speed: float = 1.0,
    lang: str = "en-gb",
    lexicon_applied: list[str] | None = None,
) -> TTSResult:
    """
    Synthesize 24 kHz neural audio locally via Kokoro-ONNX, honoring inline <short pause> / <long pause>
    segments and style-modulated cadence without ever reading bracketed stage cues aloud.
    """
    t0 = time.perf_counter()
    kokoro = ensure_kokoro_loaded(media_path)
    voice_arg = _resolve_kokoro_voice_arg(kokoro, voice_spec or "bf_emma")
    eff_speed = _adjust_speed_for_style(base_speed, style)
    lang_norm = "en-gb" if "gb" in (lang or "en-gb").lower() or str(voice_spec).startswith("b") else "en-us"

    # Split around inline <...pause...> tags so mid-line dramatic beats render true silence gaps
    tokens = re.split(r"(<[^>]+>)", spoken_with_tags)
    chunks: list[np.ndarray] = []
    sr = 24000

    for tok in tokens:
        t_s = tok.strip()
        if not t_s:
            continue
        if t_s.startswith("<") and t_s.endswith(">"):
            tag_low = t_s[1:-1].lower()
            if "long" in tag_low:
                chunks.append(np.zeros(int(0.68 * sr), dtype=np.float32))
            elif "short" in tag_low:
                chunks.append(np.zeros(int(0.24 * sr), dtype=np.float32))
            elif "pause" in tag_low:
                chunks.append(np.zeros(int(0.42 * sr), dtype=np.float32))
            continue

        # Synthesize spoken segment
        samples, sr = kokoro.create(t_s, voice=voice_arg, speed=eff_speed, lang=lang_norm)
        if len(samples) > 0:
            chunks.append(np.asarray(samples, dtype=np.float32))

    if not chunks:
        full_audio = np.zeros(int(0.25 * sr), dtype=np.float32)
    else:
        full_audio = np.concatenate(chunks)

    buf = io.BytesIO()
    sf.write(buf, full_audio, sr, format="WAV", subtype="PCM_16")
    elapsed_ms = int((time.perf_counter() - t0) * 1000)

    return TTSResult(
        wav_bytes=buf.getvalue(),
        sample_rate=sr,
        provider="local_kokoro",
        model="kokoro-v1.0-int8-onnx",
        voice_id=voice_spec or "bf_emma",
        latency_ms=elapsed_ms,
        lexicon_applied=lexicon_applied or [],
    )


def synthesize_local_http_tts(
    clean_text: str,
    style: str,
    voice_id: str,
    endpoint_url: str,
    reference_wav_path: Path | None = None,
    speed: float = 1.0,
    lexicon_applied: list[str] | None = None,
) -> TTSResult:
    """
    Connect to an external Local GPU TTS server on spinwheel-pc:
    - OpenAI-compatible `/v1/audio/speech` (Kokoro-FastAPI, Qwen-TTS, OpenedAI-Speech)
    - Reference-WAV zero-shot cloning endpoint (Chatterbox / F5-TTS / Fish Speech multipart upload)
    """
    if not endpoint_url:
        raise ValueError("Local HTTP TTS endpoint URL is not configured in Settings / .env.")

    t0 = time.perf_counter()
    with httpx.Client(timeout=90.0) as client:
        if reference_wav_path and reference_wav_path.exists() and "/v1/audio/speech" not in endpoint_url:
            # Multipart zero-shot reference-WAV cloning protocol (Chatterbox / F5-TTS style)
            with open(reference_wav_path, "rb") as rf:
                resp = client.post(
                    endpoint_url,
                    data={"text": clean_text, "style": style, "speed": str(speed)},
                    files={"reference_audio": (reference_wav_path.name, rf, "audio/wav")},
                )
        else:
            # OpenAI-compatible /v1/audio/speech JSON payload
            payload: dict[str, Any] = {
                "model": "local-tts",
                "input": clean_text,
                "voice": voice_id or "bf_emma",
                "response_format": "wav",
                "speed": speed,
            }
            if reference_wav_path and reference_wav_path.exists():
                payload["reference_audio_path"] = str(reference_wav_path)
            resp = client.post(endpoint_url, json=payload)

        resp.raise_for_status()
        wav_bytes = resp.content

    elapsed_ms = int((time.perf_counter() - t0) * 1000)
    return TTSResult(
        wav_bytes=wav_bytes,
        sample_rate=24000,
        provider="local_gpu_http",
        model=endpoint_url,
        voice_id=reference_wav_path.name if (reference_wav_path and reference_wav_path.exists()) else (voice_id or "local"),
        latency_ms=elapsed_ms,
        lexicon_applied=lexicon_applied or [],
    )
