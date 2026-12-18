from __future__ import annotations

import json
import os
import sys
from pathlib import Path
from typing import Any

from pydantic import BaseModel
from pydantic_settings import BaseSettings, SettingsConfigDict


def _read_windows_env_var(name: str) -> str:
    """Read live User/Machine environment variable on Windows first so env edits apply without process restart."""
    if sys.platform == "win32":
        try:
            import winreg

            for root, subkey in (
                (winreg.HKEY_CURRENT_USER, r"Environment"),
                (winreg.HKEY_LOCAL_MACHINE, r"SYSTEM\CurrentControlSet\Control\Session Manager\Environment"),
            ):
                try:
                    with winreg.OpenKey(root, subkey) as k:
                        raw, _ = winreg.QueryValueEx(k, name)
                        if isinstance(raw, str) and raw.strip():
                            return raw.strip()
                except OSError:
                    continue
        except Exception:
            pass
    return os.environ.get(name, "").strip()


class Settings(BaseSettings):
    model_config = SettingsConfigDict(
        env_file=(".env", "../.env"),
        env_file_encoding="utf-8",
        extra="ignore",
    )

    # Paths — on spinwheel-pc defaults via .env to C:\neuroprint\obsidian-tyss and C:\neuroprint\tyss-media
    vault_path: str = r"C:\neuroprint\obsidian-tyss"
    media_path: str = r"C:\neuroprint\tyss-media"

    # Cloud & Local API credentials / endpoints
    gemini_api_key: str = ""
    anthropic_api_key: str = ""
    openai_api_key: str = ""
    elevenlabs_api_key: str = ""

    # Local GPU / LLM endpoints on spinwheel-pc
    local_tts_http_url: str = ""
    local_clone_http_url: str = ""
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


def _resolve_secret(overrides: dict[str, Any], field: str, env_names: tuple[str, ...], fallback: str) -> str:
    ov = str(overrides.get(field) or "").strip()
    if ov:
        return ov
    for env_name in env_names:
        v = _read_windows_env_var(env_name)
        if v:
            return v
    return (fallback or "").strip()


def load_effective_settings() -> dict[str, Any]:
    base_media_str = _read_windows_env_var("MEDIA_PATH") or _BASE_SETTINGS.media_path
    base_vault_str = _read_windows_env_var("VAULT_PATH") or _BASE_SETTINGS.vault_path
    base_media = Path(base_media_str).expanduser()
    base_vault = Path(base_vault_str).expanduser()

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

    for sub in ("voices", "cache", "projects", "exports", "models", "project", "ledgers", "timelines"):
        (media / sub).mkdir(parents=True, exist_ok=True)

    return {
        "vault_path": str(vault),
        "media_path": str(media),
        "gemini_api_key": _resolve_secret(
            overrides, "gemini_api_key", ("GEMINI_API_KEY", "GOOGLE_API_KEY"), _BASE_SETTINGS.gemini_api_key
        ),
        "anthropic_api_key": _resolve_secret(
            overrides, "anthropic_api_key", ("ANTHROPIC_API_KEY",), _BASE_SETTINGS.anthropic_api_key
        ),
        "openai_api_key": _resolve_secret(
            overrides, "openai_api_key", ("OPENAI_API_KEY",), _BASE_SETTINGS.openai_api_key
        ),
        "elevenlabs_api_key": _resolve_secret(
            overrides, "elevenlabs_api_key", ("ELEVENLABS_API_KEY",), _BASE_SETTINGS.elevenlabs_api_key
        ),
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
