from __future__ import annotations

import hashlib
import html
import json
import os
import re
import sqlite3
import struct
import subprocess
import tempfile
import threading
from pathlib import Path
from typing import Any

import librosa
import numpy as np
import soundfile as sf

_ARCHIVE_LOCK = threading.RLock()
_PAK_INDEX_MEM: dict[str, tuple[int, int, int, int]] | None = None
_CONTEXT_MAP_MEM: dict[str, str] | None = None

# Verified Larian Voice.pak speaker v-prefix IDs across Baldur's Gate 3
BG3_CHARACTER_VOICE_PREFIXES: dict[str, dict[str, Any]] = {
    "astarion": {
        "display_name": "Astarion (Neil Newbon)",
        "v_prefixes": ["vc7c13742bacd460a8f65f864fe41f255"],
        "gender": "male",
    },
    "shadowheart": {
        "display_name": "Shadowheart (Jennifer English)",
        "v_prefixes": ["v3ed74f063c6042dc83f6f034cb47c679"],
        "gender": "female",
    },
    "laezel": {
        "display_name": "Lae'zel (Devora Wilde)",
        "v_prefixes": ["v58a6933340bf83581d17fff240d7fb12"],
        "gender": "female",
    },
    "gale": {
        "display_name": "Gale of Waterdeep (Tim Downie)",
        "v_prefixes": ["vad9af97d75da406aae137071c563f604"],
        "gender": "male",
    },
    "wyll": {
        "display_name": "Wyll Ravengard (Theo Solomon)",
        "v_prefixes": ["vc774d7644a1748dcb47032ace9ce447d"],
        "gender": "male",
    },
    "karlach": {
        "display_name": "Karlach Cliffgate (Samantha Béart)",
        "v_prefixes": ["v2c76687d93a2477b8b188a14b549304c"],
        "gender": "female",
    },
    "gortash": {
        "display_name": "Lord Enver Gortash (Jason Isaacs)",
        "v_prefixes": ["vb878a854f790499995c43f20f00f65ac"],
        "gender": "male",
    },
    "halsin": {
        "display_name": "Archdruid Halsin (Dave Jones)",
        "v_prefixes": ["v7628bc0e52b842a7856a13a6fd413323"],
        "gender": "male",
    },
    "kagha": {
        "display_name": "First Druid Kagha (Clare Corbett)",
        "v_prefixes": ["v95eb2b0ba5224ea58167c5f4d1418156"],
        "gender": "female",
    },
    "zevlor": {
        "display_name": "Zevlor",
        "v_prefixes": ["v475200eecc3c4dbe84b11820c02ea26a"],
        "gender": "male",
    },
    "aradin": {
        "display_name": "Aradin",
        "v_prefixes": ["v82d1b8439e8c48a59d87caddea5c193c"],
        "gender": "male",
    },
    "viconia": {
        "display_name": "Mother Superior Viconia DeVir",
        "v_prefixes": ["vb1ea974d96fb47cab6d99c85fcb69313"],
        "gender": "female",
    },
    "elminster": {
        "display_name": "Elminster Aumar",
        "v_prefixes": ["v75bb639611324064bafe205a3f156b9b"],
        "gender": "male",
    },
    "ulder_ravengard": {
        "display_name": "Grand Duke Ulder Ravengard",
        "v_prefixes": ["vf6620372ebd04511a39d8c2d4ad03f03"],
        "gender": "male",
    },
    "dream_guardian": {
        "display_name": "Dream Guardian (Female)",
        "v_prefixes": ["v8068c3c3a0af4707ae004cef3df99727"],
        "gender": "female",
    },
    "raphael": {
        "display_name": "Raphael (Andrew Wincott)",
        "v_prefixes": ["vf65becd65cd74c88b85e6dd06b60f7b8"],
        "gender": "male",
    },
    "mizora": {
        "display_name": "Mizora (Tamaryn Payne)",
        "v_prefixes": ["v491a76863081405b983c289ec8781e0a"],
        "gender": "female",
    },
    "minthara": {
        "display_name": "Minthara (Emma Gregory)",
        "v_prefixes": ["v257213130c15493581769f134385451b"],
        "gender": "female",
    },
    "dammon": {
        "display_name": "Dammon",
        "v_prefixes": ["ve2ad06ec8034479a9f69b86faea6dc79"],
        "gender": "male",
    },
    "rolan": {
        "display_name": "Rolan",
        "v_prefixes": ["vb6a3a9e9b6eb4c19ab3f4c431178fe1b"],
        "gender": "male",
    },
    "zorru": {
        "display_name": "Zorru",
        "v_prefixes": ["v77439e863f604456bd55931e2f45654f"],
        "gender": "male",
    },
    "nettie": {
        "display_name": "Nettie",
        "v_prefixes": ["v7cabf226e34b45568903a45d0fe26caf"],
        "gender": "female",
    },
    "mol": {
        "display_name": "Mol",
        "v_prefixes": ["vc8ab1ca696bb467e91c9af87bc4d3925"],
        "gender": "female",
    },
    "mattis": {
        "display_name": "Mattis",
        "v_prefixes": ["ve1fda08b45d441db84b520e9931ba5af"],
        "gender": "male",
    },
    "arabella": {
        "display_name": "Arabella",
        "v_prefixes": ["v02257c1cbbec4ae39bcb31c75a0a982f"],
        "gender": "female",
    },
    "rath": {
        "display_name": "Druid Rath",
        "v_prefixes": ["v322cf8d232ee453f987ef12b32652b5d"],
        "gender": "male",
    },
    "jeorna": {
        "display_name": "Jeorna",
        "v_prefixes": ["vd1de6b4d02d147f98e9e55a593e3dc71"],
        "gender": "female",
    },
    "bg3_narrator": {
        "display_name": "BG3 Narrator (Amelia Tyler)",
        "v_prefixes": ["vNARRATOR"],
        "gender": "female",
    },
}

