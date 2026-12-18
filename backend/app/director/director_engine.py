from __future__ import annotations

import hashlib
import json
import os
import re
import threading
import time
from pathlib import Path
from typing import Any

from google import genai
from google.genai import types

from app.affect.metrics import calibrate_held_out_speaker_spaces, measure_acoustic_observation
from app.affect.prototypes import PILOT_PROTOTYPES, hydrate_pilot_prototypes
from app.affect.routing import RoutingPolicyConfig, RoutingPolicyStore, resolve_qwen_conditioning_rule
from app.affect.semantic_router import NARRATOR_DRY_ANCHORS, select_contextual_affect_and_routing
from app.audio.dsp import process_raw_tts_wav
from app.audio.exporter import export_bandlab_and_audacity_package
from app.audio.take_cache import TakeStore, compute_take_cache_key, slugify_chapter
from app.audio.timeline_engine import TimelineEngine
from app.parser.prose_adapter import split_prose_into_panels
from app.voices.cast_registry import CastRegistry
from app.voices.clip_bank import ClipBank
from app.voices.lexicon import PronunciationLexicon
from app.voices.providers.elevenlabs_tts import synthesize_elevenlabs_tts
from app.voices.providers.gemini_tts import synthesize_gemini_tts
from app.voices.providers.qwen_gpu_tts import (
    QWEN_BASE_REPO,
    compute_character_spk_centroid,
    synthesize_qwen_clone_experimental,
)

_DIRECTOR_LOCK = threading.RLock()


def _apply_linear_gain_db_to_wav_bytes(wav_bytes: bytes, gain_db: float) -> bytes:
    if abs(gain_db) < 0.05:
        return wav_bytes
    import io
    import numpy as np
    import soundfile as sf

    samples, sr = sf.read(io.BytesIO(wav_bytes), dtype="float32", always_2d=False)
    scale = float(10.0 ** (gain_db / 20.0))
    scaled = np.clip(samples * scale, -0.98, 0.98).astype(np.float32)
    buf = io.BytesIO()
    sf.write(buf, scaled, sr, format="WAV", subtype="PCM_16")
    return buf.getvalue()


def _build_director_system_prompt(prototypes_by_char: dict[str, list[Any]]) -> str:
    proto_lines: list[str] = []
    for cid, plist in prototypes_by_char.items():
        items_desc = ", ".join(f"'{p.prototype_id}' ({p.label}: {p.intended_delivery_summary})" for p in plist)
        proto_lines.append(f"- {cid.upper()}: {items_desc}")
    proto_catalog = "\n".join(proto_lines)

    return (
        "You are the Lead Literary & Affective Performance Director for 'The Year of Three Ships Sailing — "
        "Book One: The Absolved', an engine-agnostic full-cast dark-fantasy audiobook and affective research testbed.\n\n"
        "Convert the provided canonical manuscript scene panel into a structured JSON Director's Script while "
        "preserving all spoken words verbatim (aside from dropping purely redundant bare 'Skye said' / 'she asked' "
        "tags ONLY when speaker identity is already unmistakable from distinct voices; keep rich physical action beats on NARRATOR!).\n\n"
        "CRITICAL ARCHITECTURAL RULES:\n"
        "1. FIVE NARRATIVE CONSCIOUSNESS MODES (`narrative_mode`):\n"
        "   - 'neutral_narration': Objective third-person setting/action -> speaker='NARRATOR'\n"
        "   - 'focalized_narration': Third-person narration colored by POV perception -> speaker='NARRATOR'\n"
        "   - 'free_indirect_discourse': Unquoted thoughts/questions woven into 3rd-person tense (e.g. 'Gods, when would this get easier?', "
        "'A trick of the failing light, surely.') -> DEFAULT speaker='NARRATOR' with subtle POV inflection, AND set "
        "`gate1_flag=true` with `gate1_reason='free_indirect_discourse_boundary'` so the human author can review/toggle!\n"
        "   - 'explicit_internal_monologue': Direct first-person/italicized inner speech -> speaker=POV character, `bus='fx_internal'`\n"
        "   - 'spoken_dialogue': Quoted speech -> speaker=character (`SKYE`, `ASTARION`, `SHADOWHEART`, `LAE'ZEL`, etc.)\n"
        "     *Pay close attention to speaker attribution when precede/follow action mentions a DIFFERENT character "
        "(e.g., 'The rogue shrank slightly before the gith's glower. \"Keep speaking, istik...\"' is spoken by LAE'ZEL, NOT Astarion!).*\n\n"
        "2. TEMPORAL SCOPES & NON-BLEEDING DIRECTIONS:\n"
        "   - First output a `scene_scope` object capturing the evolving scene tension, focal_pov, and interpersonal goal.\n"
        "   - Every utterance's `acting_direction` is strictly utterance-scoped (`expires_after_utterance=true`)—never repeat a "
        "mechanical catchphrase across paragraphs! Give NARRATOR varied, restrained literary pacing cues.\n\n"
        "3. SEPARATE INTERNAL AFFECT FROM OBSERVABLE EXPRESSION:\n"
        "   - Populate `internal_affect` (`positive_affect`, `negative_affect`, `arousal`, `perceived_control`: 'none'|'low'|'mild'|'moderate'|'high'|'extreme', plus `discrete_emotions`),\n"
        "   - `expressive_regulation` (`strategy`: 'unfiltered'|'suppression'|'masking'|'theatrical_deflection'|'controlled_dominance'|'partial_softening'|'collapsed_control', `emotional_concealment`),\n"
        "   - `intended_expression`: `acting_direction` (natural language for Gemini/ElevenLabs), `recommended_prototype_id` (from catalog below for Qwen characters, or null for Narrator/Skye), "
        "`spoken_with_pauses` (insert `<short pause>` or `<pause>` ONLY at intentional dramatic clause pivots—semicolons, em-dashes, hesitations—never mid-phrase!), and `post_pause_ms` (180..1100).\n\n"
        "4. GATE 1 EXCEPTION FLAGS (`gate1_flag` boolean + `gate1_reason`):\n"
        "   - Flag ONLY genuine editorial judgment calls (~10-20% of utterances): Free Indirect Discourse boundaries, "
        "tricky multi-character speaker attributions (`speaker_confidence < 0.92`), or pivotal high-concealment emotional turns.\n\n"
        f"AVAILABLE QWEN AFFECTIVE PROTOTYPES:\n{proto_catalog}\n\n"
        "CANON PRONOUNS: Skye Amakiir uses they/them/themself exclusively."
    )


