from __future__ import annotations

import hashlib
import json
import re
import time
from pathlib import Path
from typing import Any

from app.audio.dsp import process_raw_tts_wav
from app.voices.providers.base import TTSResult


def slugify_chapter(name: str) -> str:
    stem = Path(name).stem
    return re.sub(r"[^a-zA-Z0-9]+", "-", stem).strip("-").lower()


def compute_take_cache_key(
    speaker: str,
    provider: str,
    voice_id: str,
    clean_text: str,
    style: str,
    scratch_mode: bool,
    variation_idx: int = 0,
) -> str:
    payload = "|".join(
        [
            speaker.upper().strip(),
            provider.strip(),
            str(voice_id).strip(),
            "scratch" if scratch_mode else "master",
            style.lower().strip(),
            re.sub(r"\s+", " ", clean_text.strip()),
            f"v{variation_idx}",
        ]
    )
    return hashlib.sha256(payload.encode("utf-8")).hexdigest()[:20]


class TakeStore:
    """
    Content-addressed take cache and per-chapter timeline state in MEDIA_PATH.
    Follows Project Contract: archive, never delete previous takes.
    """

    def __init__(self, media_path: Path):
        self.media_path = media_path
        self.cache_dir = media_path / "cache"
        self.projects_dir = media_path / "projects"
        self.cache_dir.mkdir(parents=True, exist_ok=True)
        self.projects_dir.mkdir(parents=True, exist_ok=True)
        self.index_file = self.cache_dir / "takes_index.json"

    def _load_index(self) -> dict[str, dict[str, Any]]:
        if not self.index_file.exists():
            return {}
        try:
            return json.loads(self.index_file.read_text(encoding="utf-8"))
        except Exception:
            return {}

    def _save_index(self, idx: dict[str, dict[str, Any]]) -> None:
        self.index_file.write_text(json.dumps(idx, indent=2), encoding="utf-8")

    def get_cached_take(self, take_key: str) -> dict[str, Any] | None:
        idx = self._load_index()
        item = idx.get(take_key)
        if not item:
            return None
        wav_file = self.cache_dir / item["wav_filename"]
        if not wav_file.exists():
            return None
        return item

    def store_take(
        self,
        take_key: str,
        tts_result: TTSResult,
        speaker: str,
        clean_text: str,
        style: str,
        scratch_mode: bool,
        label: str = "Take 1",
    ) -> dict[str, Any]:
        wav_filename = f"{take_key}.wav"
        wav_path = self.cache_dir / wav_filename
        dsp_stats = process_raw_tts_wav(tts_result.wav_bytes, wav_path)

        record = {
            "take_key": take_key,
            "label": label,
            "wav_filename": wav_filename,
            "speaker": speaker,
            "provider": tts_result.provider,
            "model": tts_result.model,
            "voice_id": tts_result.voice_id,
            "style": style,
            "clean_text": clean_text,
            "scratch_mode": scratch_mode,
            "latency_ms": tts_result.latency_ms,
            "lexicon_applied": tts_result.lexicon_applied,
            "created_at": int(time.time()),
            **dsp_stats,
        }
        idx = self._load_index()
        idx[take_key] = record
        self._save_index(idx)
        return record

    def load_chapter_state(self, filename: str) -> dict[str, Any]:
        slug = slugify_chapter(filename)
        state_file = self.projects_dir / f"{slug}.json"
        if not state_file.exists():
            return {"slug": slug, "filename": filename, "turn_overrides": {}, "take_history": {}}
        try:
            return json.loads(state_file.read_text(encoding="utf-8"))
        except Exception:
            return {"slug": slug, "filename": filename, "turn_overrides": {}, "take_history": {}}

    def save_chapter_state(self, filename: str, state: dict[str, Any]) -> dict[str, Any]:
        slug = slugify_chapter(filename)
        state["slug"] = slug
        state["filename"] = filename
        state_file = self.projects_dir / f"{slug}.json"
        state_file.write_text(json.dumps(state, indent=2, ensure_ascii=False), encoding="utf-8")
        return state

    def attach_state_to_parsed_chapter(
        self,
        parsed: dict[str, Any],
        cast_registry: Any,
        scratch_mode: bool = False,
    ) -> dict[str, Any]:
        """Hydrate parsed script turns with non-destructive timing overrides, active takes, and archived alt takes."""
        state = self.load_chapter_state(parsed["filename"])
        overrides = state.get("turn_overrides", {})
        history_map = state.get("take_history", {})
        idx = self._load_index()

        hydrated_turns: list[dict[str, Any]] = []
        rendered_count = 0
        total_duration_sec = 0.0

        for turn in parsed.get("turns", []):
            chash = turn["content_hash"]
            ov = overrides.get(chash, overrides.get(str(turn["index"]), {}))
            merged = dict(turn)
            if "post_pause_ms" in ov:
                merged["post_pause_ms"] = int(ov["post_pause_ms"])
            if "style" in ov:
                merged["style"] = ov["style"]
            if "bus" in ov:
                merged["bus"] = ov["bus"]
            if "speaker" in ov:
                merged["speaker"] = ov["speaker"]

            profile = cast_registry.resolve_speaker(merged["speaker"])
            merged["canonical_speaker"] = profile["canonical_speaker"]
            merged["display_speaker"] = profile["display_name"]
            merged["speaker_color"] = profile.get("color", "#c99a45")
            merged["speaker_tier"] = profile.get("tier", "principal")

            v_cfg = profile.get("scratch_voice", {}) if scratch_mode else profile.get("master_voice", {})
            prov = v_cfg.get("provider", "local_kokoro")
            v_id = (
                v_cfg.get("gemini_voice")
                if prov == "gemini_tts"
                else (v_cfg.get("openai_voice") if prov == "openai_tts" else v_cfg.get("voice_id", "bf_emma"))
            )
            default_key = compute_take_cache_key(
                merged["canonical_speaker"],
                prov,
                str(v_id),
                merged["clean_text"],
                merged["style"],
                scratch_mode,
                0,
            )

            selected_key = ov.get("active_take_key") or default_key
            active_take = idx.get(selected_key) or idx.get(default_key)
            if active_take and not (self.cache_dir / active_take["wav_filename"]).exists():
                active_take = None

            hist_keys: list[str] = list(history_map.get(chash, []))
            if default_key in idx and default_key not in hist_keys:
                hist_keys.insert(0, default_key)
            if selected_key in idx and selected_key not in hist_keys:
                hist_keys.append(selected_key)

            takes_list = [idx[k] for k in hist_keys if k in idx and (self.cache_dir / idx[k]["wav_filename"]).exists()]

            merged["active_take"] = active_take
            merged["takes"] = takes_list
            if active_take:
                rendered_count += 1
                total_duration_sec += float(active_take["duration_sec"]) + max(
                    -0.30, float(merged["post_pause_ms"]) / 1000.0
                )

            hydrated_turns.append(merged)

        out = dict(parsed)
        out["turns"] = hydrated_turns
        out["rendered_count"] = rendered_count
        out["estimated_duration_sec"] = round(max(0.0, total_duration_sec), 2)
        out["scratch_mode"] = scratch_mode
        return out
