from __future__ import annotations

import json
import os
from pathlib import Path
from typing import Any

from pydantic import BaseModel
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(
        env_file=(".env", "../.env"),
        env_file_encoding="utf-8",
        extra="ignore",
    )

    # Paths — on spinwheel-pc defaults via .env to C:\neuroprint\obsidian-tyss and C:\neuroprint\tyss-media
    vault_path: str = "/home/antigravity/tyss-vault-sample"
    media_path: str = "/home/antigravity/tyss-media"

    # Cloud & Local API credentials / endpoints
    gemini_api_key: str = ""
    anthropic_api_key: str = ""
    openai_api_key: str = ""
    elevenlabs_api_key: str = ""

    # Local GPU / LLM endpoints on spinwheel-pc
    local_tts_http_url: str = ""  # e.g., http://127.0.0.1:8880/v1/audio/speech or Chatterbox server
    local_clone_http_url: str = ""  # e.g., http://127.0.0.1:8000/tts (Chatterbox / F5-TTS ref-wav endpoint)
    local_llm_base_url: str = "http://127.0.0.1:11434/v1"
    local_llm_model: str = "qwen2.5:14b"

    # Default model selections
    gemini_llm_model: str = "gemini-4-hydrogen"
    anthropic_llm_model: str = "claude-sonnet-4-5"
    openai_llm_model: str = "gpt-4o"

    host: str = "127.0.0.1"
    port: int = 8420


class RuntimeConfigOverrides(BaseModel):
    vault_path: str | None = None
    media_path: str | None = None
    gemini_api_key: str | None = None
    anthropic_api_key: str | None = None
    openai_api_key: str | None = None
    elevenlabs_api_key: str | None = None
    local_tts_http_url: str | None = None
    local_clone_http_url: str | None = None
    local_llm_base_url: str | None = None
    local_llm_model: str | None = None


_BASE_SETTINGS = Settings()


def _validate_vault_media_separation(vault: Path, media: Path) -> None:
    """Enforce CLAUDE.md Rule 10c: heavy audio/media must NEVER reside inside the Obsidian vault."""
    v_resolved = vault.expanduser().resolve()
    m_resolved = media.expanduser().resolve()
    if v_resolved == m_resolved or v_resolved in m_resolved.parents:
        raise ValueError(
            f"Vault Safety Violation (CLAUDE.md Rule 10c): MEDIA_PATH ({m_resolved}) "
            f"must be outside VAULT_PATH ({v_resolved}) so audio files never enter Obsidian Sync."
        )


def get_runtime_settings_file(media_dir: Path) -> Path:
    proj_dir = media_dir / "project"
    proj_dir.mkdir(parents=True, exist_ok=True)
    return proj_dir / "runtime_settings.json"


def load_effective_settings() -> dict[str, Any]:
    base_media = Path(os.environ.get("MEDIA_PATH", _BASE_SETTINGS.media_path)).expanduser()
    base_vault = Path(os.environ.get("VAULT_PATH", _BASE_SETTINGS.vault_path)).expanduser()

    overrides: dict[str, Any] = {}
    if base_media.exists() or not base_vault.exists():
        try:
            cfg_file = base_media / "project" / "runtime_settings.json"
            if cfg_file.exists():
                overrides = json.loads(cfg_file.read_text(encoding="utf-8"))
        except Exception:
            overrides = {}

    vault = Path(overrides.get("vault_path") or base_vault).expanduser()
    media = Path(overrides.get("media_path") or base_media).expanduser()
    _validate_vault_media_separation(vault, media)

    for sub in ("voices", "cache", "projects", "exports", "models", "project"):
        (media / sub).mkdir(parents=True, exist_ok=True)

    return {
        "vault_path": str(vault),
        "media_path": str(media),
        "gemini_api_key": (
            overrides.get("gemini_api_key")
            or os.environ.get("GCS_GEMINI_API_KEY")
            or os.environ.get("GEMINI_API_KEY")
            or os.environ.get("FIREBASE_GEMINI_API_KEY")
            or _BASE_SETTINGS.gemini_api_key
        ).strip(),
        "anthropic_api_key": (
            overrides.get("anthropic_api_key")
            or os.environ.get("ANTHROPIC_API_KEY")
            or _BASE_SETTINGS.anthropic_api_key
        ).strip(),
        "openai_api_key": (
            overrides.get("openai_api_key")
            or os.environ.get("OPENAI_API_KEY")
            or _BASE_SETTINGS.openai_api_key
        ).strip(),
        "elevenlabs_api_key": (
            overrides.get("elevenlabs_api_key")
            or os.environ.get("ELEVENLABS_API_KEY")
            or _BASE_SETTINGS.elevenlabs_api_key
        ).strip(),
        "local_tts_http_url": (
            overrides.get("local_tts_http_url") or _BASE_SETTINGS.local_tts_http_url
        ).strip(),
        "local_clone_http_url": (
            overrides.get("local_clone_http_url") or _BASE_SETTINGS.local_clone_http_url
        ).strip(),
        "local_llm_base_url": (
            overrides.get("local_llm_base_url") or _BASE_SETTINGS.local_llm_base_url
        ).strip(),
        "local_llm_model": (
            overrides.get("local_llm_model") or _BASE_SETTINGS.local_llm_model
        ).strip(),
        "gemini_llm_model": _BASE_SETTINGS.gemini_llm_model,
        "anthropic_llm_model": _BASE_SETTINGS.anthropic_llm_model,
        "openai_llm_model": _BASE_SETTINGS.openai_llm_model,
    }


def save_runtime_overrides(payload: RuntimeConfigOverrides) -> dict[str, Any]:
    current = load_effective_settings()
    next_vault = Path(payload.vault_path or current["vault_path"]).expanduser()
    next_media = Path(payload.media_path or current["media_path"]).expanduser()
    _validate_vault_media_separation(next_vault, next_media)

    cfg_file = get_runtime_settings_file(next_media)
    existing: dict[str, Any] = {}
    if cfg_file.exists():
        try:
            existing = json.loads(cfg_file.read_text(encoding="utf-8"))
        except Exception:
            existing = {}

    for k, v in payload.model_dump(exclude_none=True).items():
        if isinstance(v, str):
            v = v.strip()
        existing[k] = v

    cfg_file.write_text(json.dumps(existing, indent=2), encoding="utf-8")
    return load_effective_settings()
