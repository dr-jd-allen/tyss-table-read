from __future__ import annotations

import csv
import datetime as dt
import json
import re
import shutil
import subprocess
from pathlib import Path
from typing import Any

import librosa
import numpy as np
import soundfile as sf

from app.audio.dsp import (
    TARGET_SR,
    apply_dialogue_ducking_to_score,
    apply_fx_internal_stereo,
    apply_fx_telepathy_stereo,
    prepare_clip_stereo,
)
from app.audio.take_cache import slugify_chapter
from app.audio.timeline_engine import TimelineEngine


def _safe_track_slug(name: str) -> str:
    return re.sub(r"[^A-Z0-9]+", "_", name.upper()).strip("_")


def _load_clip_audio(media_path: Path, clip: dict[str, Any]) -> tuple[np.ndarray, int]:
    rel = clip.get("rel_media_path") or f"cache/{clip['wav_filename']}"
    fpath = (media_path / rel).resolve()
    if not fpath.exists():
        alt = (media_path / "cache" / Path(clip.get("wav_filename", "")).name).resolve()
        if alt.exists():
            fpath = alt
        else:
            return np.zeros((int(0.1 * TARGET_SR), 2), dtype=np.float32), TARGET_SR

    try:
        data, sr = sf.read(str(fpath), dtype="float32", always_2d=True)
        return data, int(sr)
    except Exception:
        y, sr = librosa.load(str(fpath), sr=TARGET_SR, mono=False)
        if y.ndim == 1:
            return np.stack([y, y], axis=1).astype(np.float32), int(sr)
        return y.T.astype(np.float32), int(sr)


