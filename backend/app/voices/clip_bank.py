from __future__ import annotations

import hashlib
import json
import re
from pathlib import Path
from typing import Any

import numpy as np
import soundfile as sf

from app.audio.dsp import compute_waveform_peaks


# Maps folder name prefixes/keywords in *-tableRead/ and _omitted/ to canonical CastProfile IDs
FOLDER_TO_CHARACTER_MAP: list[tuple[str, list[str]]] = [
    ("narrator", ["narrator", "alexis lancaster"]),
    ("the_wanting", ["the wanting", "matthew schmitz"]),
    ("mordecai", ["the tome", "mordecai", "kallixis"]),
    ("skye_age_16", ["skye aged 16", "skye age 16"]),
    ("skye_child", ["skye child", "young skye"]),
    ("skye", ["skye"]),
    ("eleah", ["eleah"]),
    ("gortash", ["gortash"]),
    ("shadowheart", ["shadowheart"]),
    ("jenevelle_young", ["jenevelle"]),
    ("laezel", ["laezel", "lae'zel", "lae’zel"]),
    ("astarion", ["astarion"]),
    ("gale", ["gale"]),
    ("wyll_age_10", ["wyll aged 10", "wyll age 10"]),
    ("wyll_age_17", ["wyll aged 17", "wyll age 17"]),
    ("wyll", ["wyll"]),
    ("karlach", ["karlach"]),
    ("rhys", ["rhys amakiir", "rhys"]),
    ("reyn_amakiir", ["reyn amakiir", "reyn"]),
    ("dream_guardian", ["dream guardian"]),
    ("mindflayer", ["mindflayer", "mind flayer"]),
    ("intellect_devourer", ["intellect devourer", "us)"]),
    ("kagha", ["young kagha", "kagha"]),
    ("zevlor", ["zevlor"]),
    ("viconia", ["viconia"]),
    ("ren", ["rennard", "ren"]),
    ("elminster", ["elminster"]),
    ("aradin", ["aradin"]),
    ("ulder_ravengard", ["duke ravengard", "ulder ravengard"]),
    ("damays", ["damays"]),
    ("nymessa", ["nymessa"]),
    ("arabella", ["arabella"]),
    ("mattis", ["mattis"]),
    ("mol", ["mol"]),
    ("locke", ["locke"]),
    ("komira", ["komira"]),
    ("rath", ["rath"]),
    ("halsin", ["halsin", "younger halsin"]),
    ("goblin", ["goblin", "absolutist goblin"]),
    ("minthara", ["minthara"]),
    ("rolan", ["rolan"]),
]


def _infer_character_id_from_path(folder_name: str, file_stem: str) -> str:
    combined = f"{folder_name.lower()} | {file_stem.lower()}"
    # First check folder_name specifically unless folder_name is generic like revisedText
    f_low = folder_name.lower()
    if "revisedtext" not in f_low:
        for cid, needles in FOLDER_TO_CHARACTER_MAP:
            if any(f_low.startswith(n) or n in f_low for n in needles):
                return cid
    # Otherwise inspect file_stem prefix ("Astarion - ...", "Shadowheart - ...")
    prefix = file_stem.split(" - ")[0].strip().lower()
    for cid, needles in FOLDER_TO_CHARACTER_MAP:
        if any(prefix == n or n in prefix for n in needles):
            return cid
    for cid, needles in FOLDER_TO_CHARACTER_MAP:
        if any(n in combined for n in needles):
            return cid
    return re.sub(r"[^a-z0-9]+", "_", prefix or folder_name.lower()).strip("_") or "unknown"


def _infer_mood_tags(file_stem: str) -> list[str]:
    low = file_stem.lower()
    tags: list[str] = []
    if any(w in low for w in ("_pain_", "intense pain", "agony", "hurt", "punish", "ngh", "ugh hells", "grunting")):
        tags.append("pained")
    if any(w in low for w in ("romance", "love", "darling", "pleasure", "tempting", "dance", "shhh")):
        tags.append("intimate")
    if any(
        w in low
        for w in (
            "kill",
            "fight",
            "brazen",
            "stubborn",
            "maniac",
            "foulblood",
            "cowards",
            "release me",
            "try my patience",
            "sacrifice",
            "unholy",
            "demon",
        )
    ):
        tags.append("fierce")
    if any(w in low for w in ("haha", "hehe", "clever", "wonder", "good side", "piss-poor")):
        tags.append("amused")
    if any(w in low for w in ("shh", "whisper", "quiet", "careful", "dream", "tired", "blanket")):
        tags.append("hushed")
    if not tags:
        tags.append("conversational")
    return tags


def _extract_hint_transcript(file_stem: str) -> str:
    """Derive human-readable cue phrase from 'Character - Spoken snippet' filenames."""
    if " - " in file_stem:
        rhs = file_stem.split(" - ", 1)[1].strip()
    else:
        rhs = file_stem.strip()
    rhs = re.sub(r"_[^_]+_", "", rhs)
    rhs = re.sub(r"\([^)]*\)", "", rhs).strip()
    if rhs.lower() in ("sample", "grunting", "front_matter_"):
        return ""
    return rhs


