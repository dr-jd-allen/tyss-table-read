from __future__ import annotations

import re
from functools import lru_cache
from typing import Any

NARRATOR_DRY_ANCHORS: dict[str, dict[str, str]] = {
    "literary_measured": {
        "wav_rel": "voices/narrator_literary_dry_24k.wav",
        "transcript": "Sallow light leaked from its grimy windows, casting jaundiced pools across the wet cobblestones.",
        "label": "Qwen3 Narrator · Measured",
        "acting_hint": "measured, atmospheric dark-fantasy literary narration",
    },
    "somber_intimate": {
        "wav_rel": "voices/narrator_somber_intimate_dry_24k.wav",
        "transcript": "She sat beside the dying embers in silence, watching the pale grey ash settle softly across her folded hands.",
        "label": "Qwen3 Narrator · Somber/Intimate",
        "acting_hint": "hushed, reflective, quietly intimate literary narration",
    },
    "tense_dread": {
        "wav_rel": "voices/narrator_tense_dread_dry_24k.wav",
        "transcript": "Somewhere beyond the iron threshold, something ancient shifted in the dark, listening to every shallow breath.",
        "label": "Qwen3 Narrator · Tense/Dread",
        "acting_hint": "low, taut, foreboding suspenseful literary narration",
    },
    "urgent_action": {
        "wav_rel": "voices/narrator_urgent_action_dry_24k.wav",
        "transcript": "Cold steel flashed through the smoke as boots pounded up the narrow stone stair, closing the distance in seconds.",
        "label": "Qwen3 Narrator · Urgent/Kinetic",
        "acting_hint": "crisp, urgent, kinetic dark-fantasy action narration",
    },
}

CLUSTER_LEXICONS: dict[str, tuple[str, ...]] = {
    "tender_intimate": (
        "tender", "warm", "warmth", "soft", "softly", "gentle", "gently", "intimate",
        "affection", "kindness", "forgive", "grateful", "thank you", "mercy", "darling",
        "beloved", "trust", "safe", "comfort", "reassur", "fond", "smile", "caress",
    ),
    "grief_vulnerable": (
        "grief", "sorrow", "mourn", "hurt", "pain", "pained", "broken", "tear", "tears",
        "wept", "weep", "shame", "ashamed", "regret", "sorry", "hollow", "haunted",
        "shaken", "trembl", "vulnerable", "raw", "ache", "aching", "trauma", "alone",
        "lost", "begging", "plead", "whispered brokenly", "choked",
    ),
    "menace_threat": (
        "menac", "threat", "lethal", "cold", "icy", "venom", "purr", "silky", "velvet",
        "predator", "blade", "throat", "corpse", "kill", "slit", "kneel", "warn",
        "dangerous", "deadly", "steel", "sinister", "sordid", "cruel", "hiss",
    ),
    "anger_fury": (
        "angry", "anger", "fury", "furious", "rage", "snarl", "spit", "spat", "bark",
        "shout", "yell", "bastard", "godsdamned", "damn", "hells", "betray", "liar",
        "disgust", "bitter", "vehement", "fierce", "snap", "snapped", "fumed", "scowl",
    ),
    "fear_panic": (
        "fear", "afraid", "terrified", "panic", "urgent", "urgency", "hurry", "quick",
        "quickly", "run", "trap", "trapped", "alarm", "breathless", "gasp", "dread",
        "peril", "careful", "watch out", "ambush", "rattled", "shock",
    ),
    "sardonic_wit": (
        "sardon", "sarcas", "wry", "wryly", "dry", "dryly", "mock", "mocking", "drawl",
        "scoff", "ironic", "irony", "sneer", "amused", "amusement", "theatric", "arch",
        "teas", "clever", "quip", "flippant", "smirk", "cynic",
        "clipped", "curt", "terse", "defensive",
    ),
    "solemn_reverent": (
        "solemn", "reveren", "oath", "sacred", "liturg", "ritual", "pray", "prayer",
        "goddess", "shar", "selûne", "selune", "mystra", "vlaakith", "silvanus",
        "ancient", "vow", "grave", "gravitas", "ceremon", "sanctum", "altar",
    ),
}

