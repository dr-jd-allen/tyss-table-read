from __future__ import annotations

import json
import re
import subprocess
from pathlib import Path
from typing import Any


PREBUILT_CAST_PROFILES: list[dict[str, Any]] = [
    {
        "id": "narrator",
        "speaker": "NARRATOR",
        "display_name": "Narrator (Alexis Lancaster)",
        "aliases": ["ALEXIS LANCASTER", "NARRATOR (ROBUST)", "NARRATOR (CONTINUED FROM ABOVE)"],
        "tier": "narrator",
        "color": "#c99a45",
        "gender": "female",
        "language_code": "en-GB",
        "persona_prompt": (
            "A commanding, literary British female audiobook narrator in her late 30s with a rich, "
            "velvety mezzo-contralto, dry dark-fantasy gravitas, crisp diction, and effortless warmth."
        ),
        "master_voice": {
            "provider": "local_kokoro",
            "voice_id": "bf_emma",
            "gemini_voice": "Aoede",
            "openai_voice": "fable",
            "elevenlabs_voice_id": "",
            "speed": 0.98,
        },
        "scratch_voice": {
            "provider": "local_kokoro",
            "voice_id": "bf_emma",
            "speed": 1.04,
        },
        "variants": [],
        "reference_wav": None,
        "notes": "Master narrator across all POV panels; shifts subtle tone per POV character.",
    },
    {
        "id": "skye",
        "speaker": "SKYE",
        "display_name": "Skye Amakiir",
        "aliases": ["SKYE AMAKIIR", "SKYLARK", "SKYLARK AMAKIIR"],
        "tier": "principal",
        "color": "#5ea89c",
        "gender": "neutral",
        "language_code": "en-GB",
        "persona_prompt": (
            "A 26-year-old feminine-presenting non-binary half-drow wizard scholar from Baldur's Gate. "
            "Quick-witted, nimble light mezzo voice with educated British cadence, youthful defiance, "
            "sharp profanity when cornered, and an undercurrent of guarded grief."
        ),
        "master_voice": {
            "provider": "local_kokoro",
            "voice_id": "bf_lily+af_river",
            "gemini_voice": "Leda",
            "openai_voice": "shimmer",
            "elevenlabs_voice_id": "",
            "speed": 1.02,
        },
        "scratch_voice": {
            "provider": "local_kokoro",
            "voice_id": "bf_lily",
            "speed": 1.05,
        },
        "variants": [
            {
                "id": "skye_age_16",
                "speaker_tag": "SKYE (AGE 16)",
                "label": "Age 16 (Ch. 2 Soirée Flashback)",
                "voice_id": "bf_alice+af_sky",
                "gemini_voice": "Zephyr",
                "openai_voice": "nova",
                "speed": 1.06,
                "persona_prompt": "A 16-year-old feminine-presenting non-binary mage prodigy, slightly brighter and more guardedly hesitant around highborn adults.",
            },
            {
                "id": "skye_child",
                "speaker_tag": "SKYE (CHILD)",
                "label": "Childhood (Ch. 4 Accretus Study Flashback)",
                "voice_id": "bf_alice",
                "gemini_voice": "Zephyr",
                "openai_voice": "nova",
                "speed": 1.08,
                "persona_prompt": "A bright, earnest young Baldurian child brimming with curiosity before departing for Blackstaff Academy.",
            },
        ],
        "reference_wav": None,
        "notes": "Protagonist (they/them/themself, always). Half-drow Blackstaff student carrying Accretus.",
    },
    {
        "id": "eleah",
        "speaker": "ELEAH",
        "display_name": "Eleah Lovari",
        "aliases": ["ELEAH LOVARI"],
        "tier": "principal",
        "color": "#c86452",
        "gender": "female",
        "language_code": "en-GB",
        "persona_prompt": (
            "A sharp, affectionate tiefling sorceress in her mid-20s from Scornubel. "
            "Warm, husky smoky contralto with grounded working-class poise, dry sarcasm, and protective loyalty."
        ),
        "master_voice": {
            "provider": "local_kokoro",
            "voice_id": "bf_isabella+af_nicole",
            "gemini_voice": "Kore",
            "openai_voice": "coral",
            "elevenlabs_voice_id": "",
            "speed": 0.99,
        },
        "scratch_voice": {
            "provider": "local_kokoro",
            "voice_id": "bf_isabella",
            "speed": 1.03,
        },
        "variants": [],
        "reference_wav": None,
        "notes": "Never 'Elia'. Lowborn leatherworker turned Blackstaff sorceress; calls Skye 'Skylark'.",
    },
    {
        "id": "mordecai",
        "speaker": "MORDECAI",
        "display_name": "Mordecai",
        "aliases": ["THE TOME", "THE TOME (ROBUST)"],
        "tier": "principal",
        "color": "#9b8457",
        "gender": "male",
        "language_code": "en-GB",
        "persona_prompt": (
            "An ancient, unsettling archivist masking a sentient necromantic tome. "
            "Bone-dry, rasping low baritone with unnerving calm, predatory patience, and cold archaic precision."
        ),
        "master_voice": {
            "provider": "local_kokoro",
            "voice_id": "bm_george+am_onyx",
            "gemini_voice": "Charon",
            "openai_voice": "onyx",
            "elevenlabs_voice_id": "",
            "speed": 0.91,
        },
        "scratch_voice": {
            "provider": "local_kokoro",
            "voice_id": "bm_george",
            "speed": 0.94,
        },
        "variants": [
            {
                "id": "the_wanting",
                "speaker_tag": "THE WANTING",
                "label": "The Wanting (Feral Hunger Mask)",
                "voice_id": "am_fenrir+am_onyx",
                "gemini_voice": "Fenrir",
                "openai_voice": "ash",
                "speed": 0.87,
                "persona_prompt": "Subterranean, eldritch, gravelly infernal whisper-growl radiating ancient hunger.",
            }
        ],
        "reference_wav": None,
        "notes": "Mask of the Necromancy of Thay in Chapter 1.",
    },
    {
        "id": "gortash",
        "speaker": "GORTASH",
        "display_name": "Councillor Enver Gortash",
        "aliases": ["ENVER GORTASH", "COUNCILLOR GORTASH"],
        "tier": "principal",
        "color": "#b88746",
        "gender": "male",
        "language_code": "en-GB",
        "persona_prompt": (
            "A charismatic, dangerous Baldurian politician in his mid-30s. "
            "Silky, unctuous British baritone — a viper's kiss of sugar-coated venom, calculating amusement, and velvet menace."
        ),
        "master_voice": {
            "provider": "local_kokoro",
            "voice_id": "bm_lewis+bm_daniel",
            "gemini_voice": "Orus",
            "openai_voice": "ballad",
            "elevenlabs_voice_id": "",
            "speed": 0.95,
        },
        "scratch_voice": {
            "provider": "local_kokoro",
            "voice_id": "bm_lewis",
            "speed": 0.98,
        },
        "variants": [],
        "reference_wav": None,
        "notes": "Appears at the Amakiir soirée in Ch. 2 and Karlach's flashback in Ch. 13.",
    },
    {
        "id": "shadowheart",
        "speaker": "SHADOWHEART",
        "display_name": "Shadowheart",
        "aliases": ["JENEVELLE"],
        "tier": "principal",
        "color": "#7d8da6",
        "gender": "female",
        "language_code": "en-GB",
        "persona_prompt": (
            "A guarded, sharp-tongued half-elf cleric in her late 20s with crisp aristocratic English RP diction, "
            "cool defensive poise, dry wit, and fragile hidden tenderness."
        ),
        "master_voice": {
            "provider": "local_kokoro",
            "voice_id": "bf_alice+bf_emma",
            "gemini_voice": "Callirrhoe",
            "openai_voice": "sage",
            "elevenlabs_voice_id": "",
            "speed": 0.99,
        },
        "scratch_voice": {
            "provider": "local_kokoro",
            "voice_id": "bf_alice",
            "speed": 1.02,
        },
        "variants": [
            {
                "id": "jenevelle_young",
                "speaker_tag": "JENEVELLE (YOUNG)",
                "label": "Young Jenevelle (Ch. 8 Initiation Interlude)",
                "voice_id": "bf_alice",
                "gemini_voice": "Zephyr",
                "openai_voice": "nova",
                "speed": 1.04,
                "persona_prompt": "A frightened yet resolute young half-elf girl in a moonlit forest initiation.",
            }
        ],
        "reference_wav": None,
        "notes": "First rescued aboard the nautiloid (Ch. 3) and awakened on the riverbank (Ch. 4).",
    },
    {
        "id": "laezel",
        "speaker": "LAE'ZEL",
        "display_name": "Lae'zel of crèche K'liir",
        "aliases": ["LAEZEL", "LAE’ZEL"],
        "tier": "principal",
        "color": "#8ca868",
        "gender": "female",
        "language_code": "en-GB",
        "persona_prompt": (
            "A fierce young githyanki battle-master warrior with clipped, percussive martial British diction, "
            "raspy authoritative contralto, biting arrogance, and zero wasted breath."
        ),
        "master_voice": {
            "provider": "local_kokoro",
            "voice_id": "bf_isabella+af_kore",
            "gemini_voice": "Despina",
            "openai_voice": "ash",
            "elevenlabs_voice_id": "",
            "speed": 1.03,
        },
        "scratch_voice": {
            "provider": "local_kokoro",
            "voice_id": "af_kore",
            "speed": 1.05,
        },
        "variants": [],
        "reference_wav": None,
        "notes": "First encountered in Ch. 3 aboard the nautiloid.",
    },
    {
        "id": "astarion",
        "speaker": "ASTARION",
        "display_name": "Astarion Ancunín",
        "aliases": ["ASTARION ANCUNIN"],
        "tier": "principal",
        "color": "#c97b84",
        "gender": "male",
        "language_code": "en-GB",
        "persona_prompt": (
            "An opulent, theatrical aristocratic high-elf vampire spawn with a decadent classical English tenor-baritone, "
            "purring sardonic wit, sudden razor-edged bitterness, and dramatic flair."
        ),
        "master_voice": {
            "provider": "local_kokoro",
            "voice_id": "bm_fable+am_puck",
            "gemini_voice": "Puck",
            "openai_voice": "fable",
            "elevenlabs_voice_id": "",
            "speed": 1.01,
        },
        "scratch_voice": {
            "provider": "local_kokoro",
            "voice_id": "bm_fable",
            "speed": 1.03,
        },
        "variants": [],
        "reference_wav": None,
        "notes": "POV debut in Ch. 5 (the Pale Elf).",
    },
    {
        "id": "gale",
        "speaker": "GALE",
        "display_name": "Gale of Waterdeep",
        "aliases": ["GALE DEKARIOS"],
        "tier": "principal",
        "color": "#6c9ac4",
        "gender": "male",
        "language_code": "en-GB",
        "persona_prompt": (
            "An erudite, articulate Waterdhavian wizard in his mid-30s with a warm, eloquent British baritone, "
            "gentle self-deprecating charm, and scholarly cadence."
        ),
        "master_voice": {
            "provider": "local_kokoro",
            "voice_id": "bm_daniel",
            "gemini_voice": "Iapetus",
            "openai_voice": "verse",
            "elevenlabs_voice_id": "",
            "speed": 1.0,
        },
        "scratch_voice": {
            "provider": "local_kokoro",
            "voice_id": "bm_daniel",
            "speed": 1.04,
        },
        "variants": [],
        "reference_wav": None,
        "notes": "Rescued from the sigil in Ch. 9; lectures at Blackstaff in Ch. 10.",
    },
    {
        "id": "wyll",
        "speaker": "WYLL",
        "display_name": "Wyll Ravengard",
        "aliases": ["WYLL RAVENGARD", "THE BLADE", "BLADE OF FRONTIERS"],
        "tier": "principal",
        "color": "#c98b5b",
        "gender": "male",
        "language_code": "en-GB",
        "persona_prompt": (
            "A noble, earnest young Baldurian warlock-swordsman in his mid-20s with a warm, resonant London baritone, "
            "chivalric sincerity, and quiet haunted restraint."
        ),
        "master_voice": {
            "provider": "local_kokoro",
            "voice_id": "bm_daniel+am_liam",
            "gemini_voice": "Enceladus",
            "openai_voice": "echo",
            "elevenlabs_voice_id": "",
            "speed": 1.0,
        },
        "scratch_voice": {
            "provider": "local_kokoro",
            "voice_id": "am_liam",
            "speed": 1.03,
        },
        "variants": [
            {
                "id": "wyll_age_10",
                "speaker_tag": "WYLL (AGE 10)",
                "label": "Age 10 (Ch. 11 Wyrm's Rock Wall Flashback)",
                "voice_id": "bf_lily",
                "gemini_voice": "Zephyr",
                "openai_voice": "alloy",
                "speed": 1.06,
                "persona_prompt": "A ten-year-old Baldurian boy practising wooden sword drills before dawn, earnest and eager to please his father.",
            },
            {
                "id": "wyll_age_17",
                "speaker_tag": "WYLL (AGE 17)",
                "label": "Age 17 (Ch. 11 Pact Night Flashback)",
                "voice_id": "am_puck+bm_daniel",
                "gemini_voice": "Puck",
                "openai_voice": "echo",
                "speed": 1.04,
                "persona_prompt": "A seventeen-year-old youth desperate to save his city on the night everything changes.",
            },
        ],
        "reference_wav": None,
        "notes": "Debuts in Ch. 11 (the Blade).",
    },
    {
        "id": "karlach",
        "speaker": "KARLACH",
        "display_name": "Karlach Cliffgate",
        "aliases": ["KARLACH CLIFFGATE"],
        "tier": "principal",
        "color": "#d96b43",
        "gender": "female",
        "language_code": "en-GB",
        "persona_prompt": (
            "A towering, battle-scarred tiefling soldier from Baldur's Gate Outer City in her late 20s. "
            "Husky, gravelly, warm working-class London contralto full of grit, candid profanity, and fierce heart."
        ),
        "master_voice": {
            "provider": "local_kokoro",
            "voice_id": "af_Sarah+bf_isabella".lower(),
            "gemini_voice": "Vindemiatrix",
            "openai_voice": "coral",
            "elevenlabs_voice_id": "",
            "speed": 1.01,
        },
        "scratch_voice": {
            "provider": "local_kokoro",
            "voice_id": "af_sarah",
            "speed": 1.04,
        },
        "variants": [],
        "reference_wav": None,
        "notes": "Seen silently in Ch. 2; POV frames Ch. 13 (the Lovers) and Ch. 14 (the Devil).",
    },
    {
        "id": "rhys",
        "speaker": "RHYS AMAKIIR",
        "display_name": "Lord Rhys Amakiir",
        "aliases": ["RHYS", "LORD RHYS"],
        "tier": "minor_npc",
        "color": "#8c7a6b",
        "gender": "male",
        "language_code": "en-GB",
        "persona_prompt": (
            "A weathered, bitter drow scholar-consort in his middle years; tired, wine-roughened baritone "
            "oscillating between cynical self-loathing and reluctant paternal tenderness."
        ),
        "master_voice": {
            "provider": "local_kokoro",
            "voice_id": "bm_george+bm_lewis",
            "gemini_voice": "Algenib",
            "openai_voice": "onyx",
            "elevenlabs_voice_id": "",
            "speed": 0.94,
        },
        "scratch_voice": {
            "provider": "local_kokoro",
            "voice_id": "bm_george",
            "speed": 0.97,
        },
        "variants": [],
        "reference_wav": None,
        "notes": "Skye's drow father; speaks in Ch. 4 Accretus flashback.",
    },
    {
        "id": "dream_guardian",
        "speaker": "DREAM GUARDIAN",
        "display_name": "Dream Guardian",
        "aliases": ["GUARDIAN", "THE VOICE"],
        "tier": "minor_npc",
        "color": "#6aa6a6",
        "gender": "female",
        "language_code": "en-GB",
        "persona_prompt": (
            "A calm, commanding telepathic guardian with resonant, otherworldly serenity and ancient authority."
        ),
        "master_voice": {
            "provider": "local_kokoro",
            "voice_id": "af_aoede+bf_emma",
            "gemini_voice": "Sulafat",
            "openai_voice": "sage",
            "elevenlabs_voice_id": "",
            "speed": 0.93,
        },
        "scratch_voice": {
            "provider": "local_kokoro",
            "voice_id": "af_aoede",
            "speed": 0.95,
        },
        "variants": [],
        "reference_wav": None,
        "notes": "Telepathic presence in Ch. 3 pod and Ch. 9 dream.",
    },
    {
        "id": "mindflayer",
        "speaker": "MINDFLAYER",
        "display_name": "Illithid Mindflayer",
        "aliases": ["ILLITHID", "MIND FLAYER"],
        "tier": "minor_npc",
        "color": "#5f8575",
        "gender": "male",
        "language_code": "en-GB",
        "persona_prompt": (
            "An alien telepathic aberration crooning with cold, wet, hypnotic clinical serenity inside the listener's skull."
        ),
        "master_voice": {
            "provider": "local_kokoro",
            "voice_id": "am_onyx+bm_george",
            "gemini_voice": "Charon",
            "openai_voice": "ash",
            "elevenlabs_voice_id": "",
            "speed": 0.86,
        },
        "scratch_voice": {
            "provider": "local_kokoro",
            "voice_id": "am_onyx",
            "speed": 0.88,
        },
        "variants": [],
        "reference_wav": None,
        "notes": "Nautiloid pod scene in Ch. 3.",
    },
    {
        "id": "kagha",
        "speaker": "KAGHA",
        "display_name": "First Druid Kagha",
        "aliases": [],
        "tier": "minor_npc",
        "color": "#7b9a5c",
        "gender": "female",
        "language_code": "en-GB",
        "persona_prompt": "A severe, tightly wound druid leader with brittle icy authority masking deep fear.",
        "master_voice": {
            "provider": "local_kokoro",
            "voice_id": "bf_emma+af_kore",
            "gemini_voice": "Gacrux",
            "openai_voice": "sage",
            "elevenlabs_voice_id": "",
            "speed": 0.97,
        },
        "scratch_voice": {
            "provider": "local_kokoro",
            "voice_id": "af_kore",
            "speed": 1.0,
        },
        "variants": [],
        "reference_wav": None,
        "notes": "POV and antagonist in Ch. 12 (the Idol).",
    },
    {
        "id": "zevlor",
        "speaker": "ZEVLOR",
        "display_name": "Zevlor",
        "aliases": [],
        "tier": "minor_npc",
        "color": "#b86b52",
        "gender": "male",
        "language_code": "en-GB",
        "persona_prompt": "A weary, dignified older tiefling commander with a grave, compassionate baritone.",
        "master_voice": {
            "provider": "local_kokoro",
            "voice_id": "bm_george+bm_daniel",
            "gemini_voice": "Schedar",
            "openai_voice": "onyx",
            "elevenlabs_voice_id": "",
            "speed": 0.95,
        },
        "scratch_voice": {
            "provider": "local_kokoro",
            "voice_id": "bm_george",
            "speed": 0.98,
        },
        "variants": [],
        "reference_wav": None,
        "notes": "Leader of the Elturel tiefling refugees in Ch. 11–12.",
    },
]