def match_style_to_mood(style_str: str) -> str:
    low = (style_str or "").lower()
    if any(w in low for w in ("pain", "agon", "groan", "gasp", "wounded", "strain", "scream", "chok", "sob")):
        return "pained"
    if any(w in low for w in ("whisper", "hush", "quiet", "soft", "murmur", "internal", "subdued", "tired", "weary")):
        return "hushed"
    if any(w in low for w in ("purr", "seduc", "intimate", "tender", "warm", "fond", "gentle")):
        return "intimate"
    if any(
        w in low
        for w in (
            "snarl",
            "fierce",
            "angry",
            "furious",
            "command",
            "bark",
            "snap",
            "roar",
            "spit",
            "spat",
            "threat",
            "menac",
            "harsh",
        )
    ):
        return "fierce"
    if any(w in low for w in ("laugh", "chuckle", "teas", "playful", "sardonic", "wry", "amused", "mock", "sarcas")):
        return "amused"
    return "conversational"


class ClipBank:
    """
    Indexes all curated BG3 & ElevenLabs character reference vocal clips across
    MEDIA_PATH/05_Scenes/Audiobook scripts - The Absolved/ and MEDIA_PATH/voices/.
    """

    def __init__(self, media_path: Path):
        self.media_path = media_path
        self.index_path = media_path / "project" / "clip_bank_index.json"
        self.index_path.parent.mkdir(parents=True, exist_ok=True)

    def load_or_scan(self, force_rescan: bool = False) -> dict[str, list[dict[str, Any]]]:
        if self.index_path.exists() and not force_rescan:
            try:
                data = json.loads(self.index_path.read_text(encoding="utf-8"))
                if isinstance(data, dict) and data.get("by_character"):
                    return data["by_character"]
            except Exception:
                pass
        return self.scan_all()

    def scan_all(self) -> dict[str, list[dict[str, Any]]]:
        existing_transcripts: dict[str, str] = {}
        if self.index_path.exists():
            try:
                prev = json.loads(self.index_path.read_text(encoding="utf-8"))
                for clips in prev.get("by_character", {}).values():
                    for c in clips:
                        if c.get("transcript"):
                            existing_transcripts[c["clip_id"]] = c["transcript"]
            except Exception:
                pass

        by_char: dict[str, list[dict[str, Any]]] = {}
        seen_paths: set[str] = set()

        # 1. Scan MEDIA_PATH/05_Scenes/Audiobook scripts - The Absolved/**/{*-tableRead,_omitted*,*revisedText*}/*.{wav,mp3}
        scenes_audio_root = self.media_path / "05_Scenes" / "Audiobook scripts - The Absolved"
        candidates: list[tuple[Path, str]] = []
        if scenes_audio_root.exists():
            for p in sorted(scenes_audio_root.rglob("*")):
                if not p.is_file() or p.suffix.lower() not in (".wav", ".mp3"):
                    continue
                rel_parts_low = [pt.lower() for pt in p.relative_to(scenes_audio_root).parts]
                # Skip full-chapter mixes, musical scores, and ambient SFX!
                if any(
                    any(skip in seg for skip in ("fullcast", "musicalscore", "el-sfx"))
                    for seg in rel_parts_low
                ):
                    continue
                if any(
                    any(keep in seg for keep in ("tableread", "omitted", "revisedtext"))
                    for seg in rel_parts_low
                ):
                    candidates.append((p, p.parent.name))

        # 2. Scan MEDIA_PATH/voices/*.wav and MEDIA_PATH/voices/bg3_extracted/<char_id>/*.wav
        voices_dir = self.media_path / "voices"
        if voices_dir.exists():
            for p in sorted(voices_dir.glob("*.wav")):
                candidates.append((p, p.stem))
            bg3_ext = voices_dir / "bg3_extracted"
            if bg3_ext.exists():
                for char_sub in sorted(bg3_ext.iterdir()):
                    if char_sub.is_dir():
                        for p in sorted(char_sub.glob("*.wav")):
                            candidates.append((p, char_sub.name))

        for file_path, folder_name in candidates:
            rel_media = str(file_path.relative_to(self.media_path)).replace("\\", "/")
            if rel_media in seen_paths:
                continue
            seen_paths.add(rel_media)

            cid = _infer_character_id_from_path(folder_name, file_path.stem)
            # Special disambiguation: "qwen_designed_<profile_id>*.wav" or "<profile_id>_ref_24k.wav"
            m_des = re.match(r"^(?:qwen_designed|gemini_designed)_([a-z0-9_]+?)(?:_v\d+)?$", file_path.stem.lower())
            if m_des:
                cid = m_des.group(1)
            elif file_path.stem.lower().endswith("_ref_24k"):
                cid = file_path.stem.lower().replace("_ref_24k", "")

            clip_id = hashlib.sha256(rel_media.encode("utf-8")).hexdigest()[:14]
            try:
                info = sf.info(str(file_path))
                dur = round(float(info.duration), 2)
                sr = int(info.samplerate)
            except Exception:
                dur = 0.0
                sr = 24000

            if dur < 0.4:
                continue
            # Exclude full-scene or un-trimmed long renders (> 18s) from zero-shot ICL reference anchors
            if dur > 18.0 and not rel_media.startswith("voices/"):
                continue

            # Compute lightweight waveform preview peaks for clips <= 45s
            peaks: list[float] = []
            if dur <= 45.0:
                try:
                    data, _ = sf.read(str(file_path), dtype="float32", always_2d=True)
                    mono = np.mean(data, axis=1)
                    peaks = compute_waveform_peaks(mono, bars=36)
                except Exception:
                    peaks = [0.25] * 36

            moods = _infer_mood_tags(file_path.stem)
            sidecar_txt = file_path.with_suffix(".txt")
            sidecar_val = sidecar_txt.read_text(encoding="utf-8").strip() if sidecar_txt.exists() else ""
            hint_tx = existing_transcripts.get(clip_id) or sidecar_val or _extract_hint_transcript(file_path.stem)

            # Clone suitability score: sweet spot is 4.0s - 14.0s conversational WAV
            ideal_len_bonus = 10.0 - min(10.0, abs(dur - 8.0))
            wav_bonus = 3.0 if file_path.suffix.lower() == ".wav" else 0.0
            conv_bonus = 2.5 if "conversational" in moods else 0.0
            non_grunt_bonus = -8.0 if "grunting" in file_path.stem.lower() else 0.0
            anchor_bonus = 6.0 if "qwen_designed_" in file_path.stem.lower() or "_ref_24k" in file_path.stem.lower() else 0.0
            score = round(ideal_len_bonus + wav_bonus + conv_bonus + non_grunt_bonus + anchor_bonus, 2)

            entry = {
                "clip_id": clip_id,
                "character_id": cid,
                "label": file_path.stem,
                "filename": file_path.name,
                "rel_media_path": rel_media,
                "source_folder": folder_name,
                "duration_sec": dur,
                "sample_rate": sr,
                "moods": moods,
                "transcript": hint_tx,
                "suitability_score": score,
                "peaks": peaks,
            }
            by_char.setdefault(cid, []).append(entry)

        # Sort each character's clips by suitability score descending
        for cid in by_char:
            by_char[cid].sort(key=lambda x: (-x["suitability_score"], x["label"]))

        payload = {
            "total_clips": sum(len(v) for v in by_char.values()),
            "character_count": len(by_char),
            "by_character": by_char,
        }
        self.index_path.write_text(json.dumps(payload, indent=2, ensure_ascii=False), encoding="utf-8")
        return by_char

    def get_clips_for_character(self, character_id: str) -> list[dict[str, Any]]:
        by_char = self.load_or_scan(force_rescan=False)
        return by_char.get(character_id, [])

    def get_clip_by_id(self, clip_id: str) -> dict[str, Any] | None:
        by_char = self.load_or_scan(force_rescan=False)
        for clips in by_char.values():
            for c in clips:
                if c["clip_id"] == clip_id:
                    return c
        return None

    def update_clip_transcript(self, clip_id: str, transcript: str) -> dict[str, Any] | None:
        by_char = self.load_or_scan(force_rescan=False)
        found = None
        for clips in by_char.values():
            for c in clips:
                if c["clip_id"] == clip_id:
                    c["transcript"] = transcript.strip()
                    found = c
                    break
        if found:
            payload = {
                "total_clips": sum(len(v) for v in by_char.values()),
                "character_count": len(by_char),
                "by_character": by_char,
            }
            self.index_path.write_text(json.dumps(payload, indent=2, ensure_ascii=False), encoding="utf-8")
        return found

    def select_best_reference_clip(
        self,
        character_id: str,
        style: str = "",
        preferred_clip_id: str | None = None,
    ) -> dict[str, Any] | None:
        """
        Pick explicit preferred_clip_id if valid; otherwise pick the highest-suitability clip
        matching the turn's emotional mood (e.g. pained / fierce / intimate / hushed) as long as
        its duration is >= 2.2s (avoiding ultra-short grunts for voice cloning), falling back to
        the character's top conversational anchor clip.
        """
        clips = self.get_clips_for_character(character_id)
        if not clips:
            return None

        if preferred_clip_id:
            exact = next((c for c in clips if c["clip_id"] == preferred_clip_id), None)
            if exact and (self.media_path / exact["rel_media_path"]).exists():
                return exact

        target_mood = match_style_to_mood(style)
        if target_mood != "conversational":
            mood_matches = [
                c
                for c in clips
                if target_mood in c.get("moods", [])
                and 2.4 <= float(c.get("duration_sec", 0)) <= 22.0
                and (self.media_path / c["rel_media_path"]).exists()
            ]
            if mood_matches:
                return mood_matches[0]

        valid_any = [
            c
            for c in clips
            if float(c.get("duration_sec", 0)) >= 1.8 and (self.media_path / c["rel_media_path"]).exists()
        ]
        return valid_any[0] if valid_any else clips[0]