PANEL_JSON_SCHEMA: dict[str, Any] = {
    "type": "OBJECT",
    "properties": {
        "scene_scope": {
            "type": "OBJECT",
            "properties": {
                "focal_pov": {"type": "STRING"},
                "scene_goal": {"type": "STRING"},
                "scene_acting_baseline": {"type": "STRING"},
                "dominant_tension": {"type": "STRING"},
            },
            "required": ["focal_pov", "scene_goal", "scene_acting_baseline", "dominant_tension"],
        },
        "utterances": {
            "type": "ARRAY",
            "items": {
                "type": "OBJECT",
                "properties": {
                    "speaker": {"type": "STRING"},
                    "speaker_confidence": {"type": "NUMBER"},
                    "narrative_mode": {
                        "type": "STRING",
                        "enum": [
                            "neutral_narration",
                            "focalized_narration",
                            "free_indirect_discourse",
                            "explicit_internal_monologue",
                            "spoken_dialogue",
                        ],
                    },
                    "clean_text": {"type": "STRING"},
                    "spoken_with_pauses": {"type": "STRING"},
                    "trimmed_attribution": {"type": "STRING"},
                    "internal_affect": {
                        "type": "OBJECT",
                        "properties": {
                            "positive_affect": {"type": "STRING"},
                            "negative_affect": {"type": "STRING"},
                            "arousal": {"type": "STRING"},
                            "perceived_control": {"type": "STRING"},
                            "discrete_emotions": {"type": "ARRAY", "items": {"type": "STRING"}},
                        },
                        "required": [
                            "positive_affect",
                            "negative_affect",
                            "arousal",
                            "perceived_control",
                            "discrete_emotions",
                        ],
                    },
                    "expressive_regulation": {
                        "type": "OBJECT",
                        "properties": {
                            "strategy": {
                                "type": "STRING",
                                "enum": [
                                    "unfiltered",
                                    "suppression",
                                    "masking",
                                    "theatrical_deflection",
                                    "controlled_dominance",
                                    "partial_softening",
                                    "collapsed_control",
                                ],
                            },
                            "emotional_concealment": {"type": "STRING"},
                        },
                        "required": ["strategy", "emotional_concealment"],
                    },
                    "acting_direction": {"type": "STRING"},
                    "recommended_prototype_id": {"type": "STRING"},
                    "post_pause_ms": {"type": "INTEGER"},
                    "bus": {
                        "type": "STRING",
                        "enum": ["dialogue", "fx_internal", "fx_telepathy"],
                    },
                    "gate1_flag": {"type": "BOOLEAN"},
                    "gate1_reason": {"type": "STRING"},
                },
                "required": [
                    "speaker",
                    "speaker_confidence",
                    "narrative_mode",
                    "clean_text",
                    "spoken_with_pauses",
                    "internal_affect",
                    "expressive_regulation",
                    "acting_direction",
                    "post_pause_ms",
                    "bus",
                    "gate1_flag",
                    "gate1_reason",
                ],
            },
        },
    },
    "required": ["scene_scope", "utterances"],
}


class DirectorScriptStore:
    """Manages persistent Director's Scripts, 4-scope annotations, QC queues, and human-editing telemetry."""

    def __init__(self, media_path: Path):
        self.media_path = media_path
        self.dir = media_path / "director_scripts"
        self.dir.mkdir(parents=True, exist_ok=True)

    def path_for(self, slug_or_name: str) -> Path:
        slug = slugify_chapter(slug_or_name)
        return self.dir / f"{slug}.director.json"

    def list_scripts(self) -> list[dict[str, Any]]:
        out: list[dict[str, Any]] = []
        for p in sorted(self.dir.glob("*.director.json")):
            try:
                d = json.loads(p.read_text(encoding="utf-8"))
                utts = d.get("utterances", [])
                g1 = sum(1 for u in utts if u.get("gate1_flag") and not u.get("gate1_resolved"))
                g2 = sum(1 for u in utts if u.get("qc_flags") and not u.get("qc_resolved"))
                out.append(
                    {
                        "slug": d["slug"],
                        "title": d.get("title", d["slug"]),
                        "created_at": d.get("created_at", ""),
                        "utterance_count": len(utts),
                        "rendered_count": sum(1 for u in utts if u.get("active_take")),
                        "open_gate1_flags": g1,
                        "open_gate2_qc_flags": g2,
                        "audio_duration_sec": d.get("audio_duration_sec", 0.0),
                        "master_mp3_url": d.get("master_mp3_url", ""),
                    }
                )
            except Exception:
                continue
        return out

    def load(self, slug_or_name: str) -> dict[str, Any]:
        with _DIRECTOR_LOCK:
            p = self.path_for(slug_or_name)
            if not p.exists():
                raise FileNotFoundError(f"Director's script '{slug_or_name}' not found.")
            return json.loads(p.read_text(encoding="utf-8"))

    def save(self, doc: dict[str, Any]) -> dict[str, Any]:
        with _DIRECTOR_LOCK:
            slug = slugify_chapter(doc["slug"])
            doc["slug"] = slug
            p = self.dir / f"{slug}.director.json"
            tmp = p.with_suffix(".json.tmp")
            tmp.write_text(json.dumps(doc, indent=2, ensure_ascii=False), encoding="utf-8")
            os.replace(str(tmp), str(p))
            return doc


