from __future__ import annotations

import json
from pathlib import Path
from typing import Any

from app.affect.schema import (
    AffectivePrototype,
    ExpressiveRegulation,
    InternalAffectState,
    MotivationalState,
)
from app.voices.clip_bank import ClipBank

# Phase 1 Pilot Character-Specific Affective Prototypes (100% mapped to existing BG3 recordings on disk)
PILOT_PROTOTYPES: dict[str, list[AffectivePrototype]] = {
    "astarion": [
        AffectivePrototype(
            prototype_id="ast_poised_baseline",
            character_id="astarion",
            label="Aristocratic Poise (Trait Baseline)",
            clip_id="f3f50bda5223cd",
            is_trait_baseline=True,
            verbatim_transcript="I was a magistrate, working to keep the peace in Baldur's Gate, imprisoning troublemakers, that kind of thing.",
            internal_affect=InternalAffectState(
                positive_affect="low",
                negative_affect="low",
                arousal="low",
                perceived_control="high",
                discrete_emotions=["guarded_vigilance"],
            ),
            motivational_state=MotivationalState(
                interpersonal_goal="project effortless patrician composure",
                intended_dominance="moderate",
                interpersonal_warmth="moderate",
            ),
            expressive_regulation=ExpressiveRegulation(
                strategy="masking",
                emotional_concealment="high",
                theatricality="moderate",
                genuineness="low",
            ),
            intended_delivery_summary="Smooth, polished, unhurried aristocratic cadence",
        ),
        AffectivePrototype(
            prototype_id="ast_honeyed_entreaty",
            character_id="astarion",
            label="Honeyed Urgency (Concealed Predation)",
            clip_id="4ec9bbf2d3f769",
            verbatim_transcript="Hurry, I've got one of those brain things cornered.",
            internal_affect=InternalAffectState(
                positive_affect="low",
                negative_affect="moderate",
                arousal="high",
                perceived_control="moderate",
                discrete_emotions=["predatory_anticipation", "apprehension"],
            ),
            motivational_state=MotivationalState(
                interpersonal_goal="lure target into ambush via feigned helplessness",
                intended_dominance="low",
                interpersonal_warmth="high",
            ),
            expressive_regulation=ExpressiveRegulation(
                strategy="theatrical_deflection",
                emotional_concealment="extreme",
                theatricality="high",
                genuineness="low",
            ),
            intended_delivery_summary="Breathless, theatrical desperation with performative charm",
        ),
        AffectivePrototype(
            prototype_id="ast_velvet_menace",
            character_id="astarion",
            label="Velvet Menace (Predatory Control)",
            clip_id="0afad8cfae5115",
            verbatim_transcript="Shhh. Not a word. Let's try to keep that lovely neck of yours in one piece. Hmm?",
            internal_affect=InternalAffectState(
                positive_affect="mild",
                negative_affect="moderate",
                arousal="moderate",
                perceived_control="high",
                discrete_emotions=["predatory_satisfaction", "cold_threat"],
            ),
            motivational_state=MotivationalState(
                interpersonal_goal="immobilize adversary through quiet lethal intimacy",
                intended_dominance="high",
                interpersonal_warmth="low",
            ),
            expressive_regulation=ExpressiveRegulation(
                strategy="controlled_dominance",
                emotional_concealment="moderate",
                theatricality="high",
                genuineness="moderate",
            ),
            intended_delivery_summary="Low, silky, purring intimacy over a lethal edge",
        ),
        AffectivePrototype(
            prototype_id="ast_sardonic_deflection",
            character_id="astarion",
            label="Sardonic Contempt (Wry Deflection)",
            # Updated in Phase 2 to dry natural baritone (132.1 Hz, P90=185.4 Hz) to prevent camp-falsetto octave jumps;
            # Phase 1 clip ba7221b07a2fde remains preserved in experiments/phase1_20261214/experiment_manifest.json.
            clip_id="6cd115eb2f0c76",
            verbatim_transcript="Is that so? We clearly move in different circles.",
            internal_affect=InternalAffectState(
                positive_affect="mild",
                negative_affect="moderate",
                arousal="low",
                perceived_control="moderate",
                discrete_emotions=["irritation", "amusement"],
            ),
            motivational_state=MotivationalState(
                interpersonal_goal="reassert superiority through dry mockery",
                intended_dominance="moderate",
                interpersonal_warmth="low",
            ),
            expressive_regulation=ExpressiveRegulation(
                strategy="theatrical_deflection",
                emotional_concealment="moderate",
                theatricality="high",
                genuineness="moderate",
            ),
            intended_delivery_summary="Dry, arch, mocking drawl",
        ),
        AffectivePrototype(
            prototype_id="ast_unmasked_trauma",
            character_id="astarion",
            label="Unmasked Trauma & Bitter Fear",
            clip_id="e0af4f909c93a0",
            verbatim_transcript="It was a mob of Gur that left me half-dead two hundred years ago, that left me begging Cazador to turn me, so I could survive to take revenge.",
            internal_affect=InternalAffectState(
                positive_affect="none",
                negative_affect="extreme",
                arousal="high",
                perceived_control="low",
                discrete_emotions=["trauma_recall", "shame", "fear", "rage"],
            ),
            motivational_state=MotivationalState(
                interpersonal_goal="defend exposed vulnerability after psychic breach",
                intended_dominance="low",
                interpersonal_warmth="low",
            ),
            expressive_regulation=ExpressiveRegulation(
                strategy="collapsed_control",
                emotional_concealment="low",
                theatricality="low",
                genuineness="high",
            ),
            intended_delivery_summary="Tight, haunted, unmasked bitterness with raw vocal tension",
        ),
        AffectivePrototype(
            prototype_id="ast_bitter_cynicism",
            character_id="astarion",
            label="Bitter Cynicism & Resentment",
            clip_id="c759f23984e00c",
            verbatim_transcript="Ugh, let them! Heroes are half the damn problem. Fools that believe in right and wrong, good and evil.",
            internal_affect=InternalAffectState(
                positive_affect="none",
                negative_affect="high",
                arousal="high",
                perceived_control="moderate",
                discrete_emotions=["anger", "resentment", "contempt"],
            ),
            motivational_state=MotivationalState(
                interpersonal_goal="reject moralizing and assert cynical worldview",
                intended_dominance="high",
                interpersonal_warmth="none",
            ),
            expressive_regulation=ExpressiveRegulation(
                strategy="unfiltered",
                emotional_concealment="low",
                theatricality="moderate",
                genuineness="high",
            ),
            intended_delivery_summary="Sharp, vehement, biting disgust",
        ),
    ],
    "shadowheart": [
        AffectivePrototype(
            prototype_id="sh_guarded_neutral",
            character_id="shadowheart",
            label="Guarded Neutrality (Trait Baseline)",
            clip_id="b6dd109b36e473",
            is_trait_baseline=True,
            verbatim_transcript="The divine tend to keep their interventions close to the chest. So, I suppose it's not impossible.",
            internal_affect=InternalAffectState(
                positive_affect="low",
                negative_affect="mild",
                arousal="low",
                perceived_control="high",
                discrete_emotions=["wariness"],
            ),
            motivational_state=MotivationalState(
                interpersonal_goal="maintain private boundaries and measured poise",
                intended_dominance="moderate",
                interpersonal_warmth="low",
            ),
            expressive_regulation=ExpressiveRegulation(
                strategy="suppression",
                emotional_concealment="high",
                theatricality="low",
                genuineness="moderate",
            ),
            intended_delivery_summary="Crisp English RP, cool, even, emotionally guarded",
        ),
        AffectivePrototype(
            prototype_id="sh_cool_menace",
            character_id="shadowheart",
            label="Cool Menace (Controlled Dominance)",
            clip_id="31249ce6a2b693",
            verbatim_transcript="I need them alive. Stow that blade, or I'll show you just how messy things can get.",
            internal_affect=InternalAffectState(
                positive_affect="none",
                negative_affect="high",
                arousal="moderate",
                perceived_control="high",
                discrete_emotions=["hostility", "suspicion"],
            ),
            motivational_state=MotivationalState(
                interpersonal_goal="deter threat without losing composure",
                intended_dominance="high",
                interpersonal_warmth="none",
            ),
            expressive_regulation=ExpressiveRegulation(
                strategy="controlled_dominance",
                emotional_concealment="moderate",
                theatricality="low",
                genuineness="high",
            ),
            intended_delivery_summary="Low, icy, clipped warning edged with quiet lethal certainty",
        ),
        AffectivePrototype(
            prototype_id="sh_defensive_sarcasm",
            character_id="shadowheart",
            label="Defensive Sarcasm (Prickly Deflection)",
            clip_id="fe8cd9b5edcb68",
            verbatim_transcript="Sounds vile. I assume the meaning of perfect was lost in translation.",
            internal_affect=InternalAffectState(
                positive_affect="low",
                negative_affect="moderate",
                arousal="moderate",
                perceived_control="moderate",
                discrete_emotions=["irritation", "disdain"],
            ),
            motivational_state=MotivationalState(
                interpersonal_goal="keep others at arm's length with dry barb",
                intended_dominance="moderate",
                interpersonal_warmth="low",
            ),
            expressive_regulation=ExpressiveRegulation(
                strategy="theatrical_deflection",
                emotional_concealment="moderate",
                theatricality="low",
                genuineness="moderate",
            ),
            intended_delivery_summary="Dry, barbed, briskly dismissive",
        ),
        AffectivePrototype(
            prototype_id="sh_hushed_vigilance",
            character_id="shadowheart",
            label="Hushed Vigilance & Quiet Apprehension",
            clip_id="b9469a2719150e",
            verbatim_transcript="Careful. She obviously sees your kindness as weakness. Don't let her take advantage.",
            internal_affect=InternalAffectState(
                positive_affect="low",
                negative_affect="moderate",
                arousal="moderate",
                perceived_control="moderate",
                discrete_emotions=["anxiety", "protective_caution"],
            ),
            motivational_state=MotivationalState(
                interpersonal_goal="warn ally quietly without alerting threat",
                intended_dominance="low",
                interpersonal_warmth="moderate",
            ),
            expressive_regulation=ExpressiveRegulation(
                strategy="suppression",
                emotional_concealment="moderate",
                theatricality="low",
                genuineness="high",
            ),
            intended_delivery_summary="Hushed, intimate, quietly urgent undertone",
        ),
        AffectivePrototype(
            prototype_id="sh_reluctant_warmth",
            character_id="shadowheart",
            label="Reluctant Tenderness (Partial Softening)",
            clip_id="22b9f98a962850",
            verbatim_transcript="It would have been all too easy for you to run right past my pod. But you didn't. I'll remember that.",
            internal_affect=InternalAffectState(
                positive_affect="moderate",
                negative_affect="mild",
                arousal="low",
                perceived_control="moderate",
                discrete_emotions=["gratitude", "apprehension"],
            ),
            motivational_state=MotivationalState(
                interpersonal_goal="acknowledge debt while guarding vulnerability",
                intended_dominance="low",
                interpersonal_warmth="high",
            ),
            expressive_regulation=ExpressiveRegulation(
                strategy="partial_softening",
                emotional_concealment="mild",
                theatricality="low",
                genuineness="high",
            ),
            intended_delivery_summary="Softened, sincere, slightly hesitant warmth",
        ),
        AffectivePrototype(
            prototype_id="sh_acute_distress",
            character_id="shadowheart",
            label="Acute Pain & Rattled Shock",
            clip_id="3cd455b0e4d5e8",
            verbatim_transcript="Ugh! Hells, she's just hurting me out of spite!",
            internal_affect=InternalAffectState(
                positive_affect="none",
                negative_affect="extreme",
                arousal="extreme",
                perceived_control="low",
                discrete_emotions=["pain", "shock", "fear"],
            ),
            motivational_state=MotivationalState(
                interpersonal_goal="endure acute somatic/psychic pain",
                intended_dominance="low",
                interpersonal_warmth="low",
            ),
            expressive_regulation=ExpressiveRegulation(
                strategy="collapsed_control",
                emotional_concealment="low",
                theatricality="none",
                genuineness="high",
            ),
            intended_delivery_summary="Strained, breathless, raw somatic distress",
        ),
    ],
    "laezel": [
        AffectivePrototype(
            prototype_id="lae_martial_protocol",
            character_id="laezel",
            label="Clipped Martial Discipline (Trait Baseline)",
            clip_id="c86dceeaf040b0",
            is_trait_baseline=True,
            verbatim_transcript="Githyanki protocol is clear. When infected with a ghaik tadpole, we must report to a ghustil for purification.",
            internal_affect=InternalAffectState(
                positive_affect="low",
                negative_affect="moderate",
                arousal="moderate",
                perceived_control="high",
                discrete_emotions=["vigilance", "certainty"],
            ),
            motivational_state=MotivationalState(
                interpersonal_goal="enforce doctrinal order over undisciplined allies",
                intended_dominance="high",
                interpersonal_warmth="none",
            ),
            expressive_regulation=ExpressiveRegulation(
                strategy="suppression",
                emotional_concealment="moderate",
                theatricality="none",
                genuineness="high",
            ),
            intended_delivery_summary="Crisp, percussive, militant, uncompromising diction",
        ),
        AffectivePrototype(
            prototype_id="lae_imperious_threat",
            character_id="laezel",
            label="Imperious Lethal Threat",
            clip_id="897cd742559dc1",
            verbatim_transcript="Should a single tentacle split your skull, I will not hesitate to end you.",
            internal_affect=InternalAffectState(
                positive_affect="none",
                negative_affect="high",
                arousal="high",
                perceived_control="high",
                discrete_emotions=["anger", "lethal_resolve"],
            ),
            motivational_state=MotivationalState(
                interpersonal_goal="command compliance through explicit threat",
                intended_dominance="extreme",
                interpersonal_warmth="none",
            ),
            expressive_regulation=ExpressiveRegulation(
                strategy="unfiltered",
                emotional_concealment="none",
                theatricality="none",
                genuineness="high",
            ),
            intended_delivery_summary="Hard, cold, ferocious command",
        ),
        AffectivePrototype(
            prototype_id="lae_wry_contempt",
            character_id="laezel",
            label="Dry Contempt / Grudging Respect",
            clip_id="89db0f08ebfa47",
            verbatim_transcript="You possess a modicum of competence, though it pains me to say so.",
            internal_affect=InternalAffectState(
                positive_affect="mild",
                negative_affect="mild",
                arousal="low",
                perceived_control="high",
                discrete_emotions=["reluctant_respect", "disdain"],
            ),
            motivational_state=MotivationalState(
                interpersonal_goal="concede competence without surrendering dominance",
                intended_dominance="high",
                interpersonal_warmth="low",
            ),
            expressive_regulation=ExpressiveRegulation(
                strategy="controlled_dominance",
                emotional_concealment="low",
                theatricality="low",
                genuineness="high",
            ),
            intended_delivery_summary="Dry, clipped, grudgingly measured",
        ),
        AffectivePrototype(
            prototype_id="lae_existential_urgency",
            character_id="laezel",
            label="Existential Dread & Fierce Urgency",
            clip_id="f3e8e01062c265",
            verbatim_transcript="Abominations grow inside us. Our bones should ache. Our mouths should bleed.",
            internal_affect=InternalAffectState(
                positive_affect="none",
                negative_affect="extreme",
                arousal="high",
                perceived_control="low",
                discrete_emotions=["visceral_dread", "revulsion"],
            ),
            motivational_state=MotivationalState(
                interpersonal_goal="shock companions into urgent action",
                intended_dominance="high",
                interpersonal_warmth="none",
            ),
            expressive_regulation=ExpressiveRegulation(
                strategy="unfiltered",
                emotional_concealment="low",
                theatricality="low",
                genuineness="high",
            ),
            intended_delivery_summary="Visceral, tense, urgent intensity",
        ),
        AffectivePrototype(
            prototype_id="lae_low_intimate",
            character_id="laezel",
            label="Low Intimate Intensity",
            clip_id="e8278959c61756",
            verbatim_transcript="So you noticed. Yes, you caught my eye. You've caught someone else's too.",
            internal_affect=InternalAffectState(
                positive_affect="moderate",
                negative_affect="none",
                arousal="moderate",
                perceived_control="high",
                discrete_emotions=["desire", "intrigue"],
            ),
            motivational_state=MotivationalState(
                interpersonal_goal="signal direct personal interest",
                intended_dominance="moderate",
                interpersonal_warmth="moderate",
            ),
            expressive_regulation=ExpressiveRegulation(
                strategy="unfiltered",
                emotional_concealment="none",
                theatricality="none",
                genuineness="high",
            ),
            intended_delivery_summary="Lowered, husky, direct presence",
        ),
    ],
}


