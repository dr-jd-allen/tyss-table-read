from __future__ import annotations

import time

from openai import OpenAI

from app.voices.providers.base import TTSResult


OPENAI_VOICES = [
    "alloy",
    "ash",
    "ballad",
    "coral",
    "echo",
    "fable",
    "onyx",
    "nova",
    "sage",
    "shimmer",
    "verse",
]


def synthesize_openai_tts(
    clean_text: str,
    style: str,
    persona_prompt: str,
    voice_id: str,
    api_key: str,
    speed: float = 1.0,
    lexicon_applied: list[str] | None = None,
) -> TTSResult:
    """Synthesize speech with OpenAI gpt-4o-mini-tts steerable instructions."""
    if not api_key:
        raise ValueError("OPENAI_API_KEY is not configured. Add a project inference key in Settings or .env.")

    t0 = time.perf_counter()
    client = OpenAI(api_key=api_key)
    instructions = f"Character Voice: {persona_prompt}\nTurn Delivery & Acting Cue: {style}"

    response = client.audio.speech.create(
        model="gpt-4o-mini-tts",
        voice=voice_id or "fable",
        input=clean_text,
        instructions=instructions[:950],
        response_format="wav",
        speed=max(0.75, min(1.35, float(speed or 1.0))),
    )
    wav_bytes = response.read()
    elapsed_ms = int((time.perf_counter() - t0) * 1000)

    return TTSResult(
        wav_bytes=wav_bytes,
        sample_rate=24000,
        provider="openai_tts",
        model="gpt-4o-mini-tts",
        voice_id=voice_id or "fable",
        latency_ms=elapsed_ms,
        lexicon_applied=lexicon_applied or [],
    )
