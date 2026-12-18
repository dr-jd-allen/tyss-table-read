from __future__ import annotations

from pathlib import Path
from typing import Any

from app.affect.prototypes import hydrate_pilot_prototypes
from app.affect.semantic_router import NARRATOR_DRY_ANCHORS, select_contextual_affect_and_routing
from app.voices.clip_bank import ClipBank
from app.voices.lexicon import PronunciationLexicon
from app.voices.providers.base import TTSResult
from app.voices.providers.elevenlabs_tts import synthesize_elevenlabs_tts
from app.voices.providers.gemini_tts import synthesize_gemini_tts
from app.voices.providers.local_tts import synthesize_local_http_tts, synthesize_local_kokoro
from app.voices.providers.openai_tts import synthesize_openai_tts
from app.voices.providers.qwen_gpu_tts import (
    is_qwen_gpu_available,
    synthesize_qwen_clone,
    synthesize_qwen_voicedesign,
)


def resolve_effective_voice_id(
    cast_profile: dict[str, Any],
    scratch_mode: bool = False,
    style: str = "",
    media_path: Path | None = None,
    override_clip_id: str | None = None,
    override_provider: str | None = None,
    override_voice_id: str | None = None,
    override_model: str | None = None,
) -> tuple[str, str]:
    """Return (provider, deterministic_voice_key) for content-addressed take caching."""
    voice_cfg = cast_profile.get("scratch_voice", {}) if scratch_mode else cast_profile.get("master_voice", {})
    provider = override_provider or voice_cfg.get("provider", "local_kokoro")

    if provider in ("qwen_clone", "qwen_voicedesign"):
        q_status = is_qwen_gpu_available()
        if not q_status.get("available"):
            provider = "local_kokoro"

    if provider == "qwen_clone" and media_path is not None:
        cb = ClipBank(media_path)
        char_key = cast_profile.get("clip_character_id") or cast_profile.get("id", "unknown")
        pref_id = override_clip_id or voice_cfg.get("preferred_clip_id") or None
        if override_voice_id and override_voice_id.startswith("clip:"):
            pref_id = override_voice_id.split(":", 1)[1]
        clip = cb.select_best_reference_clip(char_key, style=style, preferred_clip_id=pref_id)
        if clip:
            return "qwen_clone", f"clip:{clip['clip_id']}"
        ref_wav = cast_profile.get("reference_wav")
        if ref_wav and (media_path / "voices" / ref_wav).exists():
            return "qwen_clone", f"wav:{ref_wav}"
        return "qwen_voicedesign", f"vd:{char_key}"

    if provider == "qwen_voicedesign":
        char_key = cast_profile.get("clip_character_id") or cast_profile.get("id", "unknown")
        return "qwen_voicedesign", f"vd:{char_key}"

    if provider == "gemini_tts":
        v = str(override_voice_id or voice_cfg.get("gemini_voice") or voice_cfg.get("voice_id") or "Aoede")
        m = str(override_model or voice_cfg.get("gemini_model") or "gemini-3.8-flash-tts")
        return provider, (v if m == "gemini-3.8-flash-tts" else f"{v}@{m}")
    if provider == "openai_tts":
        v = str(override_voice_id or voice_cfg.get("openai_voice") or "fable")
        m = str(override_model or voice_cfg.get("openai_model") or "gpt-audio-1.5")
        return provider, f"{v}@{m}"
    if provider == "elevenlabs_tts":
        v = str(override_voice_id or voice_cfg.get("elevenlabs_voice_id") or voice_cfg.get("voice_id") or "")
        m = str(override_model or voice_cfg.get("elevenlabs_model") or "eleven_v4")
        return provider, f"{v}@{m}"
    return provider, str(override_voice_id or voice_cfg.get("voice_id") or "bf_emma")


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
    override_model: str | None = None,
    override_clip_id: str | None = None,
    speed_multiplier: float = 1.0,
) -> TTSResult:
    """
    Apply non-destructive pronunciation lexicon and route synthesis to the character's
    assigned TTS provider (Local RTX 5080 Qwen3-TTS Clone / VoiceDesign, Kokoro-ONNX, or manual Cloud).
    """
    media_path = Path(settings["media_path"])
    voice_cfg = cast_profile.get("scratch_voice", {}) if scratch_mode else cast_profile.get("master_voice", {})
    provider = override_provider or voice_cfg.get("provider", "local_kokoro")
    base_speed = float(voice_cfg.get("speed", 1.0)) * float(speed_multiplier or 1.0)

    if provider in ("qwen_clone", "qwen_voicedesign"):
        q_status = is_qwen_gpu_available()
        if not q_status.get("available"):
            provider = "local_kokoro"

    # Apply provider-aware pronunciation lexicon + contextual homograph disambiguation to outbound strings
    tagged_lex, applied_1 = lexicon.apply_to_text(spoken_with_tags or clean_text, provider=provider)
    clean_lex, applied_2 = lexicon.apply_to_text(clean_text, provider=provider)
    applied = list(dict.fromkeys(applied_1 + applied_2))

    if provider == "qwen_clone":
        cb = ClipBank(media_path)
        char_key = cast_profile.get("clip_character_id") or cast_profile.get("id", "unknown")
        is_var_prof = "active_variant" in cast_profile

        # Route NARRATOR through the 4 studio-dry Alexis Lancaster emotional registers unless explicitly overridden
        if char_key == "narrator" and not override_clip_id and not override_voice_id:
            sem_narr = select_contextual_affect_and_routing("narrator", style, clean_text)
            reg_meta = NARRATOR_DRY_ANCHORS.get(
                sem_narr.get("narrator_register") or "literary_measured",
                NARRATOR_DRY_ANCHORS["literary_measured"],
            )
            narr_wav = media_path / reg_meta["wav_rel"]
            if narr_wav.exists():
                return synthesize_qwen_clone(
                    spoken_with_tags=tagged_lex,
                    clean_text=clean_lex,
                    style=sem_narr["acting_direction"],
                    reference_wav_path=narr_wav,
                    reference_transcript=reg_meta["transcript"],
                    speed=base_speed,
                    lexicon_applied=applied,
                )

        # Allow override_voice_id to pass either a clip_id ("clip:abcd...") or direct filename in voices/
        cand_clip_id = override_clip_id or None
        if override_voice_id:
            if override_voice_id.startswith("clip:"):
                cand_clip_id = override_voice_id.split(":", 1)[1]
            else:
                direct_clip = cb.get_clip_by_id(override_voice_id)
                if direct_clip:
                    cand_clip_id = direct_clip["clip_id"]

        # Context-aware semantic & stage-direction prototype selection for all 15 BG3 cast characters
        if not cand_clip_id and not is_var_prof:
            protos = hydrate_pilot_prototypes(media_path).get(char_key)
            if protos:
                sem_res = select_contextual_affect_and_routing(
                    character_id=char_key,
                    style_tag=style,
                    clean_text=clean_text,
                    available_prototypes=protos,
                )
                chosen_p = next((p for p in protos if p.prototype_id == sem_res.get("prototype_id")), None)
                if chosen_p:
                    cand_clip_id = chosen_p.clip_id

        if not cand_clip_id:
            cand_clip_id = voice_cfg.get("preferred_clip_id") or None

        chosen_clip = (
            cb.get_clip_by_id(cand_clip_id)
            if cand_clip_id
            else None
        ) or cb.select_best_reference_clip(char_key, style=style, preferred_clip_id=cand_clip_id)

        if chosen_clip:
            ref_path = media_path / chosen_clip["rel_media_path"]
            if ref_path.exists():
                return synthesize_qwen_clone(
                    spoken_with_tags=tagged_lex,
                    clean_text=clean_lex,
                    style=style,
                    reference_wav_path=ref_path,
                    reference_transcript=chosen_clip.get("transcript", ""),
                    speed=base_speed,
                    lexicon_applied=applied,
                )

        # Check explicit reference_wav in voices/
        ref_name = override_voice_id if (override_voice_id and override_voice_id.endswith(".wav")) else cast_profile.get("reference_wav")
        if ref_name:
            ref_file = media_path / "voices" / Path(ref_name).name
            if ref_file.exists():
                return synthesize_qwen_clone(
                    spoken_with_tags=tagged_lex,
                    clean_text=clean_lex,
                    style=style,
                    reference_wav_path=ref_file,
                    reference_transcript="",
                    speed=base_speed,
                    lexicon_applied=applied,
                )

        # Graceful fallback to Qwen3-TTS VoiceDesign when character has no reference clip yet
        provider = "qwen_voicedesign"

    if provider == "qwen_voicedesign":
        return synthesize_qwen_voicedesign(
            spoken_with_tags=tagged_lex,
            clean_text=clean_lex,
            persona_prompt=cast_profile.get("persona_prompt", "Expressive British dark-fantasy actor."),
            style=style,
            speed=base_speed,
            lexicon_applied=applied,
        )

    if provider == "gemini_tts":
        v_id = override_voice_id or voice_cfg.get("gemini_voice") or voice_cfg.get("voice_id") or "Aoede"
        m_id = override_model or voice_cfg.get("gemini_model") or "gemini-3.8-flash-tts"
        lang_code = cast_profile.get("language_code", "en-GB")
        dialect_hint = "educated Southern British accent" if lang_code == "en-GB" else ""
        return synthesize_gemini_tts(
            spoken_with_tags=tagged_lex,
            style=style,
            voice_name_or_id=v_id,
            api_key=settings.get("gemini_api_key", ""),
            model_id=m_id,
            language_code=lang_code,
            dialect_hint=dialect_hint,
            scratch_mode=scratch_mode,
            lexicon_applied=applied,
        )

    if provider == "openai_tts":
        v_id = override_voice_id or voice_cfg.get("openai_voice") or "fable"
        m_id = override_model or voice_cfg.get("openai_model") or "gpt-audio-1.5"
        return synthesize_openai_tts(
            clean_text=clean_lex,
            style=style,
            persona_prompt=cast_profile.get("persona_prompt", ""),
            voice_id=v_id,
            api_key=settings.get("openai_api_key", ""),
            model_id=m_id,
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
        m_id = override_model or voice_cfg.get("elevenlabs_model") or "eleven_v4"
        return synthesize_elevenlabs_tts(
            clean_text=clean_lex,
            style=style,
            voice_id=v_id,
            api_key=settings.get("elevenlabs_api_key", ""),
            model_id=m_id,
            lexicon_applied=applied,
        )

    # Default / Scratch: Native 24 kHz Local Kokoro-ONNX neural TTS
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