def _normalize_speaker_key(name: str) -> str:
    cleaned = name.strip().upper()
    cleaned = cleaned.replace("’", "'")
    # Strip trailing parenthetical setting tags like (ROBUST), {robust), (CREATIVE) unless AGE/CHILD/YOUNG
    m = re.match(r"^([A-Z0-9' \-]+?)\s*[\(\{]([^\)\}]+)[\)\}]$", cleaned)
    if m:
        base, inner = m.group(1).strip(), m.group(2).strip()
        if any(tok in inner for tok in ("AGE", "CHILD", "YOUNG", "BOY", "GIRL")):
            return f"{base} ({inner})"
        return base
    return cleaned


class CastRegistry:
    """Manages YTSS cast voices, vault character sheet auto-enrichment, aliases, variants, and reference WAVs."""

    def __init__(self, vault_path: Path, media_path: Path):
        self.vault_path = vault_path
        self.media_path = media_path
        self.file_path = media_path / "project" / "cast_registry.json"
        self.voices_dir = media_path / "voices"
        self.file_path.parent.mkdir(parents=True, exist_ok=True)
        self.voices_dir.mkdir(parents=True, exist_ok=True)
        if not self.file_path.exists():
            seeded = self._enrich_from_vault(list(PREBUILT_CAST_PROFILES))
            self.save_profiles(seeded)

    def _enrich_from_vault(self, profiles: list[dict[str, Any]]) -> list[dict[str, Any]]:
        chars_dir = self.vault_path / "02_Characters"
        if not chars_dir.exists():
            return profiles

        existing_keys = {p["speaker"].upper() for p in profiles}
        for p in profiles:
            for a in p.get("aliases", []):
                existing_keys.add(a.upper())

        for md_file in sorted(chars_dir.glob("*.md")):
            if "Index" in md_file.name or "Template" in md_file.name:
                continue
            text = md_file.read_text(encoding="utf-8", errors="ignore")
            stem = md_file.stem.strip()
            key = stem.upper().replace("’", "'")
            # Extract brief bio excerpt if present
            body_lines = []
            in_front = False
            for idx, line in enumerate(text.splitlines()):
                if idx == 0 and line.strip() == "---":
                    in_front = True
                    continue
                if in_front:
                    if line.strip() == "---":
                        in_front = False
                    continue
                if line.strip() and not line.strip().startswith(("#", ">", "```")):
                    body_lines.append(line.strip())
                if len(body_lines) >= 2:
                    break
            excerpt = " ".join(body_lines)[:260]

            # Attach vault sheet path to matching prebuilt profile, or add new profile
            matched = False
            for p in profiles:
                names = [p["speaker"].upper(), p["display_name"].upper()] + [a.upper() for a in p.get("aliases", [])]
                if key in names or any(key in n for n in names):
                    p["vault_note"] = str(md_file.relative_to(self.vault_path))
                    if excerpt and not p.get("vault_excerpt"):
                        p["vault_excerpt"] = excerpt
                    matched = True
                    break

            if not matched and key not in existing_keys and "NECROMANCY" not in key:
                cid = re.sub(r"[^a-z0-9]+", "_", stem.lower()).strip("_")
                profiles.append(
                    {
                        "id": cid,
                        "speaker": key,
                        "display_name": stem,
                        "aliases": [key.split()[0]] if " " in key else [],
                        "tier": "minor_npc",
                        "color": "#8a857a",
                        "gender": "female" if any(w in text.lower() for w in ("she ", "her ", "matron", "drow paladin")) else "male",
                        "language_code": "en-GB",
                        "persona_prompt": f"Dramatic dark-fantasy voice for {stem}. {excerpt[:160]}",
                        "master_voice": {
                            "provider": "local_kokoro",
                            "voice_id": "bf_isabella" if "she " in text.lower() else "bm_lewis",
                            "gemini_voice": "Kore" if "she " in text.lower() else "Charon",
                            "openai_voice": "sage" if "she " in text.lower() else "ash",
                            "elevenlabs_voice_id": "",
                            "speed": 0.98,
                        },
                        "scratch_voice": {
                            "provider": "local_kokoro",
                            "voice_id": "bf_isabella" if "she " in text.lower() else "bm_lewis",
                            "speed": 1.02,
                        },
                        "variants": [],
                        "reference_wav": None,
                        "vault_note": str(md_file.relative_to(self.vault_path)),
                        "vault_excerpt": excerpt,
                        "notes": f"Auto-discovered from 02_Characters/{md_file.name}",
                    }
                )
        return profiles

    def list_profiles(self) -> list[dict[str, Any]]:
        try:
            return json.loads(self.file_path.read_text(encoding="utf-8"))
        except Exception:
            return list(PREBUILT_CAST_PROFILES)

    def save_profiles(self, profiles: list[dict[str, Any]]) -> list[dict[str, Any]]:
        self.file_path.write_text(json.dumps(profiles, indent=2, ensure_ascii=False), encoding="utf-8")
        return profiles

    def update_profile(self, profile_id: str, patch: dict[str, Any]) -> dict[str, Any]:
        profiles = self.list_profiles()
        for idx, p in enumerate(profiles):
            if p["id"] == profile_id:
                merged = {**p, **patch}
                profiles[idx] = merged
                self.save_profiles(profiles)
                return merged
        # Create new cast member if not found
        patch.setdefault("id", profile_id)
        profiles.append(patch)
        self.save_profiles(profiles)
        return patch

    def resolve_speaker(self, raw_speaker: str) -> dict[str, Any]:
        norm = _normalize_speaker_key(raw_speaker)
        profiles = self.list_profiles()

        # 1. Check variant tags first (e.g. "WYLL (AGE 10)", "THE WANTING")
        for p in profiles:
            for v in p.get("variants", []):
                if v.get("speaker_tag", "").upper() == norm:
                    resolved = dict(p)
                    resolved["active_variant"] = v
                    resolved["canonical_speaker"] = v["speaker_tag"]
                    resolved["master_voice"] = {
                        **p["master_voice"],
                        "voice_id": v.get("voice_id", p["master_voice"]["voice_id"]),
                        "gemini_voice": v.get("gemini_voice", p["master_voice"].get("gemini_voice", "Kore")),
                        "openai_voice": v.get("openai_voice", p["master_voice"].get("openai_voice", "sage")),
                        "speed": v.get("speed", p["master_voice"].get("speed", 1.0)),
                    }
                    resolved["persona_prompt"] = v.get("persona_prompt", p["persona_prompt"])
                    return resolved

        # 2. Direct speaker or alias match
        for p in profiles:
            candidates = [p["speaker"].upper(), p["display_name"].upper()] + [a.upper() for a in p.get("aliases", [])]
            if norm in candidates:
                resolved = dict(p)
                resolved["canonical_speaker"] = p["speaker"]
                return resolved

        # 3. Prefix match (e.g. "NARRATOR (CONTINUED FROM ABOVE)")
        if norm.startswith("NARRATOR"):
            p0 = next((p for p in profiles if p["id"] == "narrator"), profiles[0])
            resolved = dict(p0)
            resolved["canonical_speaker"] = "NARRATOR"
            return resolved

        # 4. Fallback auto-assigned minor NPC voice so uncast speakers still synthesize cleanly
        fallback_voice = "bm_lewis" if hash(norm) % 2 == 0 else "bf_alice"
        return {
            "id": f"auto_{re.sub(r'[^a-z0-9]+', '_', norm.lower()).strip('_')}",
            "speaker": norm,
            "canonical_speaker": norm,
            "display_name": raw_speaker.strip().title(),
            "aliases": [],
            "tier": "minor_npc",
            "color": "#8a857a",
            "gender": "neutral",
            "language_code": "en-GB",
            "persona_prompt": f"Expressive dark-fantasy supporting character voice for {raw_speaker}.",
            "master_voice": {
                "provider": "local_kokoro",
                "voice_id": fallback_voice,
                "gemini_voice": "Puck",
                "openai_voice": "ash",
                "elevenlabs_voice_id": "",
                "speed": 1.0,
            },
            "scratch_voice": {
                "provider": "local_kokoro",
                "voice_id": fallback_voice,
                "speed": 1.03,
            },
            "variants": [],
            "reference_wav": None,
        }

    def attach_reference_audio(
        self,
        profile_id: str,
        files: list[tuple[str, bytes]],
    ) -> dict[str, Any]:
        """
        Convert 1 or multiple uploaded dialogue clips (e.g. short 2-4s lines from bg3-dialog-reader)
        into a single clean 24 kHz mono 16-bit PCM WAV (with 220ms breath gaps, capped at 28s)
        inside MEDIA_PATH/voices/.
        """
        import io
        import numpy as np
        import soundfile as sf

        safe_id = re.sub(r"[^a-zA-Z0-9_-]+", "_", profile_id)
        out_wav = self.voices_dir / f"{safe_id}_ref_24k.wav"
        stitched_segments: list[np.ndarray] = []
        gap = np.zeros(int(0.22 * 24000), dtype=np.float32)

        for idx, (filename, raw_bytes) in enumerate(files):
            tmp_in = self.voices_dir / f"_upload_{safe_id}_{idx}_{Path(filename).name}"
            tmp_seg = self.voices_dir / f"_seg_{safe_id}_{idx}.wav"
            tmp_in.write_bytes(raw_bytes)
            try:
                subprocess.run(
                    [
                        "ffmpeg",
                        "-y",
                        "-i",
                        str(tmp_in),
                        "-ac",
                        "1",
                        "-ar",
                        "24000",
                        "-sample_fmt",
                        "s16",
                        str(tmp_seg),
                    ],
                    check=True,
                    capture_output=True,
                )
                seg_audio, _ = sf.read(str(tmp_seg), dtype="float32", always_2d=False)
                if len(seg_audio) > 0:
                    if stitched_segments:
                        stitched_segments.append(gap)
                    stitched_segments.append(np.asarray(seg_audio, dtype=np.float32))
            finally:
                tmp_in.unlink(missing_ok=True)
                tmp_seg.unlink(missing_ok=True)

        if not stitched_segments:
            raise ValueError("Could not decode any audio frames from uploaded clip(s).")

        combined = np.concatenate(stitched_segments)[: int(28.0 * 24000)]
        sf.write(str(out_wav), combined, 24000, format="WAV", subtype="PCM_16")
        return self.update_profile(profile_id, {"reference_wav": str(out_wav.name)})
