from __future__ import annotations

import csv
import json
import random
import sys
import time
from pathlib import Path
from typing import Any

import librosa
import numpy as np
import soundfile as sf

BACKEND_ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(BACKEND_ROOT))

from app.affect.metrics import calibrate_held_out_speaker_spaces, measure_acoustic_observation
from app.affect.prototypes import get_held_out_calibration_clips, hydrate_pilot_prototypes
from app.config import load_effective_settings
from app.voices.clip_bank import ClipBank
from app.voices.lexicon import PronunciationLexicon
from app.voices.providers.gemini_tts import create_gemini_designed_voice, synthesize_gemini_tts
from app.voices.providers.qwen_gpu_tts import (
    QWEN_BASE_REPO,
    compute_character_spk_centroid,
    synthesize_qwen_clone_experimental,
)

EXP_ID = "phase1_20261214"
SEEDS = [101, 202, 303]
SHARED_CARRIER_SENTENCE = (
    "You have been watching the treeline since dusk, and you still haven't told me what you expect to find out there."
)

def _load_experiment_stimuli(media: Path) -> tuple[list[dict[str, Any]], dict[str, list[dict[str, Any]]], list[dict[str, Any]], str]:
    """Load private manuscript stimuli from MEDIA_PATH/project/phase1_stimuli_private.json if available, else neutral defaults."""
    priv = media / "project" / "phase1_stimuli_private.json"
    if priv.exists():
        raw = json.loads(priv.read_text(encoding="utf-8"))
        return (
            raw["NARRATOR_PASSAGES"],
            raw["CHARACTER_TEST_ITEMS"],
            raw["SKYE_GEMINI_LINES"],
            raw.get("LITERARY_ANCHOR_VERBATIM", ""),
        )
    narr = [
        {
            "passage_id": "nar_benchmark_01",
            "source": "Synthetic Multi-Clause Benchmark",
            "narrative_mode": "focalized_narration",
            "text": (
                "Cold mist curled along the stone parapet — a damp harbour wind smelling of salt, ash, and lantern oil; "
                "neither watchman spoke until the distant bell finished its toll."
            ),
        }
    ]
    chars: dict[str, list[dict[str, Any]]] = {
        "astarion": [
            {
                "stim_id": "ast_carrier_menace",
                "kind": "ambiguous_carrier",
                "prototype_id": "ast_velvet_menace",
                "context_note": "Ambiguous carrier sentence under Velvet Menace.",
                "text": SHARED_CARRIER_SENTENCE,
            }
        ],
        "shadowheart": [
            {
                "stim_id": "sh_carrier_menace",
                "kind": "ambiguous_carrier",
                "prototype_id": "sh_cool_menace",
                "context_note": "Ambiguous carrier sentence under Cool Menace.",
                "text": SHARED_CARRIER_SENTENCE,
            }
        ],
        "laezel": [
            {
                "stim_id": "lae_carrier_threat",
                "kind": "ambiguous_carrier",
                "prototype_id": "lae_imperious_threat",
                "context_note": "Ambiguous carrier sentence under Imperious Threat.",
                "text": SHARED_CARRIER_SENTENCE,
            }
        ],
    }
    skye = [
        {
            "stim_id": "skye_carrier_ambiguous",
            "style": "quietly watchful, restrained apprehension",
            "text": SHARED_CARRIER_SENTENCE,
        }
    ]
    return narr, chars, skye, ""


def prepare_clean_literary_narrator_anchor(media: Path, ref_dir: Path, verbatim: str = "") -> tuple[Path, str]:
    """Extract or load a clean studio literary narration reference sentence."""
    out_wav = ref_dir / "narrator_literary_alexis_ch9_24k.wav"
    out_txt = ref_dir / "narrator_literary_alexis_ch9_24k.txt"
    if out_wav.exists() and out_txt.exists():
        return out_wav, out_txt.read_text(encoding="utf-8").strip()
    dry = media / "voices" / "narrator_literary_dry_24k.wav"
    if dry.exists():
        shutil_bytes = dry.read_bytes()
        out_wav.write_bytes(shutil_bytes)
        tx = dry.with_suffix(".txt").read_text(encoding="utf-8").strip() if dry.with_suffix(".txt").exists() else verbatim
        out_txt.write_text(tx, encoding="utf-8")
        return out_wav, tx
    raise FileNotFoundError("Narrator literary reference WAV not found in MEDIA_PATH.")


