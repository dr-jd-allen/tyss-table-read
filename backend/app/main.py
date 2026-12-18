from __future__ import annotations

import base64
import io
import json
import time
import zipfile
from pathlib import Path
from typing import Any

from fastapi import FastAPI, File, HTTPException, Query, UploadFile
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse, StreamingResponse
from pydantic import BaseModel

from app.affect.experiment_store import ExperimentStore
from app.affect.prototypes import hydrate_pilot_prototypes
from app.affect.routing import RoutingPolicyConfig, RoutingPolicyStore, resolve_qwen_conditioning_rule
from app.director.director_engine import (
    DirectorScriptStore,
    bounce_director_script_mix,
    build_pitch_filtered_qwen_centroids,
    generate_director_script_from_prose,
    recompute_director_telemetry,
    synthesize_and_assemble_director_script,
    synthesize_director_utterance,
)
from app.audio.chapter_assets import list_chapter_audio_assets, sync_script_to_media_revised_dir
from app.audio.exporter import export_bandlab_and_audacity_package
from app.audio.take_cache import TakeStore, compute_take_cache_key
from app.audio.timeline_engine import TimelineEngine
from app.config import RuntimeConfigOverrides, load_effective_settings, save_runtime_overrides
from app.parser.interjection_ledger import InterjectionLedgerStore
from app.parser.prose_adapter import convert_prose_to_script, split_prose_into_panels
from app.parser.script_md import (
    compute_turn_hash,
    detect_note_kind,
    is_frontmatter_or_prelude,
    parse_frontmatter,
    parse_script_markdown,
    serialize_turns_to_markdown,
)
from app.director.literary_editor import audit_chapter_repetition_and_echoes, propose_llm_ear_first_revisions
from app.voices.bg3_archive import BG3VoiceArchive
from app.voices.cast_registry import CastRegistry
from app.voices.clip_bank import ClipBank
from app.voices.lexicon import PronunciationLexicon
from app.voices.providers.elevenlabs_tts import ELEVENLABS_MODELS, list_elevenlabs_voices
from app.voices.providers.gemini_tts import GEMINI_MODELS, GEMINI_PREBUILT_VOICES, create_gemini_designed_voice
from app.voices.providers.local_tts import list_kokoro_voices
from app.voices.providers.openai_tts import OPENAI_MODELS, OPENAI_VOICES, check_openai_key_status
from app.voices.providers.qwen_gpu_tts import create_local_qwen_designed_anchor, is_qwen_gpu_available
from app.voices.providers.router import resolve_effective_voice_id, synthesize_turn


app = FastAPI(
    title="YTSS Full-Cast Table-Read Studio v2 API",
    version="2.0.0",
)

app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)


def _ctx() -> tuple[dict[str, Any], Path, Path, CastRegistry, PronunciationLexicon, TakeStore]:
    settings = load_effective_settings()
    vault = Path(settings["vault_path"])
    media = Path(settings["media_path"])
    cast = CastRegistry(vault, media)
    lexicon = PronunciationLexicon(media)
    store = TakeStore(media)
    return settings, vault, media, cast, lexicon, store


def _find_audiobook_scripts_dir(vault: Path) -> Path:
    scenes_dir = vault / "05_Scenes"
    if scenes_dir.exists():
        for child in sorted(scenes_dir.iterdir()):
            if child.is_dir() and child.name.lower().startswith("audiobook scripts"):
                return child
    target = scenes_dir / "Audiobook scripts - The Absolved"
    target.mkdir(parents=True, exist_ok=True)
    return target


def _find_novel_prose_dir(vault: Path) -> Path | None:
    scenes_dir = vault / "05_Scenes"
    if scenes_dir.exists():
        for child in sorted(scenes_dir.iterdir()):
            if child.is_dir() and child.name.lower().startswith("novel"):
                return child
    return None


@app.get("/api/health")
def health() -> dict[str, Any]:
    settings, vault, media, _, _, _ = _ctx()
    q_gpu = is_qwen_gpu_available()
    cb = ClipBank(media).load_or_scan(force_rescan=False)
    oai_status = check_openai_key_status(settings.get("openai_api_key", ""))
    return {
        "status": "ok",
        "version": "2.0.0",
        "vault_path": str(vault),
        "vault_exists": vault.exists(),
        "media_path": str(media),
        "qwen_gpu": q_gpu,
        "clip_bank": {
            "character_count": len(cb),
            "total_clips": sum(len(v) for v in cb.values()),
        },
        "providers_configured": {
            "qwen_clone": bool(q_gpu.get("available")),
            "qwen_voicedesign": bool(q_gpu.get("available")),
            "local_kokoro": True,
            "gemini_tts": bool(settings.get("gemini_api_key")),
            "openai_tts": oai_status == "valid",
            "openai_key_is_admin": oai_status in ("admin_only", "invalid"),
            "openai_key_status": oai_status,
            "anthropic_llm": bool(settings.get("anthropic_api_key")),
            "elevenlabs_tts": bool(settings.get("elevenlabs_api_key")),
            "local_gpu_http": bool(settings.get("local_tts_http_url") or settings.get("local_clone_http_url")),
        },
        "voice_catalogs": {
            "local_kokoro": list_kokoro_voices(media),
            "gemini_tts": GEMINI_PREBUILT_VOICES,
            "openai_tts": OPENAI_VOICES,
            "elevenlabs_tts": list_elevenlabs_voices(settings.get("elevenlabs_api_key", "")),
        },
    }


@app.get("/api/settings")
def get_settings() -> dict[str, Any]:
    s = load_effective_settings()
    oai_status = check_openai_key_status(s["openai_api_key"])
    return {
        "vault_path": s["vault_path"],
        "media_path": s["media_path"],
        "has_gemini_api_key": bool(s["gemini_api_key"]),
        "has_anthropic_api_key": bool(s["anthropic_api_key"]),
        "has_openai_api_key": oai_status == "valid",
        "openai_key_is_admin": oai_status in ("admin_only", "invalid"),
        "openai_key_status": oai_status,
        "has_elevenlabs_api_key": bool(s["elevenlabs_api_key"]),
        "local_tts_http_url": s["local_tts_http_url"],
        "local_clone_http_url": s["local_clone_http_url"],
        "local_llm_base_url": s["local_llm_base_url"],
        "local_llm_model": s["local_llm_model"],
    }


@app.post("/api/settings")
def update_settings(payload: RuntimeConfigOverrides) -> dict[str, Any]:
    try:
        save_runtime_overrides(payload)
        return get_settings()
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc


@app.get("/api/vault/chapters")
def list_vault_chapters() -> dict[str, Any]:
    _, vault, media, cast, _, store = _ctx()
    if not vault.exists():
        return {"chapters": [], "archived_frontmatter": [], "vault_exists": False}

    scripts_dir = _find_audiobook_scripts_dir(vault)
    novel_dir = _find_novel_prose_dir(vault)
    ledger_store = InterjectionLedgerStore(media)

    candidates: dict[str, Path] = {}
    if novel_dir and novel_dir.exists():
        for p in sorted(novel_dir.glob("*.md")):
            candidates[p.name] = p

    vtt_files: list[Path] = []
    if scripts_dir.exists():
        for p in sorted(scripts_dir.rglob("*.md")):
            if p.parent != scripts_dir:
                vtt_files.append(p)
                continue
            raw = p.read_text(encoding="utf-8", errors="ignore")
            k = detect_note_kind(raw, p.name)
            if k in ("script", "webvtt") or p.name not in candidates:
                candidates[p.name] = p

    if not candidates:
        for p in sorted(vault.glob("*.md")):
            if p.name not in ("CLAUDE.md", "AGENTS.md", "Home.md", "Character Index.md"):
                candidates[p.name] = p

    chapters: list[dict[str, Any]] = []
    archived: list[dict[str, Any]] = []

    all_paths = list(candidates.values()) + vtt_files
    for p in all_paths:
        raw = p.read_text(encoding="utf-8", errors="ignore")
        meta, body = parse_frontmatter(raw)
        kind = detect_note_kind(raw, p.name)
        is_arch = is_frontmatter_or_prelude(meta, p.name)
        rel_path = str(p.relative_to(vault))

        turn_count = 0
        rendered_count = 0
        speakers: list[str] = []
        interjection_count = 0
        if kind in ("script", "webvtt"):
            parsed = parse_script_markdown(raw, p.name)
            hydrated = store.attach_state_to_parsed_chapter(parsed, cast, scratch_mode=False)
            turn_count = hydrated["turn_count"]
            rendered_count = hydrated["rendered_count"]
            speakers = hydrated["speakers"]
            lp = ledger_store.ledger_path(p.name)
            if lp.exists():
                try:
                    interjection_count = len(json.loads(lp.read_text(encoding="utf-8")).get("items", []))
                except Exception:
                    interjection_count = 0

        item = {
            "filename": p.name,
            "rel_path": rel_path,
            "title": meta.get("title") or p.stem,
            "chapter_number": meta.get("chapter_number"),
            "order": meta.get("order", 999),
            "status": meta.get("status", "draft"),
            "pov": meta.get("pov", ""),
            "words": meta.get("words") or len(body.split()),
            "kind": kind,
            "is_frontmatter_archived": is_arch,
            "turn_count": turn_count,
            "rendered_count": rendered_count,
            "interjection_count": interjection_count,
            "speakers": speakers,
        }
        if is_arch:
            archived.append(item)
        else:
            chapters.append(item)

    def _sort_key(x: dict[str, Any]) -> tuple[float, str]:
        try:
            return (float(x.get("order") or x.get("chapter_number") or 999), x["filename"])
        except (TypeError, ValueError):
            return (999.0, x["filename"])

    chapters.sort(key=_sort_key)
    archived.sort(key=_sort_key)
    return {"chapters": chapters, "archived_frontmatter": archived, "vault_exists": True}


