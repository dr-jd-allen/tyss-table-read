from __future__ import annotations

import csv
import datetime as dt
import json
import re
import shutil
import subprocess
from collections import Counter
from pathlib import Path
from typing import Any

import numpy as np
import soundfile as sf

from app.audio.dsp import TARGET_SR
from app.audio.take_cache import slugify_chapter


MAX_BANDLAB_TRACKS = 15  # Keeps <= 15 dialogue/FX stems so Track 16 in BandLab is free for your Suno/Moises score!


def _safe_track_slug(name: str) -> str:
    return re.sub(r"[^A-Z0-9]+", "_", name.upper()).strip("_")


def export_bandlab_and_audacity_package(
    hydrated_chapter: dict[str, Any],
    media_path: Path,
    vault_path: Path,
    log_to_media_registry: bool = True,
) -> dict[str, Any]:
    """
    Assemble all rendered turns on a 24 kHz sample-accurate timeline honoring custom post_pause_ms
    and negative interruption overlaps, then write:
      1. 00:00.000-aligned WAV stems capped <= 15 tracks for BandLab (Narrator + Principals + MINOR_NPCS + FX_INTERNAL + FX_TELEPATHY)
      2. Individual trimmed clip WAVs + Audacity .lof (List of Files with exact offsets) + Audacity .labels.txt
      3. Dry composite WAV + MP3 reference master
      4. Appends a record line to VAULT_PATH/07_References/Media Registry.md
    """
    cache_dir = media_path / "cache"
    turns = [t for t in hydrated_chapter.get("turns", []) if t.get("active_take")]
    if not turns:
        raise ValueError("No synthesized audio takes found for this chapter yet. Render takes first.")

    ts = dt.datetime.now().strftime("%Y%m%d-%H%M%S")
    slug = slugify_chapter(hydrated_chapter["filename"])
    export_dir = media_path / "exports" / f"{slug}_{ts}"
    stems_dir = export_dir / "stems"
    clips_dir = export_dir / "clips"
    stems_dir.mkdir(parents=True, exist_ok=True)
    clips_dir.mkdir(parents=True, exist_ok=True)

    # Determine which dry dialogue speakers get dedicated principal tracks vs grouped into MINOR_NPCS
    # Reserve 1 track for NARRATOR, up to 2 tracks for FX_INTERNAL & FX_TELEPATHY if used, and 1 for MINOR_NPCS if overflow
    has_internal = any(t.get("bus") == "fx_internal" for t in turns)
    has_telepathy = any(t.get("bus") == "fx_telepathy" for t in turns)

    dialogue_speakers = [
        t["canonical_speaker"]
        for t in turns
        if t.get("bus", "dialogue") == "dialogue" and t["canonical_speaker"] != "NARRATOR"
    ]
    speaker_counts = Counter(dialogue_speakers)
    reserved_slots = 1 + (1 if has_internal else 0) + (1 if has_telepathy else 0)
    available_char_slots = MAX_BANDLAB_TRACKS - reserved_slots

    unique_chars = [spk for spk, _ in speaker_counts.most_common()]
    if len(unique_chars) <= available_char_slots:
        dedicated_chars = set(unique_chars)
        use_minor_group = False
    else:
        dedicated_chars = set(unique_chars[: max(1, available_char_slots - 1)])
        use_minor_group = True

    # Build ordered track key list
    track_order: list[str] = ["NARRATOR"]
    for spk in unique_chars:
        if spk in dedicated_chars:
            track_order.append(spk)
    if use_minor_group:
        track_order.append("MINOR_NPCS")
    if has_internal:
        track_order.append("FX_INTERNAL")
    if has_telepathy:
        track_order.append("FX_TELEPATHY")

    # First pass: load clip samples & compute sample-accurate start/end positions
    placements: list[dict[str, Any]] = []
    cursor_sample = 0
    max_sample = 0

    for seq_num, turn in enumerate(turns, start=1):
        take = turn["active_take"]
        src_wav = cache_dir / take["wav_filename"]
        samples, sr = sf.read(str(src_wav), dtype="float32", always_2d=False)
        if samples.ndim > 1:
            samples = np.mean(samples, axis=1).astype(np.float32)

        start_sample = max(0, cursor_sample)
        end_sample = start_sample + len(samples)
        max_sample = max(max_sample, end_sample)

        # Assign target stem track
        bus = turn.get("bus", "dialogue")
        spk = turn["canonical_speaker"]
        if bus == "fx_telepathy" and has_telepathy:
            target_track = "FX_TELEPATHY"
        elif bus == "fx_internal" and has_internal:
            target_track = "FX_INTERNAL"
        elif spk == "NARRATOR":
            target_track = "NARRATOR"
        elif spk in dedicated_chars:
            target_track = spk
        else:
            target_track = "MINOR_NPCS"

        clip_name = f"{seq_num:04d}_{_safe_track_slug(spk)}.wav"
        shutil.copy2(src_wav, clips_dir / clip_name)

        placements.append(
            {
                "seq": seq_num,
                "turn_index": turn["index"],
                "speaker": spk,
                "style": turn.get("style", ""),
                "bus": bus,
                "target_track": target_track,
                "clean_text": turn["clean_text"],
                "clip_rel": f"clips/{clip_name}",
                "start_sample": start_sample,
                "end_sample": end_sample,
                "start_sec": round(start_sample / float(TARGET_SR), 3),
                "end_sec": round(end_sample / float(TARGET_SR), 3),
                "samples": samples,
                "provider": take.get("provider", "local_kokoro"),
            }
        )

        # Advance cursor by post_pause_ms (allowing negative overlap down to -350ms for interruptions!)
        gap_ms = max(-350, int(turn.get("post_pause_ms", 420)))
        cursor_sample = end_sample + int(round((gap_ms / 1000.0) * TARGET_SR))

    total_samples = max_sample + int(0.5 * TARGET_SR)
    total_duration_sec = round(total_samples / float(TARGET_SR), 2)

    # Allocate 00:00.000 time-aligned stem buffers
    stem_buffers: dict[str, np.ndarray] = {
        trk: np.zeros(total_samples, dtype=np.float32) for trk in track_order
    }
    composite = np.zeros(total_samples, dtype=np.float32)

    for pl in placements:
        s0, s1 = pl["start_sample"], pl["end_sample"]
        arr = pl["samples"]
        stem_buffers[pl["target_track"]][s0:s1] += arr
        composite[s0:s1] += arr

    # Prevent overlap clipping on summed buffers
    composite = np.clip(composite, -0.98, 0.98)

    stem_files_written: list[dict[str, Any]] = []
    for idx_num, trk in enumerate(track_order, start=1):
        buf = np.clip(stem_buffers[trk], -0.98, 0.98)
        fname = f"{idx_num:02d}_{_safe_track_slug(trk)}.wav"
        fpath = stems_dir / fname
        sf.write(str(fpath), buf, TARGET_SR, format="WAV", subtype="PCM_16")
        stem_files_written.append(
            {
                "track_number": idx_num,
                "track_name": trk,
                "filename": f"stems/{fname}",
                "bytes": fpath.stat().st_size,
            }
        )

    # Write dry composite WAV + MP3
    comp_wav = export_dir / f"{slug}_DRY_COMPOSITE.wav"
    comp_mp3 = export_dir / f"{slug}_DRY_COMPOSITE.mp3"
    sf.write(str(comp_wav), composite, TARGET_SR, format="WAV", subtype="PCM_16")
    subprocess.run(
        ["ffmpeg", "-y", "-i", str(comp_wav), "-codec:a", "libmp3lame", "-qscale:a", "2", str(comp_mp3)],
        check=True,
        capture_output=True,
    )

    # Write Audacity .lof (List of Files — opens every clip non-destructively at its exact timestamp!)
    lof_path = export_dir / f"{slug}.lof"
    lof_lines = [f'file "{pl["clip_rel"]}" offset {pl["start_sec"]:.3f}' for pl in placements]
    lof_path.write_text("\n".join(lof_lines) + "\n", encoding="utf-8")

    # Write Audacity .labels.txt cue sheet (including frontmatter score markers if present)
    labels_path = export_dir / f"{slug}.labels.txt"
    label_rows: list[str] = []
    if hydrated_chapter.get("score"):
        sb = hydrated_chapter.get("score_begin") or "0.000"
        label_rows.append(f"0.000\t0.000\t[SCORE CUE: {hydrated_chapter['score']} ({sb})]")
    for pl in placements:
        snippet = pl["clean_text"][:72].replace("\t", " ").replace("\n", " ")
        bus_badge = f" [{pl['bus'].upper()}]" if pl["bus"] != "dialogue" else ""
        label_rows.append(f"{pl['start_sec']:.3f}\t{pl['end_sec']:.3f}\t{pl['speaker']}{bus_badge}: {snippet}")
    labels_path.write_text("\n".join(label_rows) + "\n", encoding="utf-8")

    # Write minor NPC cue CSV if grouped
    if use_minor_group:
        csv_path = export_dir / "minor_npcs_cue_sheet.csv"
        with open(csv_path, "w", newline="", encoding="utf-8") as cf:
            writer = csv.writer(cf)
            writer.writerow(["seq", "start_sec", "end_sec", "speaker", "style", "text"])
            for pl in placements:
                if pl["target_track"] == "MINOR_NPCS":
                    writer.writerow([pl["seq"], pl["start_sec"], pl["end_sec"], pl["speaker"], pl["style"], pl["clean_text"]])

    providers_used = sorted({pl["provider"] for pl in placements})
    manifest = {
        "chapter": hydrated_chapter["filename"],
        "slug": slug,
        "export_dir": str(export_dir),
        "export_folder_name": export_dir.name,
        "created_at": dt.datetime.now().isoformat(timespec="seconds"),
        "total_duration_sec": total_duration_sec,
        "turns_exported": len(placements),
        "bandlab_stem_count": len(stem_files_written),
        "stems": stem_files_written,
        "audacity_lof": f"{slug}.lof",
        "audacity_labels": f"{slug}.labels.txt",
        "composite_wav": comp_wav.name,
        "composite_mp3": comp_mp3.name,
        "providers_used": providers_used,
    }
    (export_dir / "export_manifest.json").write_text(json.dumps(manifest, indent=2), encoding="utf-8")

    if log_to_media_registry:
        _append_media_registry(vault_path, manifest)

    return manifest


def _append_media_registry(vault_path: Path, manifest: dict[str, Any]) -> None:
    """Append export record to VAULT_PATH/07_References/Media Registry.md per CLAUDE.md Rule 10c."""
    ref_dir = vault_path / "07_References"
    ref_dir.mkdir(parents=True, exist_ok=True)
    reg_file = ref_dir / "Media Registry.md"
    if not reg_file.exists():
        reg_file.write_text(
            "---\ntype: reference\ntags: [media, registry, audiobook]\n---\n\n"
            "# Media Registry\n\n"
            "| Date | Chapter | Duration | Stems | Engines | External Path |\n"
            "|---|---|---|---|---|---|\n",
            encoding="utf-8",
        )
    row = (
        f"| {manifest['created_at'][:10]} | `{manifest['chapter']}` | "
        f"`{manifest['total_duration_sec']}s` | `{manifest['bandlab_stem_count']} tracks` | "
        f"`{', '.join(manifest['providers_used'])}` | `{manifest['export_dir']}` |\n"
    )
    with open(reg_file, "a", encoding="utf-8") as f:
        f.write(row)