NARRATOR_ACTION_KWS = (
    "lunged", "struck", "slashed", "parried", "shattered", "bolted", "slammed",
    "roared", "exploded", "crashed", "sprinted", "leapt", "impact", "volley",
    "kinetic", "combat", "charged", "whipped",
)

NARRATOR_DREAD_KWS = (
    "shadow", "darkness", "crept", "labyrinth", "whisper", "foreboding", "tense",
    "tension", "eerie", "chill", "cold", "abyss", "stalked", "unseen", "echoed",
    "ominous", "dread", "thrall", "necroman",
)

# Maps cluster -> preferred prototype ID substrings in priority order
CLUSTER_TO_PROTO_HINTS: dict[str, tuple[str, ...]] = {
    "tender_intimate": ("tender_intimate", "reluctant_warmth", "low_intimate", "honeyed_entreaty"),
    "grief_vulnerable": ("grief_vulnerable", "unmasked_trauma", "raw_grief", "acute_distress"),
    "menace_threat": ("velvet_menace", "cool_menace", "menace_threat", "imperious_threat"),
    "anger_fury": ("anger_fury", "bitter_cynicism", "imperious_threat", "acute_distress"),
    "fear_panic": ("fear_panic", "existential_urgency", "hushed_vigilance", "acute_distress", "honeyed_entreaty"),
    "sardonic_wit": ("sardonic_deflection", "defensive_sarcasm", "wry_contempt", "sardonic_wit"),
    "solemn_reverent": ("solemn_reverent", "low_intimate", "hushed_vigilance"),
}

CLUSTER_ACTING_SUMMARY: dict[str, str] = {
    "tender_intimate": "softened, intimate warmth with gentle presence",
    "grief_vulnerable": "quiet, unmasked vulnerability and aching restraint",
    "menace_threat": "low, controlled, lethal warning",
    "anger_fury": "sharp, heated indignation and forceful bite",
    "fear_panic": "taut, breathless urgency and heightened vigilance",
    "sardonic_wit": "dry, wry, understated ironic inflection",
    "solemn_reverent": "unhurried, resonant, solemn gravitas",
}


# Limit boundary changes to known collisions. Preserve intentional stems. Avoid
# matching "anger" inside "stranger", "rage" inside "courage", etc.
@lru_cache(maxsize=256)
def _cue_pattern(cue: str) -> re.Pattern[str]:
    if cue not in {"shar", "arch", "raw", "shadow", "rage", "anger", "ache", "wept", "reveren", "curt", "hiss"}:
        return re.compile(re.escape(cue))
    end = r"(?!\w)" if cue in {"shar", "arch", "raw", "shadow", "curt"} else ""
    return re.compile(r"(?<!\w)" + re.escape(cue) + end)


def _has_cue(text: str, cue: str) -> bool:
    return _cue_pattern(cue).search(text) is not None


def _score_clusters(style_tag: str, clean_text: str, prev_context: str) -> dict[str, float]:
    s_low = (style_tag or "").lower()
    t_low = (clean_text or "").lower()
    p_low = (prev_context or "").lower()

    scores: dict[str, float] = {k: 0.0 for k in CLUSTER_LEXICONS}
    for cluster, kws in CLUSTER_LEXICONS.items():
        for kw in kws:
            if _has_cue(s_low, kw):
                scores[cluster] += 2.6
            if _has_cue(t_low, kw):
                scores[cluster] += 1.15
            if p_low and _has_cue(p_low, kw):
                scores[cluster] += 0.35

    # Punctuation / prosodic cues on the spoken line itself
    if "!" in clean_text:
        scores["anger_fury"] += 0.65
        scores["fear_panic"] += 0.55
    if "…" in clean_text or "..." in clean_text:
        scores["grief_vulnerable"] += 0.55
        scores["tender_intimate"] += 0.35
    if re.search(r"\b(tsk'va|k'chakhi|ghaik|istik)\b", t_low):
        scores["anger_fury"] += 0.50
    return scores