class LoadChapterReq(BaseModel):
    rel_path: str
    scratch_mode: bool = False


@app.post("/api/chapters/load")
def load_chapter(req: LoadChapterReq) -> dict[str, Any]:
    _, vault, media, cast, _, store = _ctx()
    target = (vault / req.rel_path).resolve()
    if not target.exists():
        raise HTTPException(status_code=404, detail=f"Note not found: {req.rel_path}")

    raw = target.read_text(encoding="utf-8", errors="ignore")
    kind = detect_note_kind(raw, target.name)
    assets = list_chapter_audio_assets(media, target.name)

    if kind == "prose":
        meta, panels = split_prose_into_panels(raw)
        return {
            "filename": target.name,
            "rel_path": req.rel_path,
            "kind": "prose",
            "title": meta.get("title") or target.stem,
            "chapter_number": meta.get("chapter_number"),
            "pov": meta.get("pov"),
            "frontmatter": meta,
            "panels": panels,
            "raw_prose": raw,
            "chapter_assets": assets,
        }

    parsed = parse_script_markdown(raw, target.name)
    hydrated = store.attach_state_to_parsed_chapter(parsed, cast, scratch_mode=req.scratch_mode)
    hydrated["rel_path"] = req.rel_path
    hydrated["chapter_assets"] = assets
    ledger = InterjectionLedgerStore(media).load_or_build_for_script(hydrated)
    hydrated["ledger"] = ledger
    hydrated["timeline"] = TimelineEngine(media).sync_from_hydrated_chapter(hydrated, reset_positions=False)
    return hydrated


class ConvertProseReq(BaseModel):
    rel_path: str
    llm_backend: str = "smart_rule_engine"
    trim_bare_attributions: bool = True
    save_to_vault: bool = True
    scratch_mode: bool = False


@app.post("/api/chapters/convert-prose")
async def api_convert_prose(req: ConvertProseReq) -> dict[str, Any]:
    settings, vault, media, cast, _, store = _ctx()
    target = (vault / req.rel_path).resolve()
    if not target.exists():
        raise HTTPException(status_code=404, detail=f"Prose chapter not found: {req.rel_path}")

    # Default 'auto' to zero-cost deterministic YTSS Ear-First Engine so cloud keys are never spent unprompted
    chosen_backend = "smart_rule_engine" if req.llm_backend == "auto" else req.llm_backend

    raw = target.read_text(encoding="utf-8", errors="ignore")
    result = await convert_prose_to_script(
        raw_md=raw,
        filename=target.name,
        vault_path=vault,
        settings=settings,
        llm_backend=chosen_backend,
        trim_bare_attributions=req.trim_bare_attributions,
    )

    saved_rel_path = req.rel_path
    if req.save_to_vault:
        scripts_dir = _find_audiobook_scripts_dir(vault)
        out_path = scripts_dir / target.name
        out_path.write_text(result["adapted_markdown"], encoding="utf-8")
        sync_script_to_media_revised_dir(media, target.name, result["adapted_markdown"])
        saved_rel_path = str(out_path.relative_to(vault))

    hydrated = store.attach_state_to_parsed_chapter(result, cast, scratch_mode=req.scratch_mode)
    hydrated["rel_path"] = saved_rel_path
    hydrated["adapted_markdown"] = result["adapted_markdown"]
    hydrated["engine_used"] = result.get("engine_used", "smart_rule_engine")
    hydrated["chapter_assets"] = list_chapter_audio_assets(media, target.name)
    hydrated["ledger"] = InterjectionLedgerStore(media).load_or_build_for_script(hydrated)
    hydrated["timeline"] = TimelineEngine(media).sync_from_hydrated_chapter(hydrated, reset_positions=False)
    if result.get("llm_fallback_notice"):
        hydrated["llm_fallback_notice"] = result["llm_fallback_notice"]
    return hydrated


class SaveScriptReq(BaseModel):
    filename: str
    frontmatter: dict[str, Any]
    turns: list[dict[str, Any]]
    scratch_mode: bool = False


@app.post("/api/chapters/save-script")
def api_save_script(req: SaveScriptReq) -> dict[str, Any]:
    _, vault, media, cast, _, store = _ctx()
    scripts_dir = _find_audiobook_scripts_dir(vault)
    out_path = scripts_dir / Path(req.filename).name
    md_out = serialize_turns_to_markdown(req.frontmatter, req.turns)
    out_path.write_text(md_out, encoding="utf-8")
    sync_script_to_media_revised_dir(media, out_path.name, md_out)
    parsed = parse_script_markdown(md_out, out_path.name)
    hydrated = store.attach_state_to_parsed_chapter(parsed, cast, scratch_mode=req.scratch_mode)
    hydrated["rel_path"] = str(out_path.relative_to(vault))
    hydrated["chapter_assets"] = list_chapter_audio_assets(media, out_path.name)
    hydrated["ledger"] = InterjectionLedgerStore(media).load_or_build_for_script(hydrated)
    hydrated["timeline"] = TimelineEngine(media).sync_from_hydrated_chapter(hydrated, reset_positions=False)
    return hydrated


class LedgerDecisionReq(BaseModel):
    filename: str
    frontmatter: dict[str, Any]
    turns: list[dict[str, Any]]
    item_id: str
    action: str  # keep_narrator | strip_merge | strip_split | fold_style
    edited_narrator_text: str | None = None
    folded_style_cue: str | None = None
    save_to_vault: bool = False
    scratch_mode: bool = False


@app.post("/api/chapters/ledger/apply")
def api_apply_ledger_decision(req: LedgerDecisionReq) -> dict[str, Any]:
    _, vault, media, cast, _, store = _ctx()
    ledger_store = InterjectionLedgerStore(media)
    try:
        updated_turns, updated_ledger = ledger_store.apply_decision_to_turns(
            filename=req.filename,
            turns=req.turns,
            item_id=req.item_id,
            new_action=req.action,
            edited_narrator_text=req.edited_narrator_text,
            folded_style_cue=req.folded_style_cue,
        )
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc

    md_out = serialize_turns_to_markdown(req.frontmatter, updated_turns)
    scripts_dir = _find_audiobook_scripts_dir(vault)
    out_path = scripts_dir / Path(req.filename).name
    if req.save_to_vault:
        out_path.write_text(md_out, encoding="utf-8")
        sync_script_to_media_revised_dir(media, out_path.name, md_out)

    parsed = parse_script_markdown(md_out, out_path.name)
    hydrated = store.attach_state_to_parsed_chapter(parsed, cast, scratch_mode=req.scratch_mode)
    hydrated["rel_path"] = str(out_path.relative_to(vault))
    hydrated["chapter_assets"] = list_chapter_audio_assets(media, out_path.name)
    hydrated["ledger"] = updated_ledger
    hydrated["timeline"] = TimelineEngine(media).sync_from_hydrated_chapter(hydrated, reset_positions=False)
    return hydrated


class MutateTurnsReq(BaseModel):
    filename: str
    frontmatter: dict[str, Any]
    turns: list[dict[str, Any]]
    operation: str  # insert_above | insert_below | split_turn | merge_next | delete_turn
    turn_index: int
    split_char_offset: int | None = None
    speaker: str | None = None
    scratch_mode: bool = False


