from __future__ import annotations

import base64
import hashlib
import time

import httpx
from openai import OpenAI

from app.voices.providers.base import TTSResult

OPENAI_MODELS = [
    {"id": "gpt-audio-1.5", "label": "GPT-Audio 1.5 (Latest Flagship Audio)"},
    {"id": "gpt-4o-mini-tts-2025-12-15", "label": "gpt-4o-mini-tts (2025-12-15)"},
    {"id": "tts-1-hd", "label": "tts-1-hd (Classic HD)"},
]

_KEY_STATUS_CACHE: dict[str, tuple[float, str]] = {}
_KEY_CACHE_TTL = 300.0


def check_openai_key_status(api_key: str) -> str:
    """Return 'valid', 'admin_only', 'invalid', or 'missing' (0-cost metadata check, cached 5m)."""
    clean = (api_key or "").strip()
    if not clean:
        return "missing"
    if clean.startswith("sk-admin-"):
        return "admin_only"

    khash = hashlib.sha256(clean.encode("utf-8")).hexdigest()[:16]
    now = time.monotonic()
    cached = _KEY_STATUS_CACHE.get(khash)
    if cached and (now - cached[0]) < _KEY_CACHE_TTL:
        return cached[1]

    try:
        with httpx.Client(timeout=8.0, trust_env=False) as client:
            r = client.get(
                "https://api.openai.com/v1/models",
                headers={"Authorization": f"Bearer {clean}"},
            )
            # Note: 401 = invalid/revoked key; 403 on /v1/models can occur on valid Restricted/Service-Account keys
            status = "invalid" if r.status_code == 401 else "valid"
    except Exception:
        status = "valid"

    _KEY_STATUS_CACHE[khash] = (now, status)
    return status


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
    model_id: str = "gpt-audio-1.5",
    speed: float = 1.0,
    lexicon_applied: list[str] | None = None,
) -> TTSResult:
    """Synthesize speech with OpenAI GPT-Audio 1.5 or gpt-4o-mini-tts."""
    if not api_key:
        raise ValueError("OPENAI_API_KEY is not configured. Add a project inference key in Settings or .env.")
    if api_key.strip().startswith("sk-admin-"):
        raise ValueError(
            "OpenAI 'sk-admin-...' keys are for Organization Admin only and cannot run TTS audio. "
            "Paste a standard Project/Service-Account key ('sk-svcacct-...' or 'sk-proj-...') in Settings."
        )

    chosen_model = (model_id or "gpt-audio-1.5").strip()
    effective_voice = (voice_id or "fable").strip()
    t0 = time.perf_counter()
    client = OpenAI(api_key=api_key)

    if chosen_model.startswith("gpt-audio"):
        sys_prompt = (
            "You are a professional dark-fantasy audiobook voice actor. "
            "Read the user's exact text VERBATIM word-for-word without adding, omitting, or paraphrasing anything. "
            f"Character Voice: {persona_prompt}\nActing Direction: {style or 'natural, expressive'}"
        )
        chat_resp = client.chat.completions.create(
            model=chosen_model,
            modalities=["text", "audio"],
            audio={"voice": effective_voice, "format": "wav"},
            messages=[
                {"role": "system", "content": sys_prompt[:1200]},
                {"role": "user", "content": clean_text},
            ],
        )
        aud_obj = chat_resp.choices[0].message.audio
        if not aud_obj or not aud_obj.data:
            raise RuntimeError(f"{chosen_model} returned no audio payload.")
        wav_bytes = base64.b64decode(aud_obj.data)
    elif chosen_model.startswith("tts-1"):
        response = client.audio.speech.create(
            model=chosen_model,
            voice=effective_voice if effective_voice in ("alloy", "ash", "coral", "echo", "fable", "onyx", "nova", "sage", "shimmer") else "fable",
            input=clean_text,
            response_format="wav",
            speed=max(0.75, min(1.35, float(speed or 1.0))),
        )
        wav_bytes = response.read()
    else:
        instructions = f"Character Voice: {persona_prompt}\nTurn Delivery & Acting Cue: {style}"
        response = client.audio.speech.create(
            model=chosen_model,
            voice=effective_voice,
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
        model=chosen_model,
        voice_id=effective_voice,
        latency_ms=elapsed_ms,
        lexicon_applied=lexicon_applied or [],
    )
