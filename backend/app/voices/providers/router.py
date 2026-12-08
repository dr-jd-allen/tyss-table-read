from __future__ import annotations

from pathlib import Path
from typing import Any

from app.voices.lexicon import PronunciationLexicon
from app.voices.providers.base import TTSResult
from app.voices.providers.elevenlabs_tts import synthesize_elevenlabs_tts
from app.voices.providers.gemini_tts import synthesize_gemini_tts
from app.voices.providers.local_tts import synthesize_local_http_tts, synthesize_local_kokoro
from app.voices.providers.openai_tts import synthesize_openai_tts


def synthesize_turn(
    spoken_with_tags: str,
    clean_text: str,
    style: str,
    cast_profile: dict[str, Any],
    settings: dict[str, Any],
    lexicon: PronunciationLexicon,
    scratch_mode: bool = False,
    override_provider: str | None = None,
    override_voice_id: str | None = None,
    speed_multiplier: float = 1.0,
) -> TTSResult:
    """
    Apply non-destructive pronunciation lexicon and route synthesis to the character's
    assigned TTS provider (or explicit shootout override).
    """
    media_path = Path(settings["media_path"])
    voice_cfg = cast_profile.get("scratch_voice", {}) if scratch_mode else cast_profile.get("master_voice", {})
    provider = override_provider or voice_cfg.get("provider", "local_kokoro")
    base_speed = float(voice_cfg.get("speed", 1.0)) * float(speed_multiplier or 1.0)

    # Apply pronunciation lexicon strictly to the outbound synthesis strings
    tagged_lex, applied_1 = lexicon.apply_to_text(spoken_with_tags or clean_text)
    clean_lex, applied_2 = lexicon.apply_to_text(clean_text)
    applied = list(dict.fromkeys(applied_1 + applied_2))

    if provider == "gemini_tts":
        v_id = override_voice_id or voice_cfg.get("gemini_voice") or voice_cfg.get("voice_id") or "Kore"
        return synthesize_gemini_tts(
            spoken_with_tags=tagged_lex,
            style=style,
            voice_name_or_id=v_id,
            api_key=settings.get("gemini_api_key", ""),
            scratch_mode=scratch_mode,
            lexicon_applied=applied,
        )

    if provider == "openai_tts":
        v_id = override_voice_id or voice_cfg.get("openai_voice") or "fable"
        return synthesize_openai_tts(
            clean_text=clean_lex,
            style=style,
            persona_prompt=cast_profile.get("persona_prompt", ""),
            voice_id=v_id,
            api_key=settings.get("openai_api_key", ""),
            speed=base_speed,
            lexicon_applied=applied,
        )

    if provider == "local_gpu_http":
        ref_name = cast_profile.get("reference_wav")
        ref_path = (media_path / "voices" / ref_name) if ref_name else None
        endpoint = (
            settings.get("local_clone_http_url")
            if (ref_path and ref_path.exists() and settings.get("local_clone_http_url"))
            else settings.get("local_tts_http_url", "")
        )
        v_id = override_voice_id or voice_cfg.get("voice_id") or "bf_emma"
        return synthesize_local_http_tts(
            clean_text=clean_lex,
            style=style,
            voice_id=v_id,
            endpoint_url=endpoint,
            reference_wav_path=ref_path,
            speed=base_speed,
            lexicon_applied=applied,
        )

    if provider == "elevenlabs_tts":
        v_id = override_voice_id or voice_cfg.get("elevenlabs_voice_id") or voice_cfg.get("voice_id", "")
        return synthesize_elevenlabs_tts(
            clean_text=clean_lex,
            style=style,
            voice_id=v_id,
            api_key=settings.get("elevenlabs_api_key", ""),
            lexicon_applied=applied,
        )

    # Default: Native 24 kHz Local Kokoro-ONNX neural TTS
    v_id = override_voice_id or voice_cfg.get("voice_id") or "bf_emma"
    return synthesize_local_kokoro(
        spoken_with_tags=tagged_lex,
        style=style,
        voice_spec=v_id,
        media_path=media_path,
        base_speed=base_speed,
        lang=cast_profile.get("language_code", "en-GB"),
        lexicon_applied=applied,
    )