@app.post("/api/chapters/turns/mutate")
def api_mutate_turns(req: MutateTurnsReq) -> dict[str, Any]:
    _, vault, media, cast, _, store = _ctx()
    turns = [dict(t) for t in req.turns]
    idx = req.turn_index
    if idx < 0 or idx >= len(turns):
        raise HTTPException(status_code=400, detail="Invalid turn_index.")

    if req.operation in ("insert_above", "insert_below"):
        spk = (req.speaker or turns[idx].get("speaker") or "NARRATOR").upper()
        style_str = "narrative, measured" if spk == "NARRATOR" else "natural, in-character"
        txt = "New line."
        chash = compute_turn_hash(spk, txt, style_str)
        new_turn = {
            "index": idx,
            "turn_id": f"t{idx:04d}_{chash[:8]}",
            "content_hash": chash,
            "speaker": spk,
            "raw_speaker": spk,
            "style": style_str,
            "spoken_with_tags": txt,
            "clean_text": txt,
            "post_pause_ms": 420,
            "bus": "dialogue",
            "is_interruption": False,
            "is_heading": False,
            "raw_markdown": f"**{spk}**: [{style_str}] {txt}",
        }
        ins_pos = idx if req.operation == "insert_above" else idx + 1
        turns.insert(ins_pos, new_turn)

    elif req.operation == "split_turn":
        cur = turns[idx]
        full_txt = (cur.get("clean_text") or "").strip()
        offset = req.split_char_offset
        if offset is None or offset <= 2 or offset >= len(full_txt) - 2:
            # Find nearest sentence boundary near midpoint
            mid = len(full_txt) // 2
            best_pos = None
            for pos_m in range(max(4, mid - 80), min(len(full_txt) - 4, mid + 80)):
                if full_txt[pos_m - 1] in ".!?…" and full_txt[pos_m] == " ":
                    best_pos = pos_m
                    break
            offset = best_pos or mid
        left_txt = full_txt[:offset].strip()
        right_txt = full_txt[offset:].strip()
        if left_txt and right_txt:
            cur["clean_text"] = left_txt
            cur["spoken_with_tags"] = left_txt
            second = dict(cur)
            second["clean_text"] = right_txt
            second["spoken_with_tags"] = right_txt
            turns.insert(idx + 1, second)

    elif req.operation == "merge_next":
        if idx + 1 < len(turns):
            left = turns[idx]
            right = turns[idx + 1]
            merged_txt = f"{left['clean_text'].rstrip()} {right['clean_text'].lstrip()}".strip()
            left["clean_text"] = merged_txt
            left["spoken_with_tags"] = merged_txt
            left["post_pause_ms"] = right.get("post_pause_ms", 420)
            del turns[idx + 1]

    elif req.operation == "delete_turn":
        if len(turns) > 1:
            del turns[idx]

    for i_new, t in enumerate(turns):
        t["index"] = i_new
        ch = compute_turn_hash(t["speaker"], t["clean_text"], t.get("style", ""))
        t["content_hash"] = ch
        t["turn_id"] = f"t{i_new:04d}_{ch[:8]}"

    parsed = {
        "filename": req.filename,
        "kind": "script",
        "is_frontmatter_archived": is_frontmatter_or_prelude(req.frontmatter, req.filename),
        "frontmatter": req.frontmatter,
        "title": req.frontmatter.get("title") or Path(req.filename).stem,
        "chapter_number": req.frontmatter.get("chapter_number"),
        "pov": req.frontmatter.get("pov"),
        "speakers": list(dict.fromkeys(t["speaker"] for t in turns)),
        "turn_count": len(turns),
        "turns": turns,
    }
    hydrated = store.attach_state_to_parsed_chapter(parsed, cast, scratch_mode=req.scratch_mode)
    scripts_dir = _find_audiobook_scripts_dir(vault)
    hydrated["rel_path"] = str((scripts_dir / Path(req.filename).name).relative_to(vault))
    hydrated["chapter_assets"] = list_chapter_audio_assets(media, req.filename)
    hydrated["ledger"] = InterjectionLedgerStore(media).load_or_build_for_script(hydrated)
    hydrated["timeline"] = TimelineEngine(media).sync_from_hydrated_chapter(hydrated, reset_positions=False)
    return hydrated


class TurnOverrideReq(BaseModel):
    filename: str
    content_hash: str
    post_pause_ms: int | None = None
    style: str | None = None
    bus: str | None = None
    speaker: str | None = None
    preferred_clip_id: str | None = None
    active_take_key: str | None = None
    user_pinned_take: bool | None = None


@app.post("/api/chapters/turn-override")
def api_turn_override(req: TurnOverrideReq) -> dict[str, Any]:
    _, _, _, _, _, store = _ctx()
    state = store.load_chapter_state(req.filename)
    overrides = state.setdefault("turn_overrides", {})
    entry = overrides.setdefault(req.content_hash, {})
    for field in ("post_pause_ms", "style", "bus", "speaker", "preferred_clip_id", "active_take_key", "user_pinned_take"):
        val = getattr(req, field)
        if val is not None:
            entry[field] = val
    store.save_chapter_state(req.filename, state)
    return {"status": "ok", "override": entry}


class RenderTurnReq(BaseModel):
    filename: str
    speaker: str
    clean_text: str
    spoken_with_tags: str | None = None
    style: str = "natural, expressive"
    content_hash: str
    preferred_clip_id: str | None = None
    override_provider: str | None = None
    override_voice_id: str | None = None
    override_model: str | None = None
    scratch_mode: bool = False
    spin_count: int = 1
    force_new: bool = False


_PROVIDER_SHORT_LABELS: dict[str, str] = {
    "qwen_clone": "Qwen RTX",
    "qwen_voicedesign": "Qwen Design",
    "local_kokoro": "Kokoro CPU",
    "elevenlabs_tts": "ElevenLabs",
    "openai_tts": "OpenAI",
    "gemini_tts": "Gemini",
}


@app.post("/api/tts/render-turn")
def api_render_turn(req: RenderTurnReq) -> dict[str, Any]:
    settings, _, media, cast, lexicon, store = _ctx()
    profile = cast.resolve_speaker(req.speaker)

    state = store.load_chapter_state(req.filename)
    history = state.setdefault("take_history", {}).setdefault(req.content_hash, [])
    overrides = state.setdefault("turn_overrides", {}).setdefault(req.content_hash, {})
    clip_override = req.preferred_clip_id or overrides.get("preferred_clip_id") or None
    prov_override = (req.override_provider or "").strip() or None
    voice_override = (req.override_voice_id or "").strip() or None
    model_override = (req.override_model or "").strip() or None

    prov, v_id = resolve_effective_voice_id(
        profile,
        scratch_mode=req.scratch_mode if not prov_override else False,
        style=req.style,
        media_path=media,
        override_clip_id=clip_override,
        override_provider=prov_override,
        override_voice_id=voice_override,
        override_model=model_override,
    )

    created_takes: list[dict[str, Any]] = []
    cadence_mults = [1.0] if req.spin_count <= 1 else [0.96, 1.00, 1.04]
    style_tweaks = (
        [req.style]
        if req.spin_count <= 1
        else [
            f"{req.style}; restrained, deliberate",
            req.style,
            f"{req.style}; heightened urgency",
        ]
    )

    v_cfg = profile.get("scratch_voice", {}) if (req.scratch_mode and not prov_override) else profile.get("master_voice", {})
    base_spd = float(v_cfg.get("speed", 1.0))
    eff_pitch = 0.0 if (req.scratch_mode and not prov_override) else float(v_cfg.get("pitch_semitones", 0.0))

    existing_count = len(history)
    for idx_spin, (mult, sty_var) in enumerate(zip(cadence_mults, style_tweaks)):
        var_num = (existing_count + idx_spin + 1) if (req.force_new or req.spin_count > 1) else 0
        t_key = compute_take_cache_key(
            profile["canonical_speaker"],
            prov,
            str(v_id),
            req.clean_text,
            sty_var,
            req.scratch_mode if not prov_override else False,
            var_num,
            speed=base_spd * mult,
            pitch_semitones=eff_pitch,
        )
        cached = None if (req.force_new or req.spin_count > 1) else store.get_cached_take(t_key)
        if cached:
            record = cached
        else:
            try:
                tts_res = synthesize_turn(
                    spoken_with_tags=req.spoken_with_tags or req.clean_text,
                    clean_text=req.clean_text,
                    style=sty_var,
                    cast_profile=profile,
                    settings=settings,
                    lexicon=lexicon,
                    scratch_mode=req.scratch_mode if not prov_override else False,
                    override_provider=prov_override,
                    override_voice_id=voice_override,
                    override_model=model_override,
                    override_clip_id=clip_override,
                    speed_multiplier=mult,
                )
            except Exception as exc:
                raise HTTPException(status_code=400, detail=str(exc)) from exc

            short_eng = _PROVIDER_SHORT_LABELS.get(tts_res.provider, tts_res.provider)
            take_label = f"{short_eng}" + (
                f" ({['Measured', 'Balanced', 'Urgent'][idx_spin]})" if req.spin_count > 1 else ""
            )
            record = store.store_take(
                take_key=t_key,
                tts_result=tts_res,
                speaker=profile["canonical_speaker"],
                clean_text=req.clean_text,
                style=sty_var,
                scratch_mode=req.scratch_mode if not prov_override else False,
                label=take_label,
                pitch_semitones=eff_pitch,
                desired_speed=base_spd * mult,
            )
        if record["take_key"] not in history:
            history.append(record["take_key"])
        created_takes.append(record)

    chosen_active = created_takes[1]["take_key"] if len(created_takes) == 3 else created_takes[-1]["take_key"]
    overrides["active_take_key"] = chosen_active
    if clip_override is not None:
        overrides["preferred_clip_id"] = clip_override
    store.save_chapter_state(req.filename, state)

    all_takes = [t for k in history if (t := store.get_cached_take(k)) is not None]
    active_obj = store.get_cached_take(chosen_active)
    return {"active_take": active_obj, "takes": all_takes}


