from __future__ import annotations

import hashlib
import json
import os
import re
import threading
import time
from pathlib import Path
from typing import Any

from app.audio.dsp import process_raw_tts_wav
from app.voices.providers.base import TTSResult
from app.voices.providers.router import resolve_effective_voice_id

_TAKE_STORE_LOCK = threading.RLock()
_CACHED_INDEX: dict[str, dict[str, Any]] | None = None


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
    speed: float = 1.0,
    pitch_semitones: float = 0.0,
) -> str:
    parts = [
        speaker.upper().strip(),
        provider.strip(),
        str(voice_id).strip(),
        "scratch" if scratch_mode else "master",
        style.lower().strip(),
        re.sub(r"\s+", " ", clean_text.strip()),
        f"v{variation_idx}",
    ]
    if abs(float(speed or 1.0) - 1.0) >= 0.015:
        parts.append(f"spd{float(speed):.2f}")
    if abs(float(pitch_semitones or 0.0)) >= 0.05:
        parts.append(f"pit{float(pitch_semitones):+.2f}")
    payload = "|".join(parts)
    return hashlib.sha256(payload.encode("utf-8")).hexdigest()[:20]


class TakeStore:
    """
    Content-addressed take cache and per-chapter turn override state in MEDIA_PATH.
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
        global _CACHED_INDEX
        with _TAKE_STORE_LOCK:
            if _CACHED_INDEX is not None:
                return _CACHED_INDEX
            if not self.index_file.exists():
                _CACHED_INDEX = {}
                return _CACHED_INDEX
            try:
                _CACHED_INDEX = json.loads(self.index_file.read_text(encoding="utf-8"))
                return _CACHED_INDEX
            except Exception:
                return _CACHED_INDEX if _CACHED_INDEX is not None else {}

    def _save_index(self, idx: dict[str, dict[str, Any]]) -> None:
        global _CACHED_INDEX
        with _TAKE_STORE_LOCK:
            _CACHED_INDEX = idx
            tmp = self.index_file.with_suffix(".json.tmp")
            tmp.write_text(json.dumps(idx, indent=2, ensure_ascii=False), encoding="utf-8")
            os.replace(str(tmp), str(self.index_file))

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
        pitch_semitones: float = 0.0,
        desired_speed: float = 1.0,
    ) -> dict[str, Any]:
        wav_filename = f"{take_key}.wav"
        wav_path = self.cache_dir / wav_filename
        # Providers that do not natively time-stretch via API get formant-preserved Rubber Band tempo scaling
        needs_dsp_tempo = tts_result.provider in ("gemini_tts", "elevenlabs_tts") or tts_result.model.startswith("gpt-audio")
        dsp_stats = process_raw_tts_wav(
            tts_result.wav_bytes,
            wav_path,
            pitch_semitones=pitch_semitones,
            tempo_multiplier=desired_speed if needs_dsp_tempo else 1.0,
            speaker=speaker,
        )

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
            "pitch_semitones": round(float(pitch_semitones or 0.0), 2),
            "latency_ms": tts_result.latency_ms,
            "lexicon_applied": tts_result.lexicon_applied,
            "created_at": int(time.time()),
            **dsp_stats,
        }
        with _TAKE_STORE_LOCK:
            idx = self._load_index()
            idx[take_key] = record
            self._save_index(idx)
        return record

    def load_chapter_state(self, filename: str) -> dict[str, Any]:
        with _TAKE_STORE_LOCK:
            slug = slugify_chapter(filename)
            state_file = self.projects_dir / f"{slug}.json"
            if not state_file.exists():
                return {"slug": slug, "filename": filename, "turn_overrides": {}, "take_history": {}}
            try:
                return json.loads(state_file.read_text(encoding="utf-8"))
            except Exception:
                return {"slug": slug, "filename": filename, "turn_overrides": {}, "take_history": {}}

    def save_chapter_state(self, filename: str, state: dict[str, Any]) -> dict[str, Any]:
        with _TAKE_STORE_LOCK:
            slug = slugify_chapter(filename)
            state["slug"] = slug
            state["filename"] = filename
            state_file = self.projects_dir / f"{slug}.json"
            tmp = state_file.with_suffix(".json.tmp")
            tmp.write_text(json.dumps(state, indent=2, ensure_ascii=False), encoding="utf-8")
            os.replace(str(tmp), str(state_file))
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
            if "preferred_clip_id" in ov:
                merged["preferred_clip_id"] = ov["preferred_clip_id"]

            profile = cast_registry.resolve_speaker(merged["speaker"])
            merged["profile_id"] = profile.get("id", "")
            merged["clip_character_id"] = profile.get("clip_character_id", profile.get("id", ""))
            merged["canonical_speaker"] = profile["canonical_speaker"]
            merged["display_speaker"] = profile["display_name"]
            merged["speaker_color"] = profile.get("color", "#c99a45")
            merged["speaker_tier"] = profile.get("tier", "principal")

            prov, v_id = resolve_effective_voice_id(
                profile,
                scratch_mode=scratch_mode,
                style=merged["style"],
                media_path=self.media_path,
                override_clip_id=merged.get("preferred_clip_id"),
            )
            v_cfg = profile.get("scratch_voice", {}) if scratch_mode else profile.get("master_voice", {})
            eff_speed = float(v_cfg.get("speed", 1.0))
            eff_pitch = 0.0 if scratch_mode else float(v_cfg.get("pitch_semitones", 0.0))
            default_key = compute_take_cache_key(
                merged["canonical_speaker"],
                prov,
                str(v_id),
                merged["clean_text"],
                merged["style"],
                scratch_mode,
                0,
                speed=eff_speed,
                pitch_semitones=eff_pitch,
            )

            hist_keys: list[str] = list(history_map.get(chash, []))
            if default_key in idx and default_key not in hist_keys:
                hist_keys.insert(0, default_key)
            sel_ov_key = ov.get("active_take_key")
            if sel_ov_key and sel_ov_key in idx and sel_ov_key not in hist_keys:
                hist_keys.append(sel_ov_key)

            takes_list = [idx[k] for k in hist_keys if k in idx and (self.cache_dir / idx[k]["wav_filename"]).exists()]

            # Respect the character's currently selected Primary Engine if a take for it exists (unless user manually pinned a specific take)
            active_take = None
            if ov.get("user_pinned_take") and sel_ov_key and sel_ov_key in idx:
                active_take = idx.get(sel_ov_key)
            if (
                not active_take
                and sel_ov_key
                and sel_ov_key in idx
                and idx[sel_ov_key].get("provider") == prov
                and abs(float(idx[sel_ov_key].get("pitch_semitones", 0.0)) - eff_pitch) < 0.05
                and (
                    default_key not in idx
                    or int(idx[sel_ov_key].get("created_at", 0)) >= int(idx[default_key].get("created_at", 0))
                )
            ):
                active_take = idx.get(sel_ov_key)
            if not active_take and default_key in idx:
                active_take = idx.get(default_key)
            if not active_take:
                matching_prov = [t for t in takes_list if t.get("provider") == prov]
                if matching_prov:
                    active_take = matching_prov[-1]
            if not active_take and sel_ov_key and sel_ov_key in idx:
                active_take = idx.get(sel_ov_key)
            if active_take and not (self.cache_dir / active_take["wav_filename"]).exists():
                active_take = None
            if not active_take and takes_list:
                active_take = takes_list[-1]

            merged["active_take"] = active_take
            merged["takes"] = takes_list
            if active_take:
                rendered_count += 1
                total_duration_sec += float(active_take["duration_sec"]) + max(
                    -0.30, float(merged["post_pause_ms"]) / 1000.0
                )

            hydrated_turns.append(merged)

        out = dict(parsed)
        out["slug"] = slugify_chapter(parsed["filename"])
        out["turns"] = hydrated_turns
        out["rendered_count"] = rendered_count
        out["estimated_duration_sec"] = round(max(0.0, total_duration_sec), 2)
        out["scratch_mode"] = scratch_mode
        return out