def select_contextual_affect_and_routing(
    character_id: str,
    style_tag: str,
    clean_text: str,
    prev_context: str = "",
    available_prototypes: list[Any] | None = None,
) -> dict[str, Any]:
    """
    Context-Aware Affective & Prosodic Router:
    Jointly evaluates:
      1) Explicit [Stage Direction] / acting_direction tags (weight 2.6x)
      2) Semantic emotional undertones & punctuation of the spoken line (weight 1.15x)
      3) Surrounding narrative framing beat (weight 0.35x, preventing abrupt tone disconnects)
    Returns:
      - `narrator_register` (for NARRATOR: one of the 4 studio-dry Alexis Lancaster registers)
      - `prototype_id` (for any of the 15 prototyped BG3 characters)
      - `dominant_cluster`
      - `acting_direction` (enriched turn-scoped direction when input was generic)
    """
    scores = _score_clusters(style_tag, clean_text, prev_context)
    best_cluster, best_score = max(scores.items(), key=lambda kv: kv[1])
    if best_score < 0.95:
        best_cluster = "poised_conversational"

    generic_styles = {
        "", "natural, in-character", "natural, expressive", "narrative, measured",
        "narrative", "measured", "in-character",
    }
    raw_style = (style_tag or "").strip()
    is_generic_style = raw_style.lower() in generic_styles

    # 1. NARRATOR 4-register emotional undertone routing
    if character_id == "narrator":
        comb = f"{style_tag} {clean_text}".lower()
        act_hits = sum(1 for kw in NARRATOR_ACTION_KWS if _has_cue(comb, kw))
        dread_hits = sum(1 for kw in NARRATOR_DREAD_KWS if _has_cue(comb, kw))

        kinetic_cues = (
            "urgent", "kinetic", "combat", "action", "panic", "hurry",
            "sprinted", "bolted", "lunged", "quicker", "quickening", "accelerate", "alarm",
        )
        has_kinetic = act_hits >= 1 or any(_has_cue(comb, k) for k in kinetic_cues)

        if has_kinetic and (act_hits >= 2 or best_cluster in ("anger_fury", "fear_panic")):
            n_reg = "urgent_action"
        elif best_cluster in ("grief_vulnerable", "tender_intimate") and best_score >= 1.6 and dread_hits < 2:
            n_reg = "somber_intimate"
        elif dread_hits >= 2 or any(_has_cue(comb, k) for k in ("forebod", "dread", "ominous", "suspense")) or (
            best_cluster in ("menace_threat", "solemn_reverent") and best_score >= 1.8
        ):
            n_reg = "tense_dread"
        else:
            n_reg = "literary_measured"

        reg_meta = NARRATOR_DRY_ANCHORS[n_reg]
        enriched_dir = reg_meta["acting_hint"] if is_generic_style else raw_style
        return {
            "dominant_cluster": best_cluster,
            "cluster_score": round(best_score, 2),
            "narrator_register": n_reg,
            "narrator_wav_rel": reg_meta["wav_rel"],
            "narrator_transcript": reg_meta["transcript"],
            "narrator_label": reg_meta["label"],
            "prototype_id": None,
            "acting_direction": enriched_dir,
        }

    # 2. Character prototype selection across all 15 BG3 cast repertoires
    chosen_pid: str | None = None
    protos = available_prototypes or []
    if protos:
        baseline_p = next((p for p in protos if getattr(p, "is_trait_baseline", False)), protos[0])
        if best_cluster == "poised_conversational":
            chosen_pid = baseline_p.prototype_id
        else:
            hints = CLUSTER_TO_PROTO_HINTS.get(best_cluster, ())
            for h in hints:
                match = next((p for p in protos if h in p.prototype_id), None)
                if match is not None:
                    chosen_pid = match.prototype_id
                    break
            if chosen_pid is None:
                chosen_pid = baseline_p.prototype_id

    if is_generic_style and best_cluster != "poised_conversational":
        enriched_dir = CLUSTER_ACTING_SUMMARY.get(best_cluster, raw_style or "natural, in-character")
    else:
        enriched_dir = raw_style or "natural, in-character"

    return {
        "dominant_cluster": best_cluster,
        "cluster_score": round(best_score, 2),
        "narrator_register": None,
        "prototype_id": chosen_pid,
        "acting_direction": enriched_dir,
    }
