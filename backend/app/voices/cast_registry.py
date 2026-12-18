from __future__ import annotations

import json
import os
import re
import subprocess
import threading
from pathlib import Path
from typing import Any

_CAST_FILE_LOCK = threading.RLock()
_LAST_GOOD_PROFILES: list[dict[str, Any]] | None = None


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
        "sample_quote": "Rain lashed the shutters of the Plucked Pixie, rattling the warped panes above the hearth.",
        "master_voice": {
            "provider": "qwen_clone",
            "voice_id": "bf_emma",
            "preferred_clip_id": "",
            "gemini_voice": "Aoede",
            "openai_voice": "fable",
            "elevenlabs_voice_id": "",
            "speed": 0.99,
        },
        "scratch_voice": {
            "provider": "local_kokoro",
            "voice_id": "bf_emma",
            "speed": 1.04,
        },
        "variants": [],
        "reference_wav": "narrator_ref_24k.wav",
        "notes": "Master narrator across all POV panels; cloned from Alexis Lancaster reference anchor.",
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
            "Quick-witted, nimble light-mezzo voice with educated Southern British cadence, dry understatement, "
            "sharp profanity when cornered, and an undercurrent of guarded grief."
        ),
        "sample_quote": "We’ll show all those pompous-assed pricks at the Academy that a half-breed and a lowborn can master the Art.",
        "master_voice": {
            "provider": "qwen_clone",
            "voice_id": "bf_lily+af_river",
            "preferred_clip_id": "",
            "gemini_voice": "Leda",
            "openai_voice": "shimmer",
            "elevenlabs_voice_id": "",
            "speed": 1.0,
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
                "speed": 1.02,
                "persona_prompt": (
                    "A 16-year-old feminine-presenting non-binary mage prodigy from Baldur's Gate, "
                    "educated British light-mezzo, slightly younger, brighter, and guardedly hesitant around highborn adults."
                ),
            },
            {
                "id": "skye_child",
                "speaker_tag": "SKYE (CHILD)",
                "label": "Childhood (Ch. 4 Accretus Study Flashback)",
                "voice_id": "bf_alice",
                "gemini_voice": "Zephyr",
                "openai_voice": "nova",
                "speed": 1.04,
                "persona_prompt": (
                    "A bright, earnest ten-year-old Baldurian child with an educated English accent, "
                    "brimming with quiet wonder before departing for Blackstaff Academy."
                ),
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
            "Warm, husky, smoky contralto with a subtle Northern British and gentle Scottish lilt, "
            "grounded working-class poise, dry teasing sarcasm, and fierce protective warmth."
        ),
        "sample_quote": "Look at you, Skylark. Soaked to the bone and clutching that parcel like it’s the Crown of Horns.",
        "master_voice": {
            "provider": "qwen_clone",
            "voice_id": "bf_isabella+af_nicole",
            "preferred_clip_id": "",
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
        "notes": "Never 'Elia'. Lowborn Scornubel leatherworker turned Blackstaff sorceress; Northern UK/Scottish inflection.",
    },
    {
        "id": "mordecai",
        "speaker": "MORDECAI",
        "display_name": "Mordecai / The Tome",
        "aliases": ["THE TOME", "THE TOME (ROBUST)", "KALLIXIS"],
        "tier": "principal",
        "color": "#9b8457",
        "gender": "male",
        "language_code": "en-GB",
        "persona_prompt": (
            "An ancient, unsettling archivist masking a sentient necromantic tome. "
            "Bone-dry, rasping low British baritone with unnerving calm, predatory patience, and cold archaic precision."
        ),
        "sample_quote": "They believe that I am a book. Leather and vellum, ink and binding. Yes.",
        "master_voice": {
            "provider": "qwen_clone",
            "voice_id": "bm_george+am_onyx",
            "preferred_clip_id": "",
            "gemini_voice": "Charon",
            "openai_voice": "onyx",
            "elevenlabs_voice_id": "",
            "speed": 0.95,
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
                "speed": 0.94,
                "persona_prompt": "Subterranean, eldritch, gravelly infernal whisper-growl radiating ancient hunger.",
            }
        ],
        "reference_wav": "mordecai_ref_24k.wav",
        "notes": "Mask of the Necromancy of Thay in Part I Prelude (0.5) and Chapter 1.",
    },
    {
        "id": "gortash",
        "speaker": "GORTASH",
        "display_name": "Councillor Enver Gortash",
        "aliases": ["ENVER GORTASH", "COUNCILLOR GORTASH", "ENVER"],
        "tier": "principal",
        "color": "#b88746",
        "gender": "male",
        "language_code": "en-GB",
        "persona_prompt": (
            "A charismatic, dangerous Baldurian politician in his mid-30s. "
            "Silky, unctuous British baritone — sugar-coated venom, calculating amusement, and velvet menace."
        ),
        "sample_quote": "Everyone in that ballroom is starving for something, little bird. Power, coin, indulgence.",
        "master_voice": {
            "provider": "qwen_clone",
            "voice_id": "bm_lewis+bm_daniel",
            "preferred_clip_id": "",
            "gemini_voice": "Orus",
            "openai_voice": "ballad",
            "elevenlabs_voice_id": "",
            "speed": 0.98,
        },
        "scratch_voice": {
            "provider": "local_kokoro",
            "voice_id": "bm_lewis",
            "speed": 0.98,
        },
        "variants": [],
        "reference_wav": None,
        "notes": "Cloned from curated BG3 Enver Gortash vocal clips (Ch. 2 & Ch. 13).",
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
        "sample_quote": "A secret kept at that age is usually somebody else’s. Now give me your arm before it festers.",
        "master_voice": {
            "provider": "qwen_clone",
            "voice_id": "bf_alice+bf_emma",
            "preferred_clip_id": "",
            "gemini_voice": "Callirrhoe",
            "openai_voice": "sage",
            "elevenlabs_voice_id": "",
            "speed": 1.0,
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
                "speed": 1.02,
                "persona_prompt": (
                    "A frightened yet resolute young half-elf girl of twelve with a clear English RP accent "
                    "lost in a moonlit forest trial."
                ),
            }
        ],
        "reference_wav": None,
        "notes": "Cloned from 52 curated BG3 Shadowheart vocal clips across emotional registers.",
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
        "sample_quote": "Tsk'va! Stop admiring the water and fill the skins, istik. Crèche K'liir does not wait.",
        "master_voice": {
            "provider": "qwen_clone",
            "voice_id": "bf_isabella+af_kore",
            "preferred_clip_id": "",
            "gemini_voice": "Despina",
            "openai_voice": "ash",
            "elevenlabs_voice_id": "",
            "speed": 1.0,
        },
        "scratch_voice": {
            "provider": "local_kokoro",
            "voice_id": "af_kore",
            "speed": 1.05,
        },
        "variants": [],
        "reference_wav": None,
        "notes": "Cloned from 56 curated BG3 Lae'zel vocal clips.",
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
        "sample_quote": "Darling, I made a career of two hundred years in the gap between what people want and what they say yes to.",
        "master_voice": {
            "provider": "qwen_clone",
            "voice_id": "bm_fable+am_puck",
            "preferred_clip_id": "",
            "gemini_voice": "Puck",
            "openai_voice": "fable",
            "elevenlabs_voice_id": "",
            "speed": 1.0,
        },
        "scratch_voice": {
            "provider": "local_kokoro",
            "voice_id": "bm_fable",
            "speed": 1.03,
        },
        "variants": [],
        "reference_wav": None,
        "notes": "Cloned from 46 curated BG3 Astarion vocal clips.",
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
        "sample_quote": "A thermal seam! Somewhere up that gorge there’ll be a vent, a sulphurous pool, and an unwritten monograph.",
        "master_voice": {
            "provider": "qwen_clone",
            "voice_id": "bm_daniel",
            "preferred_clip_id": "",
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
        "notes": "Cloned from 41 curated BG3 Gale vocal clips.",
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
            "A noble, earnest young Baldurian warlock-swordsman in his mid-20s with a warm, resonant Southern English baritone, "
            "chivalric sincerity, and quiet haunted restraint."
        ),
        "sample_quote": "I was taught that you never shut a gate on anyone. You get your own inside. Then you shut it behind them.",
        "master_voice": {
            "provider": "qwen_clone",
            "voice_id": "bm_daniel+am_liam",
            "preferred_clip_id": "",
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
                "speed": 1.03,
                "persona_prompt": (
                    "An earnest ten-year-old London boy with a clear young treble voice, "
                    "practising wooden sword drills before dawn and eager to make his father proud."
                ),
            },
            {
                "id": "wyll_age_17",
                "speaker_tag": "WYLL (AGE 17)",
                "label": "Age 17 (Ch. 11 Pact Night Flashback)",
                "voice_id": "am_puck+bm_daniel",
                "gemini_voice": "Puck",
                "openai_voice": "echo",
                "speed": 1.02,
                "persona_prompt": (
                    "A breathless, desperate seventeen-year-old British youth with a youthful tenor-baritone "
                    "on the night everything changes."
                ),
            },
        ],
        "reference_wav": None,
        "notes": "Cloned from 21 curated BG3 Wyll vocal clips.",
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
            "Husky, gravelly, warm working-class London contralto full of grit, candid humour, and fierce heart."
        ),
        "sample_quote": "Draught, boss. I think they just wanted their mum.",
        "master_voice": {
            "provider": "qwen_clone",
            "voice_id": "af_sarah+bf_isabella",
            "preferred_clip_id": "",
            "gemini_voice": "Vindemiatrix",
            "openai_voice": "coral",
            "elevenlabs_voice_id": "",
            "speed": 1.0,
        },
        "scratch_voice": {
            "provider": "local_kokoro",
            "voice_id": "af_sarah",
            "speed": 1.04,
        },
        "variants": [],
        "reference_wav": None,
        "notes": "Cloned from 10 curated BG3 Karlach vocal clips (Ch. 13 & Ch. 14).",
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
            "A weathered, bitter drow scholar-consort in his middle years; tired, wine-roughened British baritone "
            "oscillating between cynical self-loathing and reluctant paternal tenderness."
        ),
        "sample_quote": "Hold Accretus properly, child. Waterdeep will not forgive a shaky grip.",
        "master_voice": {
            "provider": "qwen_clone",
            "voice_id": "bm_george+bm_lewis",
            "preferred_clip_id": "",
            "gemini_voice": "Algenib",
            "openai_voice": "onyx",
            "elevenlabs_voice_id": "",
            "speed": 0.96,
        },
        "scratch_voice": {
            "provider": "local_kokoro",
            "voice_id": "bm_george",
            "speed": 0.97,
        },
        "variants": [],
        "reference_wav": None,
        "notes": "Cloned from curated Rhys Amakiir clips (Ch. 2 & Ch. 4).",
    },
    {
        "id": "reyn_amakiir",
        "speaker": "REYN AMAKIIR",
        "display_name": "Lady Reyn Amakiir",
        "aliases": ["LADY REYN", "LADY AMAKIIR", "REYN"],
        "tier": "minor_npc",
        "color": "#a8927b",
        "gender": "female",
        "language_code": "en-GB",
        "persona_prompt": (
            "An aristocratic Upper City Baldurian noblewoman in her 40s. Cool, clipped, society-polished English RP mezzo "
            "with brittle poise and anxious calculation."
        ),
        "sample_quote": "Stand straight, Skye, and for the love of the gods stop tugging at your collar.",
        "master_voice": {
            "provider": "qwen_clone",
            "voice_id": "bf_emma",
            "preferred_clip_id": "",
            "gemini_voice": "Gacrux",
            "openai_voice": "sage",
            "elevenlabs_voice_id": "",
            "speed": 0.98,
        },
        "scratch_voice": {
            "provider": "local_kokoro",
            "voice_id": "bf_emma",
            "speed": 1.0,
        },
        "variants": [],
        "reference_wav": None,
        "notes": "Skye's human mother ('Reyn', never 'Reyne' per Canon Lock).",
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
            "A tranquil, resonant telepathic guardian woman in her 30s with a luminous British mezzo voice, "
            "otherworldly serenity, and calm ancient authority."
        ),
        "sample_quote": "Do not yield. Your life is not yet spent. Hear my voice and wake.",
        "master_voice": {
            "provider": "qwen_clone",
            "voice_id": "af_aoede+bf_emma",
            "preferred_clip_id": "",
            "gemini_voice": "Sulafat",
            "openai_voice": "sage",
            "elevenlabs_voice_id": "",
            "speed": 0.95,
        },
        "scratch_voice": {
            "provider": "local_kokoro",
            "voice_id": "af_aoede",
            "speed": 0.95,
        },
        "variants": [],
        "reference_wav": None,
        "notes": "Telepathic presence in Ch. 3 pod and Ch. 9 dream (`fx_telepathy` bus).",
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
            "An alien telepathic aberration speaking with a cold, low, sibilant, clinical bass-baritone croon "
            "echoing unnervingly inside the listener's skull."
        ),
        "sample_quote": "Thrall. Connect the nerves of the transponder. Obey, and live.",
        "master_voice": {
            "provider": "qwen_clone",
            "voice_id": "am_onyx+bm_george",
            "preferred_clip_id": "",
            "gemini_voice": "Charon",
            "openai_voice": "ash",
            "elevenlabs_voice_id": "",
            "speed": 0.90,
        },
        "scratch_voice": {
            "provider": "local_kokoro",
            "voice_id": "am_onyx",
            "speed": 0.88,
        },
        "variants": [],
        "reference_wav": None,
        "notes": "Nautiloid pod and helm scene in Ch. 3 (`fx_telepathy` bus).",
    },
    {
        "id": "intellect_devourer",
        "speaker": "INTELLECT DEVOURER",
        "display_name": "Us (Intellect Devourer)",
        "aliases": ["US", "INTELLECT DEVOURER (US)"],
        "tier": "minor_npc",
        "color": "#a87396",
        "gender": "neutral",
        "language_code": "en-GB",
        "persona_prompt": "An eager, raspy, high-pitched psionic creature whispering urgently from an exposed skull.",
        "sample_quote": "Friend! Free us from this cage, and we shall march to the helm together!",
        "master_voice": {
            "provider": "qwen_clone",
            "voice_id": "am_puck",
            "preferred_clip_id": "",
            "gemini_voice": "Puck",
            "openai_voice": "alloy",
            "elevenlabs_voice_id": "",
            "speed": 1.0,
        },
        "scratch_voice": {
            "provider": "local_kokoro",
            "voice_id": "am_puck",
            "speed": 1.04,
        },
        "variants": [],
        "reference_wav": None,
        "notes": "Cloned from curated BG3 Intellect Devourer (Us) clips in Ch. 3.",
    },
    {
        "id": "damays",
        "speaker": "DAMAYS",
        "display_name": "Damays",
        "aliases": [],
        "tier": "minor_npc",
        "color": "#a66c58",
        "gender": "male",
        "language_code": "en-GB",
        "persona_prompt": "A jittery young tiefling scout armed with a bow, defensive and out of his depth.",
        "sample_quote": "Keep back! That yellow-skinned thing came right out of the ship!",
        "master_voice": {
            "provider": "qwen_clone",
            "voice_id": "am_liam",
            "preferred_clip_id": "",
            "gemini_voice": "Puck",
            "openai_voice": "echo",
            "elevenlabs_voice_id": "",
            "speed": 1.0,
        },
        "scratch_voice": {"provider": "local_kokoro", "voice_id": "am_liam", "speed": 1.02},
        "variants": [],
        "reference_wav": None,
        "notes": "Cloned from BG3 Damays clip (Ch. 6).",
    },
    {
        "id": "nymessa",
        "speaker": "NYMESSA",
        "display_name": "Nymessa",
        "aliases": [],
        "tier": "minor_npc",
        "color": "#b87a62",
        "gender": "female",
        "language_code": "en-GB",
        "persona_prompt": "A pragmatic, wary tiefling refugee scout, sharper and steadier than Damays.",
        "sample_quote": "Lower the bow, Damays. If we leave it hanging there, the goblins will have us all.",
        "master_voice": {
            "provider": "qwen_clone",
            "voice_id": "bf_isabella",
            "preferred_clip_id": "",
            "gemini_voice": "Kore",
            "openai_voice": "coral",
            "elevenlabs_voice_id": "",
            "speed": 1.0,
        },
        "scratch_voice": {"provider": "local_kokoro", "voice_id": "bf_isabella", "speed": 1.02},
        "variants": [],
        "reference_wav": None,
        "notes": "Cloned from BG3 Nymessa clip (Ch. 6).",
    },
    {
        "id": "viconia",
        "speaker": "VICONIA",
        "display_name": "Mother Superior Viconia DeVir",
        "aliases": ["VICONIA DEVIR", "MOTHER SUPERIOR"],
        "tier": "minor_npc",
        "color": "#7b6c8c",
        "gender": "female",
        "language_code": "en-GB",
        "persona_prompt": (
            "An imperious Victorian aristocratic British drow Mother Superior in her prime. "
            "Rich, icy, commanding dark mezzo-contralto dripping with liturgical authority and velvet cruelty."
        ),
        "sample_quote": "You cannot lose what you never held, child. Give your name to the Lady of Loss, and rise.",
        "master_voice": {
            "provider": "qwen_clone",
            "voice_id": "bf_emma+bf_isabella",
            "preferred_clip_id": "",
            "gemini_voice": "Gacrux",
            "openai_voice": "sage",
            "elevenlabs_voice_id": "",
            "speed": 0.95,
        },
        "scratch_voice": {"provider": "local_kokoro", "voice_id": "bf_emma", "speed": 0.96},
        "variants": [],
        "reference_wav": None,
        "notes": "Ch. 8 Initiation Interlude & Ch. 14 recalled memory echo.",
    },
    {
        "id": "ren",
        "speaker": "REN",
        "display_name": "Ren (Sharran Initiate)",
        "aliases": ["RENNARD"],
        "tier": "minor_npc",
        "color": "#8b94a3",
        "gender": "neutral",
        "language_code": "en-GB",
        "persona_prompt": (
            "An earnest, breathless young teenaged initiate in a moonlit forest with a gentle, warm, "
            "androgynous British alto-tenor register, quiet kindness, and fragile courage."
        ),
        "sample_quote": "Take the orchid, Jenevelle. Even in the dark, something knows how to bloom.",
        "master_voice": {
            "provider": "qwen_clone",
            "voice_id": "bf_lily+am_puck",
            "preferred_clip_id": "",
            "gemini_voice": "Leda",
            "openai_voice": "alloy",
            "elevenlabs_voice_id": "",
            "speed": 1.0,
        },
        "scratch_voice": {"provider": "local_kokoro", "voice_id": "bf_lily", "speed": 1.02},
        "variants": [],
        "reference_wav": None,
        "notes": "Ch. 8 Initiation Interlude. Canon Lock #41: Ren never carries gendered pronouns in narration.",
    },
    {
        "id": "elminster",
        "speaker": "ELMINSTER",
        "display_name": "Elminster Aumar",
        "aliases": ["ELMINSTER AUMAR"],
        "tier": "minor_npc",
        "color": "#948c75",
        "gender": "male",
        "language_code": "en-GB",
        "persona_prompt": "A centuries-old, gravel-voiced sage wizard with grandfatherly Yorkshire-inflected British gravitas and weary fondness.",
        "sample_quote": "Ah, my boy. Even the Weave itself grows heavy when a mortal tries to carry all of it in his chest.",
        "master_voice": {
            "provider": "qwen_clone",
            "voice_id": "bm_george",
            "preferred_clip_id": "",
            "gemini_voice": "Algenib",
            "openai_voice": "onyx",
            "elevenlabs_voice_id": "",
            "speed": 0.96,
        },
        "scratch_voice": {"provider": "local_kokoro", "voice_id": "bm_george", "speed": 0.96},
        "variants": [],
        "reference_wav": None,
        "notes": "Cloned from 4 curated BG3 Elminster clips (Ch. 10).",
    },
    {
        "id": "ulder_ravengard",
        "speaker": "ULDER RAVENGARD",
        "display_name": "Grand Duke Ulder Ravengard",
        "aliases": ["DUKE RAVENGARD", "MARSHAL RAVENGARD", "RAVENGARD"],
        "tier": "minor_npc",
        "color": "#9e7b56",
        "gender": "male",
        "language_code": "en-GB",
        "persona_prompt": "A stern, commanding Baldurian Flaming Fist marshal with a deep, booming, disciplined baritone.",
        "sample_quote": "Look at the man, Wyll. Never look at the stick.",
        "master_voice": {
            "provider": "qwen_clone",
            "voice_id": "bm_george+am_onyx",
            "preferred_clip_id": "",
            "gemini_voice": "Schedar",
            "openai_voice": "onyx",
            "elevenlabs_voice_id": "",
            "speed": 0.96,
        },
        "scratch_voice": {"provider": "local_kokoro", "voice_id": "bm_george", "speed": 0.97},
        "variants": [],
        "reference_wav": None,
        "notes": "Cloned from BG3 Ulder Ravengard clips (Ch. 11 & Ch. 14).",
    },
    {
        "id": "aradin",
        "speaker": "ARADIN",
        "display_name": "Aradin",
        "aliases": ["ARADIN BENOIT"],
        "tier": "minor_npc",
        "color": "#a37b5c",
        "gender": "male",
        "language_code": "en-GB",
        "persona_prompt": "A panicked, belligerent Northern English mercenary captain with a rough Manchester/Lancashire snarl.",
        "sample_quote": "Open the bloody gate, Zevlor! There's goblins right on our heels!",
        "master_voice": {
            "provider": "qwen_clone",
            "voice_id": "bm_lewis",
            "preferred_clip_id": "",
            "gemini_voice": "Orus",
            "openai_voice": "ash",
            "elevenlabs_voice_id": "",
            "speed": 1.02,
        },
        "scratch_voice": {"provider": "local_kokoro", "voice_id": "bm_lewis", "speed": 1.03},
        "variants": [],
        "reference_wav": None,
        "notes": "Cloned from 12 curated BG3 Aradin clips (Ch. 11).",
    },
    {
        "id": "zevlor",
        "speaker": "ZEVLOR",
        "display_name": "Zevlor",
        "aliases": ["COMMANDER ZEVLOR"],
        "tier": "minor_npc",
        "color": "#b86b52",
        "gender": "male",
        "language_code": "en-GB",
        "persona_prompt": "A weary, dignified older tiefling commander with a grave, compassionate British baritone.",
        "sample_quote": "Find Halsin, or clear the road, and we will walk it on our own feet, behind nobody.",
        "master_voice": {
            "provider": "qwen_clone",
            "voice_id": "bm_george+bm_daniel",
            "preferred_clip_id": "",
            "gemini_voice": "Schedar",
            "openai_voice": "onyx",
            "elevenlabs_voice_id": "",
            "speed": 0.98,
        },
        "scratch_voice": {"provider": "local_kokoro", "voice_id": "bm_george", "speed": 0.98},
        "variants": [],
        "reference_wav": None,
        "notes": "Cloned from 12 curated BG3 Zevlor clips (Ch. 11 & Ch. 12).",
    },
    {
        "id": "kanon",
        "speaker": "KANON",
        "display_name": "Kanon",
        "aliases": [],
        "tier": "minor_npc",
        "color": "#b57e65",
        "gender": "male",
        "language_code": "en-GB",
        "persona_prompt": "A brave, earnest tiefling tailor-turned-lookout in his late 20s with an urgent, warm British tenor.",
        "sample_quote": "Get the winch turning! Don't stand there staring, pull!",
        "master_voice": {
            "provider": "qwen_clone",
            "voice_id": "am_liam",
            "preferred_clip_id": "",
            "gemini_voice": "Enceladus",
            "openai_voice": "echo",
            "elevenlabs_voice_id": "",
            "speed": 1.01,
        },
        "scratch_voice": {"provider": "local_kokoro", "voice_id": "am_liam", "speed": 1.03},
        "variants": [],
        "reference_wav": None,
        "notes": "Emerald Grove gate lookout in Ch. 11.",
    },
    {
        "id": "goblin",
        "speaker": "GOBLIN",
        "display_name": "Absolutist Goblin",
        "aliases": ["ABSOLUTIST GOBLIN", "TRUE SOUL GOBLIN", "GOBLIN TRACKER"],
        "tier": "minor_npc",
        "color": "#7b8c52",
        "gender": "male",
        "language_code": "en-GB",
        "persona_prompt": "A scrappy, raspy Cockney goblin raider alternating between vicious glee and sudden awestruck terror.",
        "sample_quote": "Didn't mean no offence, True Soul! We didn't know!",
        "master_voice": {
            "provider": "qwen_clone",
            "voice_id": "am_puck",
            "preferred_clip_id": "",
            "gemini_voice": "Puck",
            "openai_voice": "ash",
            "elevenlabs_voice_id": "",
            "speed": 1.02,
        },
        "scratch_voice": {"provider": "local_kokoro", "voice_id": "am_puck", "speed": 1.05},
        "variants": [],
        "reference_wav": None,
        "notes": "Cloned from BG3 Goblin clip (Ch. 11).",
    },
    {
        "id": "kagha",
        "speaker": "KAGHA",
        "display_name": "First Druid Kagha",
        "aliases": ["FIRST DRUID KAGHA"],
        "tier": "minor_npc",
        "color": "#7b9a5c",
        "gender": "female",
        "language_code": "en-GB",
        "persona_prompt": "A severe, tightly wound wood-elf druid leader with brittle, icy British authority masking deep fear.",
        "sample_quote": "When the Rite is sung, the Grove closes. What is inside the thorns is the Grove’s.",
        "master_voice": {
            "provider": "qwen_clone",
            "voice_id": "bf_emma+af_kore",
            "preferred_clip_id": "",
            "gemini_voice": "Gacrux",
            "openai_voice": "sage",
            "elevenlabs_voice_id": "",
            "speed": 0.98,
        },
        "scratch_voice": {"provider": "local_kokoro", "voice_id": "af_kore", "speed": 1.0},
        "variants": [
            {
                "id": "kagha_young",
                "speaker_tag": "KAGHA (YOUNG)",
                "label": "Young Kagha (Ch. 12 Wren & Viper Flashback)",
                "voice_id": "bf_alice",
                "gemini_voice": "Zephyr",
                "openai_voice": "nova",
                "speed": 1.03,
                "persona_prompt": (
                    "A fierce, grieving young wood-elf girl with a small, taut English voice holding a forked stick over a viper."
                ),
            }
        ],
        "reference_wav": None,
        "notes": "Cloned from BG3 Kagha clip (Ch. 12).",
    },
    {
        "id": "halsin",
        "speaker": "HALSIN",
        "display_name": "Archdruid Halsin",
        "aliases": ["FIRST DRUID HALSIN", "ARCHDRUID HALSIN"],
        "tier": "minor_npc",
        "color": "#648c58",
        "gender": "male",
        "language_code": "en-GB",
        "persona_prompt": (
            "A massive, gentle wood-elf archdruid with a deep, unhurried, warm resonant baritone "
            "like an old river moving through stone."
        ),
        "sample_quote": "Whatever is inside the Grove is the Grove’s, little one, and we keep all of it.",
        "master_voice": {
            "provider": "qwen_clone",
            "voice_id": "bm_daniel+bm_george",
            "preferred_clip_id": "",
            "gemini_voice": "Schedar",
            "openai_voice": "onyx",
            "elevenlabs_voice_id": "",
            "speed": 0.95,
        },
        "scratch_voice": {"provider": "local_kokoro", "voice_id": "bm_daniel", "speed": 0.96},
        "variants": [],
        "reference_wav": None,
        "notes": "Ch. 12 Kagha flashback.",
    },
    {
        "id": "rath",
        "speaker": "RATH",
        "display_name": "Druid Rath",
        "aliases": [],
        "tier": "minor_npc",
        "color": "#748866",
        "gender": "male",
        "language_code": "en-GB",
        "persona_prompt": "A principled, conflicted middle-aged human druid with a quiet, grave, troubled British baritone.",
        "sample_quote": "Kagha. Think on what Halsin would say if he stood in this chamber.",
        "master_voice": {
            "provider": "qwen_clone",
            "voice_id": "bm_daniel",
            "preferred_clip_id": "",
            "gemini_voice": "Iapetus",
            "openai_voice": "echo",
            "elevenlabs_voice_id": "",
            "speed": 0.97,
        },
        "scratch_voice": {"provider": "local_kokoro", "voice_id": "bm_daniel", "speed": 0.98},
        "variants": [],
        "reference_wav": None,
        "notes": "Inner sanctum druid in Ch. 12.",
    },
    {
        "id": "jeorna",
        "speaker": "JEORNA",
        "display_name": "Jeorna (Sanctum Guard)",
        "aliases": ["DRUID GUARD", "GREY DRUID"],
        "tier": "minor_npc",
        "color": "#7e8a74",
        "gender": "female",
        "language_code": "en-GB",
        "persona_prompt": "A stern, grey-haired older female druid sentinel with flat, unyielding British authority.",
        "sample_quote": "The commander. No one else. And that one — Kagha wants the one the goblin knelt to.",
        "master_voice": {
            "provider": "qwen_clone",
            "voice_id": "bf_emma",
            "preferred_clip_id": "",
            "gemini_voice": "Gacrux",
            "openai_voice": "sage",
            "elevenlabs_voice_id": "",
            "speed": 0.97,
        },
        "scratch_voice": {"provider": "local_kokoro", "voice_id": "bf_emma", "speed": 0.98},
        "variants": [],
        "reference_wav": None,
        "notes": "Guards the inner sanctum stair in Ch. 12.",
    },
    {
        "id": "arabella",
        "speaker": "ARABELLA",
        "display_name": "Arabella",
        "aliases": [],
        "tier": "minor_npc",
        "color": "#c98474",
        "gender": "female",
        "language_code": "en-GB",
        "persona_prompt": (
            "A nine-year-old tiefling girl with a small, clear Northern English child's voice, "
            "trying bravely to keep her voice steady while terrified."
        ),
        "sample_quote": "Nobody. Nobody sent me, I swear it.",
        "master_voice": {
            "provider": "qwen_clone",
            "voice_id": "bf_alice",
            "preferred_clip_id": "",
            "gemini_voice": "Zephyr",
            "openai_voice": "nova",
            "elevenlabs_voice_id": "",
            "speed": 1.01,
        },
        "scratch_voice": {"provider": "local_kokoro", "voice_id": "bf_alice", "speed": 1.04},
        "variants": [],
        "reference_wav": None,
        "notes": "Ch. 12 inner chamber scene.",
    },
    {
        "id": "mattis",
        "speaker": "MATTIS",
        "display_name": "Mattis",
        "aliases": [],
        "tier": "minor_npc",
        "color": "#c99668",
        "gender": "male",
        "language_code": "en-GB",
        "persona_prompt": "A cheeky, quick-talking twelve-year-old tiefling street hawker with theatrical London charm.",
        "sample_quote": "It’s not mockery, Blade. It’s homage. Second act’s a copper.",
        "master_voice": {
            "provider": "qwen_clone",
            "voice_id": "am_puck",
            "preferred_clip_id": "",
            "gemini_voice": "Puck",
            "openai_voice": "alloy",
            "elevenlabs_voice_id": "",
            "speed": 1.02,
        },
        "scratch_voice": {"provider": "local_kokoro", "voice_id": "am_puck", "speed": 1.05},
        "variants": [],
        "reference_wav": None,
        "notes": "Cloned from 5 curated BG3 Mattis clips (Ch. 12).",
    },
    {
        "id": "mol",
        "speaker": "MOL",
        "display_name": "Mol",
        "aliases": [],
        "tier": "minor_npc",
        "color": "#b85f52",
        "gender": "female",
        "language_code": "en-GB",
        "persona_prompt": "A cool, streetwise sixteen-year-old tiefling ringleader with dry, unimpressed London authority.",
        "sample_quote": "Commander. The druids have got Arabella up at the pool. They’re saying she had their idol.",
        "master_voice": {
            "provider": "qwen_clone",
            "voice_id": "bf_lily",
            "preferred_clip_id": "",
            "gemini_voice": "Leda",
            "openai_voice": "coral",
            "elevenlabs_voice_id": "",
            "speed": 1.0,
        },
        "scratch_voice": {"provider": "local_kokoro", "voice_id": "bf_lily", "speed": 1.03},
        "variants": [],
        "reference_wav": None,
        "notes": "Cloned from 3 curated BG3 Mol clips (Ch. 12).",
    },
    {
        "id": "komira",
        "speaker": "KOMIRA",
        "display_name": "Komira",
        "aliases": [],
        "tier": "minor_npc",
        "color": "#b57468",
        "gender": "female",
        "language_code": "en-GB",
        "persona_prompt": "Arabella's distraught, fiercely loving tiefling mother.",
        "sample_quote": "Arabella! Let me through, that’s my daughter in there!",
        "master_voice": {
            "provider": "qwen_clone",
            "voice_id": "bf_isabella",
            "preferred_clip_id": "",
            "gemini_voice": "Kore",
            "openai_voice": "coral",
            "elevenlabs_voice_id": "",
            "speed": 1.0,
        },
        "scratch_voice": {"provider": "local_kokoro", "voice_id": "bf_isabella", "speed": 1.02},
        "variants": [],
        "reference_wav": None,
        "notes": "Cloned from BG3 Komira clip (Ch. 12).",
    },
    {
        "id": "locke",
        "speaker": "LOCKE",
        "display_name": "Locke",
        "aliases": [],
        "tier": "minor_npc",
        "color": "#9c7468",
        "gender": "male",
        "language_code": "en-GB",
        "persona_prompt": "Arabella's anxious, weary tiefling father.",
        "sample_quote": "Easy, love, easy — Zevlor’s going inside.",
        "master_voice": {
            "provider": "qwen_clone",
            "voice_id": "bm_lewis",
            "preferred_clip_id": "",
            "gemini_voice": "Orus",
            "openai_voice": "echo",
            "elevenlabs_voice_id": "",
            "speed": 1.0,
        },
        "scratch_voice": {"provider": "local_kokoro", "voice_id": "bm_lewis", "speed": 1.02},
        "variants": [],
        "reference_wav": None,
        "notes": "Cloned from BG3 Locke clips (Ch. 12).",
    },
]


