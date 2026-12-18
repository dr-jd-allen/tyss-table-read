from __future__ import annotations

import hashlib
import time
from typing import Any

import httpx

from app.voices.providers.base import TTSResult

_VOICE_CACHE: dict[str, tuple[float, list[dict[str, str]]]] = {}
_CACHE_TTL_SEC = 300.0


def list_elevenlabs_voices(api_key: str) -> list[dict[str, str]]:
    """Fetch available ElevenLabs voices (metadata GET; 0 character credits). Cached for 5 min."""
    clean_key = (api_key or "").strip()
    if not clean_key:
        return []

    key_hash = hashlib.sha256(clean_key.encode("utf-8")).hexdigest()[:16]
    now = time.monotonic()
    cached = _VOICE_CACHE.get(key_hash)
    if cached and (now - cached[0]) < _CACHE_TTL_SEC:
        return cached[1]

    try:
        with httpx.Client(timeout=12.0) as client:
            resp = client.get(
                "https://api.elevenlabs.io/v1/voices",
                headers={"xi-api-key": clean_key},
            )
            resp.raise_for_status()
            raw_voices = resp.json().get("voices", [])
    except Exception:
        return cached[1] if cached else []

    cat_rank = {"cloned": 0, "generated": 1, "professional": 2, "premade": 3}
    items: list[dict[str, str]] = []
    for v in raw_voices:
        vid = str(v.get("voice_id") or "").strip()
        name = str(v.get("name") or vid).strip()
        cat = str(v.get("category") or "other").strip()
        if vid:
            items.append({"voice_id": vid, "name": name, "category": cat})

    items.sort(key=lambda x: (cat_rank.get(x["category"], 9), x["name"].lower()))
    _VOICE_CACHE[key_hash] = (now, items)
    return items


ELEVENLABS_MODELS = [
    {"id": "eleven_v4", "label": "Eleven v4 (Latest Frontier · Expressive Tags)"},
    {"id": "eleven_v4_turbo", "label": "Eleven v4 Turbo (Low-Latency v4)"},
    {"id": "eleven_v3", "label": "Eleven v3 (Expressive Audio Tags)"},
    {"id": "eleven_multilingual_v2", "label": "Eleven Multilingual v2 (Classic Stable)"},
    {"id": "eleven_flash_v2_5", "label": "Eleven Flash v2.5 (Fast)"},
]


def synthesize_elevenlabs_tts(
    clean_text: str,
    style: str,
    voice_id: str,
    api_key: str,
    model_id: str = "eleven_v4",
    lexicon_applied: list[str] | None = None,
) -> TTSResult:
    """ElevenLabs API adapter supporting Eleven v4, v4 Turbo, v3, and Multilingual v2."""
    if not api_key:
        raise ValueError("ELEVENLABS_API_KEY is not configured in Settings or .env.")

    effective_voice_id = (voice_id or "").strip()
    if not effective_voice_id:
        voices = list_elevenlabs_voices(api_key)
        if voices:
            effective_voice_id = voices[0]["voice_id"]
        else:
            raise ValueError("An ElevenLabs voice_id is required on this character profile.")

    chosen_model = (model_id or "eleven_v4").strip()
    # Eleven v3 and v4 natively interpret bracketed [acting direction] tags!
    outbound_text = clean_text
    clean_style = (style or "").strip()
    if (
        chosen_model.startswith(("eleven_v4", "eleven_v3"))
        and clean_style
        and clean_style.lower() not in ("natural, expressive", "narrative, measured", "natural, in-character")
        and not outbound_text.lstrip().startswith("[")
    ):
        outbound_text = f"[{clean_style}] {outbound_text}"

    t0 = time.perf_counter()
    stability = 0.5 if chosen_model.startswith("eleven_v3") else (
        0.38 if any(k in clean_style.lower() for k in ("scream", "feral", "angry", "creative", "urgent")) else 0.50
    )
    v_settings: dict[str, Any] = {
        "stability": stability,
        "similarity_boost": 0.78,
    }
    if chosen_model == "eleven_multilingual_v2":
        v_settings["style"] = 0.25

    url = f"https://api.elevenlabs.io/v1/text-to-speech/{effective_voice_id}?output_format=pcm_24000"
    models_to_try = [chosen_model]
    for fb in ("eleven_v3", "eleven_multilingual_v2"):
        if fb not in models_to_try:
            models_to_try.append(fb)

    pcm_bytes = b""
    last_exc: Exception | None = None
    with httpx.Client(timeout=60.0) as client:
        for cand_m in models_to_try:
            cand_settings = dict(v_settings)
            if cand_m.startswith("eleven_v3"):
                cand_settings = {"stability": 0.5}
            try:
                resp = client.post(
                    url,
                    headers={"xi-api-key": api_key, "Content-Type": "application/json"},
                    json={
                        "text": outbound_text if cand_m.startswith(("eleven_v4", "eleven_v3")) else clean_text,
                        "model_id": cand_m,
                        "voice_settings": cand_settings,
                    },
                )
                if resp.status_code in (400, 404, 422) and cand_m != models_to_try[-1]:
                    continue
                resp.raise_for_status()
                chosen_model = cand_m
                pcm_bytes = resp.content
                break
            except Exception as exc:
                last_exc = exc
                if cand_m == models_to_try[-1]:
                    raise
    if not pcm_bytes and last_exc:
        raise last_exc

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
        model=chosen_model,
        voice_id=effective_voice_id,
        latency_ms=elapsed_ms,
        lexicon_applied=lexicon_applied or [],
    )
