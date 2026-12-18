from __future__ import annotations

import hashlib
import re
from pathlib import Path
from typing import Any
from urllib.parse import quote

import numpy as np
import soundfile as sf

from app.audio.dsp import compute_waveform_peaks


def _extract_chapter_num_prefix(filename: str) -> str:
    """Map '0.0 - Front matter.md', '0.5 - Part I...', '01 - the Rendition.md' -> '00', '01', ..., '14'."""
    name = Path(filename).name.strip()
    if name.startswith(("0.0", "0.5", "00")):
        return "00"
    m = re.match(r"^(\d{1,2})\b", name)
    if m:
        return f"{int(m.group(1)):02d}"
    m2 = re.match(r"^(\d+)\.\d+\b", name)
    if m2:
        return f"{int(m2.group(1)):02d}"
    return ""


def find_chapter_media_folder(media_path: Path, filename: str) -> Path | None:
    scenes_root = media_path / "05_Scenes" / "Audiobook scripts - The Absolved"
    if not scenes_root.exists():
        return None
    prefix = _extract_chapter_num_prefix(filename)
    if not prefix:
        return None
    for child in sorted(scenes_root.iterdir()):
        if child.is_dir() and child.name.startswith(f"{prefix} "):
            return child
    return None


def sync_script_to_media_revised_dir(media_path: Path, filename: str, markdown_text: str) -> str | None:
    """Mirror clean UTF-8 script markdown into MEDIA_PATH/05_Scenes/.../*-revisedText [WIP]/."""
    folder = find_chapter_media_folder(media_path, filename)
    if not folder:
        return None
    rev_dirs = [d for d in sorted(folder.iterdir()) if d.is_dir() and "revisedtext" in d.name.lower()]
    if rev_dirs:
        target_dir = rev_dirs[0]
    else:
        prefix = _extract_chapter_num_prefix(filename)
        target_dir = folder / f"ch{int(prefix)}-audiobookScript-revisedText [WIP]"
        target_dir.mkdir(parents=True, exist_ok=True)
    out_file = target_dir / Path(filename).name
    out_file.write_text(markdown_text, encoding="utf-8")
    return str(out_file)


def _inspect_audio_asset(file_path: Path, media_path: Path, category: str) -> dict[str, Any]:
    rel = str(file_path.relative_to(media_path)).replace("\\", "/")
    asset_id = hashlib.sha256(rel.encode("utf-8")).hexdigest()[:14]
    dur = 0.0
    sr = 24000
    peaks: list[float] = [0.22] * 40
    try:
        info = sf.info(str(file_path))
        dur = round(float(info.duration), 2)
        sr = int(info.samplerate)
        if dur <= 240.0:
            data, _ = sf.read(str(file_path), dtype="float32", always_2d=True)
            mono = np.mean(data, axis=1)
            peaks = compute_waveform_peaks(mono, bars=40)
    except Exception:
        pass

    return {
        "asset_id": asset_id,
        "category": category,
        "label": file_path.stem,
        "filename": file_path.name,
        "rel_media_path": rel,
        "stream_url": f"/api/media/scene-asset?rel={quote(rel)}",
        "duration_sec": dur,
        "sample_rate": sr,
        "peaks": peaks,
    }


def list_chapter_audio_assets(media_path: Path, filename: str) -> dict[str, Any]:
    """
    Discover per-chapter EL-SFX, EL-musicalScore, and EL-fullCast audio files
    stored in MEDIA_PATH/05_Scenes/Audiobook scripts - The Absolved/<chapter>/.
    """
    folder = find_chapter_media_folder(media_path, filename)
    sfx: list[dict[str, Any]] = []
    musical_score: list[dict[str, Any]] = []
    legacy_full_cast: list[dict[str, Any]] = []

    if folder and folder.exists():
        for p in sorted(folder.rglob("*")):
            if not p.is_file() or p.suffix.lower() not in (".mp3", ".wav", ".flac", ".ogg"):
                continue
            parent_low = p.parent.name.lower()
            stem_low = p.stem.lower()
            if "el-sfx" in parent_low:
                sfx.append(_inspect_audio_asset(p, media_path, "sfx"))
            elif "musicalscore" in parent_low or "eternal lights" in stem_low:
                musical_score.append(_inspect_audio_asset(p, media_path, "score"))
            elif "fullcast" in parent_low:
                legacy_full_cast.append(_inspect_audio_asset(p, media_path, "legacy_full_cast"))

    return {
        "chapter_folder": folder.name if folder else None,
        "sfx": sfx,
        "musical_score": musical_score,
        "legacy_full_cast": legacy_full_cast,
    }
