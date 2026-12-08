from __future__ import annotations

import base64
import io
import zipfile
from pathlib import Path
from typing import Any

from fastapi import FastAPI, File, HTTPException, UploadFile
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse, StreamingResponse
from pydantic import BaseModel

from app.audio.exporter import export_bandlab_and_audacity_package
from app.audio.take_cache import TakeStore, compute_take_cache_key
from app.config import RuntimeConfigOverrides, load_effective_settings, save_runtime_overrides
from app.parser.prose_adapter import convert_prose_to_script, split_prose_into_panels
from app.parser.script_md import (
    detect_note_kind,
    is_frontmatter_or_prelude,
    parse_frontmatter,
    parse_script_markdown,
    serialize_turns_to_markdown,
)
from app.voices.cast_registry import CastRegistry
from app.voices.lexicon import PronunciationLexicon
from app.voices.providers.gemini_tts import GEMINI_PREBUILT_VOICES, create_gemini_designed_voice
from app.voices.providers.local_tts import list_kokoro_voices
from app.voices.providers.openai_tts import OPENAI_VOICES
from app.voices.providers.router import synthesize_turn


app = FastAPI(
    title="YTSS Full-Cast Table-Read Studio API",
    version="1.0.0",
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
    return {
        "status": "ok",
        "vault_path": str(vault),
        "vault_exists": vault.exists(),
        "media_path": str(media),
        "providers_configured": {
            "local_kokoro": True,
            "gemini_tts": bool(settings.get("gemini_api_key")),
            "openai_tts": bool(settings.get("openai_api_key")),
            "anthropic_llm": bool(settings.get("anthropic_api_key")),
            "elevenlabs_tts": bool(settings.get("elevenlabs_api_key")),
            "local_gpu_http": bool(settings.get("local_tts_http_url") or settings.get("local_clone_http_url")),
        },
        "voice_catalogs": {
            "local_kokoro": list_kokoro_voices(media),
            "gemini_tts": GEMINI_PREBUILT_VOICES,
            "openai_tts": OPENAI_VOICES,
        },
    }


@app.get("/api/settings")
def get_settings() -> dict[str, Any]:
    s = load_effective_settings()
    return {
        "vault_path": s["vault_path"],
        "media_path": s["media_path"],
        "has_gemini_api_key": bool(s["gemini_api_key"]),
        "has_anthropic_api_key": bool(s["anthropic_api_key"]),
        "has_openai_api_key": bool(s["openai_api_key"]),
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
    _, vault, _, cast, _, store = _ctx()
    if not vault.exists():
        return {"chapters": [], "archived_frontmatter": [], "vault_exists": False}

    scripts_dir = _find_audiobook_scripts_dir(vault)
    novel_dir = _find_novel_prose_dir(vault)

    # Collect markdown files across Audiobook scripts (including VTT subfolder) & Novel prose
    candidates: dict[str, Path] = {}
    if novel_dir and novel_dir.exists():
        for p in sorted(novel_dir.glob("*.md")):
            candidates[p.name] = p

    # Files in Audiobook scripts take precedence when already adapted into 'script' kind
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

    # Fallback if user pointed VAULT_PATH directly at a flat folder of .md notes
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
        if kind in ("script", "webvtt"):
            parsed = parse_script_markdown(raw, p.name)
            hydrated = store.attach_state_to_parsed_chapter(parsed, cast, scratch_mode=False)
            turn_count = hydrated["turn_count"]
            rendered_count = hydrated["rendered_count"]
            speakers = hydrated["speakers"]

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
    _, vault, _, cast, _, store = _ctx()
    target = (vault / req.rel_path).resolve()
    if not target.exists():
        raise HTTPException(status_code=404, detail=f"Note not found: {req.rel_path}")

    raw = target.read_text(encoding="utf-8", errors="ignore")
    kind = detect_note_kind(raw, target.name)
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
        }

    parsed = parse_script_markdown(raw, target.name)
    hydrated = store.attach_state_to_parsed_chapter(parsed, cast, scratch_mode=req.scratch_mode)
    hydrated["rel_path"] = req.rel_path
    return hydrated


class ConvertProseReq(BaseModel):
    rel_path: str
    llm_backend: str = "auto"
    trim_bare_attributions: bool = True
    save_to_vault: bool = True
    scratch_mode: bool = False


@app.post("/api/chapters/convert-prose")
async def api_convert_prose(req: ConvertProseReq) -> dict[str, Any]:
    settings, vault, _, cast, _, store = _ctx()
    target = (vault / req.rel_path).resolve()
    if not target.exists():
        raise HTTPException(status_code=404, detail=f"Prose chapter not found: {req.rel_path}")

    raw = target.read_text(encoding="utf-8", errors="ignore")
    result = await convert_prose_to_script(
        raw_md=raw,
        filename=target.name,
        vault_path=vault,
        settings=settings,
        llm_backend=req.llm_backend,
        trim_bare_attributions=req.trim_bare_attributions,
    )

    saved_rel_path = req.rel_path
    if req.save_to_vault:
        scripts_dir = _find_audiobook_scripts_dir(vault)
        out_path = scripts_dir / target.name
        out_path.write_text(result["adapted_markdown"], encoding="utf-8")
        saved_rel_path = str(out_path.relative_to(vault))

    hydrated = store.attach_state_to_parsed_chapter(result, cast, scratch_mode=req.scratch_mode)
    hydrated["rel_path"] = saved_rel_path
    hydrated["adapted_markdown"] = result["adapted_markdown"]
    hydrated["engine_used"] = result.get("engine_used", "smart_rule_engine")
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
    _, vault, _, cast, _, store = _ctx()
    scripts_dir = _find_audiobook_scripts_dir(vault)
    out_path = scripts_dir / Path(req.filename).name
    md_out = serialize_turns_to_markdown(req.frontmatter, req.turns)
    out_path.write_text(md_out, encoding="utf-8")
    parsed = parse_script_markdown(md_out, out_path.name)
    hydrated = store.attach_state_to_parsed_chapter(parsed, cast, scratch_mode=req.scratch_mode)
    hydrated["rel_path"] = str(out_path.relative_to(vault))
    return hydrated


class TurnOverrideReq(BaseModel):
    filename: str
    content_hash: str
    post_pause_ms: int | None = None
    style: str | None = None
    bus: str | None = None
    speaker: str | None = None
    active_take_key: str | None = None


@app.post("/api/chapters/turn-override")
def api_turn_override(req: TurnOverrideReq) -> dict[str, Any]:
    _, _, _, _, _, store = _ctx()
    state = store.load_chapter_state(req.filename)
    overrides = state.setdefault("turn_overrides", {})
    entry = overrides.setdefault(req.content_hash, {})
    for field in ("post_pause_ms", "style", "bus", "speaker", "active_take_key"):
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
    scratch_mode: bool = False
    spin_count: int = 1  # 1 = single take; 3 = "Spin 3 Alt Takes" carousel!
    force_new: bool = False


@app.post("/api/tts/render-turn")
def api_render_turn(req: RenderTurnReq) -> dict[str, Any]:
    settings, _, _, cast, lexicon, store = _ctx()
    profile = cast.resolve_speaker(req.speaker)
    v_cfg = profile.get("scratch_voice", {}) if req.scratch_mode else profile.get("master_voice", {})
    prov = v_cfg.get("provider", "local_kokoro")
    v_id = (
        v_cfg.get("gemini_voice")
        if prov == "gemini_tts"
        else (v_cfg.get("openai_voice") if prov == "openai_tts" else v_cfg.get("voice_id", "bf_emma"))
    )

    state = store.load_chapter_state(req.filename)
    history = state.setdefault("take_history", {}).setdefault(req.content_hash, [])
    overrides = state.setdefault("turn_overrides", {}).setdefault(req.content_hash, {})

    created_takes: list[dict[str, Any]] = []
    cadence_mults = [1.0] if req.spin_count <= 1 else [0.96, 1.00, 1.05]
    style_Tweaks = (
        [req.style]
        if req.spin_count <= 1
        else [
            f"{req.style}; restrained, deliberate",
            req.style,
            f"{req.style}; heightened urgency",
        ]
    )

    existing_count = len(history)
    for idx_spin, (mult, sty_var) in enumerate(zip(cadence_mults, style_Tweaks)):
        var_num = (existing_count + idx_spin + 1) if (req.force_new or req.spin_count > 1) else 0
        t_key = compute_take_cache_key(
            profile["canonical_speaker"],
            prov,
            str(v_id),
            req.clean_text,
            sty_var,
            req.scratch_mode,
            var_num,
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
                    scratch_mode=req.scratch_mode,
                    speed_multiplier=mult,
                )
            except Exception as exc:
                raise HTTPException(status_code=400, detail=str(exc)) from exc

            take_label = f"Take {len(history) + 1}" + (
                f" ({['Measured', 'Balanced', 'Urgent'][idx_spin]})" if req.spin_count > 1 else ""
            )
            record = store.store_take(
                take_key=t_key,
                tts_result=tts_res,
                speaker=profile["canonical_speaker"],
                clean_text=req.clean_text,
                style=sty_var,
                scratch_mode=req.scratch_mode,
                label=take_label,
            )
        if record["take_key"] not in history:
            history.append(record["take_key"])
        created_takes.append(record)

    # Set most recently generated balanced take as active
    chosen_active = created_takes[1]["take_key"] if len(created_takes) == 3 else created_takes[-1]["take_key"]
    overrides["active_take_key"] = chosen_active
    store.save_chapter_state(req.filename, state)

    all_takes = [t for k in history if (t := store.get_cached_take(k)) is not None]
    active_obj = store.get_cached_take(chosen_active)
    return {"active_take": active_obj, "takes": all_takes}


class BatchRenderReq(BaseModel):
    rel_path: str
    start_index: int = 0
    count: int = 20
    scratch_mode: bool = False
    force_regenerate: bool = False


@app.post("/api/tts/render-batch")
def api_render_batch(req: BatchRenderReq) -> dict[str, Any]:
    settings, vault, _, cast, lexicon, store = _ctx()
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
        if turn.get("active_take") and not req.force_regenerate:
            cache_hits += 1
            continue

        profile = cast.resolve_speaker(turn["speaker"])
        v_cfg = profile.get("scratch_voice", {}) if req.scratch_mode else profile.get("master_voice", {})
        prov = v_cfg.get("provider", "local_kokoro")
        v_id = (
            v_cfg.get("gemini_voice")
            if prov == "gemini_tts"
            else (v_cfg.get("openai_voice") if prov == "openai_tts" else v_cfg.get("voice_id", "bf_emma"))
        )
        t_key = compute_take_cache_key(
            profile["canonical_speaker"],
            prov,
            str(v_id),
            turn["clean_text"],
            turn["style"],
            req.scratch_mode,
            0,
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
            )
            rec = store.store_take(
                take_key=t_key,
                tts_result=tts_res,
                speaker=profile["canonical_speaker"],
                clean_text=turn["clean_text"],
                style=turn["style"],
                scratch_mode=req.scratch_mode,
                label="Take 1",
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
    updated["batch_summary"] = {"newly_rendered": newly_rendered, "cache_hits": cache_hits}
    return updated


class ShootoutCandidate(BaseModel):
    provider: str
    voice_id: str
    label: str


class ShootoutReq(BaseModel):
    speaker: str
    text: str
    style: str = "dramatic, in-character"
    candidates: list[ShootoutCandidate]


@app.post("/api/tts/shootout")
def api_voice_shootout(req: ShootoutReq) -> dict[str, Any]:
    """Side-by-side multi-provider / multi-voice auditioner."""
    settings, _, _, cast, lexicon, store = _ctx()
    profile = cast.resolve_speaker(req.speaker)
    results: list[dict[str, Any]] = []

    for cand in req.candidates:
        t_key = compute_take_cache_key(
            f"SHOOTOUT_{profile['canonical_speaker']}",
            cand.provider,
            cand.voice_id,
            req.text,
            req.style,
            False,
            0,
        )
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
            )
            rec = store.store_take(
                take_key=t_key,
                tts_result=tts_res,
                speaker=profile["canonical_speaker"],
                clean_text=req.text,
                style=req.style,
                scratch_mode=False,
                label=cand.label,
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


@app.get("/api/cast")
def api_list_cast() -> dict[str, Any]:
    _, _, media, cast, _, _ = _ctx()
    return {
        "profiles": cast.list_profiles(),
        "kokoro_voices": list_kokoro_voices(media),
        "gemini_voices": GEMINI_PREBUILT_VOICES,
        "openai_voices": OPENAI_VOICES,
    }


@app.put("/api/cast/{profile_id}")
def api_update_cast_profile(profile_id: str, patch: dict[str, Any]) -> dict[str, Any]:
    _, _, _, cast, _, _ = _ctx()
    updated = cast.update_profile(profile_id, patch)
    return {"profile": updated}


@app.post("/api/cast/{profile_id}/reference-clip")
async def api_upload_reference_clip(
    profile_id: str,
    files: list[UploadFile] = File(..., alias="file"),
) -> dict[str, Any]:
    _, _, _, cast, _, _ = _ctx()
    collected: list[tuple[str, bytes]] = []
    for f in files:
        raw = await f.read()
        if raw:
            collected.append((f.filename or "ref.wav", raw))
    if not collected:
        raise HTTPException(status_code=400, detail="Empty audio upload.")
    try:
        updated = cast.attach_reference_audio(profile_id, collected)
    except Exception as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    return {"profile": updated}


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


class ExportReq(BaseModel):
    rel_path: str
    scratch_mode: bool = False
    log_to_media_registry: bool = True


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


@app.get("/api/media/exports/{folder_name}/{subpath:path}")
def stream_exported_file(folder_name: str, subpath: str) -> FileResponse:
    _, _, media, _, _, _ = _ctx()
    base_exports = (media / "exports").resolve()
    fpath = (base_exports / folder_name / subpath).resolve()
    if not fpath.exists() or base_exports not in fpath.parents:
        raise HTTPException(status_code=404, detail="Exported file not found.")
    mime = "audio/mpeg" if fpath.suffix.lower() == ".mp3" else "audio/wav"
    return FileResponse(fpath, media_type=mime)
