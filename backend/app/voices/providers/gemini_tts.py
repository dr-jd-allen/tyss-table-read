from __future__ import annotations

import base64
import time
from typing import Any

from google import genai

from app.voices.providers.base import TTSResult


GEMINI_PREBUILT_VOICES = [
    "Aoede",
    "Kore",
    "Leda",
    "Zephyr",
    "Charon",
    "Fenrir",
    "Orus",
    "Puck",
    "Callirrhoe",
    "Despina",
    "Iapetus",
    "Enceladus",
    "Vindemiatrix",
    "Algenib",
    "Sulafat",
    "Gacrux",
    "Schedar",
]


def synthesize_gemini_tts(
    spoken_with_tags: str,
    style: str,
    voice_name_or_id: str,
    api_key: str,
    scratch_mode: bool = False,
    lexicon_applied: list[str] | None = None,
) -> TTSResult:
    """
    Synthesize expressive speech using Gemini 3.8 TTS (Interactions API v1beta)
    with speech_metadata style annotations and inline angle-bracket vocal/pause tags.
    """
    if not api_key:
        raise ValueError("GEMINI_API_KEY is not configured. Add it in Settings or .env.")

    model_name = "gemini-3.8-flash-lite-tts" if scratch_mode else "gemini-3.8-flash-tts"
    t0 = time.perf_counter()

    client = genai.Client(api_key=api_key, http_options={"api_version": "v1beta"})
    interaction = client.interactions.create(
        model=model_name,
        input=[
            {
                "type": "user_input",
                "content": [
                    {
                        "type": "text",
                        "text": spoken_with_tags,
                        "annotations": [
                            {
                                "type": "speech_metadata",
                                "style": style or "natural, expressive",
                            }
                        ],
                    }
                ],
            }
        ],
        response_format={"type": "audio"},
        generation_config={
            "speech_config": [
                {"voice": voice_name_or_id or "Kore"},
            ]
        },
    )

    if not interaction.output_audio or not interaction.output_audio.data:
        raise RuntimeError("Gemini 3.8 TTS returned no audio payload.")

    wav_bytes = base64.b64decode(interaction.output_audio.data)
    elapsed_ms = int((time.perf_counter() - t0) * 1000)

    return TTSResult(
        wav_bytes=wav_bytes,
        sample_rate=24000,
        provider="gemini_tts",
        model=model_name,
        voice_id=voice_name_or_id or "Kore",
        latency_ms=elapsed_ms,
        lexicon_applied=lexicon_applied or [],
    )


def create_gemini_designed_voice(
    display_name: str,
    persona_prompt: str,
    gender: str,
    language_code: str,
    api_key: str,
) -> dict[str, Any]:
    """
    Create a persistent Gemini 3.8 Voice Design persona (POST /v1beta/voices, type='prompted')
    and return its reusable voice_id + preview WAV bytes.
    """
    if not api_key:
        raise ValueError("GEMINI_API_KEY is not configured.")

    client = genai.Client(api_key=api_key, http_options={"api_version": "v1beta"})
    voice_payload: dict[str, Any] = {
        "model": "gemini-3.8-flash-tts",
        "type": "prompted",
        "display_name": display_name[:60],
        "language_code": language_code or "en-GB",
        "prompted": {
            "input": persona_prompt,
        },
    }
    if gender in ("male", "female"):
        voice_payload["gender"] = gender

    created = client.voices.create(store=True, voice=voice_payload)
    preview_b64 = None
    if getattr(created, "sample_audio", None) and getattr(created.sample_audio, "data", None):
        preview_b64 = created.sample_audio.data

    return {
        "voice_id": created.id,
        "display_name": display_name,
        "sample_audio_b64": preview_b64,
    }