class DeleteTakeReq(BaseModel):
    filename: str
    content_hash: str
    take_key: str


@app.post("/api/chapters/delete-take")
def api_delete_take(req: DeleteTakeReq) -> dict[str, Any]:
    _, _, _, _, _, store = _ctx()
    state = store.load_chapter_state(req.filename)
    history = state.setdefault("take_history", {}).get(req.content_hash, [])
    history = [k for k in history if k != req.take_key]
    state["take_history"][req.content_hash] = history

    overrides = state.setdefault("turn_overrides", {}).setdefault(req.content_hash, {})
    if overrides.get("active_take_key") == req.take_key:
        overrides["active_take_key"] = history[0] if history else ""
    store.save_chapter_state(req.filename, state)

    all_takes = [t for k in history if (t := store.get_cached_take(k)) is not None]
    active_obj = store.get_cached_take(overrides.get("active_take_key", "")) if overrides.get("active_take_key") else (all_takes[0] if all_takes else None)
    return {"active_take": active_obj, "takes": all_takes}


class BatchRenderReq(BaseModel):
    rel_path: str
    start_index: int = 0
    count: int = 20
    scratch_mode: bool = False
    force_regenerate: bool = False


@app.post("/api/tts/render-batch")
def api_render_batch(req: BatchRenderReq) -> dict[str, Any]:
    settings, vault, media, cast, lexicon, store = _ctx()
    target = (vault / req.rel_path).resolve()
    if not target.exists():
        raise HTTPException(status_code=404, detail=f"Script not found: {req.rel_path}")

    raw = target.read_text(encoding="utf-8", errors="ignore")
    parsed = parse_script_markdown(raw, target.name)
    hydrated = store.attach_state_to_parsed_chapter(parsed, cast, scratch_mode=req.scratch_mode)

    state = store.load_chapter_state(target.name)
    history_map = state.setdefault("take_history", {})
    overrides_map = state.setdefault("turn_overrides", {})

    slice_turns = hydrated["turns"][req.start_index : req.start_index + req.count]
    newly_rendered = 0
    cache_hits = 0

    for turn in slice_turns:
        profile = cast.resolve_speaker(turn["speaker"])
        clip_ov = turn.get("preferred_clip_id")
        prov, v_id = resolve_effective_voice_id(
            profile,
            scratch_mode=req.scratch_mode,
            style=turn["style"],
            media_path=media,
            override_clip_id=clip_ov,
        )
        v_cfg = profile.get("scratch_voice", {}) if req.scratch_mode else profile.get("master_voice", {})
        eff_speed = float(v_cfg.get("speed", 1.0))
        eff_pitch = 0.0 if req.scratch_mode else float(v_cfg.get("pitch_semitones", 0.0))

        cur_take = turn.get("active_take")
        if (
            cur_take
            and not req.force_regenerate
            and cur_take.get("provider") == prov
            and abs(float(cur_take.get("pitch_semitones", 0.0)) - eff_pitch) < 0.05
        ):
            cache_hits += 1
            continue

        t_key = compute_take_cache_key(
            profile["canonical_speaker"],
            prov,
            str(v_id),
            turn["clean_text"],
            turn["style"],
            req.scratch_mode,
            0,
            speed=eff_speed,
            pitch_semitones=eff_pitch,
        )
        cached = None if req.force_regenerate else store.get_cached_take(t_key)
        if cached:
            rec = cached
            cache_hits += 1
        else:
            tts_res = synthesize_turn(
                spoken_with_tags=turn.get("spoken_with_tags") or turn["clean_text"],
                clean_text=turn["clean_text"],
                style=turn["style"],
                cast_profile=profile,
                settings=settings,
                lexicon=lexicon,
                scratch_mode=req.scratch_mode,
                override_clip_id=clip_ov,
            )
            short_eng = _PROVIDER_SHORT_LABELS.get(tts_res.provider, tts_res.provider)
            rec = store.store_take(
                take_key=t_key,
                tts_result=tts_res,
                speaker=profile["canonical_speaker"],
                clean_text=turn["clean_text"],
                style=turn["style"],
                scratch_mode=req.scratch_mode,
                label=short_eng,
                pitch_semitones=eff_pitch,
                desired_speed=eff_speed,
            )
            newly_rendered += 1

        chash = turn["content_hash"]
        h_list = history_map.setdefault(chash, [])
        if rec["take_key"] not in h_list:
            h_list.append(rec["take_key"])
        overrides_map.setdefault(chash, {})["active_take_key"] = rec["take_key"]

    store.save_chapter_state(target.name, state)
    updated = store.attach_state_to_parsed_chapter(parsed, cast, scratch_mode=req.scratch_mode)
    updated["rel_path"] = req.rel_path
    updated["chapter_assets"] = list_chapter_audio_assets(media, target.name)
    updated["ledger"] = InterjectionLedgerStore(media).load_or_build_for_script(updated)
    updated["timeline"] = TimelineEngine(media).sync_from_hydrated_chapter(updated, reset_positions=False)
    updated["batch_summary"] = {"newly_rendered": newly_rendered, "cache_hits": cache_hits}
    return updated


class ShootoutCandidate(BaseModel):
    provider: str
    voice_id: str
    model_id: str | None = None
    label: str


class ShootoutReq(BaseModel):
    speaker: str
    text: str
    style: str = "dramatic, in-character"
    candidates: list[ShootoutCandidate]


@app.post("/api/tts/shootout")
def api_voice_shootout(req: ShootoutReq) -> dict[str, Any]:
    settings, _, _, cast, lexicon, store = _ctx()
    profile = cast.resolve_speaker(req.speaker)
    mv = profile.get("master_voice", {})
    eff_speed = float(mv.get("speed", 1.0))
    eff_pitch = float(mv.get("pitch_semitones", 0.0))
    results: list[dict[str, Any]] = []

    for cand in req.candidates:
        t_key = compute_take_cache_key(
            f"SHOOTOUT_{profile['canonical_speaker']}",
            cand.provider,
            f"{cand.voice_id}@{cand.model_id}" if cand.model_id else cand.voice_id,
            req.text,
            req.style,
            False,
            0,
            speed=eff_speed,
            pitch_semitones=eff_pitch,
        )
        cached = store.get_cached_take(t_key)
        if cached:
            results.append({"status": "ok", "label": cand.label, "take": cached})
            continue
        try:
            tts_res = synthesize_turn(
                spoken_with_tags=req.text,
                clean_text=req.text,
                style=req.style,
                cast_profile=profile,
                settings=settings,
                lexicon=lexicon,
                scratch_mode=False,
                override_provider=cand.provider,
                override_voice_id=cand.voice_id,
                override_model=cand.model_id,
            )
            rec = store.store_take(
                take_key=t_key,
                tts_result=tts_res,
                speaker=profile["canonical_speaker"],
                clean_text=req.text,
                style=req.style,
                scratch_mode=False,
                label=cand.label,
                pitch_semitones=eff_pitch,
                desired_speed=eff_speed,
            )
            results.append({"status": "ok", "label": cand.label, "take": rec})
        except Exception as exc:
            results.append(
                {
                    "status": "error",
                    "label": cand.label,
                    "provider": cand.provider,
                    "voice_id": cand.voice_id,
                    "error": str(exc),
                }
            )
    return {"results": results}