def main() -> None:
    t0_all = time.perf_counter()
    settings = load_effective_settings()
    media = Path(settings["media_path"])
    lexicon = PronunciationLexicon(media)
    cb = ClipBank(media)

    NARRATOR_PASSAGES, CHARACTER_TEST_ITEMS, SKYE_GEMINI_LINES, lit_verbatim = _load_experiment_stimuli(media)
    exp_dir = media / "experiments" / EXP_ID
    samples_dir = exp_dir / "samples"
    ref_dir = exp_dir / "references"
    samples_dir.mkdir(parents=True, exist_ok=True)
    ref_dir.mkdir(parents=True, exist_ok=True)

    print("=== STEP 1: CALIBRATING HELD-OUT HUMAN SPEAKER EMBEDDING DISTRIBUTIONS (WavLM-Base-Plus-SV) ===", flush=True)
    pilot_chars = ["astarion", "shadowheart", "laezel"]
    calibrations, held_out_centroids = calibrate_held_out_speaker_spaces(media, pilot_chars)
    for cid, cal in calibrations.items():
        print(
            f"  [{cid:12s}] held_out={cal.held_out_clip_count:2d} clips | "
            f"within_mean={cal.within_char_mean:.4f} (SD={cal.within_char_std:.4f}, P10={cal.within_char_p10:.4f}) | "
            f"between_mean={cal.between_char_mean:.4f} | d'={cal.separability_dprime}",
            flush=True,
        )

    print("\n=== STEP 2: COMPUTING Qwen3 SPEAKER EMBEDDING CENTROIDS FOR CONFIG C ===", flush=True)
    prototypes_by_char = hydrate_pilot_prototypes(media)
    qwen_centroids: dict[str, Any] = {}
    for cid in pilot_chars:
        # Build centroid from top 8 clean held-out + baseline clips (3.5s - 11.5s)
        all_char_clips = [
            c
            for c in cb.get_clips_for_character(cid)
            if 3.5 <= float(c.get("duration_sec", 0.0)) <= 11.5
            and "grunting" not in c.get("filename", "").lower()
        ][:10]
        wav_list = [media / c["rel_media_path"] for c in all_char_clips if (media / c["rel_media_path"]).exists()]
        qwen_centroids[cid] = compute_character_spk_centroid(wav_list)
        print(f"  [{cid:12s}] Qwen3 centroid computed from {len(wav_list)} clean clips.", flush=True)

    all_samples: list[dict[str, Any]] = []

    # -------------------------------------------------------------------------
    # BLOCK 1A: Isolated Narrator Segmentation Fix (Control vs Treatment)
    # -------------------------------------------------------------------------
    print("\n=== BLOCK 1A: ISOLATED NARRATOR SEGMENTATION A/B (Holding narrator_ref_24k.wav constant) ===", flush=True)
    nar_promo_clip = cb.get_clip_by_id("e785452b6dd364")
    if not nar_promo_clip:
        raise RuntimeError("Narrator baseline clip e785452b6dd364 not found.")
    nar_promo_path = media / nar_promo_clip["rel_media_path"]
    nar_promo_tx = nar_promo_clip.get("transcript", "")

    for p_item in NARRATOR_PASSAGES:
        lex_txt, lex_applied = lexicon.apply_to_text(p_item["text"])
        for seg_mode in ("legacy_165", "sentence_intact"):
            for seed in SEEDS:
                sid = f"exp1a_{p_item['passage_id']}_{seg_mode}_s{seed}"
                wav_name = f"{sid}.wav"
                wav_path = samples_dir / wav_name
                res = synthesize_qwen_clone_experimental(
                    spoken_with_tags=lex_txt,
                    clean_text=lex_txt,
                    reference_wav_path=nar_promo_path,
                    reference_transcript=nar_promo_tx,
                    override_spk_embedding=None,
                    segmenter_mode=seg_mode,
                    seed=seed,
                    speed=0.98,
                )
                wav_path.write_bytes(res["wav_bytes"])
                obs = measure_acoustic_observation(wav_path, p_item["text"])
                all_samples.append(
                    {
                        "sample_id": sid,
                        "block": "exp1a_narrator_segmentation",
                        "character_id": "narrator",
                        "stimulus_id": p_item["passage_id"],
                        "narrative_mode": p_item["narrative_mode"],
                        "target_text": p_item["text"],
                        "condition_id": seg_mode,
                        "condition_label": (
                            "Legacy 165-char Forced-Period" if seg_mode == "legacy_165" else "Sentence-Intact + Room Join"
                        ),
                        "engine": "qwen_clone",
                        "model_version": QWEN_BASE_REPO,
                        "prototype_id": "nar_frontmatter_promo",
                        "reference_clip_id": "e785452b6dd364",
                        "reference_wav": str(nar_promo_clip["rel_media_path"]),
                        "reference_transcript": nar_promo_tx,
                        "seed": seed,
                        "segment_count": res["segment_count"],
                        "latency_ms": res["latency_ms"],
                        "lexicon_applied": lex_applied,
                        "rel_wav_path": f"samples/{wav_name}",
                        "acoustic_observation": obs.model_dump(),
                    }
                )
        print(f"  [1A Done] {p_item['passage_id']} (legacy_165 vs sentence_intact x 3 seeds)", flush=True)

    # -------------------------------------------------------------------------
    # BLOCK 1B: Narrator Reference Register Check (Promo vs Literary Anchor, holding sentence_intact fixed)
    # -------------------------------------------------------------------------
    print("\n=== BLOCK 1B: NARRATOR REFERENCE REGISTER CHECK (Promo vs Literary Anchor) ===", flush=True)
    lit_wav_path, lit_tx = prepare_clean_literary_narrator_anchor(media, ref_dir)
    for p_item in NARRATOR_PASSAGES[:2]:
        lex_txt, lex_applied = lexicon.apply_to_text(p_item["text"])
        for seed in SEEDS:
            sid = f"exp1b_{p_item['passage_id']}_literary_anchor_s{seed}"
            wav_name = f"{sid}.wav"
            wav_path = samples_dir / wav_name
            res = synthesize_qwen_clone_experimental(
                spoken_with_tags=lex_txt,
                clean_text=lex_txt,
                reference_wav_path=lit_wav_path,
                reference_transcript=lit_tx,
                override_spk_embedding=None,
                segmenter_mode="sentence_intact",
                seed=seed,
                speed=0.98,
            )
            wav_path.write_bytes(res["wav_bytes"])
            obs = measure_acoustic_observation(wav_path, p_item["text"])
            all_samples.append(
                {
                    "sample_id": sid,
                    "block": "exp1b_narrator_anchor_register",
                    "character_id": "narrator",
                    "stimulus_id": p_item["passage_id"],
                    "narrative_mode": p_item["narrative_mode"],
                    "target_text": p_item["text"],
                    "condition_id": "literary_ch9_anchor",
                    "condition_label": "Sentence-Intact + Ch.9 Literary Anchor",
                    "engine": "qwen_clone",
                    "model_version": QWEN_BASE_REPO,
                    "prototype_id": "nar_literary_ch9",
                    "reference_clip_id": "ch9_literary_slice",
                    "reference_wav": f"experiments/{EXP_ID}/references/{lit_wav_path.name}",
                    "reference_transcript": lit_tx,
                    "seed": seed,
                    "segment_count": res["segment_count"],
                    "latency_ms": res["latency_ms"],
                    "lexicon_applied": lex_applied,
                    "rel_wav_path": f"samples/{wav_name}",
                    "acoustic_observation": obs.model_dump(),
                }
            )
        print(f"  [1B Done] {p_item['passage_id']} with clean Ch.9 literary Alexis anchor", flush=True)

    # -------------------------------------------------------------------------
    # BLOCK 2: 3-Way Qwen Conditioning Matrix (3 Characters x 4 Stimuli x 3 Configs x 3 Seeds = 108 WAVs)
    # -------------------------------------------------------------------------
    print("\n=== BLOCK 2: 3-WAY QWEN AFFECTIVE CONDITIONING MATRIX (108 UTTERANCES) ===", flush=True)
    for cid in pilot_chars:
        plist = prototypes_by_char[cid]
        proto_map = {p.prototype_id: p for p in plist}
        baseline_proto = next(p for p in plist if p.is_trait_baseline)
        base_wav = media / baseline_proto.rel_media_path
        cal = calibrations[cid]
        ho_centroid = held_out_centroids[cid]
        q_centroid = qwen_centroids[cid]

        for stim in CHARACTER_TEST_ITEMS[cid]:
            target_proto = proto_map[stim["prototype_id"]]
            proto_wav = media / target_proto.rel_media_path
            lex_txt, lex_applied = lexicon.apply_to_text(stim["text"])

            configs = [
                (
                    "cfgA_fixed_baseline",
                    "Config A: Fixed Baseline (spk_emb + ref_code)",
                    base_wav,
                    baseline_proto.verbatim_transcript,
                    None,
                    baseline_proto.prototype_id,
                    baseline_proto.clip_id,
                ),
                (
                    "cfgB_full_prototype",
                    f"Config B: Full Prototype Switch ({target_proto.label})",
                    proto_wav,
                    target_proto.verbatim_transcript,
                    None,
                    target_proto.prototype_id,
                    target_proto.clip_id,
                ),
                (
                    "cfgC_hybrid_centroid",
                    f"Config C: Fixed Centroid spk_emb + Prototype ICL ({target_proto.label})",
                    proto_wav,
                    target_proto.verbatim_transcript,
                    q_centroid,
                    target_proto.prototype_id,
                    target_proto.clip_id,
                ),
            ]

            for cfg_id, cfg_label, r_wav, r_tx, ov_emb, used_proto_id, used_clip_id in configs:
                for seed in SEEDS:
                    sid = f"exp2_{stim['stim_id']}_{cfg_id}_s{seed}"
                    wav_name = f"{sid}.wav"
                    wav_path = samples_dir / wav_name
                    res = synthesize_qwen_clone_experimental(
                        spoken_with_tags=lex_txt,
                        clean_text=lex_txt,
                        reference_wav_path=r_wav,
                        reference_transcript=r_tx,
                        override_spk_embedding=ov_emb,
                        segmenter_mode="sentence_intact",
                        seed=seed,
                        speed=0.98,
                    )
                    wav_path.write_bytes(res["wav_bytes"])
                    obs = measure_acoustic_observation(
                        wav_path,
                        stim["text"],
                        held_out_centroid=ho_centroid,
                        calibration=cal,
                    )
                    all_samples.append(
                        {
                            "sample_id": sid,
                            "block": "exp2_qwen_3way_affect",
                            "character_id": cid,
                            "stimulus_id": stim["stim_id"],
                            "stimulus_kind": stim["kind"],
                            "context_note": stim["context_note"],
                            "target_prototype_id": stim["prototype_id"],
                            "target_prototype_label": target_proto.label,
                            "internal_affect": target_proto.internal_affect.model_dump(),
                            "expressive_regulation": target_proto.expressive_regulation.model_dump(),
                            "target_text": stim["text"],
                            "condition_id": cfg_id,
                            "condition_label": cfg_label,
                            "engine": "qwen_clone",
                            "model_version": f"{QWEN_BASE_REPO} ({res['mode_tag']})",
                            "prototype_id": used_proto_id,
                            "reference_clip_id": used_clip_id,
                            "reference_wav": str(r_wav.relative_to(media)).replace("\\", "/"),
                            "reference_transcript": r_tx,
                            "seed": seed,
                            "segment_count": res["segment_count"],
                            "latency_ms": res["latency_ms"],
                            "lexicon_applied": lex_applied,
                            "rel_wav_path": f"samples/{wav_name}",
                            "acoustic_observation": obs.model_dump(),
                        }
                    )
            print(
                f"  [Exp2 Done] {cid:11s} | {stim['stim_id']:24s} -> {target_proto.label}",
                flush=True,
            )

    # -------------------------------------------------------------------------
    # BLOCK 3: Gemini 3.8 British Accent (en-GB) & Trait-State Steering Check (Skye)
    # -------------------------------------------------------------------------
    print("\n=== BLOCK 3: GEMINI 3.8 BRITISH ACCENT & TRAIT-STATE CHECK (SKYE) ===", flush=True)
    gem_key = settings.get("gemini_api_key", "")
    designed_voice_id: str | None = None
    designed_note = ""
    if gem_key:
        try:
            created = create_gemini_designed_voice(
                display_name="Skye Amakiir British Pilot",
                persona_prompt=(
                    "A 26-year-old feminine-presenting non-binary scholar-mage from Southern England. "
                    "Educated Southern British accent, nimble light-mezzo timbre, crisp diction, dry restraint."
                ),
                gender="neutral",
                language_code="en-GB",
                api_key=gem_key,
            )
            designed_voice_id = created.get("voice_id")
            designed_note = f"Gemini 3.8 Prompted Voice Design ({designed_voice_id})"
            print(f"  [Gem VoiceDesign] Created persistent en-GB voice: {designed_voice_id}", flush=True)
        except Exception as exc:
            designed_note = f"Gemini 2.5 Pro Preview en-GB fallback (voices.create note: {exc})"
            print(f"  [Gem VoiceDesign] voices.create unavailable ({exc}); testing Gemini 2.5 Pro en-GB as Condition C.", flush=True)

        for s_line in SKYE_GEMINI_LINES:
            lex_txt, lex_applied = lexicon.apply_to_text(s_line["text"])
            gem_conds = [
                ("gemA_sulafat_default", "Gem A: Sulafat (No en-GB Lock)", "Sulafat", "gemini-3.8-flash-tts", "", ""),
                (
                    "gemB_sulafat_engb_style",
                    "Gem B: Sulafat + en-GB + British RP Style",
                    "Sulafat",
                    "gemini-3.8-flash-tts",
                    "en-GB",
                    "Educated Southern British accent",
                ),
            ]
            if designed_voice_id:
                gem_conds.append(
                    (
                        "gemC_prompted_engb_voice",
                        "Gem C: Persistent en-GB Prompted Voice + Situational Style",
                        designed_voice_id,
                        "gemini-3.8-flash-tts",
                        "en-GB",
                        "",
                    )
                )
            else:
                gem_conds.append(
                    (
                        "gemC_pro25_engb",
                        "Gem C: Gemini 2.5 Pro TTS + en-GB SpeechConfig + British Dialect",
                        "Sulafat",
                        "gemini-2.5-pro-preview-tts",
                        "en-GB",
                        "Educated Southern British accent",
                    )
                )

            for cond_id, cond_label, v_name, m_id, lang_c, d_hint in gem_conds:
                sid = f"exp3_{s_line['stim_id']}_{cond_id}"
                wav_name = f"{sid}.wav"
                wav_path = samples_dir / wav_name
                tts_res = synthesize_gemini_tts(
                    spoken_with_tags=lex_txt,
                    style=s_line["style"],
                    voice_name_or_id=v_name,
                    api_key=gem_key,
                    model_id=m_id,
                    language_code=lang_c,
                    dialect_hint=d_hint,
                    lexicon_applied=lex_applied,
                )
                wav_path.write_bytes(tts_res.wav_bytes)
                obs = measure_acoustic_observation(wav_path, s_line["text"])
                all_samples.append(
                    {
                        "sample_id": sid,
                        "block": "exp3_gemini_british_accent",
                        "character_id": "skye",
                        "stimulus_id": s_line["stim_id"],
                        "target_text": s_line["text"],
                        "condition_id": cond_id,
                        "condition_label": cond_label,
                        "engine": "gemini_tts",
                        "model_version": m_id,
                        "prototype_id": v_name,
                        "reference_clip_id": "",
                        "reference_wav": "",
                        "reference_transcript": "",
                        "seed": 0,
                        "segment_count": 1,
                        "latency_ms": tts_res.latency_ms,
                        "lexicon_applied": lex_applied,
                        "rel_wav_path": f"samples/{wav_name}",
                        "acoustic_observation": obs.model_dump(),
                    }
                )
                time.sleep(0.4)
            print(f"  [Exp3 Done] Skye {s_line['stim_id']} across 3 Gemini accent conditions", flush=True)

    # -------------------------------------------------------------------------
    # BUILD CURATED, BLINDED 14-TRIAL AUDITION QUEUE (Randomized Option Labels!)
    # -------------------------------------------------------------------------
    rng = random.Random(20261214)
    by_sid = {s["sample_id"]: s for s in all_samples}
    blinded_trials: list[dict[str, Any]] = []

    # 1. Narrator Segmentation & Anchor Trials (3 trials: 2 pure 1A segmentation A/Bs + 1 3-way with Ch.9 literary anchor)
    for idx_n, p_item in enumerate(NARRATOR_PASSAGES[:3]):
        pid = p_item["passage_id"]
        cands = [
            by_sid[f"exp1a_{pid}_legacy_165_s202"],
            by_sid[f"exp1a_{pid}_sentence_intact_s202"],
        ]
        if idx_n == 0 and f"exp1b_{pid}_literary_anchor_s202" in by_sid:
            cands.append(by_sid[f"exp1b_{pid}_literary_anchor_s202"])
        shuffled = list(cands)
        rng.shuffle(shuffled)
        blinded_trials.append(
            {
                "trial_id": f"trial_nar_{idx_n+1:02d}_{pid}",
                "section": "1. Narrator Segmentation & Anchor Isolation",
                "character_id": "narrator",
                "display_speaker": "Narrator (Alexis Lancaster)",
                "question_focus": (
                    "Does whole-sentence segmentation eliminate false mid-sentence period drops? "
                    + ("(Includes 3rd option with dry Ch.9 literary anchor clip!)" if len(shuffled) == 3 else "")
                ),
                "context_note": f"{p_item['source']} [{p_item['narrative_mode']}]",
                "target_text": p_item["text"],
                "options": [
                    {
                        "blind_label": f"Sample {chr(65 + j)}",
                        "sample_id": s["sample_id"],
                        "rel_wav_path": s["rel_wav_path"],
                        "hidden_condition_id": s["condition_id"],
                        "hidden_condition_label": s["condition_label"],
                        "alt_seed_wavs": [
                            by_sid[s["sample_id"].replace("_s202", f"_s{sd}")]["rel_wav_path"]
                            for sd in SEEDS
                            if s["sample_id"].replace("_s202", f"_s{sd}") in by_sid
                        ],
                    }
                    for j, s in enumerate(shuffled)
                ],
            }
        )

    # 2. Qwen 3-Configuration Affective Repertoire Trials (9 trials: 2 carrier/scene per character across 3 characters)
    selected_exp2_stims = [
        ("astarion", "ast_carrier_menace"),
        ("astarion", "ast_carrier_trauma"),
        ("astarion", "ast_ch5_plea_concealed"),
        ("shadowheart", "sh_carrier_menace"),
        ("shadowheart", "sh_carrier_warmth"),
        ("shadowheart", "sh_ch5_throat_shock"),
        ("laezel", "lae_carrier_threat"),
        ("laezel", "lae_carrier_intimate"),
        ("laezel", "lae_ch6_cage_urgency"),
    ]
    for idx_q, (cid, stim_id) in enumerate(selected_exp2_stims, start=1):
        cands = [
            by_sid[f"exp2_{stim_id}_cfgA_fixed_baseline_s202"],
            by_sid[f"exp2_{stim_id}_cfgB_full_prototype_s202"],
            by_sid[f"exp2_{stim_id}_cfgC_hybrid_centroid_s202"],
        ]
        shuffled = list(cands)
        rng.shuffle(shuffled)
        s0 = cands[1]
        proto_obj = next(p for p in prototypes_by_char[cid] if p.prototype_id == s0["target_prototype_id"])
        blinded_trials.append(
            {
                "trial_id": f"trial_qwen_{idx_q:02d}_{stim_id}",
                "section": "2. Qwen3 Affective Repertoire (3-Config Blinded Triplets)",
                "character_id": cid,
                "display_speaker": cid.capitalize() if cid != "laezel" else "Lae'zel",
                "target_prototype_label": s0["target_prototype_label"],
                "reference_clip_rel_path": proto_obj.rel_media_path,
                "internal_affect": s0["internal_affect"],
                "expressive_regulation": s0["expressive_regulation"],
                "question_focus": f"Target Expressive State: {s0['target_prototype_label']} — compare vocal identity stability vs. affective transfer.",
                "context_note": s0["context_note"],
                "target_text": s0["target_text"],
                "options": [
                    {
                        "blind_label": f"Sample {chr(65 + j)}",
                        "sample_id": s["sample_id"],
                        "rel_wav_path": s["rel_wav_path"],
                        "hidden_condition_id": s["condition_id"],
                        "hidden_condition_label": s["condition_label"],
                        "alt_seed_wavs": [
                            by_sid[s["sample_id"].replace("_s202", f"_s{sd}")]["rel_wav_path"]
                            for sd in SEEDS
                            if s["sample_id"].replace("_s202", f"_s{sd}") in by_sid
                        ],
                    }
                    for j, s in enumerate(shuffled)
                ],
            }
        )

    # 3. Gemini British Accent Trials (2 trials)
    for idx_g, s_line in enumerate(SKYE_GEMINI_LINES, start=1):
        stim_id = s_line["stim_id"]
        cands = [s for s in all_samples if s["block"] == "exp3_gemini_british_accent" and s["stimulus_id"] == stim_id]
        if cands:
            shuffled = list(cands)
            rng.shuffle(shuffled)
            blinded_trials.append(
                {
                    "trial_id": f"trial_gem_{idx_g:02d}_{stim_id}",
                    "section": "3. Gemini TTS British Accent (en-GB) & Trait-State Check",
                    "character_id": "skye",
                    "display_speaker": "Skye Amakiir (Gemini TTS)",
                    "question_focus": "Evaluate British dialect consistency alongside Qwen3 BG3 cast + situational style fidelity.",
                    "context_note": f"Style cue: [{s_line['style']}] ({designed_note})",
                    "target_text": s_line["text"],
                    "options": [
                        {
                            "blind_label": f"Sample {chr(65 + j)}",
                            "sample_id": s["sample_id"],
                            "rel_wav_path": s["rel_wav_path"],
                            "hidden_condition_id": s["condition_id"],
                            "hidden_condition_label": s["condition_label"],
                            "alt_seed_wavs": [s["rel_wav_path"]],
                        }
                        for j, s in enumerate(shuffled)
                    ],
                }
            )

    # Write CSV of objective metrics (strictly Layer 5 acoustic measurements)
    csv_path = exp_dir / "samples_acoustic_metrics.csv"
    with csv_path.open("w", newline="", encoding="utf-8") as fh:
        writer = csv.writer(fh)
        writer.writerow(
            [
                "sample_id",
                "block",
                "character_id",
                "stimulus_id",
                "condition_id",
                "prototype_id",
                "seed",
                "duration_sec",
                "rms_active_db",
                "f0_median_hz",
                "f0_iqr_semitones",
                "articulation_rate_wps",
                "max_internal_pause_ms",
                "whisper_wer",
                "whisper_cer",
                "wavlm_cosine_to_centroid",
                "wavlm_calibrated_zscore",
                "wavlm_within_human_p10",
            ]
        )
        for s in all_samples:
            ao = s["acoustic_observation"]
            writer.writerow(
                [
                    s["sample_id"],
                    s["block"],
                    s["character_id"],
                    s["stimulus_id"],
                    s["condition_id"],
                    s["prototype_id"],
                    s["seed"],
                    ao["duration_sec"],
                    ao["rms_active_db"],
                    ao["f0_median_hz"],
                    ao["f0_iqr_semitones"],
                    ao["articulation_rate_wps"],
                    ao["max_internal_pause_ms"],
                    ao["whisper_wer"],
                    ao["whisper_cer"],
                    ao["wavlm_cosine_to_centroid"],
                    ao["wavlm_calibrated_zscore"],
                    ao["wavlm_within_human_p10"],
                ]
            )

    # Compute condition-level aggregate summary (strictly objective acoustics & calibration)
    agg: dict[str, Any] = {}
    for blk_cond in sorted({(s["block"], s["condition_id"]) for s in all_samples}):
        sub = [s for s in all_samples if (s["block"], s["condition_id"]) == blk_cond]
        wers = [s["acoustic_observation"]["whisper_wer"] for s in sub]
        pauses = [s["acoustic_observation"]["max_internal_pause_ms"] for s in sub]
        sims = [
            s["acoustic_observation"]["wavlm_cosine_to_centroid"]
            for s in sub
            if s["acoustic_observation"]["wavlm_cosine_to_centroid"] is not None
        ]
        zs = [
            s["acoustic_observation"]["wavlm_calibrated_zscore"]
            for s in sub
            if s["acoustic_observation"]["wavlm_calibrated_zscore"] is not None
        ]
        p10_ok = [
            1.0 if s["acoustic_observation"]["wavlm_within_human_p10"] else 0.0
            for s in sub
            if s["acoustic_observation"]["wavlm_within_human_p10"] is not None
        ]
        agg[f"{blk_cond[0]}::{blk_cond[1]}"] = {
            "n": len(sub),
            "mean_whisper_wer": round(float(np.mean(wers)), 4),
            "mean_max_internal_pause_ms": round(float(np.mean(pauses)), 1),
            "mean_wavlm_cosine": round(float(np.mean(sims)), 4) if sims else None,
            "sd_wavlm_cosine": round(float(np.std(sims)), 4) if len(sims) > 1 else None,
            "mean_calibrated_zscore": round(float(np.mean(zs)), 2) if zs else None,
            "pct_within_human_p10": round(float(np.mean(p10_ok)) * 100.0, 1) if p10_ok else None,
        }

    manifest = {
        "experiment_id": EXP_ID,
        "title": "Phase 1 — Narrator Segmentation Isolation, 3-Way Qwen Affective Repertoire & Gemini en-GB Pilot",
        "created_at": time.strftime("%Y-%m-%dT%H:%M:%S"),
        "elapsed_sec": round(time.perf_counter() - t0_all, 1),
        "shared_carrier_sentence": SHARED_CARRIER_SENTENCE,
        "seeds": SEEDS,
        "held_out_speaker_calibrations": {cid: cal.model_dump() for cid, cal in calibrations.items()},
        "prototypes_tested": {
            cid: [p.model_dump() for p in plist]
            for cid, plist in prototypes_by_char.items()
        },
        "condition_aggregates": agg,
        "blinded_trials": blinded_trials,
        "samples": all_samples,
    }
    (exp_dir / "experiment_manifest.json").write_text(
        json.dumps(manifest, indent=2, ensure_ascii=False), encoding="utf-8"
    )
    (exp_dir / "calibration.json").write_text(
        json.dumps({cid: cal.model_dump() for cid, cal in calibrations.items()}, indent=2),
        encoding="utf-8",
    )
    print(f"\nPHASE 1 EXPERIMENT COMPLETE in {manifest['elapsed_sec']}s -> {exp_dir / 'experiment_manifest.json'}", flush=True)


if __name__ == "__main__":
    main()