def _normalize_speaker_key(name: str) -> str:
    cleaned = name.strip().upper()
    cleaned = cleaned.replace("’", "'")
    # Strip trailing parenthetical setting tags like (ROBUST), {robust), (CREATIVE) unless AGE/CHILD/YOUNG/US
    m = re.match(r"^([A-Z0-9' \-]+?)\s*[\(\{]([^\)\}]+)[\)\}]$", cleaned)
    if m:
        base, inner = m.group(1).strip(), m.group(2).strip()
        if any(tok in inner for tok in ("AGE", "CHILD", "YOUNG", "BOY", "GIRL")):
            return f"{base} ({inner})"
        return base
    return cleaned


class CastRegistry:
    """Manages YTSS cast voices, vault character sheet auto-enrichment, aliases, variants, and ClipBank anchors."""

    def __init__(self, vault_path: Path, media_path: Path):
        self.vault_path = vault_path
        self.media_path = media_path
        self.file_path = media_path / "project" / "cast_registry.json"
        self.voices_dir = media_path / "voices"
        self.file_path.parent.mkdir(parents=True, exist_ok=True)
        self.voices_dir.mkdir(parents=True, exist_ok=True)
        self._ensure_synced_profiles()

    def _ensure_synced_profiles(self) -> None:
        if not self.file_path.exists():
            seeded = self._enrich_from_vault([dict(p) for p in PREBUILT_CAST_PROFILES])
            self.save_profiles(seeded)
            return

        # Merge any newly added prebuilt profiles/variants without overwriting user customizations
        current = self.list_profiles()
        by_id = {p["id"]: p for p in current}
        changed = False

        for pre in PREBUILT_CAST_PROFILES:
            pid = pre["id"]
            if pid not in by_id:
                current.append(dict(pre))
                by_id[pid] = current[-1]
                changed = True
            else:
                existing = by_id[pid]
                if not existing.get("sample_quote") and pre.get("sample_quote"):
                    existing["sample_quote"] = pre["sample_quote"]
                    changed = True
                # Merge any new variants (e.g. kagha_young)
                existing_v_ids = {v["id"] for v in existing.get("variants", [])}
                for v in pre.get("variants", []):
                    if v["id"] not in existing_v_ids:
                        existing.setdefault("variants", []).append(dict(v))
                        changed = True
                # Upgrade legacy default local_kokoro master_voice to qwen_clone when untouched
                mv = existing.get("master_voice", {})
                if mv.get("provider") == "local_kokoro" and not existing.get("user_locked_provider"):
                    mv["provider"] = pre["master_voice"]["provider"]
                    changed = True
                if pre.get("reference_wav") and not existing.get("reference_wav"):
                    existing["reference_wav"] = pre["reference_wav"]
                    changed = True

        if changed:
            enriched = self._enrich_from_vault(current)
            self.save_profiles(enriched)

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
                is_fem = any(w in text.lower() for w in ("she ", "her ", "matron", "drow paladin"))
                profiles.append(
                    {
                        "id": cid,
                        "speaker": key,
                        "display_name": stem,
                        "aliases": [key.split()[0]] if " " in key else [],
                        "tier": "minor_npc",
                        "color": "#8a857a",
                        "gender": "female" if is_fem else "male",
                        "language_code": "en-GB",
                        "persona_prompt": f"Dramatic British dark-fantasy voice for {stem}. {excerpt[:160]}",
                        "sample_quote": f"Remember who stands before you in the dark.",
                        "master_voice": {
                            "provider": "qwen_clone",
                            "voice_id": "bf_isabella" if is_fem else "bm_lewis",
                            "preferred_clip_id": "",
                            "gemini_voice": "Kore" if is_fem else "Charon",
                            "openai_voice": "sage" if is_fem else "ash",
                            "elevenlabs_voice_id": "",
                            "speed": 0.98,
                        },
                        "scratch_voice": {
                            "provider": "local_kokoro",
                            "voice_id": "bf_isabella" if is_fem else "bm_lewis",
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
        global _LAST_GOOD_PROFILES
        with _CAST_FILE_LOCK:
            try:
                data = json.loads(self.file_path.read_text(encoding="utf-8"))
                if isinstance(data, list) and data:
                    _LAST_GOOD_PROFILES = data
                    return data
            except Exception:
                pass
            if _LAST_GOOD_PROFILES:
                return [dict(p) for p in _LAST_GOOD_PROFILES]
            return [dict(p) for p in PREBUILT_CAST_PROFILES]

    def save_profiles(self, profiles: list[dict[str, Any]]) -> list[dict[str, Any]]:
        global _LAST_GOOD_PROFILES
        with _CAST_FILE_LOCK:
            payload = json.dumps(profiles, indent=2, ensure_ascii=False)
            tmp_path = self.file_path.with_suffix(".json.tmp")
            tmp_path.write_text(payload, encoding="utf-8")
            os.replace(str(tmp_path), str(self.file_path))
            _LAST_GOOD_PROFILES = profiles
            return profiles

    def update_profile(self, profile_id: str, patch: dict[str, Any]) -> dict[str, Any]:
        with _CAST_FILE_LOCK:
            profiles = self.list_profiles()
            for idx, p in enumerate(profiles):
                if p["id"] == profile_id:
                    if "master_voice" in patch:
                        patch["user_locked_provider"] = True
                    merged = {**p, **patch}
                    profiles[idx] = merged
                    self.save_profiles(profiles)
                    return merged
            patch.setdefault("id", profile_id)
            profiles.append(patch)
            self.save_profiles(profiles)
            return patch

    def resolve_speaker(self, raw_speaker: str) -> dict[str, Any]:
        norm = _normalize_speaker_key(raw_speaker)
        profiles = self.list_profiles()

        # 1. Check variant tags first (e.g. "WYLL (AGE 10)", "SKYE (AGE 16)", "THE WANTING")
        for p in profiles:
            for v in p.get("variants", []):
                if v.get("speaker_tag", "").upper() == norm:
                    resolved = dict(p)
                    resolved["active_variant"] = v
                    resolved["clip_character_id"] = v["id"]
                    resolved["canonical_speaker"] = v["speaker_tag"]
                    resolved["display_name"] = f"{p['display_name']} — {v['label']}"
                    resolved["master_voice"] = {
                        **p["master_voice"],
                        "provider": v.get("provider", p["master_voice"].get("provider", "qwen_clone")),
                        "voice_id": v.get("voice_id", p["master_voice"]["voice_id"]),
                        "preferred_clip_id": v.get("preferred_clip_id", ""),
                        "gemini_voice": v.get("gemini_voice", p["master_voice"].get("gemini_voice", "Aoede")),
                        "gemini_model": v.get("gemini_model", p["master_voice"].get("gemini_model", "gemini-3.8-flash-tts")),
                        "elevenlabs_model": v.get("elevenlabs_model", p["master_voice"].get("elevenlabs_model", "eleven_v4")),
                        "openai_voice": v.get("openai_voice", p["master_voice"].get("openai_voice", "fable")),
                        "openai_model": v.get("openai_model", p["master_voice"].get("openai_model", "gpt-audio-1.5")),
                        "speed": v.get("speed", p["master_voice"].get("speed", 1.0)),
                        "pitch_semitones": v.get("pitch_semitones", p["master_voice"].get("pitch_semitones", 0.0)),
                    }
                    resolved["persona_prompt"] = v.get("persona_prompt", p["persona_prompt"])
                    resolved["reference_wav"] = v.get("reference_wav")
                    return resolved

        # 2. Direct speaker or alias match
        for p in profiles:
            candidates = [p["speaker"].upper(), p["display_name"].upper()] + [a.upper() for a in p.get("aliases", [])]
            if norm in candidates:
                resolved = dict(p)
                resolved["clip_character_id"] = p["id"]
                resolved["canonical_speaker"] = p["speaker"]
                return resolved

        # 3. Prefix match (e.g. "NARRATOR (CONTINUED FROM ABOVE)")
        if norm.startswith("NARRATOR"):
            p0 = next((p for p in profiles if p["id"] == "narrator"), profiles[0])
            resolved = dict(p0)
            resolved["clip_character_id"] = "narrator"
            resolved["canonical_speaker"] = "NARRATOR"
            return resolved

        # 4. Fallback auto-assigned minor NPC voice
        fallback_voice = "bm_lewis" if hash(norm) % 2 == 0 else "bf_alice"
        cid = f"auto_{re.sub(r'[^a-z0-9]+', '_', norm.lower()).strip('_')}"
        return {
            "id": cid,
            "clip_character_id": cid,
            "speaker": norm,
            "canonical_speaker": norm,
            "display_name": raw_speaker.strip().title(),
            "aliases": [],
            "tier": "minor_npc",
            "color": "#8a857a",
            "gender": "neutral",
            "language_code": "en-GB",
            "persona_prompt": f"Expressive British dark-fantasy supporting character voice for {raw_speaker}.",
            "master_voice": {
                "provider": "qwen_voicedesign",
                "voice_id": fallback_voice,
                "preferred_clip_id": "",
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

    def attach_reference_audio(self, profile_id: str, filename: str, raw_bytes: bytes) -> dict[str, Any]:
        """Convert uploaded clip via ffmpeg to 24 kHz mono 16-bit PCM WAV in MEDIA_PATH/voices/."""
        safe_id = re.sub(r"[^a-zA-Z0-9_-]+", "_", profile_id)
        tmp_in = self.voices_dir / f"_upload_{safe_id}_{Path(filename).name}"
        out_wav = self.voices_dir / f"{safe_id}_ref_24k.wav"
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
                    "-t",
                    "30",
                    str(out_wav),
                ],
                check=True,
                capture_output=True,
            )
        finally:
            tmp_in.unlink(missing_ok=True)

        return self.update_profile(profile_id, {"reference_wav": str(out_wav.name)})