def export_bandlab_and_audacity_package(
    hydrated_chapter: dict[str, Any],
    media_path: Path,
    vault_path: Path,
    log_to_media_registry: bool = True,
    timeline_override: dict[str, Any] | None = None,
) -> dict[str, Any]:
    """
    Sample-accurate Studio DAW Master & Stem Exporter:
    Honors the chapter's Multi-Track DAW Timeline (exact user clip drag offsets, trims, fades,
    clip gains, per-track fader dB, stereo pan, mute/solo, wet FX_INTERNAL / FX_TELEPATHY presets,
    SFX cues, and dialogue-ducked Musical Score), writing:
      1. Finished Stereo Master Mix (<slug>_MASTER_MIX.wav + .mp3)
      2. Dry Dialogue Reference Composite (<slug>_DRY_COMPOSITE.wav + .mp3)
      3. 00:00.000-aligned BandLab Stems (<= 16 tracks including SFX & SCORE when populated)
      4. Trimmed clip WAVs + Audacity .lof (exact dragged start_sec offsets) + .labels.txt
      5. Appends an export row to VAULT_PATH/07_References/Media Registry.md
    """
    tl_engine = TimelineEngine(media_path)
    timeline = timeline_override or tl_engine.sync_from_hydrated_chapter(hydrated_chapter, reset_positions=False)

    tracks = timeline.get("tracks", [])
    clips = timeline.get("clips", [])
    voice_clips = [c for c in clips if c.get("kind") == "voice"]
    if not voice_clips:
        raise ValueError("No synthesized voice clips found on this chapter's timeline yet. Render takes first.")

    ts = dt.datetime.now().strftime("%Y%m%d-%H%M%S")
    slug = slugify_chapter(hydrated_chapter["filename"])
    export_dir = media_path / "exports" / f"{slug}_{ts}"
    stems_dir = export_dir / "stems"
    clips_dir = export_dir / "clips"
    stems_dir.mkdir(parents=True, exist_ok=True)
    clips_dir.mkdir(parents=True, exist_ok=True)

    track_by_id = {tr["id"]: tr for tr in tracks}
    any_solo = any(bool(tr.get("solo")) for tr in tracks)

    def _is_track_audible(tr: dict[str, Any]) -> bool:
        if tr.get("mute"):
            return False
        if any_solo and not tr.get("solo"):
            return False
        return True

    # Determine total sample length including FX reverb/echo tails
    max_end_sec = max(
        (float(c.get("start_sec", 0.0)) + float(c.get("duration_sec", 0.5)) for c in clips),
        default=1.0,
    )
    total_samples = int(round((max_end_sec + 1.0) * TARGET_SR))
    total_duration_sec = round(total_samples / float(TARGET_SR), 2)

    # Allocate stereo buffers per track
    track_buffers: dict[str, np.ndarray] = {
        tr["id"]: np.zeros((total_samples, 2), dtype=np.float32) for tr in tracks
    }
    dry_dialogue = np.zeros((total_samples, 2), dtype=np.float32)

    lof_entries: list[str] = []
    label_rows: list[str] = []
    minor_npc_rows: list[list[Any]] = []
    providers_used: set[str] = set()

    # Sort clips chronologically for clean numbering in clips/ & .lof
    sorted_clips = sorted(clips, key=lambda x: (float(x.get("start_sec", 0.0)), x.get("turn_index") or 9999))

    for seq_num, clip in enumerate(sorted_clips, start=1):
        tid = clip.get("track_id", "NARRATOR")
        tr = track_by_id.get(tid)
        if not tr:
            continue

        raw_audio, orig_sr = _load_clip_audio(media_path, clip)
        clip_stereo = prepare_clip_stereo(
            raw_samples=raw_audio,
            orig_sr=orig_sr,
            target_sr=TARGET_SR,
            trim_start_sec=float(clip.get("trim_start_sec", 0.0)),
            trim_end_sec=float(clip.get("trim_end_sec", 0.0)),
            gain_db=float(clip.get("gain_db", 0.0)),
            fade_in_ms=float(clip.get("fade_in_ms", 10.0)),
            fade_out_ms=float(clip.get("fade_out_ms", 14.0)),
            pan=float(tr.get("pan", 0.0)),
        )

        s0 = max(0, int(round(float(clip.get("start_sec", 0.0)) * TARGET_SR)))
        s1 = min(total_samples, s0 + len(clip_stereo))
        seg_len = max(0, s1 - s0)
        if seg_len <= 0:
            continue

        track_buffers[tid][s0:s1] += clip_stereo[:seg_len]

        if clip.get("kind") == "voice":
            providers_used.add(str(clip.get("provider") or "qwen_clone"))
            if _is_track_audible(tr):
                dry_dialogue[s0:s1] += clip_stereo[:seg_len]

            spk_slug = _safe_track_slug(clip.get("speaker") or tid)
            clip_wav_name = f"{seq_num:04d}_{spk_slug}.wav"
            sf.write(str(clips_dir / clip_wav_name), clip_stereo[:seg_len], TARGET_SR, format="WAV", subtype="PCM_16")
            lof_entries.append(f'file "clips/{clip_wav_name}" offset {float(clip.get("start_sec", 0.0)):.3f}')

            end_sec = round(s1 / float(TARGET_SR), 3)
            snippet = str(clip.get("clean_text", ""))[:72].replace("\t", " ").replace("\n", " ")
            bus_badge = f" [{clip.get('bus', '').upper()}]" if clip.get("bus") not in ("dialogue", "", None) else ""
            label_rows.append(
                f"{float(clip.get('start_sec', 0.0)):.3f}\t{end_sec:.3f}\t{clip.get('speaker', tid)}{bus_badge}: {snippet}"
            )
            if tid == "MINOR_NPCS":
                minor_npc_rows.append(
                    [
                        seq_num,
                        round(float(clip.get("start_sec", 0.0)), 3),
                        end_sec,
                        clip.get("speaker", ""),
                        clip.get("style", ""),
                        clip.get("clean_text", ""),
                    ]
                )
        else:
            # Also export trimmed SFX / Score cue into clips/ so Audacity .lof opens the complete mix!
            cue_slug = _safe_track_slug(clip.get("label") or tid)[:28]
            clip_wav_name = f"{seq_num:04d}_{tid}_{cue_slug}.wav"
            sf.write(str(clips_dir / clip_wav_name), clip_stereo[:seg_len], TARGET_SR, format="WAV", subtype="PCM_16")
            lof_entries.append(f'file "clips/{clip_wav_name}" offset {float(clip.get("start_sec", 0.0)):.3f}')
            end_sec = round(s1 / float(TARGET_SR), 3)
            label_rows.append(
                f"{float(clip.get('start_sec', 0.0)):.3f}\t{end_sec:.3f}\t[{tid}] {clip.get('label', '')}"
            )

    # Apply per-track FX presets & track volume dB, then sum Master Mix (with dialogue sidechain ducking on SCORE)
    dialogue_and_fx_sum = np.zeros((total_samples, 2), dtype=np.float32)
    processed_stems: dict[str, np.ndarray] = {}

    for tr in tracks:
        tid = tr["id"]
        buf = track_buffers[tid]
        if float(np.max(np.abs(buf))) <= 1e-6:
            continue

        fx_preset = tr.get("fx_preset", "dry")
        if fx_preset == "internal_thought":
            fx_out = apply_fx_internal_stereo(buf, TARGET_SR)
            buf = fx_out[:total_samples]
        elif fx_preset == "telepathy_psychic":
            fx_out = apply_fx_telepathy_stereo(buf, TARGET_SR)
            buf = fx_out[:total_samples]

        vol_lin = 10.0 ** (float(tr.get("volume_db", 0.0)) / 20.0)
        buf = (buf * vol_lin).astype(np.float32)
        processed_stems[tid] = buf

        if tr.get("kind") in ("dialogue", "fx") and _is_track_audible(tr):
            dialogue_and_fx_sum += buf

    # Apply smooth dialogue ducking to any SCORE track with duck_under_dialogue=True
    master_mix = np.zeros((total_samples, 2), dtype=np.float32)
    stem_files_written: list[dict[str, Any]] = []
    track_num = 0

    for tr in tracks:
        tid = tr["id"]
        if tid not in processed_stems:
            continue
        buf = processed_stems[tid]
        if tr.get("kind") == "score" and tr.get("duck_under_dialogue", True):
            buf = apply_dialogue_ducking_to_score(buf, dialogue_and_fx_sum, TARGET_SR, duck_db=-7.5)
            processed_stems[tid] = buf

        if _is_track_audible(tr):
            master_mix += buf

        track_num += 1
        clipped_stem = np.clip(buf, -0.98, 0.98)
        fname = f"{track_num:02d}_{_safe_track_slug(tid)}.wav"
        fpath = stems_dir / fname
        sf.write(str(fpath), clipped_stem, TARGET_SR, format="WAV", subtype="PCM_16")
        stem_files_written.append(
            {
                "track_number": track_num,
                "track_name": tid,
                "filename": f"stems/{fname}",
                "bytes": fpath.stat().st_size,
            }
        )

    # Soft ceiling limiter on Master Mix & Dry Dialogue Composite
    master_mix = np.tanh(master_mix * 1.02) * 0.96
    dry_dialogue = np.clip(dry_dialogue, -0.98, 0.98)

    master_wav = export_dir / f"{slug}_MASTER_MIX.wav"
    master_mp3 = export_dir / f"{slug}_MASTER_MIX.mp3"
    sf.write(str(master_wav), master_mix.astype(np.float32), TARGET_SR, format="WAV", subtype="PCM_16")
    subprocess.run(
        ["ffmpeg", "-y", "-i", str(master_wav), "-codec:a", "libmp3lame", "-qscale:a", "2", str(master_mp3)],
        check=True,
        capture_output=True,
    )

    comp_wav = export_dir / f"{slug}_DRY_COMPOSITE.wav"
    comp_mp3 = export_dir / f"{slug}_DRY_COMPOSITE.mp3"
    sf.write(str(comp_wav), dry_dialogue.astype(np.float32), TARGET_SR, format="WAV", subtype="PCM_16")
    subprocess.run(
        ["ffmpeg", "-y", "-i", str(comp_wav), "-codec:a", "libmp3lame", "-qscale:a", "2", str(comp_mp3)],
        check=True,
        capture_output=True,
    )

    lof_path = export_dir / f"{slug}.lof"
    lof_path.write_text("\n".join(lof_entries) + "\n", encoding="utf-8")

    labels_path = export_dir / f"{slug}.labels.txt"
    labels_path.write_text("\n".join(label_rows) + "\n", encoding="utf-8")

    if minor_npc_rows:
        csv_path = export_dir / "minor_npcs_cue_sheet.csv"
        with open(csv_path, "w", newline="", encoding="utf-8") as cf:
            writer = csv.writer(cf)
            writer.writerow(["seq", "start_sec", "end_sec", "speaker", "style", "text"])
            writer.writerows(minor_npc_rows)

    manifest = {
        "chapter": hydrated_chapter["filename"],
        "slug": slug,
        "export_dir": str(export_dir),
        "export_folder_name": export_dir.name,
        "created_at": dt.datetime.now().isoformat(timespec="seconds"),
        "total_duration_sec": total_duration_sec,
        "turns_exported": len(voice_clips),
        "clips_exported": len(sorted_clips),
        "bandlab_stem_count": len(stem_files_written),
        "stems": stem_files_written,
        "audacity_lof": f"{slug}.lof",
        "audacity_labels": f"{slug}.labels.txt",
        "master_wav": master_wav.name,
        "master_mp3": master_mp3.name,
        "composite_wav": comp_wav.name,
        "composite_mp3": comp_mp3.name,
        "providers_used": sorted(providers_used),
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