def generate_director_script_from_prose(
    raw_prose_md: str,
    slug_name: str,
    settings: dict[str, Any],
    llm_model: str = "gemini-3.8-flash",
) -> dict[str, Any]:
    """Ingest canonical prose and generate a 4-scope, 6-layer Director's Script with full inference provenance."""
    media = Path(settings["media_path"])
    vault = Path(settings["vault_path"])
    cast = CastRegistry(vault, media)
    policy = RoutingPolicyStore(media).load()
    prototypes_by_char = hydrate_pilot_prototypes(media)
    prototypes_by_char = hydrate_pilot_prototypes(media)

    meta, panels = split_prose_into_panels(raw_prose_md)
    sys_prompt = _build_director_system_prompt(prototypes_by_char)
    prompt_hash = hashlib.sha256(sys_prompt.encode("utf-8")).hexdigest()[:16]

    api_key = settings.get("gemini_api_key", "")
    if not api_key:
        raise ValueError("GEMINI_API_KEY is required to run the LLM Director's Script annotator.")

    client = genai.Client(api_key=api_key)
    scenes_out: list[dict[str, Any]] = []
    utterances_out: list[dict[str, Any]] = []

    t0 = time.perf_counter()
    global_idx = 0

    for panel in panels:
        p_idx = panel["panel_index"]
        user_msg = (
            f"Scene Panel {p_idx + 1} (Default POV: {panel['pov']}). "
            "Annotate every sentence/dialogue beat in chronological order without omitting any story prose:\n\n"
            f"{panel['prose']}"
        )
        resp = client.models.generate_content(
            model=llm_model,
            contents=user_msg,
            config=types.GenerateContentConfig(
                system_instruction=sys_prompt,
                response_mime_type="application/json",
                response_schema=PANEL_JSON_SCHEMA,
                temperature=0.2,
            ),
        )
        parsed_panel = json.loads(resp.text or "{}")
        sc_obj = parsed_panel.get("scene_scope", {})
        scene_id = f"scene_{p_idx + 1:02d}"
        scenes_out.append(
            {
                "scene_id": scene_id,
                "panel_index": p_idx,
                "word_count": panel["word_count"],
                "reset_on_panel_boundary": True,
                **sc_obj,
            }
        )

        for u_raw in parsed_panel.get("utterances", []):
            clean_txt = re.sub(r"\s+", " ", (u_raw.get("clean_text") or "").strip())
            if not clean_txt:
                continue
            spk_raw = (u_raw.get("speaker") or "NARRATOR").strip().upper().replace("’", "'")
            prof = cast.resolve_speaker(spk_raw)
            cid = prof["id"]
            canon_spk = prof["canonical_speaker"]

            txt_hash = hashlib.sha256(f"{canon_spk}|{clean_txt}".encode("utf-8")).hexdigest()[:10]
            utt_id = f"u_{slugify_chapter(slug_name)}_{global_idx:04d}_{txt_hash}"

            rec_proto = (u_raw.get("recommended_prototype_id") or "").strip() or None
            if cid in prototypes_by_char:
                valid_pids = {p.prototype_id for p in prototypes_by_char[cid]}
                if rec_proto not in valid_pids:
                    rec_proto = next(p.prototype_id for p in prototypes_by_char[cid] if p.is_trait_baseline)
            else:
                rec_proto = None

            # Determine provisional routing plan with explicit rule provenance
            if canon_spk == "NARRATOR":
                routing_plan = {
                    "engine": "qwen_clone",
                    "conditioning_mode": f"narrator_{policy.narrator_anchor_mode}",
                    "segmenter": policy.narrator_segmenter,
                    "gain_trim_db": 0.0,
                    "rule_triggered": f"narrator->{policy.narrator_anchor_mode}+{policy.narrator_segmenter}",
                }
            elif cid == "skye":
                routing_plan = {
                    "engine": "gemini_tts",
                    "model_id": policy.skye_gemini_model,
                    "voice_id": policy.skye_gemini_voice,
                    "language_code": policy.skye_language_code,
                    "dialect_hint": policy.skye_dialect_hint,
                    "gain_trim_db": policy.gemini_loudness_trim_db,
                    "rule_triggered": "skye->gemB_sulafat_enGB_with_trim",
                }
            elif prof.get("master_voice", {}).get("provider") == "elevenlabs_tts":
                mv = prof["master_voice"]
                routing_plan = {
                    "engine": "elevenlabs_tts",
                    "model_id": mv.get("elevenlabs_model", "eleven_v4"),
                    "voice_id": mv.get("elevenlabs_voice_id", ""),
                    "gain_trim_db": policy.elevenlabs_loudness_trim_db,
                    "rule_triggered": "cast_locked->elevenlabs_v4",
                }
            else:
                q_rule = resolve_qwen_conditioning_rule(rec_proto, policy)
                routing_plan = {
                    "engine": "qwen_clone",
                    "prototype_id": rec_proto,
                    "gain_trim_db": 0.0,
                    **q_rule,
                }

            g1_flag = bool(u_raw.get("gate1_flag")) or float(u_raw.get("speaker_confidence", 1.0)) < 0.90
            g1_reason = (u_raw.get("gate1_reason") or "").strip()
            if not g1_reason and float(u_raw.get("speaker_confidence", 1.0)) < 0.90:
                g1_reason = f"low_speaker_confidence ({u_raw.get('speaker_confidence'):.2f})"

            utterances_out.append(
                {
                    "index": global_idx,
                    "utterance_id": utt_id,
                    "content_hash": txt_hash,
                    "scene_id": scene_id,
                    "panel_index": p_idx,
                    "speaker": canon_spk,
                    "character_id": cid,
                    "display_speaker": prof["display_name"],
                    "speaker_color": prof.get("color", "#c99a45"),
                    "speaker_confidence": round(float(u_raw.get("speaker_confidence", 0.98)), 3),
                    "narrative_mode": u_raw.get("narrative_mode", "spoken_dialogue"),
                    "clean_text": clean_txt,
                    "spoken_with_pauses": (u_raw.get("spoken_with_pauses") or clean_txt).strip(),
                    "trimmed_attribution": (u_raw.get("trimmed_attribution") or "").strip(),
                    "internal_affect": u_raw.get("internal_affect", {}),
                    "expressive_regulation": u_raw.get("expressive_regulation", {}),
                    "intended_expression": {
                        "interpretive": {
                            "acting_direction": (u_raw.get("acting_direction") or "natural, in-character").strip(),
                            "recommended_prototype_id": rec_proto,
                        },
                        "deterministic": {
                            "post_pause_ms": max(140, min(1400, int(u_raw.get("post_pause_ms", 420)))),
                            "bus": u_raw.get("bus", "dialogue"),
                        },
                    },
                    "expires_after_utterance": True,
                    "routing_plan": routing_plan,
                    "gate1_flag": g1_flag,
                    "gate1_reason": g1_reason,
                    "gate1_resolved": False,
                    "active_take": None,
                    "takes": [],
                    "acoustic_observation": None,
                    "qc_flags": [],
                    "qc_resolved": False,
                    "qc_resolution_kind": None,
                    "regeneration_count": 0,
                }
            )
            global_idx += 1

    elapsed = round(time.perf_counter() - t0, 2)
    doc = {
        "slug": slugify_chapter(slug_name),
        "filename": f"{slugify_chapter(slug_name)}.md",
        "title": meta.get("title") or slug_name,
        "chapter_number": meta.get("chapter_number", 7),
        "pov": meta.get("pov", "Skye"),
        "frontmatter": meta,
        "created_at": time.strftime("%Y-%m-%dT%H:%M:%S"),
        "inference_provenance": {
            "llm_model": llm_model,
            "system_prompt_sha256": prompt_hash,
            "routing_policy_version": policy.policy_version,
            "annotation_latency_sec": elapsed,
            "panel_count": len(panels),
        },
        "manuscript_panels": panels,
        "scenes": scenes_out,
        "utterances": utterances_out,
        "audio_duration_sec": 0.0,
        "master_mp3_url": "",
        "export_folder_name": "",
        "telemetry": {
            "active_human_editing_sec": 0.0,
            "editing_min_per_audio_min": 0.0,
            "total_utterances": len(utterances_out),
            "gate1_initial_flags": sum(1 for u in utterances_out if u["gate1_flag"]),
            "gate2_initial_qc_flags": 0,
            "qc_false_positive_count": 0,
            "qc_true_positive_count": 0,
            "total_regenerations": 0,
            "regeneration_events": [],
            "first_pass_accepted_count": len(utterances_out),
            "first_pass_acceptance_rate": 1.0,
        },
    }
    return DirectorScriptStore(media).save(doc)


def build_pitch_filtered_qwen_centroids(media: Path, char_ids: list[str]) -> dict[str, Any]:
    """
    Build 10-clip Qwen speaker centroids per character while filtering out theatrical falsetto / shriek
    clips (e.g., med_f0 > 165 Hz or P90 > 245 Hz on male baritones) that otherwise induce octave-jump drift.
    """
    import librosa
    import numpy as np

    cb = ClipBank(media)
    male_baritone_ids = {
        "astarion", "gale", "halsin", "wyll", "aradin", "raphael",
        "dammon", "zevlor", "gortash", "elminster", "dream_guardian",
    }
    qwen_centroids: dict[str, Any] = {}

    # Build 4-register studio-dry Narrator speaker centroid so emotional register shifts never drift in vocal identity
    narr_wavs = [
        media / meta["wav_rel"]
        for meta in NARRATOR_DRY_ANCHORS.values()
        if (media / meta["wav_rel"]).exists()
    ]
    if narr_wavs:
        try:
            qwen_centroids["narrator"] = compute_character_spk_centroid(narr_wavs)
        except Exception:
            pass

    for cid in char_ids:
        if cid == "narrator":
            continue
        candidates = [
            c
            for c in cb.get_clips_for_character(cid)
            if 3.5 <= float(c.get("duration_sec", 0.0)) <= 11.5
            and "grunting" not in c.get("filename", "").lower()
        ]
        selected_wavs: list[Path] = []
        for c in candidates:
            wp = media / c["rel_media_path"]
            if not wp.exists():
                continue
            if cid in male_baritone_ids:
                y, sr = librosa.load(str(wp), sr=24000, mono=True)
                f0 = librosa.yin(y, fmin=65.0, fmax=450.0, sr=sr)
                voiced = f0[(f0 > 70.0) & (f0 < 430.0)]
                if len(voiced) >= 6:
                    med_f0 = float(np.median(voiced))
                    p90_f0 = float(np.percentile(voiced, 90))
                    if med_f0 > 165.0 or p90_f0 > 245.0:
                        continue
            selected_wavs.append(wp)
            if len(selected_wavs) >= 10:
                break

        if not selected_wavs:
            selected_wavs = [media / c["rel_media_path"] for c in candidates[:10] if (media / c["rel_media_path"]).exists()]
        if selected_wavs:
            qwen_centroids[cid] = compute_character_spk_centroid(selected_wavs)
    return qwen_centroids


def _measure_sub75_rumble_ratio(wav_path: Path) -> float:
    import librosa
    import numpy as np

    try:
        y, sr = librosa.load(str(wav_path), sr=24000, mono=True)
        if len(y) < 2048:
            return 0.0
        S = np.abs(librosa.stft(y, n_fft=2048))
        freqs = librosa.fft_frequencies(sr=sr, n_fft=2048)
        sub75 = float(np.mean(S[freqs < 75.0, :] ** 2))
        voice = float(np.mean(S[(freqs >= 120.0) & (freqs <= 4000.0), :] ** 2))
        return round(sub75 / max(voice, 1e-12), 4)
    except Exception:
        return 0.0