@app.get("/api/auditions")
def api_get_audition_gallery() -> dict[str, Any]:
    _, _, media, _, _, _ = _ctx()
    gal_file = media / "project" / "audition_gallery.json"
    if not gal_file.exists():
        return {"entries": []}
    try:
        return json.loads(gal_file.read_text(encoding="utf-8"))
    except Exception:
        return {"entries": []}


@app.get("/api/clips")
def api_list_clips(force_rescan: bool = False) -> dict[str, Any]:
    _, _, media, _, _, _ = _ctx()
    cb = ClipBank(media)
    by_char = cb.load_or_scan(force_rescan=force_rescan)
    return {
        "by_character": by_char,
        "character_count": len(by_char),
        "total_clips": sum(len(v) for v in by_char.values()),
    }


class ClipTranscriptReq(BaseModel):
    transcript: str


@app.put("/api/clips/{clip_id}/transcript")
def api_update_clip_transcript(clip_id: str, req: ClipTranscriptReq) -> dict[str, Any]:
    _, _, media, _, _, _ = _ctx()
    updated = ClipBank(media).update_clip_transcript(clip_id, req.transcript)
    if not updated:
        raise HTTPException(status_code=404, detail="Clip not found.")
    return {"clip": updated}


@app.get("/api/media/clip/{clip_id}")
def stream_clip_by_id(clip_id: str) -> FileResponse:
    _, _, media, _, _, _ = _ctx()
    clip = ClipBank(media).get_clip_by_id(clip_id)
    if not clip:
        raise HTTPException(status_code=404, detail="Clip ID not found.")
    fpath = (media / clip["rel_media_path"]).resolve()
    if not fpath.exists() or media.resolve() not in fpath.parents:
        raise HTTPException(status_code=404, detail="Clip audio file missing.")
    mime = "audio/mpeg" if fpath.suffix.lower() == ".mp3" else "audio/wav"
    return FileResponse(fpath, media_type=mime)


@app.get("/api/cast")
def api_list_cast() -> dict[str, Any]:
    settings, _, media, cast, _, _ = _ctx()
    cb = ClipBank(media).load_or_scan(force_rescan=False)
    q_gpu = is_qwen_gpu_available()
    oai_status = check_openai_key_status(settings.get("openai_api_key", ""))
    return {
        "profiles": cast.list_profiles(),
        "clip_bank": cb,
        "qwen_gpu": q_gpu,
        "providers_configured": {
            "qwen_clone": bool(q_gpu.get("available")),
            "qwen_voicedesign": bool(q_gpu.get("available")),
            "local_kokoro": True,
            "gemini_tts": bool(settings.get("gemini_api_key")),
            "openai_tts": oai_status == "valid",
            "openai_key_is_admin": oai_status in ("admin_only", "invalid"),
            "elevenlabs_tts": bool(settings.get("elevenlabs_api_key")),
        },
        "kokoro_voices": list_kokoro_voices(media),
        "gemini_voices": GEMINI_PREBUILT_VOICES,
        "openai_voices": OPENAI_VOICES,
        "elevenlabs_voices": list_elevenlabs_voices(settings.get("elevenlabs_api_key", "")),
        "model_catalogs": {
            "gemini_tts": GEMINI_MODELS,
            "elevenlabs_tts": ELEVENLABS_MODELS,
            "openai_tts": OPENAI_MODELS,
        },
    }


class CastPreviewReq(BaseModel):
    text: str | None = None
    style: str = "natural, expressive, in-character"
    force_new: bool = False


@app.post("/api/cast/{profile_id}/preview")
def api_preview_cast_profile(profile_id: str, req: CastPreviewReq) -> dict[str, Any]:
    """Synthesize a character preview strictly using their active master_voice (provider, voice, speed, pitch)."""
    settings, _, media, cast, lexicon, store = _ctx()
    profiles = cast.list_profiles()
    target = next((p for p in profiles if p["id"] == profile_id), None)
    if not target:
        raise HTTPException(status_code=404, detail=f"Cast profile {profile_id} not found.")

    resolved = cast.resolve_speaker(target["speaker"])
    sample_txt = (
        (req.text or "").strip()
        or target.get("sample_quote")
        or "Careful where you step in the dark. Not everything down here has forgotten its name."
    )
    mv = resolved.get("master_voice", {})
    eff_speed = float(mv.get("speed", 1.0))
    eff_pitch = float(mv.get("pitch_semitones", 0.0))
    prov, v_id = resolve_effective_voice_id(
        resolved,
        scratch_mode=False,
        style=req.style,
        media_path=media,
    )
    t_key = compute_take_cache_key(
        f"CASTPREVIEW_{resolved['canonical_speaker']}",
        prov,
        str(v_id),
        sample_txt,
        req.style,
        False,
        int(time.time()) % 10000 if req.force_new else 0,
        speed=eff_speed,
        pitch_semitones=eff_pitch,
    )
    cached = None if req.force_new else store.get_cached_take(t_key)
    if cached:
        return {"take": cached}

    try:
        tts_res = synthesize_turn(
            spoken_with_tags=sample_txt,
            clean_text=sample_txt,
            style=req.style,
            cast_profile=resolved,
            settings=settings,
            lexicon=lexicon,
            scratch_mode=False,
        )
    except Exception as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc

    short_eng = _PROVIDER_SHORT_LABELS.get(tts_res.provider, tts_res.provider)
    rec = store.store_take(
        take_key=t_key,
        tts_result=tts_res,
        speaker=resolved["canonical_speaker"],
        clean_text=sample_txt,
        style=req.style,
        scratch_mode=False,
        label=f"{short_eng} Preview",
        pitch_semitones=eff_pitch,
        desired_speed=eff_speed,
    )
    return {"take": rec}


@app.put("/api/cast/{profile_id}")
def api_update_cast_profile(profile_id: str, patch: dict[str, Any]) -> dict[str, Any]:
    _, _, _, cast, _, _ = _ctx()
    updated = cast.update_profile(profile_id, patch)
    return {"profile": updated}


@app.post("/api/cast/{profile_id}/reference-clip")
async def api_upload_reference_clip(profile_id: str, file: UploadFile = File(...)) -> dict[str, Any]:
    _, _, media, cast, _, _ = _ctx()
    raw = await file.read()
    if not raw:
        raise HTTPException(status_code=400, detail="Empty audio upload.")
    updated = cast.attach_reference_audio(profile_id, file.filename or "ref.wav", raw)
    ClipBank(media).scan_all()
    return {"profile": updated}


class QwenVoiceDesignReq(BaseModel):
    persona_prompt: str
    anchor_text: str | None = None
    candidate_index: int = 1
    variant_id: str | None = None


@app.post("/api/cast/{profile_id}/qwen-design")
def api_design_local_qwen_voice(profile_id: str, req: QwenVoiceDesignReq) -> dict[str, Any]:
    """Mint a $0.00 local RTX 5080 Qwen3-TTS-1.7B-VoiceDesign Anchor WAV + verbatim ICL transcript!"""
    _, _, media, cast, _, _ = _ctx()
    profiles = cast.list_profiles()
    target = next((p for p in profiles if p["id"] == profile_id), None)
    if not target:
        raise HTTPException(status_code=404, detail=f"Cast profile {profile_id} not found.")

    target_cid = req.variant_id or profile_id
    default_line = target.get("sample_quote") or (
        "Careful where you step in the dark. Not everything down here has forgotten its name."
    )
    anchor_line = (req.anchor_text or default_line).strip()

    try:
        minted = create_local_qwen_designed_anchor(
            profile_id=target_cid,
            persona_prompt=req.persona_prompt,
            anchor_text=anchor_line,
            voices_dir=media / "voices",
            candidate_index=req.candidate_index,
        )
    except Exception as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc

    cb = ClipBank(media)
    by_char = cb.scan_all()
    minted_clip = next(
        (c for c in by_char.get(target_cid, []) if c["filename"] == minted["wav_filename"]),
        None,
    )
    if minted_clip:
        cb.update_clip_transcript(minted_clip["clip_id"], anchor_line)

    if not req.variant_id:
        mv = dict(target.get("master_voice", {}))
        mv["provider"] = "qwen_clone"
        if minted_clip:
            mv["preferred_clip_id"] = minted_clip["clip_id"]
        cast.update_profile(
            profile_id,
            {
                "master_voice": mv,
                "persona_prompt": req.persona_prompt,
                "reference_wav": minted["wav_filename"],
            },
        )
    else:
        variants = [dict(v) for v in target.get("variants", [])]
        for v in variants:
            if v["id"] == req.variant_id:
                v["persona_prompt"] = req.persona_prompt
                v["reference_wav"] = minted["wav_filename"]
                if minted_clip:
                    v["preferred_clip_id"] = minted_clip["clip_id"]
        cast.update_profile(profile_id, {"variants": variants})

    return {
        "wav_filename": minted["wav_filename"],
        "clip": minted_clip,
        "latency_ms": minted["latency_ms"],
    }


