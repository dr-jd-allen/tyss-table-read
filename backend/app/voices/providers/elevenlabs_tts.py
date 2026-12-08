from __future__ import annotations

import time

import httpx

from app.voices.providers.base import TTSResult


def synthesize_elevenlabs_tts(
    clean_text: str,
    style: str,
    voice_id: str,
    api_key: str,
    lexicon_applied: list[str] | None = None,
) -> TTSResult:
    """Optional ElevenLabs API adapter for direct legacy voice_id synthesis."""
    if not api_key:
        raise ValueError("ELEVENLABS_API_KEY is not configured in Settings or .env.")
    if not voice_id:
        raise ValueError("An ElevenLabs voice_id is required on this character profile.")

    t0 = time.perf_counter()
    stability = 0.35 if any(k in (style or "").lower() for k in ("scream", "feral", "angry", "creative")) else 0.55
    url = f"https://api.elevenlabs.io/v1/text-to-speech/{voice_id}?output_format=pcm_24000"
    with httpx.Client(timeout=60.0) as client:
        resp = client.post(
            url,
            headers={"xi-api-key": api_key, "Content-Type": "application/json"},
            json={
                "text": clean_text,
                "model_id": "eleven_multilingual_v2",
                "voice_settings": {
                    "stability": stability,
                    "similarity_boost": 0.78,
                    "style": 0.25,
                },
            },
        )
        resp.raise_for_status()
        pcm_bytes = resp.content

    # Wrap raw 24kHz 16-bit mono PCM in WAV container
    import io
    import numpy as np
    import soundfile as sf

    samples = np.frombuffer(pcm_bytes, dtype=np.int16)
    buf = io.BytesIO()
    sf.write(buf, samples, 24000, format="WAV", subtype="PCM_16")
    elapsed_ms = int((time.perf_counter() - t0) * 1000)

    return TTSResult(
        wav_bytes=buf.getvalue(),
        sample_rate=24000,
        provider="elevenlabs_tts",
        model="eleven_multilingual_v2",
        voice_id=voice_id,
        latency_ms=elapsed_ms,
        lexicon_applied=lexicon_applied or [],
    )