def _evaluate_advisory_qc_flags(
    utt: dict[str, Any],
    obs_dict: dict[str, Any],
    wav_path: Path | None = None,
) -> list[dict[str, str]]:
    """Advisory Post-Synthesis Quality Control (Layer 5 anomaly detector)."""
    flags: list[dict[str, str]] = []
    clean_txt = utt["clean_text"]
    clen = len(clean_txt)
    dur_sec = float(obs_dict.get("duration_sec", 0.0))
    wer = float(obs_dict.get("whisper_wer", 0.0))
    cer = float(obs_dict.get("whisper_cer", 0.0))
    if clen >= 22 and wer > 0.20 and cer > 0.11:
        flags.append(
            {
                "code": "asr_word_mismatch",
                "severity": "warn",
                "detail": f"Whisper WER={wer*100:.0f}% ('{obs_dict.get('whisper_transcript', '')[:70]}')",
            }
        )

    # Check male baritone octave/falsetto flip (e.g., Astarion jumping > 188 Hz into soprano/mezzo register)
    male_baritone_speakers = {
        "ASTARION", "GALE", "HALSIN", "WYLL", "ARADIN", "RAPHAEL",
        "DAMMON", "ZEVLOR", "GORTASH", "ELMINSTER",
    }
    f0_med = obs_dict.get("f0_median_hz")
    spk_up = (utt.get("speaker") or "").upper()
    if spk_up in male_baritone_speakers and f0_med is not None and float(f0_med) > 188.0:
        flags.append(
            {
                "code": "male_baritone_register_flip",
                "severity": "warn",
                "detail": f"Median F0={float(f0_med):.1f} Hz jumped above male baritone ceiling (188 Hz)",
            }
        )

    # Check youth/child anti-chipmunk F0 ceiling
    if f0_med is not None and any(tok in spk_up for tok in ("(YOUNG)", "(CHILD)", "(AGE ")):
        youth_cap = 165.0 if "AGE 17" in spk_up else (238.0 if "AGE 10" in spk_up else 258.0)
        if float(f0_med) > youth_cap:
            flags.append(
                {
                    "code": "youth_chipmunk_register",
                    "severity": "warn",
                    "detail": f"Youth F0={float(f0_med):.1f} Hz exceeded natural ceiling ({youth_cap:.0f} Hz)",
                }
            )

    # Check sub-bass thunder/explosion boom hallucination (<75 Hz, strictly on Qwen clone takes)
    if (
        utt.get("routing_plan", {}).get("engine") == "qwen_clone"
        and wav_path is not None
        and wav_path.exists()
    ):
        sub75_ratio = _measure_sub75_rumble_ratio(wav_path)
        if sub75_ratio > 0.35:
            flags.append(
                {
                    "code": "low_freq_rumble_artifact",
                    "severity": "warn",
                    "detail": f"Sub-75 Hz rumble/boom energy ratio={sub75_ratio:.2f} detected",
                }
            )

    if obs_dict.get("wavlm_within_human_p10") is False:
        z_val = float(obs_dict.get("wavlm_calibrated_zscore") or 0.0)
        # Ultra-short (<1.8s) clips have higher WavLM frame-pooling variance; require stronger deviation
        if dur_sec >= 1.8 or z_val < -2.6:
            flags.append(
                {
                    "code": "speaker_identity_drift",
                    "severity": "warn",
                    "detail": (
                        f"WavLM sim={obs_dict.get('wavlm_cosine_to_centroid')} "
                        f"(z={z_val:.2f}σ, below human P10)"
                    ),
                }
            )

    max_p = float(obs_dict.get("max_internal_pause_ms", 0.0))
    spoken_p = utt.get("spoken_with_pauses", "")
    has_long_tag = "<pause>" in spoken_p.lower() or "<long pause>" in spoken_p.lower()
    has_sentence_or_ellipsis_break = bool(
        re.search(r"[.?!…—]\s+\S|<short pause>", spoken_p, flags=re.IGNORECASE)
    )
    pause_limit_ms = 1420.0 if (has_long_tag or has_sentence_or_ellipsis_break) else 780.0
    if max_p > pause_limit_ms:
        flags.append(
            {
                "code": "unexpected_internal_pause",
                "severity": "info",
                "detail": f"Internal silence gap of {max_p:.0f} ms detected mid-utterance (limit {pause_limit_ms:.0f} ms)",
            }
        )

    wps = float(obs_dict.get("articulation_rate_wps", 3.0))
    if clen >= 28 and (wps > 5.2 or wps < 1.5):
        flags.append(
            {
                "code": "speaking_rate_outlier",
                "severity": "info",
                "detail": f"Speaking rate {wps:.2f} words/sec outside normal narrative range",
            }
        )
    return flags


def synthesize_director_utterance(
    utt: dict[str, Any],
    settings: dict[str, Any],
    policy: RoutingPolicyConfig,
    prototypes_by_char: dict[str, list[Any]],
    qwen_centroids: dict[str, Any],
    held_out_centroids: dict[str, Any],
    calibrations: dict[str, Any],
    force_new_seed: int | None = None,
    max_auto_retries: int = 3,
) -> tuple[dict[str, Any], dict[str, Any], list[dict[str, str]]]:
    """
    Synthesize a single Director's Script utterance according to its `routing_plan`, score Layer-5 QC,
    and automatically self-heal stochastic defects (register flips, rumble booms, ASR drops) before human review.
    """
    base_seed = force_new_seed if force_new_seed is not None else 202
    rp = utt["routing_plan"]
    engine = rp["engine"]
    # Allow self-healing retries on Qwen stochastic generation (3 in batch mode, 2 on manual re-spin for warn-level defects)
    allowed_retries = max_auto_retries if engine == "qwen_clone" else 0
    if force_new_seed is not None and allowed_retries > 2:
        allowed_retries = 2

    best_bundle: tuple[dict[str, Any], dict[str, Any], list[dict[str, str]]] | None = None
    best_penalty = 999999.0

    for attempt in range(allowed_retries + 1):
        cur_seed = base_seed + attempt * 107
        rec, obs_dict, qc_flags = _synthesize_director_utterance_once(
            utt=utt,
            settings=settings,
            policy=policy,
            prototypes_by_char=prototypes_by_char,
            qwen_centroids=qwen_centroids,
            held_out_centroids=held_out_centroids,
            calibrations=calibrations,
            seed_val=cur_seed,
            is_manual_spin=(force_new_seed is not None or attempt > 0),
        )
        warn_count = sum(1 for f in qc_flags if f.get("severity") == "warn")
        info_count = len(qc_flags) - warn_count
        wer_pen = float(obs_dict.get("whisper_wer", 0.0)) * 2.0
        sim_bonus = float(obs_dict.get("wavlm_cosine_to_centroid") or 0.9)
        penalty = warn_count * 100.0 + info_count * 15.0 + wer_pen - sim_bonus
        if penalty < best_penalty:
            best_penalty = penalty
            best_bundle = (rec, obs_dict, qc_flags)

        # Accept immediately if clean (or on manual spin if zero warn-level defects)
        if len(qc_flags) == 0 or (force_new_seed is not None and warn_count == 0):
            break

    assert best_bundle is not None
    return best_bundle


