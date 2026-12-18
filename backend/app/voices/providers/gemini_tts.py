from __future__ import annotations

import base64
import io
import time
from typing import Any

import numpy as np
import soundfile as sf
from google import genai
from google.genai import types

from app.voices.providers.base import TTSResult

GEMINI_MODELS = [
    {"id": "gemini-3.8-flash-tts", "label": "Gemini 3.8 Flash TTS (Latest Frontier)"},
    {"id": "gemini-2.5-pro-preview-tts", "label": "Gemini 2.5 Pro TTS (High-Depth Studio Pro)"},
    {"id": "gemini-3.1-flash-tts-preview", "label": "Gemini 3.1 Flash TTS"},
    {"id": "gemini-3.8-flash-lite-tts", "label": "Gemini 3.8 Flash Lite TTS (Fast)"},
]


GEMINI_PREBUILT_VOICES = [
    "Aoede",
    "Sulafat",
    "Despina",
    "Kore",
    "Leda",
    "Zephyr",
    "Callirrhoe",
    "Autonoe",
    "Erinome",
    "Laomedeia",
    "Achernar",
    "Vindemiatrix",
    "Pulcherrima",
    "Charon",
    "Orus",
    "Fenrir",
    "Algenib",
    "Gacrux",
    "Schedar",
    "Sadaltager",
    "Rasalgethi",
    "Iapetus",
    "Enceladus",
    "Alnilam",
    "Algieba",
    "Umbriel",
    "Puck",
    "Achird",
    "Zubenelgenubi",
    "Sadachbia",
]


def _ensure_wav_container(raw_bytes: bytes, sample_rate: int = 24000) -> bytes:
    """Wrap raw L16 PCM bytes in a WAV container if not already RIFF WAV."""
    if raw_bytes[:4] == b"RIFF":
        return raw_bytes
    samples = np.frombuffer(raw_bytes, dtype=np.int16)
    buf = io.BytesIO()
    sf.write(buf, samples, sample_rate, format="WAV", subtype="PCM_16")
    return buf.getvalue()


def synthesize_gemini_tts(
    spoken_with_tags: str,
    style: str,
    voice_name_or_id: str,
    api_key: str,
    model_id: str = "gemini-3.8-flash-tts",
    language_code: str = "en-GB",
    dialect_hint: str = "",
    scratch_mode: bool = False,
    lexicon_applied: list[str] | None = None,
) -> TTSResult:
    """
    Synthesize expressive speech using Gemini 3.8 Flash TTS (Interactions API) or
    Gemini 2.5 Pro Preview TTS / 3.1 Flash TTS (GenerateContent AUDIO modality).
    """
    if not api_key:
        raise ValueError("GEMINI_API_KEY is not configured. Add it in Settings or .env.")

    chosen_model = "gemini-3.8-flash-lite-tts" if scratch_mode else (model_id or "gemini-3.8-flash-tts").strip()
    effective_voice = (voice_name_or_id or "Aoede").strip()
    effective_style = (style or "natural, expressive").strip()
    if dialect_hint and dialect_hint.lower() not in effective_style.lower():
        effective_style = f"{dialect_hint}; {effective_style}"
    t0 = time.perf_counter()

    client = genai.Client(api_key=api_key, http_options={"api_version": "v1beta"})

    if chosen_model.startswith("gemini-3.8"):
        speech_entry: dict[str, Any] = {"voice": effective_voice}
        if language_code:
            speech_entry["language_code"] = language_code
        interaction = None
        last_err: Exception | None = None
        for attempt in range(4):
            try:
                interaction = client.interactions.create(
                    model=chosen_model,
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
                                            "style": effective_style,
                                        }
                                    ],
                                }
                            ],
                        }
                    ],
                    response_format={"type": "audio"},
                    generation_config={
                        "speech_config": [speech_entry if attempt < 2 else {"voice": effective_voice}],
                    },
                )
                if interaction and interaction.output_audio and interaction.output_audio.data:
                    break
            except Exception as exc:
                last_err = exc
                time.sleep(2.0 * (attempt + 1))
        if not interaction or not interaction.output_audio or not interaction.output_audio.data:
            if last_err:
                raise last_err
            raise RuntimeError(f"{chosen_model} returned no audio payload.")
        raw_audio = base64.b64decode(interaction.output_audio.data)
        wav_bytes = _ensure_wav_container(raw_audio, 24000)
    else:
        prompt = (
            f"Read the following audiobook line verbatim in a {effective_style} tone: "
            f"{spoken_with_tags}"
        )
        resp = client.models.generate_content(
            model=chosen_model,
            contents=prompt,
            config=types.GenerateContentConfig(
                response_modalities=["AUDIO"],
                speech_config=types.SpeechConfig(
                    language_code=language_code or None,
                    voice_config=types.VoiceConfig(
                        prebuilt_voice_config=types.PrebuiltVoiceConfig(voice_name=effective_voice)
                    ),
                ),
            ),
        )
        part = resp.candidates[0].content.parts[0].inline_data
        raw_audio = part.data if isinstance(part.data, bytes) else base64.b64decode(part.data)
        wav_bytes = _ensure_wav_container(raw_audio, 24000)

    elapsed_ms = int((time.perf_counter() - t0) * 1000)

    return TTSResult(
        wav_bytes=wav_bytes,
        sample_rate=24000,
        provider="gemini_tts",
        model=chosen_model,
        voice_id=effective_voice,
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