class GeminiVoiceDesignReq(BaseModel):
    display_name: str
    persona_prompt: str
    gender: str = "neutral"
    language_code: str = "en-GB"


@app.post("/api/cast/{profile_id}/gemini-design")
def api_design_gemini_voice(profile_id: str, req: GeminiVoiceDesignReq) -> dict[str, Any]:
    settings, _, media, cast, _, _ = _ctx()
    try:
        designed = create_gemini_designed_voice(
            display_name=req.display_name,
            persona_prompt=req.persona_prompt,
            gender=req.gender,
            language_code=req.language_code,
            api_key=settings.get("gemini_api_key", ""),
        )
    except Exception as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc

    preview_filename = None
    if designed.get("sample_audio_b64"):
        preview_filename = f"gemini_designed_{profile_id}.wav"
        (media / "voices" / preview_filename).write_bytes(base64.b64decode(designed["sample_audio_b64"]))

    profiles = cast.list_profiles()
    target = next((p for p in profiles if p["id"] == profile_id), None)
    if target:
        mv = dict(target.get("master_voice", {}))
        mv["provider"] = "gemini_tts"
        mv["gemini_voice"] = designed["voice_id"]
        cast.update_profile(
            profile_id,
            {"master_voice": mv, "persona_prompt": req.persona_prompt, "gemini_preview_wav": preview_filename},
        )
    return {"voice_id": designed["voice_id"], "preview_wav": preview_filename}


@app.get("/api/lexicon")
def api_get_lexicon() -> dict[str, Any]:
    _, _, _, _, lexicon, _ = _ctx()
    return {"entries": lexicon.list_entries()}


@app.post("/api/lexicon")
def api_upsert_lexicon(entry: dict[str, Any]) -> dict[str, Any]:
    _, _, _, _, lexicon, _ = _ctx()
    return {"entries": lexicon.upsert_entry(entry)}


@app.delete("/api/lexicon/{entry_id}")
def api_delete_lexicon(entry_id: str) -> dict[str, Any]:
    _, _, _, _, lexicon, _ = _ctx()
    return {"entries": lexicon.delete_entry(entry_id)}


class LexiconPreviewReq(BaseModel):
    term: str
    phonetic: str
    speaker: str = "NARRATOR"


@app.post("/api/lexicon/preview")
def api_preview_lexicon_word(req: LexiconPreviewReq) -> dict[str, Any]:
    settings, _, _, cast, lexicon, store = _ctx()
    profile = cast.resolve_speaker(req.speaker)
    sample_sentence = f"{req.phonetic}. Spoken in context: {req.phonetic}."
    t_key = compute_take_cache_key("LEXICON_PREVIEW", "local_kokoro", "bf_emma", sample_sentence, "clear", False, 0)
    tts_res = synthesize_turn(
        spoken_with_tags=sample_sentence,
        clean_text=sample_sentence,
        style="clear, articulate pronunciation check",
        cast_profile=profile,
        settings=settings,
        lexicon=lexicon,
        scratch_mode=False,
        override_provider="local_kokoro",
    )
    rec = store.store_take(
        take_key=t_key,
        tts_result=tts_res,
        speaker=profile["canonical_speaker"],
        clean_text=sample_sentence,
        style="pronunciation check",
        scratch_mode=False,
        label=f"{req.term} -> {req.phonetic}",
    )
    return {"take": rec}


class TimelineSyncReq(BaseModel):
    rel_path: str
    scratch_mode: bool = False
    reset_positions: bool = False


@app.post("/api/timeline/sync")
def api_sync_timeline(req: TimelineSyncReq) -> dict[str, Any]:
    _, vault, media, cast, _, store = _ctx()
    target = (vault / req.rel_path).resolve()
    if not target.exists():
        raise HTTPException(status_code=404, detail=f"Script not found: {req.rel_path}")
    raw = target.read_text(encoding="utf-8", errors="ignore")
    parsed = parse_script_markdown(raw, target.name)
    hydrated = store.attach_state_to_parsed_chapter(parsed, cast, scratch_mode=req.scratch_mode)
    tl = TimelineEngine(media).sync_from_hydrated_chapter(hydrated, reset_positions=req.reset_positions)
    return {"timeline": tl}


class TimelineSaveReq(BaseModel):
    filename: str
    timeline: dict[str, Any]


@app.put("/api/timeline")
def api_save_timeline(req: TimelineSaveReq) -> dict[str, Any]:
    _, _, media, _, _, _ = _ctx()
    saved = TimelineEngine(media).save_timeline(req.filename, req.timeline)
    return {"timeline": saved}


class TimelineAddAssetReq(BaseModel):
    filename: str
    asset: dict[str, Any]
    track_id: str = "SFX"
    start_sec: float = 0.0
    max_duration_sec: float | None = None
    gain_db: float = 0.0


@app.post("/api/timeline/add-asset")
def api_timeline_add_asset(req: TimelineAddAssetReq) -> dict[str, Any]:
    _, _, media, _, _, _ = _ctx()
    try:
        updated = TimelineEngine(media).add_asset_clip(
            filename=req.filename,
            asset=req.asset,
            track_id=req.track_id,
            start_sec=req.start_sec,
            max_duration_sec=req.max_duration_sec,
            gain_db=req.gain_db,
        )
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    return {"timeline": updated}


class ExportReq(BaseModel):
    rel_path: str
    scratch_mode: bool = False
    log_to_media_registry: bool = True
    timeline_override: dict[str, Any] | None = None


@app.post("/api/export")
def api_export_chapter(req: ExportReq) -> dict[str, Any]:
    _, vault, media, cast, _, store = _ctx()
    target = (vault / req.rel_path).resolve()
    if not target.exists():
        raise HTTPException(status_code=404, detail=f"Script not found: {req.rel_path}")

    raw = target.read_text(encoding="utf-8", errors="ignore")
    parsed = parse_script_markdown(raw, target.name)
    hydrated = store.attach_state_to_parsed_chapter(parsed, cast, scratch_mode=req.scratch_mode)
    try:
        manifest = export_bandlab_and_audacity_package(
            hydrated_chapter=hydrated,
            media_path=media,
            vault_path=vault,
            log_to_media_registry=req.log_to_media_registry,
            timeline_override=req.timeline_override,
        )
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    return {"manifest": manifest}


@app.get("/api/export/zip/{folder_name}")
def api_download_export_zip(folder_name: str) -> StreamingResponse:
    _, _, media, _, _, _ = _ctx()
    export_dir = (media / "exports" / folder_name).resolve()
    if not export_dir.exists() or (media / "exports").resolve() not in export_dir.parents:
        raise HTTPException(status_code=404, detail="Export folder not found.")

    mem = io.BytesIO()
    with zipfile.ZipFile(mem, mode="w", compression=zipfile.ZIP_DEFLATED) as zf:
        for file_path in sorted(export_dir.rglob("*")):
            if file_path.is_file():
                zf.write(file_path, arcname=str(file_path.relative_to(export_dir)))
    mem.seek(0)
    return StreamingResponse(
        mem,
        media_type="application/zip",
        headers={"Content-Disposition": f'attachment; filename="{folder_name}.zip"'},
    )


@app.get("/api/media/cache/{wav_filename}")
def stream_cached_take(wav_filename: str) -> FileResponse:
    _, _, media, _, _, _ = _ctx()
    fpath = (media / "cache" / Path(wav_filename).name).resolve()
    if not fpath.exists():
        raise HTTPException(status_code=404, detail="Take WAV not found.")
    return FileResponse(fpath, media_type="audio/wav")


@app.get("/api/media/voices/{wav_filename}")
def stream_reference_voice(wav_filename: str) -> FileResponse:
    _, _, media, _, _, _ = _ctx()
    fpath = (media / "voices" / Path(wav_filename).name).resolve()
    if not fpath.exists():
        raise HTTPException(status_code=404, detail="Voice WAV not found.")
    return FileResponse(fpath, media_type="audio/wav")


@app.get("/api/media/scene-asset")
def stream_scene_asset(rel: str = Query(...)) -> FileResponse:
    _, _, media, _, _, _ = _ctx()
    base = media.resolve()
    fpath = (base / rel).resolve()
    if not fpath.exists() or base not in fpath.parents:
        raise HTTPException(status_code=404, detail="Scene audio asset not found.")
    ext = fpath.suffix.lower()
    mime = "audio/mpeg" if ext == ".mp3" else ("audio/flac" if ext == ".flac" else "audio/wav")
    return FileResponse(fpath, media_type=mime)