def _synthesize_director_utterance_once(
    utt: dict[str, Any],
    settings: dict[str, Any],
    policy: RoutingPolicyConfig,
    prototypes_by_char: dict[str, list[Any]],
    qwen_centroids: dict[str, Any],
    held_out_centroids: dict[str, Any],
    calibrations: dict[str, Any],
    seed_val: int = 202,
    is_manual_spin: bool = False,
) -> tuple[dict[str, Any], dict[str, Any], list[dict[str, str]]]:
    media = Path(settings["media_path"])
    lexicon = PronunciationLexicon(media)
    store = TakeStore(media)
    cb = ClipBank(media)

    rp = utt["routing_plan"]
    engine = rp["engine"]
    acting_dir = utt["intended_expression"]["interpretive"]["acting_direction"]
    spoken_pauses = utt.get("spoken_with_pauses") or utt["clean_text"]
    tagged_lex, applied_1 = lexicon.apply_to_text(spoken_pauses, provider=engine)
    clean_lex, applied_2 = lexicon.apply_to_text(utt["clean_text"], provider=engine)
    applied = list(dict.fromkeys(applied_1 + applied_2))

    gain_trim_db = float(rp.get("gain_trim_db", 0.0))
    pitch_st = float(rp.get("pitch_semitones", 0.0))
    des_speed = float(rp.get("speed", 0.98 if engine == "qwen_clone" else 1.0))

    if engine == "gemini_tts":
        v_id = rp.get("voice_id", policy.skye_gemini_voice)
        m_id = rp.get("model_id", policy.skye_gemini_model)
        tts_res = synthesize_gemini_tts(
            spoken_with_tags=tagged_lex,
            style=acting_dir,
            voice_name_or_id=v_id,
            api_key=settings.get("gemini_api_key", ""),
            model_id=m_id,
            language_code=rp.get("language_code", "en-GB"),
            dialect_hint=rp.get("dialect_hint", ""),
            lexicon_applied=applied,
        )
        t_key = compute_take_cache_key(
            utt["speaker"],
            "gemini_tts",
            f"{v_id}@{m_id}:enGB",
            tagged_lex,
            acting_dir,
            False,
            seed_val if is_manual_spin else 0,
            speed=des_speed,
            pitch_semitones=pitch_st,
        )
        rec = store.store_take(
            take_key=t_key,
            tts_result=tts_res,
            speaker=utt["speaker"],
            clean_text=utt["clean_text"],
            style=acting_dir,
            scratch_mode=False,
            label=f"Gemini ({v_id})",
            pitch_semitones=pitch_st,
            desired_speed=des_speed,
        )
        wav_path = store.cache_dir / rec["wav_filename"]
        if abs(gain_trim_db) >= 0.05:
            trimmed = _apply_linear_gain_db_to_wav_bytes(wav_path.read_bytes(), gain_trim_db)
            wav_path.write_bytes(trimmed)

    elif engine == "elevenlabs_tts":
        v_id = rp.get("voice_id", "")
        m_id = rp.get("model_id", "eleven_v4")
        tts_res = synthesize_elevenlabs_tts(
            clean_text=clean_lex,
            style=acting_dir,
            voice_id=v_id,
            api_key=settings.get("elevenlabs_api_key", ""),
            model_id=m_id,
            lexicon_applied=applied,
        )
        t_key = compute_take_cache_key(
            utt["speaker"],
            "elevenlabs_tts",
            f"{v_id}@{m_id}",
            clean_lex,
            acting_dir,
            False,
            seed_val if is_manual_spin else 0,
            speed=des_speed,
            pitch_semitones=pitch_st,
        )
        rec = store.store_take(
            take_key=t_key,
            tts_result=tts_res,
            speaker=utt["speaker"],
            clean_text=utt["clean_text"],
            style=acting_dir,
            scratch_mode=False,
            label="ElevenLabs",
            pitch_semitones=pitch_st,
            desired_speed=des_speed,
        )
        wav_path = store.cache_dir / rec["wav_filename"]
        if abs(gain_trim_db) >= 0.05:
            trimmed = _apply_linear_gain_db_to_wav_bytes(wav_path.read_bytes(), gain_trim_db)
            wav_path.write_bytes(trimmed)

    else:
        # Qwen3-TTS (Narrator Literary Anchor OR Character Conditional Config C / Config B / Alpha-Blend / Cast Clone)
        cid = utt["character_id"]
        ov_emb = None
        label_short = "Qwen3"

        if utt["speaker"] == "NARRATOR":
            sem_narr = select_contextual_affect_and_routing("narrator", acting_dir, utt["clean_text"])
            reg_key = rp.get("narrator_register") or sem_narr["narrator_register"] or "literary_measured"
            reg_meta = NARRATOR_DRY_ANCHORS.get(reg_key, NARRATOR_DRY_ANCHORS["literary_measured"])
            cand_path = media / (rp.get("narrator_wav_rel") or reg_meta["wav_rel"])
            lit_fallback = media / policy.narrator_literary_wav
            if policy.narrator_anchor_mode == "literary_measured" and (cand_path.exists() or lit_fallback.exists()):
                ref_wav = cand_path if cand_path.exists() else lit_fallback
                txt_p = ref_wav.with_suffix(".txt")
                ref_tx = (
                    txt_p.read_text(encoding="utf-8").strip()
                    if txt_p.exists()
                    else (reg_meta["transcript"] or policy.narrator_literary_transcript)
                )
                ov_emb = qwen_centroids.get("narrator")
                label_short = reg_meta["label"]
            else:
                c0 = cb.get_clip_by_id("e785452b6dd364")
                ref_wav = media / c0["rel_media_path"]
                ref_tx = c0.get("transcript", "")
                label_short = "Qwen3 PromoRef"
        else:
            is_var = bool(rp.get("is_variant"))
            plist = [] if is_var else prototypes_by_char.get(cid, [])
            proto_id = rp.get("prototype_id")
            chosen_proto = next((p for p in plist if p.prototype_id == proto_id), None)
            if not chosen_proto and plist:
                chosen_proto = next((p for p in plist if p.is_trait_baseline), plist[0])

            if chosen_proto:
                ref_wav = media / chosen_proto.rel_media_path
                ref_tx = chosen_proto.verbatim_transcript
                cond_mode = rp.get("conditioning_mode", "cfgC_hybrid_centroid")
                alpha = float(rp.get("centroid_alpha", 1.0 if cond_mode == "cfgC_hybrid_centroid" else 0.0))
                if alpha >= 0.99 and cid in qwen_centroids:
                    ov_emb = qwen_centroids[cid]
                    label_short = f"Cfg-C · {chosen_proto.prototype_id.split('_', 1)[-1]}"
                elif 0.01 < alpha < 0.99 and cid in qwen_centroids:
                    import torch

                    proto_emb = compute_character_spk_centroid([ref_wav])
                    cent_emb = qwen_centroids[cid].to(proto_emb.device).float()
                    p_f = proto_emb.float()
                    target_norm = float((1.0 - alpha) * torch.linalg.norm(p_f) + alpha * torch.linalg.norm(cent_emb))
                    blended = (1.0 - alpha) * (p_f / torch.linalg.norm(p_f)) + alpha * (
                        cent_emb / torch.linalg.norm(cent_emb)
                    )
                    ov_emb = (blended / torch.clamp(torch.linalg.norm(blended), min=1e-8) * target_norm).to(
                        proto_emb.dtype
                    )
                    label_short = f"α={alpha:.2f} · {chosen_proto.prototype_id.split('_', 1)[-1]}"
                else:
                    ov_emb = None
                    label_short = f"Cfg-B · {chosen_proto.prototype_id.split('_', 1)[-1]}"
            else:
                pref_cid = rp.get("preferred_clip_id") or None
                lookup_cid = rp.get("clip_character_id") or cid
                best_c = (cb.get_clip_by_id(pref_cid) if pref_cid else None) or cb.select_best_reference_clip(
                    lookup_cid, style=acting_dir, preferred_clip_id=pref_cid
                ) or cb.select_best_reference_clip(cid, style=acting_dir, preferred_clip_id=pref_cid)
                if not best_c:
                    raise ValueError(f"No reference clip available for {cid} ({utt['speaker']})")
                ref_wav = media / best_c["rel_media_path"]
                ref_tx = best_c.get("transcript", "")
                if not is_var and cid in qwen_centroids:
                    ov_emb = qwen_centroids[cid]
                    label_short = f"Cfg-C · {cid}"
                else:
                    label_short = f"Qwen3 · {Path(ref_wav).stem[:18]}"

        is_narr = utt["speaker"] == "NARRATOR"
        exp_res = synthesize_qwen_clone_experimental(
            spoken_with_tags=tagged_lex,
            clean_text=clean_lex,
            reference_wav_path=ref_wav,
            reference_transcript=ref_tx,
            override_spk_embedding=ov_emb,
            segmenter_mode=rp.get("segmenter", policy.narrator_segmenter),
            seed=seed_val,
            speed=des_speed,
            temperature=0.62 if is_narr else 0.76,
            subtalker_temperature=0.72 if is_narr else 0.84,
            top_p=0.86 if is_narr else 0.90,
        )
        from app.voices.providers.base import TTSResult

        tts_res = TTSResult(
            wav_bytes=exp_res["wav_bytes"],
            sample_rate=exp_res["sample_rate"],
            provider="qwen_clone",
            model=f"{QWEN_BASE_REPO} ({exp_res['mode_tag']})",
            voice_id=ref_wav.name,
            latency_ms=exp_res["latency_ms"],
            lexicon_applied=applied,
        )
        t_key = compute_take_cache_key(
            utt["speaker"],
            "qwen_clone",
            f"{ref_wav.name}:{rp.get('conditioning_mode','cfgC')}:s{seed_val}",
            clean_lex,
            tagged_lex,
            False,
            0,
            speed=des_speed,
            pitch_semitones=pitch_st,
        )
        rec = store.store_take(
            take_key=t_key,
            tts_result=tts_res,
            speaker=utt["speaker"],
            clean_text=utt["clean_text"],
            style=acting_dir,
            scratch_mode=False,
            label=label_short,
            pitch_semitones=pitch_st,
            desired_speed=des_speed,
        )
        wav_path = store.cache_dir / rec["wav_filename"]

    cid_lookup = utt["character_id"]
    is_var_utt = bool(rp.get("is_variant"))
    obs = measure_acoustic_observation(
        wav_path=wav_path,
        target_text=utt["clean_text"],
        held_out_centroid=None if is_var_utt else held_out_centroids.get(cid_lookup),
        calibration=None if is_var_utt else calibrations.get(cid_lookup),
    )
    obs_dict = obs.model_dump()
    qc_flags = _evaluate_advisory_qc_flags(utt, obs_dict, wav_path=wav_path)
    return rec, obs_dict, qc_flags