AFFECT_SEARCH_PRESETS: dict[str, list[str]] = {
    "tender_intimate": [
        "forgive", "trust", "stay with me", "care about", "gentle", "heart", "miss",
        "thank you", "glad you're", "safe", "warm", "hold", "love", "never leave",
    ],
    "grief_vulnerable": [
        "sorry", "lost", "afraid", "scared", "alone", "hurt", "mourn", "dead",
        "grief", "fault", "ashamed", "remember", "broken", "tears", "begged",
    ],
    "menace_threat": [
        "kill", "throat", "careful", "bleed", "warn", "cross me", "regret",
        "quiet", "blade", "shadow", "corpse", "mercy", "destroy", "kneel",
    ],
    "sardonic_wit": [
        "darling", "delightful", "charming", "honestly", "please", "ridiculous",
        "suppose", "dramatic", "amusing", "ironic", "clever", "fools",
    ],
    "anger_fury": [
        "damn", "hells", "bastard", "coward", "liar", "betray", "enough",
        "furious", "hate", "curse", "traitor", "bloody",
    ],
    "fear_panic": [
        "run", "help", "stop", "get back", "something's wrong", "trap",
        "gods", "hurry", "can't breathe", "stay back",
    ],
    "solemn_reverent": [
        "goddess", "oath", "faith", "duty", "sacred", "ancient", "prayer",
        "shadow", "weave", "mystra", "shar", "vlaakith", "oak father", "destiny",
    ],
    "poised_conversational": [
        "perhaps", "consider", "understand", "curious", "matter", "suppose",
        "certainly", "indeed", "question", "believe", "truth",
    ],
}


def detect_bg3_data_dir() -> Path | None:
    """Locate Baldur's Gate 3 Data folder + bg3dialogreader index if installed locally."""
    env_p = os.environ.get("BG3_DATA_PATH", "").strip()
    candidates = [Path(env_p)] if env_p else []
    for drv in "CDEFG":
        candidates.extend(
            [
                Path(f"{drv}:/Program Files (x86)/Steam/steamapps/common/Baldurs Gate 3/Data"),
                Path(f"{drv}:/SteamLibrary/steamapps/common/Baldurs Gate 3/Data"),
                Path(f"{drv}:/GOG Games/Baldurs Gate 3/Data"),
            ]
        )
    for c in candidates:
        if c.exists() and (c / "Localization" / "Voice.pak").exists() and (c / "bg3dialogreader" / "bg3.db").exists():
            return c
    return None


def strip_bg3_markup(raw_text: str) -> str:
    s = html.unescape(raw_text or "")
    s = re.sub(r"<[^>]+>", "", s)
    s = s.strip()
    if s.startswith("*") and s.endswith("*") and len(s) > 2:
        s = s[1:-1].strip()
    return re.sub(r"\s+", " ", s).strip()


