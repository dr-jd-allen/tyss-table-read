from __future__ import annotations

import hashlib
import json
import re
from collections import Counter
from pathlib import Path
from typing import Any

from app.audio.take_cache import slugify_chapter


MAX_BANDLAB_VOICE_TRACKS = 14  # Leaves room for SFX + SCORE in 16-track BandLab projects!


def _safe_track_id(name: str) -> str:
    return re.sub(r"[^A-Z0-9]+", "_", name.upper()).strip("_")


class TimelineEngine:
    """
    Stage 3 — Studio Multi-Track Timeline DAW State Manager.
    Persists per-chapter multi-track clip arrangement, manual drag offsets, trims, fades,
    per-track fader/pan/mute/solo/FX settings, and SFX/Musical Score placements in
    MEDIA_PATH/timelines/<slug>.json.
    """

    def __init__(self, media_path: Path):
        self.media_path = media_path
        self.timelines_dir = media_path / "timelines"
        self.timelines_dir.mkdir(parents=True, exist_ok=True)

    def timeline_path(self, filename: str) -> Path:
        return self.timelines_dir / f"{slugify_chapter(filename)}.json"

    def load_raw(self, filename: str) -> dict[str, Any] | None:
        p = self.timeline_path(filename)
        if not p.exists():
            return None
        try:
            return json.loads(p.read_text(encoding="utf-8"))
        except Exception:
            return None

    def save_timeline(self, filename: str, timeline: dict[str, Any]) -> dict[str, Any]:
        timeline["slug"] = slugify_chapter(filename)
        timeline["filename"] = filename
        # Recompute total_duration_sec from clips
        max_end = 5.0
        for c in timeline.get("clips", []):
            eff_dur = max(
                0.05,
                float(c.get("source_duration_sec", c.get("duration_sec", 0.0)))
                - float(c.get("trim_start_sec", 0.0))
                - float(c.get("trim_end_sec", 0.0)),
            )
            c["duration_sec"] = round(eff_dur, 3)
            max_end = max(max_end, float(c.get("start_sec", 0.0)) + eff_dur)
        timeline["total_duration_sec"] = round(max_end + 0.8, 2)
        self.timeline_path(filename).write_text(
            json.dumps(timeline, indent=2, ensure_ascii=False), encoding="utf-8"
        )
        return timeline

    def sync_from_hydrated_chapter(
        self,
        hydrated_chapter: dict[str, Any],
        reset_positions: bool = False,
    ) -> dict[str, Any]:
        """
        Build or non-destructively sync a Multi-Track DAW Timeline from a hydrated chapter's
        rendered turns, preserving manual clip drag positions, trims, fades, track mixer levels,
        and placed SFX / Musical Score clips.
        """
        filename = hydrated_chapter["filename"]
        existing = None if reset_positions else self.load_raw(filename)
        existing_full = self.load_raw(filename)  # Keep SFX/Score & track mixer even on reset_positions!

        turns = hydrated_chapter.get("turns", [])
        rendered_turns = [t for t in turns if t.get("active_take")]

        # Determine dedicated voice tracks vs grouped MINOR_NPCS
        has_internal = any(t.get("bus") == "fx_internal" for t in turns)
        has_telepathy = any(t.get("bus") == "fx_telepathy" for t in turns)
        dialogue_speakers = [
            t["canonical_speaker"]
            for t in turns
            if t.get("bus", "dialogue") == "dialogue" and t["canonical_speaker"] != "NARRATOR"
        ]
        speaker_counts = Counter(dialogue_speakers)
        reserved = 1 + (1 if has_internal else 0) + (1 if has_telepathy else 0)
        avail_char_slots = max(2, MAX_BANDLAB_VOICE_TRACKS - reserved)
        unique_chars = [spk for spk, _ in speaker_counts.most_common()]
        if len(unique_chars) <= avail_char_slots:
            dedicated_chars = set(unique_chars)
            use_minor = False
        else:
            dedicated_chars = set(unique_chars[: avail_char_slots - 1])
            use_minor = True

        # Color lookup per speaker
        color_by_spk: dict[str, str] = {"NARRATOR": "#c99a45"}
        for t in turns:
            color_by_spk.setdefault(t["canonical_speaker"], t.get("speaker_color") or "#8a857a")

        # Build canonical track list while preserving existing user mixer settings
        prev_tracks_by_id: dict[str, dict[str, Any]] = {}
        if existing_full:
            for tr in existing_full.get("tracks", []):
                prev_tracks_by_id[tr["id"]] = tr

        def _make_track(
            tid: str,
            name: str,
            kind: str,
            color: str,
            default_vol: float = 0.0,
            fx_preset: str = "dry",
            duck: bool = False,
        ) -> dict[str, Any]:
            prev = prev_tracks_by_id.get(tid, {})
            return {
                "id": tid,
                "name": name,
                "kind": kind,  # dialogue | fx | sfx | score
                "color": prev.get("color") or color,
                "volume_db": float(prev.get("volume_db", default_vol)),
                "pan": float(prev.get("pan", 0.0)),
                "mute": bool(prev.get("mute", False)),
                "solo": bool(prev.get("solo", False)),
                "fx_preset": prev.get("fx_preset", fx_preset),
                "duck_under_dialogue": bool(prev.get("duck_under_dialogue", duck)),
            }

        tracks: list[dict[str, Any]] = [
            _make_track("NARRATOR", "Narrator", "dialogue", "#c99a45", 0.0, "dry"),
        ]
        for spk in unique_chars:
            if spk in dedicated_chars:
                tid = _safe_track_id(spk)
                tracks.append(_make_track(tid, spk.title(), "dialogue", color_by_spk.get(spk, "#5ea89c"), 0.0, "dry"))
        if use_minor:
            tracks.append(_make_track("MINOR_NPCS", "Supporting Cast", "dialogue", "#8c8272", 0.0, "dry"))
        if has_internal:
            tracks.append(
                _make_track("FX_INTERNAL", "FX · Internal Thought", "fx", "#5ca89b", -0.5, "internal_thought")
            )
        if has_telepathy:
            tracks.append(
                _make_track("FX_TELEPATHY", "FX · Telepathy", "fx", "#d46856", 0.0, "telepathy_psychic")
            )
        tracks.append(_make_track("SFX", "Ambient & Spot SFX", "sfx", "#8ca868", -4.5, "dry"))
        tracks.append(_make_track("SCORE", "Musical Score", "score", "#6c9ac4", -10.5, "dry", duck=True))

        valid_track_ids = {tr["id"] for tr in tracks}

        # Map existing voice clips by turn_index or content_hash
        prev_voice_by_hash: dict[str, dict[str, Any]] = {}
        prev_voice_by_turn_idx: dict[int, dict[str, Any]] = {}
        if existing:
            for c in existing.get("clips", []):
                if c.get("kind") == "voice":
                    if c.get("content_hash"):
                        prev_voice_by_hash[c["content_hash"]] = c
                    if c.get("turn_index") is not None:
                        prev_voice_by_turn_idx[int(c["turn_index"])] = c

        # Preserve non-voice (SFX & Score) clips across syncs/re-packs!
        non_voice_clips: list[dict[str, Any]] = []
        if existing_full:
            for c in existing_full.get("clips", []):
                if c.get("kind") in ("sfx", "score"):
                    non_voice_clips.append(dict(c))

        voice_clips: list[dict[str, Any]] = []
        cursor_sec = 0.35  # Gentle 350ms opening breath before Turn 1

        for turn in rendered_turns:
            take = turn["active_take"]
            spk = turn["canonical_speaker"]
            bus = turn.get("bus", "dialogue")
            if bus == "fx_telepathy" and "FX_TELEPATHY" in valid_track_ids:
                default_tid = "FX_TELEPATHY"
            elif bus == "fx_internal" and "FX_INTERNAL" in valid_track_ids:
                default_tid = "FX_INTERNAL"
            elif spk == "NARRATOR":
                default_tid = "NARRATOR"
            elif _safe_track_id(spk) in valid_track_ids:
                default_tid = _safe_track_id(spk)
            else:
                default_tid = "MINOR_NPCS" if "MINOR_NPCS" in valid_track_ids else "NARRATOR"

            src_dur = float(take.get("duration_sec", 1.0))
            chash = turn["content_hash"]
            t_idx = int(turn["index"])

            prev_clip = prev_voice_by_hash.get(chash) or prev_voice_by_turn_idx.get(t_idx)
            if prev_clip and prev_clip.get("user_positioned") and not reset_positions:
                start_sec = max(0.0, float(prev_clip["start_sec"]))
                tid = prev_clip["track_id"] if prev_clip.get("track_id") in valid_track_ids else default_tid
                trim_s = float(prev_clip.get("trim_start_sec", 0.0))
                trim_e = float(prev_clip.get("trim_end_sec", 0.0))
                fade_in = float(prev_clip.get("fade_in_ms", 10.0))
                fade_out = float(prev_clip.get("fade_out_ms", 14.0))
                gain_db = float(prev_clip.get("gain_db", 0.0))
                user_pos = True
            else:
                start_sec = max(0.0, round(cursor_sec, 3))
                tid = default_tid
                trim_s = 0.0
                trim_e = 0.0
                fade_in = 10.0
                fade_out = 14.0
                gain_db = 0.0
                user_pos = False

            eff_dur = max(0.08, src_dur - trim_s - trim_e)
            clip_id = (
                prev_clip["id"]
                if prev_clip and prev_clip.get("id")
                else "vc_" + hashlib.sha256(f"{t_idx}|{chash}".encode("utf-8")).hexdigest()[:10]
            )

            snippet = turn["clean_text"][:68] + ("…" if len(turn["clean_text"]) > 68 else "")
            voice_clips.append(
                {
                    "id": clip_id,
                    "track_id": tid,
                    "kind": "voice",
                    "turn_index": t_idx,
                    "content_hash": chash,
                    "speaker": spk,
                    "style": turn.get("style", ""),
                    "bus": bus,
                    "label": f"#{t_idx + 1} {spk}: {snippet}",
                    "clean_text": turn["clean_text"],
                    "wav_filename": take["wav_filename"],
                    "rel_media_path": f"cache/{take['wav_filename']}",
                    "stream_url": f"/api/media/cache/{take['wav_filename']}",
                    "provider": take.get("provider", "qwen_clone"),
                    "start_sec": round(start_sec, 3),
                    "source_duration_sec": round(src_dur, 3),
                    "duration_sec": round(eff_dur, 3),
                    "trim_start_sec": round(trim_s, 3),
                    "trim_end_sec": round(trim_e, 3),
                    "fade_in_ms": round(fade_in, 1),
                    "fade_out_ms": round(fade_out, 1),
                    "gain_db": round(gain_db, 2),
                    "user_positioned": user_pos,
                    "peaks": take.get("peaks") or [0.25] * 40,
                }
            )

            gap_sec = max(-0.35, float(turn.get("post_pause_ms", 420)) / 1000.0)
            cursor_sec = max(cursor_sec, start_sec + eff_dur + gap_sec)

        all_clips = voice_clips + non_voice_clips
        timeline = {
            "slug": slugify_chapter(filename),
            "filename": filename,
            "title": hydrated_chapter.get("title") or Path(filename).stem,
            "sample_rate": 24000,
            "tracks": tracks,
            "clips": all_clips,
        }
        return self.save_timeline(filename, timeline)

    def add_asset_clip(
        self,
        filename: str,
        asset: dict[str, Any],
        track_id: str,
        start_sec: float = 0.0,
        max_duration_sec: float | None = None,
        gain_db: float = 0.0,
        fade_in_ms: float = 180.0,
        fade_out_ms: float = 450.0,
    ) -> dict[str, Any]:
        """Place an EL-SFX or EL-musicalScore asset clip onto the chapter's DAW timeline."""
        tl = self.load_raw(filename)
        if not tl:
            raise ValueError(f"Timeline not initialized for {filename}")

        src_dur = float(asset.get("duration_sec", 5.0))
        trim_end = 0.0
        if max_duration_sec is not None and src_dur > max_duration_sec:
            trim_end = round(src_dur - max_duration_sec, 3)

        cid = "ac_" + hashlib.sha256(f"{asset['rel_media_path']}|{start_sec}|{len(tl['clips'])}".encode("utf-8")).hexdigest()[:10]
        kind = "score" if track_id == "SCORE" or asset.get("category") == "score" else "sfx"
        eff_dur = max(0.1, src_dur - trim_end)

        tl["clips"].append(
            {
                "id": cid,
                "track_id": track_id,
                "kind": kind,
                "turn_index": None,
                "content_hash": None,
                "speaker": kind.upper(),
                "style": "",
                "bus": kind,
                "label": asset["label"],
                "clean_text": asset["label"],
                "wav_filename": asset["filename"],
                "rel_media_path": asset["rel_media_path"],
                "stream_url": asset["stream_url"],
                "provider": "scene_asset",
                "start_sec": round(max(0.0, start_sec), 3),
                "source_duration_sec": round(src_dur, 3),
                "duration_sec": round(eff_dur, 3),
                "trim_start_sec": 0.0,
                "trim_end_sec": trim_end,
                "fade_in_ms": fade_in_ms,
                "fade_out_ms": fade_out_ms,
                "gain_db": gain_db,
                "user_positioned": True,
                "peaks": asset.get("peaks") or [0.25] * 40,
            }
        )
        return self.save_timeline(filename, tl)