def infer_pilot_prototype_from_style(
    cid: str,
    style_str: str,
    clean_text: str = "",
    prev_context: str = "",
    prototypes_by_char: dict[str, list[Any]] | None = None,
) -> str | None:
    """Context-aware mapping from [Style] tags, line semantics, and narrative context onto character prototypes."""
    avail = (prototypes_by_char or {}).get(cid)
    if avail:
        res = select_contextual_affect_and_routing(
            character_id=cid,
            style_tag=style_str,
            clean_text=clean_text,
            prev_context=prev_context,
            available_prototypes=avail,
        )
        if res.get("prototype_id"):
            return res["prototype_id"]
    s = f"{style_str} {clean_text[:40]}".lower()
    if cid == "astarion":
        if any(k in s for k in ("menac", "purr", "silky", "low", "velvet", "threat", "predator", "whisper", "lean", "close")):
            return "ast_velvet_menace"
        if any(k in s for k in ("haunt", "raw", "trauma", "quiet", "hollow", "somber", "shaken", "grief", "vulnerable")):
            return "ast_unmasked_trauma"
        if any(k in s for k in ("bitter", "cynic", "disgust", "angry", "snarl", "spit", "resent", "scoff")):
            return "ast_bitter_cynicism"
        if any(k in s for k in ("honey", "plead", "urgent", "charm", "coax", "sweet", "flirt")):
            return "ast_honeyed_entreaty"
        if any(k in s for k in ("sardon", "sarcas", "wry", "mock", "dry", "drawl", "amused", "theatric", "teas")):
            return "ast_sardonic_deflection"
        return "ast_poised_baseline"

    if cid == "shadowheart":
        if any(k in s for k in ("menac", "cold", "icy", "threat", "sharp", "warning", "venom", "steel")):
            return "sh_cool_menace"
        if any(k in s for k in ("grief", "pain", "shock", "hurt", "broken", "fear", "haunt", "trembl", "distress")):
            return "sh_raw_grief"
        if any(k in s for k in ("warm", "soft", "gentle", "tender", "concern", "kind", "sympath", "wistful")):
            return "sh_reluctant_warmth"
        if any(k in s for k in ("sarcas", "dry", "biting", "deflect", "wry", "mock", "snide")):
            return "sh_defensive_sarcasm"
        if any(k in s for k in ("hush", "whisper", "vigilan", "tense", "urgent", "careful")):
            return "sh_hushed_vigilance"
        return "sh_guarded_neutral"

    if cid == "laezel":
        if any(k in s for k in ("low", "intimat", "quiet", "solemn", "grave", "reveren", "murmur")):
            return "lae_low_intimate"
        if any(k in s for k in ("threat", "snarl", "growl", "danger", "lethal", "warning", "furious", "rage")):
            return "lae_imperious_threat"
        if any(k in s for k in ("urgent", "bark", "shout", "combat", "strike", "command", "fierce")):
            return "lae_urgent_combat"
        if any(k in s for k in ("contempt", "scorn", "disgust", "mock", "sneer", "deris", "irritat")):
            return "lae_wry_contempt"
        return "lae_martial_protocol"

    return None