@app.get("/api/media/exports/{folder_name}/{subpath:path}")
def stream_exported_file(folder_name: str, subpath: str) -> FileResponse:
    _, _, media, _, _, _ = _ctx()
    base_exports = (media / "exports").resolve()
    fpath = (base_exports / folder_name / subpath).resolve()
    if not fpath.exists() or base_exports not in fpath.parents:
        raise HTTPException(status_code=404, detail="Exported file not found.")
    mime = "audio/mpeg" if fpath.suffix.lower() == ".mp3" else "audio/wav"
    return FileResponse(fpath, media_type=mime)


@app.get("/api/affect/prototypes")
def api_list_affect_prototypes() -> dict[str, Any]:
    _, _, media, _, _, _ = _ctx()
    hydrated = hydrate_pilot_prototypes(media)
    return {
        "by_character": {
            cid: [p.model_dump() for p in plist]
            for cid, plist in hydrated.items()
        }
    }


class RoutePreviewReq(BaseModel):
    character_id: str
    style_tag: str = ""
    clean_text: str = ""
    prev_context: str = ""


@app.post("/api/affect/route-preview")
def api_route_preview(req: RoutePreviewReq) -> dict[str, Any]:
    from app.affect.semantic_router import select_contextual_affect_and_routing

    _, _, media, _, _, _ = _ctx()
    protos = hydrate_pilot_prototypes(media).get(req.character_id)
    return select_contextual_affect_and_routing(
        character_id=req.character_id,
        style_tag=req.style_tag,
        clean_text=req.clean_text,
        prev_context=req.prev_context,
        available_prototypes=protos,
    )


@app.get("/api/experiments")
def api_list_experiments() -> dict[str, Any]:
    _, _, media, _, _, _ = _ctx()
    return {"experiments": ExperimentStore(media).list_experiments()}


@app.get("/api/experiments/{exp_id}")
def api_get_experiment(exp_id: str) -> dict[str, Any]:
    _, _, media, _, _, _ = _ctx()
    try:
        return ExperimentStore(media).load_experiment(exp_id)
    except FileNotFoundError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc


@app.post("/api/experiments/{exp_id}/ratings/{trial_id}")
def api_save_experiment_rating(exp_id: str, trial_id: str, payload: dict[str, Any]) -> dict[str, Any]:
    _, _, media, _, _, _ = _ctx()
    try:
        saved = ExperimentStore(media).save_trial_rating(exp_id, trial_id, payload)
        return {"status": "ok", "perceptual_ratings": saved}
    except FileNotFoundError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc


@app.get("/api/media/experiments/{exp_id}/{subpath:path}")
def stream_experiment_audio(exp_id: str, subpath: str) -> FileResponse:
    _, _, media, _, _, _ = _ctx()
    base_exp = (media / "experiments" / exp_id).resolve()
    fpath = (base_exp / subpath).resolve()
    if not fpath.exists() or base_exp not in fpath.parents:
        raise HTTPException(status_code=404, detail="Experiment audio file not found.")
    mime = "audio/mpeg" if fpath.suffix.lower() == ".mp3" else "audio/wav"
    return FileResponse(fpath, media_type=mime)


# --- Phase 2: Configurable Routing Policy, Director's Script, Exception-First QC & Telemetry ---


@app.get("/api/director/routing-policy")
def api_get_routing_policy() -> dict[str, Any]:
    _, _, media, _, _, _ = _ctx()
    return {"policy": RoutingPolicyStore(media).load().model_dump()}


@app.put("/api/director/routing-policy")
def api_save_routing_policy(payload: dict[str, Any]) -> dict[str, Any]:
    _, _, media, _, _, _ = _ctx()
    cfg = RoutingPolicyConfig(**payload)
    saved = RoutingPolicyStore(media).save(cfg)
    return {"policy": saved.model_dump()}


@app.get("/api/director/scripts")
def api_list_director_scripts() -> dict[str, Any]:
    _, _, media, _, _, _ = _ctx()
    return {"scripts": DirectorScriptStore(media).list_scripts()}


@app.get("/api/director/scripts/{slug}")
def api_get_director_script(slug: str) -> dict[str, Any]:
    _, _, media, _, _, _ = _ctx()
    try:
        return DirectorScriptStore(media).load(slug)
    except FileNotFoundError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc


@app.post("/api/director/scripts/{slug}/utterances/{utterance_id}/update")
def api_update_director_utterance(slug: str, utterance_id: str, patch: dict[str, Any]) -> dict[str, Any]:
    _, vault, media, cast, _, _ = _ctx()
    d_store = DirectorScriptStore(media)
    try:
        doc = d_store.load(slug)
    except FileNotFoundError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc

    target = next((u for u in doc.get("utterances", []) if u["utterance_id"] == utterance_id), None)
    if not target:
        raise HTTPException(status_code=404, detail=f"Utterance {utterance_id} not found.")

    if "speaker" in patch and patch["speaker"]:
        prof = cast.resolve_speaker(str(patch["speaker"]))
        target["speaker"] = prof["canonical_speaker"]
        target["character_id"] = prof["id"]
        target["display_speaker"] = prof["display_name"]
        target["speaker_color"] = prof.get("color", "#c99a45")
        # Update routing plan if toggled between NARRATOR and POV character (e.g., Skye FID toggle)
        policy = RoutingPolicyStore(media).load()
        if prof["canonical_speaker"] == "NARRATOR":
            target["routing_plan"] = {
                "engine": "qwen_clone",
                "conditioning_mode": f"narrator_{policy.narrator_anchor_mode}",
                "segmenter": policy.narrator_segmenter,
                "gain_trim_db": 0.0,
                "rule_triggered": f"narrator->{policy.narrator_anchor_mode}+{policy.narrator_segmenter}",
            }
        elif prof["id"] == "skye":
            target["routing_plan"] = {
                "engine": "gemini_tts",
                "model_id": policy.skye_gemini_model,
                "voice_id": policy.skye_gemini_voice,
                "language_code": policy.skye_language_code,
                "dialect_hint": policy.skye_dialect_hint,
                "gain_trim_db": policy.gemini_loudness_trim_db,
                "rule_triggered": "skye->gemB_sulafat_enGB_with_trim",
            }

    if "narrative_mode" in patch:
        target["narrative_mode"] = patch["narrative_mode"]
    if "spoken_with_pauses" in patch:
        target["spoken_with_pauses"] = patch["spoken_with_pauses"]
    if "clean_text" in patch:
        target["clean_text"] = patch["clean_text"]
    if "acting_direction" in patch:
        target["intended_expression"]["interpretive"]["acting_direction"] = patch["acting_direction"]
    if "post_pause_ms" in patch:
        target["intended_expression"]["deterministic"]["post_pause_ms"] = int(patch["post_pause_ms"])
    if "bus" in patch:
        target["intended_expression"]["deterministic"]["bus"] = patch["bus"]
    if "gate1_resolved" in patch:
        target["gate1_resolved"] = bool(patch["gate1_resolved"])

    if "qc_resolution_kind" in patch:
        kind = patch["qc_resolution_kind"]
        prev_kind = target.get("qc_resolution_kind")
        target["qc_resolved"] = True
        target["qc_resolution_kind"] = kind
        tel = doc.setdefault("telemetry", {})
        if kind == "false_positive" and prev_kind != "false_positive":
            tel["qc_false_positive_count"] = int(tel.get("qc_false_positive_count", 0)) + 1
        elif kind == "true_positive_fixed" and prev_kind != "true_positive_fixed":
            tel["qc_true_positive_count"] = int(tel.get("qc_true_positive_count", 0)) + 1

    recompute_director_telemetry(doc)
    saved = d_store.save(doc)
    return {"utterance": target, "telemetry": saved["telemetry"]}