class BG3VoiceArchive:
    """
    Fast, read-only interface over Baldur's Gate 3's 128,207 voiced lines (`bg3.db`),
    Larian cinematic context notes, and LSPK v18 `Voice.pak` + `vgmstream-cli.exe` studio extraction.
    """

    def __init__(self, media_path: Path, bg3_data_dir: Path | None = None):
        self.media_path = media_path
        self.bg3_data_dir = bg3_data_dir or detect_bg3_data_dir()
        self.index_cache_file = media_path / "project" / "bg3_voice_pak_offsets.json"
        self.context_cache_file = media_path / "project" / "bg3_dialog_contexts.json"

    @property
    def available(self) -> bool:
        if not self.bg3_data_dir:
            return False
        return (
            (self.bg3_data_dir / "Localization" / "Voice.pak").exists()
            and (self.bg3_data_dir / "bg3dialogreader" / "bg3.db").exists()
            and (self.bg3_data_dir / "bg3dialogreader" / "vgmstream-cli.exe").exists()
        )

    def get_status(self) -> dict[str, Any]:
        if not self.available or not self.bg3_data_dir:
            return {"available": False, "characters": []}
        chars = [
            {
                "character_id": cid,
                "display_name": meta["display_name"],
                "gender": meta["gender"],
            }
            for cid, meta in BG3_CHARACTER_VOICE_PREFIXES.items()
        ]
        return {
            "available": True,
            "bg3_data_dir": str(self.bg3_data_dir),
            "presets": list(AFFECT_SEARCH_PRESETS.keys()),
            "characters": chars,
        }

    def _ensure_pak_index(self) -> dict[str, tuple[int, int, int, int]]:
        """Return map of wem_basename -> (offset, flags, disk_size, uncomp_size)."""
        global _PAK_INDEX_MEM
        with _ARCHIVE_LOCK:
            if _PAK_INDEX_MEM is not None:
                return _PAK_INDEX_MEM
            if self.index_cache_file.exists():
                try:
                    raw = json.loads(self.index_cache_file.read_text(encoding="utf-8"))
                    _PAK_INDEX_MEM = {k: (v[0], v[1], v[2], v[3]) for k, v in raw.items()}
                    return _PAK_INDEX_MEM
                except Exception:
                    pass

            if not self.bg3_data_dir:
                raise FileNotFoundError("BG3 Data directory not available.")
            import lz4.block

            vpak = self.bg3_data_dir / "Localization" / "Voice.pak"
            with vpak.open("rb") as f:
                hdr = f.read(36)
                magic, _ver, tbl_off, _tbl_sz = struct.unpack("<4sIQI", hdr[:20])
                if magic != b"LSPK":
                    raise RuntimeError(f"Unexpected Voice.pak magic: {magic!r}")
                f.seek(tbl_off)
                num_files, comp_sz = struct.unpack("<II", f.read(8))
                raw_tbl = lz4.block.decompress(f.read(comp_sz), uncompressed_size=num_files * 272)

            idx: dict[str, tuple[int, int, int, int]] = {}
            for i in range(num_files):
                base = i * 272
                rel_name = raw_tbl[base : base + 256].split(b"\x00", 1)[0].decode("utf-8", errors="ignore")
                bname = Path(rel_name).name
                off_lo, off_hi, _part, flags, disk_sz, uncomp_sz = struct.unpack(
                    "<IHBBII", raw_tbl[base + 256 : base + 272]
                )
                offset = off_lo | (off_hi << 32)
                idx[bname] = (offset, flags, disk_sz, uncomp_sz)

            self.index_cache_file.parent.mkdir(parents=True, exist_ok=True)
            self.index_cache_file.write_text(json.dumps(idx), encoding="utf-8")
            _PAK_INDEX_MEM = idx
            return idx

    def _ensure_context_map(self) -> dict[str, str]:
        """Extract Larian CinematicNodeContext / NodeContext notes from Companion & Camp HTML files."""
        global _CONTEXT_MAP_MEM
        with _ARCHIVE_LOCK:
            if _CONTEXT_MAP_MEM is not None:
                return _CONTEXT_MAP_MEM
            if self.context_cache_file.exists():
                try:
                    _CONTEXT_MAP_MEM = json.loads(self.context_cache_file.read_text(encoding="utf-8"))
                    return _CONTEXT_MAP_MEM
                except Exception:
                    pass

            ctx_map: dict[str, str] = {}
            if self.bg3_data_dir:
                html_root = self.bg3_data_dir / "bg3dialogreader" / "Dialogs"
                pat = re.compile(
                    r"<span class='dialog'>([^<]+)</span>\s*<span class='context' title='([^']+)'"
                )
                scan_dirs = [html_root / "Companions", html_root / "Camp"]
                for sd in scan_dirs:
                    if not sd.exists():
                        continue
                    for hp in sd.glob("*.html"):
                        htxt = hp.read_text(encoding="utf-8", errors="ignore")
                        for m in pat.finditer(htxt):
                            dlg = strip_bg3_markup(m.group(1))
                            note = html.unescape(m.group(2)).replace("\r", " ").replace("\n", " ").strip(" |")
                            if dlg and note and dlg not in ctx_map:
                                ctx_map[dlg] = note[:220]

                self.context_cache_file.parent.mkdir(parents=True, exist_ok=True)
                self.context_cache_file.write_text(
                    json.dumps(ctx_map, ensure_ascii=False), encoding="utf-8"
                )
            _CONTEXT_MAP_MEM = ctx_map
            return ctx_map

    def search_lines(
        self,
        character_id: str,
        query: str = "",
        affect_preset: str = "",
        min_words: int = 6,
        max_words: int = 34,
        limit: int = 40,
    ) -> list[dict[str, Any]]:
        if not self.available or not self.bg3_data_dir:
            return []
        meta = BG3_CHARACTER_VOICE_PREFIXES.get(character_id)
        if not meta:
            return []

        db_path = self.bg3_data_dir / "bg3dialogreader" / "bg3.db"
        ctx_map = self._ensure_context_map()
        pak_idx = self._ensure_pak_index()

        conn = sqlite3.connect(f"file:{db_path}?mode=ro", uri=True)
        cur = conn.cursor()

        v_clauses = " OR ".join("description LIKE ?" for _ in meta["v_prefixes"])
        params: list[Any] = [f"{vp}_%.wem" for vp in meta["v_prefixes"]]

        sql = f"SELECT uuid, name, description FROM tagsflags WHERE ({v_clauses})"
        q_clean = query.strip()
        if q_clean:
            sql += " AND name LIKE ?"
            params.append(f"%{q_clean}%")

        rows = cur.execute(sql, params).fetchall()
        conn.close()

        preset_kws = [k.lower() for k in AFFECT_SEARCH_PRESETS.get(affect_preset, [])]
        results: list[dict[str, Any]] = []
        seen_texts: set[str] = set()

        for uid, raw_name, wem_name in rows:
            if not raw_name or wem_name not in pak_idx:
                continue
            clean = strip_bg3_markup(raw_name)
            if not clean or clean.lower() in seen_texts:
                continue
            words = clean.split()
            if len(words) < min_words or len(words) > max_words:
                continue
            # Skip non-speech combat barks / spell incantations unless explicitly searched
            if not q_clean and any(
                clean.lower().startswith(bad)
                for bad in ("*grunt", "*cough", "*scream", "*laugh", "ignis", "ardet", "dolor", "tears!")
            ):
                continue

            ctx_note = ctx_map.get(clean, "")
            hay = f"{clean} {ctx_note}".lower()
            score = 0
            if preset_kws:
                hits = sum(1 for kw in preset_kws if kw in hay)
                if hits == 0:
                    continue
                score += hits * 10
            if ctx_note:
                score += 3
            # Prefer sweet-spot 10..24 word sentences (~4.5s - 9.5s) for Qwen3 cloning
            if 10 <= len(words) <= 24:
                score += 4

            seen_texts.add(clean.lower())
            disk_sz = pak_idx[wem_name][2]
            results.append(
                {
                    "uuid": uid,
                    "character_id": character_id,
                    "wem_filename": wem_name,
                    "transcript": clean,
                    "word_count": len(words),
                    "larian_context": ctx_note,
                    "approx_kb": round(disk_sz / 1024.0, 1),
                    "score": score,
                }
            )

        results.sort(key=lambda r: (-r["score"], abs(r["word_count"] - 16)))
        return results[:limit]

    def extract_wem_to_wav_24k(self, wem_filename: str, out_wav_path: Path) -> dict[str, Any]:
        """Extract a single .wem from Voice.pak and decode to clean 24kHz mono PCM_16 WAV."""
        if not self.available or not self.bg3_data_dir:
            raise FileNotFoundError("BG3 Voice.pak archive is not available.")
        import lz4.block

        pak_idx = self._ensure_pak_index()
        bname = Path(wem_filename).name
        if bname not in pak_idx:
            raise FileNotFoundError(f"{bname} not found in Voice.pak index.")

        offset, flags, disk_sz, uncomp_sz = pak_idx[bname]
        vpak = self.bg3_data_dir / "Localization" / "Voice.pak"
        vgm = self.bg3_data_dir / "bg3dialogreader" / "vgmstream-cli.exe"

        with vpak.open("rb") as f:
            f.seek(offset)
            chunk = f.read(disk_sz)
        if (flags & 0x0F) == 2:
            chunk = lz4.block.decompress(chunk, uncompressed_size=uncomp_sz)

        with tempfile.TemporaryDirectory() as td:
            td_p = Path(td)
            wem_p = td_p / bname
            raw_wav = td_p / "decoded.wav"
            wem_p.write_bytes(chunk)
            subprocess.run([str(vgm), "-o", str(raw_wav), str(wem_p)], check=True, capture_output=True)
            y, sr = librosa.load(str(raw_wav), sr=24000, mono=True)

        # Gentle leading/trailing studio dead-air trim with 60ms natural breath pad
        yt, _ = librosa.effects.trim(y, top_db=44)
        pad = np.zeros(int(0.06 * 24000), dtype=np.float32)
        y_clean = np.concatenate([pad, yt.astype(np.float32), pad])

        out_wav_path.parent.mkdir(parents=True, exist_ok=True)
        sf.write(str(out_wav_path), y_clean, 24000, subtype="PCM_16")

        dur = round(len(y_clean) / 24000.0, 2)
        f0_med = 0.0
        if len(yt) > 8000:
            f0 = librosa.yin(yt, fmin=65.0, fmax=480.0, sr=24000)
            voiced = f0[(f0 > 70.0) & (f0 < 450.0)]
            if len(voiced) >= 6:
                f0_med = round(float(np.median(voiced)), 1)

        rms_f = librosa.feature.rms(y=y_clean, frame_length=1024, hop_length=256)[0]
        p10_db = round(float(20.0 * np.log10(np.percentile(rms_f, 10) + 1e-9)), 1)
        return {
            "wav_path": str(out_wav_path),
            "duration_sec": dur,
            "f0_median_hz": f0_med,
            "p10_floor_db": p10_db,
        }

    def import_into_clip_bank(
        self,
        character_id: str,
        wem_filename: str,
        transcript: str,
        mood_tags: list[str] | None = None,
    ) -> dict[str, Any]:
        """Extract a BG3 line into MEDIA_PATH/voices/bg3_extracted/<char>/ and register it in ClipBank."""
        from app.audio.dsp import compute_waveform_peaks
        from app.voices.clip_bank import ClipBank

        bname = Path(wem_filename).stem
        safe_slug = re.sub(r"[^a-zA-Z0-9_-]+", "_", transcript[:36]).strip("_")
        out_rel = Path("voices") / "bg3_extracted" / character_id / f"{character_id}_{safe_slug}_{bname[-8:]}.wav"
        out_abs = self.media_path / out_rel
        stats = self.extract_wem_to_wav_24k(wem_filename, out_abs)
        out_abs.with_suffix(".txt").write_text(transcript.strip(), encoding="utf-8")

        data, _ = sf.read(str(out_abs), dtype="float32", always_2d=True)
        peaks = compute_waveform_peaks(np.mean(data, axis=1), bars=36)

        cb = ClipBank(self.media_path)
        rel_str = str(out_rel).replace("\\", "/")
        clip_id = hashlib.sha256(rel_str.encode("utf-8")).hexdigest()[:14]
        dur = stats["duration_sec"]
        ideal_len_bonus = 10.0 - min(10.0, abs(dur - 7.5))
        entry = {
            "clip_id": clip_id,
            "character_id": character_id,
            "label": f"[BG3] {transcript[:48]}",
            "filename": out_abs.name,
            "rel_media_path": rel_str,
            "source_folder": "bg3_voice_pak",
            "duration_sec": dur,
            "sample_rate": 24000,
            "transcript": transcript.strip(),
            "moods": mood_tags or ["conversational"],
            "f0_median_hz": stats["f0_median_hz"],
            "suitability_score": round(ideal_len_bonus + 6.5, 2),
            "peaks": peaks,
        }
        by_char = cb.load_or_scan(force_rescan=False)
        char_list = by_char.setdefault(character_id, [])
        existing_idx = next((i for i, c in enumerate(char_list) if c.get("clip_id") == clip_id), None)
        if existing_idx is not None:
            char_list[existing_idx] = entry
        else:
            char_list.append(entry)
        char_list.sort(key=lambda x: (-float(x.get("suitability_score", 0.0)), x.get("label", "")))
        payload = {
            "total_clips": sum(len(v) for v in by_char.values()),
            "character_count": len(by_char),
            "by_character": by_char,
        }
        cb.index_path.write_text(json.dumps(payload, indent=2, ensure_ascii=False), encoding="utf-8")
        return entry