def build_director_script_from_audioscript(
    raw_script_md: str,
    filename: str,
    settings: dict[str, Any],
) -> dict[str, Any]:
    """
    Convert an existing YTSS Audioscript (.md) directly into a 4-scope Phase 2 Director's Script
    with strict per-turn style expiration (`expires_after_utterance=True`) and configurable routing.
    """
    from app.parser.script_md import parse_script_markdown

    media = Path(settings["media_path"])
    vault = Path(settings["vault_path"])
    cast = CastRegistry(vault, media)
    policy = RoutingPolicyStore(media).load()
    prototypes_by_char = hydrate_pilot_prototypes(media)

    parsed = parse_script_markdown(raw_script_md, filename)
    meta = parsed.get("frontmatter", {})
    turns = parsed.get("turns", [])
    slug = slugify_chapter(filename)

    scene_obj = {
        "scene_id": "scene_01",
        "panel_index": 0,
        "word_count": sum(len(t["clean_text"].split()) for t in turns),
        "reset_on_panel_boundary": True,
        "focal_pov": str(meta.get("pov") or "Skye"),
        "scene_goal": f"Full-cast table-read performance of {meta.get('title') or filename}",
        "scene_acting_baseline": "Measured dark-fantasy literary narration with character-grounded dramatic dialogue",
        "dominant_tension": "Sustained narrative momentum with strict turn-level style expiration",
    }

    utterances_out: list[dict[str, Any]] = []
    for idx, t in enumerate(turns):
        prof = cast.resolve_speaker(t["speaker"])
        canon_spk = prof["canonical_speaker"]
        cid = prof["id"]
        mv = prof.get("master_voice", {})
        is_var = "active_variant" in prof
        style_str = (t.get("style") or "").strip()
        clean_txt = t["clean_text"]
        spoken_pauses = t.get("spoken_with_tags") or clean_txt
        bus = t.get("bus", "dialogue")
        pitch_st = float(mv.get("pitch_semitones", 0.0))
        spd = float(mv.get("speed", 0.98))

        prev_ctx = ""
        if idx > 0:
            pt = turns[idx - 1]
            prev_ctx = f"{pt.get('style', '')} {pt.get('clean_text', '')[:160]}".strip()

        sem_route = select_contextual_affect_and_routing(
            character_id="narrator" if canon_spk == "NARRATOR" else cid,
            style_tag=style_str,
            clean_text=clean_txt,
            prev_context=prev_ctx,
            available_prototypes=None if is_var else prototypes_by_char.get(cid),
        )
        eff_acting_dir = sem_route["acting_direction"]

        if canon_spk == "NARRATOR":
            n_mode = "neutral_narration"
            n_reg = sem_route.get("narrator_register") or "literary_measured"
            routing_plan: dict[str, Any] = {
                "engine": "qwen_clone",
                "conditioning_mode": f"narrator_{n_reg}",
                "narrator_register": n_reg,
                "narrator_wav_rel": sem_route.get("narrator_wav_rel", policy.narrator_literary_wav),
                "segmenter": policy.narrator_segmenter,
                "gain_trim_db": 0.0,
                "pitch_semitones": 0.0,
                "speed": 0.98,
                "rule_triggered": f"narrator->{n_reg}+{policy.narrator_segmenter}",
            }
        elif cid == "skye":
            n_mode = "explicit_internal_monologue" if bus == "fx_internal" else "spoken_dialogue"
            routing_plan = {
                "engine": "gemini_tts",
                "model_id": policy.skye_gemini_model,
                "voice_id": mv.get("gemini_voice") or policy.skye_gemini_voice,
                "language_code": policy.skye_language_code,
                "dialect_hint": policy.skye_dialect_hint,
                "gain_trim_db": policy.gemini_loudness_trim_db,
                "pitch_semitones": pitch_st,
                "speed": spd if abs(spd - 1.0) >= 0.02 else 1.0,
                "is_variant": is_var,
                "rule_triggered": "skye->gemB_sulafat_enGB_with_trim",
            }
        elif mv.get("provider") == "gemini_tts":
            n_mode = "spoken_dialogue"
            routing_plan = {
                "engine": "gemini_tts",
                "model_id": mv.get("gemini_model", "gemini-3.8-flash-tts"),
                "voice_id": mv.get("gemini_voice", "Kore"),
                "language_code": prof.get("language_code", "en-GB"),
                "dialect_hint": "Educated Southern British accent" if prof.get("language_code", "en-GB") == "en-GB" else "",
                "gain_trim_db": policy.gemini_loudness_trim_db,
                "pitch_semitones": pitch_st,
                "speed": spd,
                "is_variant": is_var,
                "rule_triggered": "cast_locked->gemini_3.8_enGB",
            }
        elif mv.get("provider") == "elevenlabs_tts":
            n_mode = "spoken_dialogue"
            routing_plan = {
                "engine": "elevenlabs_tts",
                "model_id": mv.get("elevenlabs_model", "eleven_v4"),
                "voice_id": mv.get("elevenlabs_voice_id", ""),
                "gain_trim_db": policy.elevenlabs_loudness_trim_db,
                "pitch_semitones": pitch_st,
                "speed": 1.0,
                "is_variant": is_var,
                "rule_triggered": "cast_locked->elevenlabs_v4",
            }
        else:
            n_mode = "explicit_internal_monologue" if bus == "fx_internal" else "spoken_dialogue"
            rec_proto = None if is_var else (
                sem_route.get("prototype_id")
                or infer_pilot_prototype_from_style(cid, style_str, clean_txt, prev_ctx, prototypes_by_char)
            )
            q_rule = resolve_qwen_conditioning_rule(rec_proto, policy)
            pref_clip = mv.get("preferred_clip_id") or ("eb93e6e2d5fbdd" if cid == "eleah" else "")
            routing_plan = {
                "engine": "qwen_clone",
                "prototype_id": rec_proto,
                "preferred_clip_id": pref_clip,
                "clip_character_id": prof.get("clip_character_id", cid),
                "is_variant": is_var,
                "gain_trim_db": 0.0,
                "pitch_semitones": pitch_st,
                "speed": float(mv.get("speed", 0.98)) if is_var else 0.98,
                **q_rule,
            }

        txt_hash = hashlib.sha256(f"{canon_spk}|{clean_txt}".encode("utf-8")).hexdigest()[:10]
        utterances_out.append(
            {
                "index": idx,
                "utterance_id": f"u_{slug}_{idx:04d}_{txt_hash}",
                "content_hash": txt_hash,
                "source_turn_hash": t["content_hash"],
                "scene_id": "scene_01",
                "panel_index": 0,
                "speaker": canon_spk,
                "character_id": cid,
                "display_speaker": prof["display_name"],
                "speaker_color": prof.get("color", "#c99a45"),
                "speaker_confidence": 1.0,
                "narrative_mode": n_mode,
                "clean_text": clean_txt,
                "spoken_with_pauses": spoken_pauses,
                "trimmed_attribution": "",
                "internal_affect": {"arousal": "moderate", "dominant_cluster": sem_route.get("dominant_cluster", "poised_conversational")},
                "expressive_regulation": {"strategy": "audioscript_authored", "emotional_concealment": "unspecified"},
                "intended_expression": {
                    "interpretive": {
                        "acting_direction": eff_acting_dir,
                        "recommended_prototype_id": routing_plan.get("prototype_id"),
                    },
                    "deterministic": {
                        "post_pause_ms": int(t.get("post_pause_ms", 420)),
                        "bus": bus,
                    },
                },
                "expires_after_utterance": True,
                "routing_plan": routing_plan,
                "gate1_flag": False,
                "gate1_reason": "",
                "gate1_resolved": True,
                "active_take": None,
                "takes": [],
                "acoustic_observation": None,
                "qc_flags": [],
                "qc_resolved": False,
                "qc_resolution_kind": None,
                "regeneration_count": 0,
            }
        )

    doc = {
        "slug": slug,
        "filename": filename,
        "title": f"{Path(filename).stem}",
        "chapter_number": meta.get("chapter_number"),
        "pov": meta.get("pov", "Skye"),
        "frontmatter": meta,
        "created_at": time.strftime("%Y-%m-%dT%H:%M:%S"),
        "inference_provenance": {
            "llm_model": "audioscript_authored_v2",
            "system_prompt_sha256": "audioscript_direct",
            "routing_policy_version": policy.policy_version,
            "annotation_latency_sec": 0.0,
            "panel_count": 1,
        },
        "manuscript_panels": [],
        "scenes": [scene_obj],
        "utterances": utterances_out,
        "audio_duration_sec": 0.0,
        "master_mp3_url": "",
        "export_folder_name": "",
        "telemetry": {
            "active_human_editing_sec": 0.0,
            "editing_min_per_audio_min": 0.0,
            "total_utterances": len(utterances_out),
            "gate1_initial_flags": 0,
            "gate2_initial_qc_flags": 0,
            "qc_false_positive_count": 0,
            "qc_true_positive_count": 0,
            "total_regenerations": 0,
            "regeneration_events": [],
            "first_pass_accepted_count": len(utterances_out),
            "first_pass_acceptance_rate": 1.0,
        },
    }
    return DirectorScriptStore(media).save(doc)