@app.post("/api/director/scripts/{slug}/utterances/{utterance_id}/regenerate")
def api_regenerate_director_utterance(slug: str, utterance_id: str, payload: dict[str, Any]) -> dict[str, Any]:
    settings, _, media, _, _, _ = _ctx()
    d_store = DirectorScriptStore(media)
    try:
        doc = d_store.load(slug)
    except FileNotFoundError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc

    target = next((u for u in doc.get("utterances", []) if u["utterance_id"] == utterance_id), None)
    if not target:
        raise HTTPException(status_code=404, detail=f"Utterance {utterance_id} not found.")

    policy = RoutingPolicyStore(media).load()
    rp = dict(target.get("routing_plan", {}))

    if payload.get("override_engine"):
        rp["engine"] = payload["override_engine"]
        if rp["engine"] == "gemini_tts" and target["character_id"] == "skye":
            rp["voice_id"] = policy.skye_gemini_voice
            rp["model_id"] = policy.skye_gemini_model
            rp["language_code"] = "en-GB"
            rp["dialect_hint"] = policy.skye_dialect_hint
            rp["gain_trim_db"] = policy.gemini_loudness_trim_db
        elif rp["engine"] == "elevenlabs_tts":
            cast_prof = CastRegistry(Path(settings["vault_path"]), media).resolve_speaker(target["speaker"])
            mv = cast_prof.get("master_voice", {})
            rp["voice_id"] = mv.get("elevenlabs_voice_id", "")
            rp["model_id"] = mv.get("elevenlabs_model", "eleven_v4")
            rp["gain_trim_db"] = policy.elevenlabs_loudness_trim_db
            rp["rule_triggered"] = "manual_escalation->elevenlabs_v4"

    if payload.get("override_prototype_id"):
        rp["prototype_id"] = payload["override_prototype_id"]
        q_rule = resolve_qwen_conditioning_rule(rp["prototype_id"], policy)
        rp.update(q_rule)

    if payload.get("override_conditioning_mode"):
        rp["conditioning_mode"] = payload["override_conditioning_mode"]
        rp["centroid_alpha"] = float(
            payload.get(
                "centroid_alpha",
                1.0 if rp["conditioning_mode"] == "cfgC_hybrid_centroid" else 0.0,
            )
        )
        rp["rule_triggered"] = f"manual_override->{rp['conditioning_mode']}"

    if payload.get("narrator_anchor_mode") and target["speaker"] == "NARRATOR":
        policy.narrator_anchor_mode = payload["narrator_anchor_mode"]
        rp["conditioning_mode"] = f"narrator_{policy.narrator_anchor_mode}"
        rp["rule_triggered"] = f"manual_narrator->{policy.narrator_anchor_mode}"

    target["routing_plan"] = rp

    from app.affect.metrics import calibrate_held_out_speaker_spaces

    prototypes_by_char = hydrate_pilot_prototypes(media)
    cid = target["character_id"]
    calibrations, held_out_centroids = (
        calibrate_held_out_speaker_spaces(media, [cid]) if cid in prototypes_by_char else ({}, {})
    )
    qwen_centroids: dict[str, Any] = (
        build_pitch_filtered_qwen_centroids(media, [cid])
        if cid in prototypes_by_char and rp.get("engine") == "qwen_clone"
        else {}
    )

    old_key = target.get("active_take", {}).get("take_key") if target.get("active_take") else None
    next_seed = 303 + int(target.get("regeneration_count", 0)) * 101
    rec, obs_dict, qc_flags = synthesize_director_utterance(
        utt=target,
        settings=settings,
        policy=policy,
        prototypes_by_char=prototypes_by_char,
        qwen_centroids=qwen_centroids,
        held_out_centroids=held_out_centroids,
        calibrations=calibrations,
        force_new_seed=next_seed,
    )
    target["active_take"] = rec
    target.setdefault("takes", []).append(rec)
    target["acoustic_observation"] = obs_dict
    target["qc_flags"] = qc_flags
    target["qc_resolved"] = len(qc_flags) == 0
    target["regeneration_count"] = int(target.get("regeneration_count", 0)) + 1

    tel = doc.setdefault("telemetry", {})
    tel["total_regenerations"] = int(tel.get("total_regenerations", 0)) + 1
    tel.setdefault("regeneration_events", []).append(
        {
            "utterance_id": utterance_id,
            "speaker": target["speaker"],
            "old_take_key": old_key,
            "new_take_key": rec["take_key"],
            "reason": payload.get("reason", "editorial_refinement"),
            "routing_plan": rp,
            "timestamp": time.strftime("%Y-%m-%dT%H:%M:%S"),
        }
    )
    recompute_director_telemetry(doc)
    saved = d_store.save(doc)
    return {"utterance": target, "telemetry": saved["telemetry"]}


@app.post("/api/director/scripts/{slug}/rebounce")
def api_rebounce_director_script(slug: str) -> dict[str, Any]:
    _, vault, media, _, _, _ = _ctx()
    d_store = DirectorScriptStore(media)
    try:
        doc = d_store.load(slug)
    except FileNotFoundError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    doc = bounce_director_script_mix(doc, media, vault)
    recompute_director_telemetry(doc)
    saved = d_store.save(doc)
    return {"script": saved}


@app.post("/api/director/scripts/{slug}/telemetry")
def api_record_director_telemetry(slug: str, payload: dict[str, Any]) -> dict[str, Any]:
    _, _, media, _, _, _ = _ctx()
    d_store = DirectorScriptStore(media)
    try:
        doc = d_store.load(slug)
    except FileNotFoundError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    delta = max(0.0, min(120.0, float(payload.get("delta_active_sec", 0.0))))
    tel = doc.setdefault("telemetry", {})
    tel["active_human_editing_sec"] = round(float(tel.get("active_human_editing_sec", 0.0)) + delta, 1)
    recompute_director_telemetry(doc)
    saved = d_store.save(doc)
    return {"telemetry": saved["telemetry"]}


# --- BG3 Game Audio Vault Discovery & Lossless Studio Extraction ---


@app.get("/api/bg3/status")
def api_bg3_status() -> dict[str, Any]:
    _, _, media, _, _, _ = _ctx()
    return BG3VoiceArchive(media).get_status()


class BG3SearchReq(BaseModel):
    character_id: str
    query: str = ""
    affect_preset: str = ""
    min_words: int = 6
    max_words: int = 34
    limit: int = 40


@app.post("/api/bg3/search")
def api_bg3_search(req: BG3SearchReq) -> dict[str, Any]:
    _, _, media, _, _, _ = _ctx()
    arc = BG3VoiceArchive(media)
    if not arc.available:
        raise HTTPException(status_code=400, detail="BG3 Voice.pak / bg3dialogreader not detected on this host.")
    lines = arc.search_lines(
        character_id=req.character_id,
        query=req.query,
        affect_preset=req.affect_preset,
        min_words=req.min_words,
        max_words=req.max_words,
        limit=req.limit,
    )
    return {"lines": lines, "count": len(lines)}


@app.get("/api/bg3/preview")
def api_bg3_preview(wem_filename: str = Query(...)) -> FileResponse:
    _, _, media, _, _, _ = _ctx()
    arc = BG3VoiceArchive(media)
    if not arc.available:
        raise HTTPException(status_code=400, detail="BG3 Voice.pak not available.")
    safe_stem = Path(wem_filename).stem
    preview_wav = (media / "cache" / "bg3_preview" / f"{safe_stem}.wav").resolve()
    if not preview_wav.exists():
        try:
            arc.extract_wem_to_wav_24k(Path(wem_filename).name, preview_wav)
        except Exception as exc:
            raise HTTPException(status_code=404, detail=f"Failed to decode {wem_filename}: {exc}") from exc
    return FileResponse(preview_wav, media_type="audio/wav")


class BG3ImportReq(BaseModel):
    character_id: str
    target_profile_id: str | None = None
    wem_filename: str
    transcript: str
    mood_tags: list[str] | None = None


@app.post("/api/bg3/import")
def api_bg3_import(req: BG3ImportReq) -> dict[str, Any]:
    _, _, media, _, _, _ = _ctx()
    arc = BG3VoiceArchive(media)
    if not arc.available:
        raise HTTPException(status_code=400, detail="BG3 Voice.pak not available.")
    dest_char = (req.target_profile_id or req.character_id).strip()
    try:
        entry = arc.import_into_clip_bank(
            character_id=dest_char,
            wem_filename=Path(req.wem_filename).name,
            transcript=req.transcript,
            mood_tags=req.mood_tags,
        )
    except Exception as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    return {"clip": entry}


# --- Frontier LLM Literary Clarity & Anti-Repetition Workbench ---


class EditorialAuditReq(BaseModel):
    turns: list[dict[str, Any]]
    echo_window_words: int = 60


@app.post("/api/editorial/audit")
def api_editorial_audit(req: EditorialAuditReq) -> dict[str, Any]:
    return audit_chapter_repetition_and_echoes(req.turns, echo_window_words=req.echo_window_words)


class EditorialPolishReq(BaseModel):
    turns: list[dict[str, Any]]
    llm_model: str = "gemini-3.8-flash"
    max_suggestions: int = 16


@app.post("/api/editorial/polish")
def api_editorial_polish(req: EditorialPolishReq) -> dict[str, Any]:
    settings, _, _, _, _, _ = _ctx()
    try:
        return propose_llm_ear_first_revisions(
            turns=req.turns,
            settings=settings,
            llm_model=req.llm_model,
            max_suggestions=req.max_suggestions,
        )
    except Exception as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