def load_expanded_prototypes(media_path: Path) -> dict[str, list[AffectivePrototype]]:
    exp_file = media_path / "project" / "expanded_affect_prototypes.json"
    if not exp_file.exists():
        return {}
    try:
        raw = json.loads(exp_file.read_text(encoding="utf-8"))
        out: dict[str, list[AffectivePrototype]] = {}
        for cid, plist in raw.get("prototypes_by_character", {}).items():
            out[cid] = [AffectivePrototype(**p) for p in plist]
        return out
    except Exception:
        return {}


def hydrate_pilot_prototypes(media_path: Path, include_expanded: bool = True) -> dict[str, list[AffectivePrototype]]:
    cb = ClipBank(media_path)
    merged_source: dict[str, list[AffectivePrototype]] = {
        cid: list(plist) for cid, plist in PILOT_PROTOTYPES.items()
    }
    if include_expanded:
        expanded = load_expanded_prototypes(media_path)
        for cid, exp_list in expanded.items():
            cur = merged_source.setdefault(cid, [])
            existing_ids = {p.prototype_id for p in cur}
            for ep in exp_list:
                if ep.prototype_id not in existing_ids:
                    cur.append(ep)
                    existing_ids.add(ep.prototype_id)

    out: dict[str, list[AffectivePrototype]] = {}
    for cid, plist in merged_source.items():
        hydrated_list: list[AffectivePrototype] = []
        for proto in plist:
            clip = cb.get_clip_by_id(proto.clip_id)
            copy_p = proto.model_copy(deep=True)
            if clip:
                copy_p.rel_media_path = clip["rel_media_path"]
                copy_p.duration_sec = float(clip["duration_sec"])
            hydrated_list.append(copy_p)
        out[cid] = hydrated_list
    return out


def get_held_out_calibration_clips(media_path: Path, character_id: str) -> list[dict[str, Any]]:
    """
    Return strictly held-out real human recordings for `character_id` (excluding all prototype_ids
    and excluding wordless grunts < 1.8s) to empirically calibrate natural within-actor emotional variability.
    """
    cb = ClipBank(media_path)
    all_clips = cb.get_clips_for_character(character_id)
    all_protos = hydrate_pilot_prototypes(media_path, include_expanded=True)
    proto_clip_ids = {p.clip_id for p in all_protos.get(character_id, [])}
    held_out = []
    for c in all_clips:
        if c["clip_id"] in proto_clip_ids:
            continue
        if float(c.get("duration_sec", 0.0)) < 1.8:
            continue
        if "grunting" in c.get("filename", "").lower():
            continue
        if (media_path / c["rel_media_path"]).exists():
            held_out.append(c)
    return held_out