def sync_director_takes_to_chapter_state(doc: dict[str, Any], media: Path) -> None:
    """Pin newly rendered Phase 2 takes directly into TakeStore chapter state so Stage 2 & Stage 3 DAW see them immediately."""
    store = TakeStore(media)
    fname = doc.get("filename", "")
    if not fname:
        return
    state = store.load_chapter_state(fname)
    ov = state.setdefault("turn_overrides", {})
    hist = state.setdefault("take_history", {})
    for u in doc.get("utterances", []):
        src_hash = u.get("source_turn_hash") or u.get("content_hash")
        at = u.get("active_take")
        if not src_hash or not at:
            continue
        tkey = at["take_key"]
        cur_ov = dict(ov.get(src_hash, {}))
        cur_ov["active_take_key"] = tkey
        cur_ov["user_pinned_take"] = True
        cur_ov["post_pause_ms"] = int(u["intended_expression"]["deterministic"].get("post_pause_ms", 420))
        ov[src_hash] = cur_ov
        h_list = list(hist.get(src_hash, []))
        if tkey not in h_list:
            h_list.append(tkey)
        hist[src_hash] = h_list
    store.save_chapter_state(fname, state)


def synthesize_and_assemble_director_script(
    slug_or_name: str,
    settings: dict[str, Any],
) -> dict[str, Any]:
    """Synthesize all unrendered utterances in a Director's Script, run Layer-5 QC, and bounce Master Mix."""
    media = Path(settings["media_path"])
    vault = Path(settings["vault_path"])
    d_store = DirectorScriptStore(media)
    doc = d_store.load(slug_or_name)
    policy = RoutingPolicyStore(media).load()
    prototypes_by_char = hydrate_pilot_prototypes(media)

    chapter_proto_chars = [
        c
        for c in prototypes_by_char.keys()
        if any(u["character_id"] == c and not u.get("routing_plan", {}).get("is_variant") for u in doc["utterances"])
    ]
    calibrations, held_out_centroids = calibrate_held_out_speaker_spaces(media, chapter_proto_chars)

    all_qwen_chars = list(
        dict.fromkeys(
            ["narrator"]
            + chapter_proto_chars
            + [
                u["character_id"]
                for u in doc["utterances"]
                if u.get("routing_plan", {}).get("engine") == "qwen_clone"
                and u["speaker"] != "NARRATOR"
                and not u.get("routing_plan", {}).get("is_variant")
            ]
        )
    )
    qwen_centroids = build_pitch_filtered_qwen_centroids(media, all_qwen_chars)

    utts = doc["utterances"]
    for idx, utt in enumerate(utts):
        if utt.get("active_take") and utt.get("acoustic_observation"):
            continue
        rec, obs_dict, qc_flags = synthesize_director_utterance(
            utt=utt,
            settings=settings,
            policy=policy,
            prototypes_by_char=prototypes_by_char,
            qwen_centroids=qwen_centroids,
            held_out_centroids=held_out_centroids,
            calibrations=calibrations,
        )
        utt["active_take"] = rec
        if not any(t["take_key"] == rec["take_key"] for t in utt.get("takes", [])):
            utt.setdefault("takes", []).append(rec)
        utt["acoustic_observation"] = obs_dict
        utt["qc_flags"] = qc_flags
        if len(qc_flags) == 0:
            utt["qc_resolved"] = True
        if (idx + 1) % 10 == 0 or (idx + 1) == len(utts):
            d_store.save(doc)
            print(
                f"  [{doc['slug']}] {idx+1}/{len(utts)} | #{utt['index']+1:03d} {utt['speaker']:16s} "
                f"({rec['label']}, {rec['duration_sec']:.2f}s) | qc_flags={len(qc_flags)}",
                flush=True,
            )

    sync_director_takes_to_chapter_state(doc, media)
    doc = bounce_director_script_mix(doc, media, vault)
    tel = doc["telemetry"]
    if tel.get("gate2_initial_qc_flags", 0) == 0:
        tel["gate2_initial_qc_flags"] = sum(1 for u in utts if u.get("qc_flags"))
    recompute_director_telemetry(doc)
    return d_store.save(doc)


def bounce_director_script_mix(doc: dict[str, Any], media: Path, vault: Path) -> dict[str, Any]:
    """Assemble sample-accurate voice-only timeline & Master Mix from a Director's Script."""
    turns_for_tl: list[dict[str, Any]] = []
    for u in doc["utterances"]:
        det = u["intended_expression"]["deterministic"]
        turns_for_tl.append(
            {
                "index": u["index"],
                "turn_id": u["utterance_id"],
                "content_hash": u["content_hash"],
                "speaker": u["speaker"],
                "canonical_speaker": u["speaker"],
                "display_speaker": u["display_speaker"],
                "speaker_color": u.get("speaker_color", "#c99a45"),
                "speaker_tier": "narrator" if u["speaker"] == "NARRATOR" else "principal",
                "style": u["intended_expression"]["interpretive"]["acting_direction"],
                "spoken_with_tags": u.get("spoken_with_pauses") or u["clean_text"],
                "clean_text": u["clean_text"],
                "post_pause_ms": int(det.get("post_pause_ms", 420)),
                "bus": det.get("bus", "dialogue"),
                "is_interruption": False,
                "is_heading": False,
                "active_take": u.get("active_take"),
                "takes": u.get("takes", []),
            }
        )
    hydrated_compat = {
        "slug": doc["slug"],
        "filename": doc["filename"],
        "title": doc["title"],
        "speakers": list(dict.fromkeys(u["speaker"] for u in doc["utterances"])),
        "turn_count": len(turns_for_tl),
        "rendered_count": sum(1 for t in turns_for_tl if t["active_take"]),
        "turns": turns_for_tl,
    }
    tl_engine = TimelineEngine(media)
    timeline = tl_engine.sync_from_hydrated_chapter(hydrated_compat, reset_positions=True)
    timeline["clips"] = [c for c in timeline.get("clips", []) if c.get("kind") == "voice"]
    tl_engine.save_timeline(doc["filename"], timeline)

    manifest = export_bandlab_and_audacity_package(
        hydrated_chapter=hydrated_compat,
        media_path=media,
        vault_path=vault,
        log_to_media_registry=False,
        timeline_override=timeline,
    )
    doc["audio_duration_sec"] = manifest["total_duration_sec"]
    doc["export_folder_name"] = manifest["export_folder_name"]
    doc["master_mp3_url"] = (
        f"/api/media/exports/{manifest['export_folder_name']}/{manifest['master_mp3']}"
        if manifest.get("master_mp3")
        else ""
    )
    doc["export_dir"] = manifest["export_dir"]
    return doc


def recompute_director_telemetry(doc: dict[str, Any]) -> dict[str, Any]:
    tel = doc.setdefault("telemetry", {})
    utts = doc.get("utterances", [])
    total = max(1, len(utts))
    unregenerated = sum(1 for u in utts if int(u.get("regeneration_count", 0)) == 0)
    tel["total_utterances"] = len(utts)
    tel["first_pass_accepted_count"] = unregenerated
    tel["first_pass_acceptance_rate"] = round(unregenerated / float(total), 4)

    audio_min = max(0.01, float(doc.get("audio_duration_sec", 0.0)) / 60.0)
    edit_min = float(tel.get("active_human_editing_sec", 0.0)) / 60.0
    tel["editing_min_per_audio_min"] = round(edit_min / audio_min, 3)

    # Breakdown by routing rule
    by_rule: dict[str, dict[str, Any]] = {}
    for u in utts:
        rule = u.get("routing_plan", {}).get("rule_triggered", "unknown")
        bucket = by_rule.setdefault(rule, {"utterances": 0, "regenerated": 0, "qc_flagged": 0, "false_positives": 0})
        bucket["utterances"] += 1
        if int(u.get("regeneration_count", 0)) > 0:
            bucket["regenerated"] += 1
        if u.get("qc_flags"):
            bucket["qc_flagged"] += 1
        if u.get("qc_resolution_kind") == "false_positive":
            bucket["false_positives"] += 1
    tel["by_routing_rule"] = by_rule
    return tel
