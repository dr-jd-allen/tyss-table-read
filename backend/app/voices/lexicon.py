from __future__ import annotations

import json
import re
from pathlib import Path
from typing import Any


DEFAULT_LEXICON_ENTRIES: list[dict[str, Any]] = [
    {
        "id": "faerun",
        "term": "Faerûn",
        "variants": ["Faerun"],
        "phonetic": "Fay-roon",
        "ipa": "feɪˈruːn",
        "category": "Forgotten Realms",
        "notes": "Continent of Toril; stress on second syllable.",
        "enabled": True,
    },
    {
        "id": "chionthar",
        "term": "Chionthar",
        "variants": ["Chiontar"],
        "phonetic": "Kee-on-thar",
        "ipa": "kiˈɒnθɑːr",
        "category": "Forgotten Realms",
        "notes": "River running through Elturel and Baldur's Gate (also catches Ch. 11 Chiontar typo).",
        "enabled": True,
    },
    {
        "id": "scornubel",
        "term": "Scornubel",
        "variants": [],
        "phonetic": "Skor-nuh-bel",
        "ipa": "ˈskɔːrnəbɛl",
        "category": "Forgotten Realms",
        "notes": "Caravan city on the Chionthar where Eleah sold leatherwork.",
        "enabled": True,
    },
    {
        "id": "zalantar",
        "term": "zalantar",
        "variants": ["Zalantar"],
        "phonetic": "zah-lan-tar",
        "ipa": "zəˈlæntɑːr",
        "category": "Forgotten Realms",
        "notes": "Chultan blackwood from which Skye's quarterstaff Accretus is carved.",
        "enabled": True,
    },
    {
        "id": "laezel",
        "term": "Lae'zel",
        "variants": ["Lae’zel", "Laezel"],
        "phonetic": "Lay-zel",
        "ipa": "leɪˈzɛl",
        "category": "BG3 Canon",
        "notes": "Githyanki fighter of crèche K'liir.",
        "enabled": True,
    },
    {
        "id": "creche_kliir",
        "term": "crèche K'liir",
        "variants": ["crèche K’liir", "creche K'liir", "Crèche K'liir"],
        "phonetic": "kresh Kuh-leer",
        "ipa": "krɛʃ kəˈlɪər",
        "category": "Githyanki",
        "notes": "Lae'zel's hatching crèche in Stardock.",
        "enabled": True,
    },
    {
        "id": "vlaakith",
        "term": "Vlaakith",
        "variants": [],
        "phonetic": "Vlah-kith",
        "ipa": "ˈvlɑːkɪθ",
        "category": "Githyanki",
        "notes": "Lich-Queen Vlaakith CLVII.",
        "enabled": True,
    },
    {
        "id": "kchakhi",
        "term": "k'chakhi",
        "variants": ["k’chakhi", "K'chakhi"],
        "phonetic": "kuh-chah-kee",
        "ipa": "kəˈtʃɑːki",
        "category": "Githyanki",
        "notes": "Githyanki insult/slur used by Lae'zel in Ch. 3.",
        "enabled": True,
    },
    {
        "id": "szass_tam",
        "term": "Szass Tam",
        "variants": [],
        "phonetic": "Zass Tam",
        "ipa": "zæs tæm",
        "category": "Forgotten Realms",
        "notes": "Zulkir of Necromancy in Thay; silent initial S.",
        "enabled": True,
    },
    {
        "id": "illithid",
        "term": "illithid",
        "variants": ["Illithid"],
        "phonetic": "ih-lith-id",
        "ipa": "ɪˈlɪθɪd",
        "category": "Forgotten Realms",
        "notes": "Mind flayer species.",
        "enabled": True,
    },
    {
        "id": "ceremorphosis",
        "term": "ceremorphosis",
        "variants": ["Ceremorphosis"],
        "phonetic": "sair-eh-mor-foh-sis",
        "ipa": "ˌsɛrɪmɔːrˈfoʊsɪs",
        "category": "Forgotten Realms",
        "notes": "Tadpole transformation process.",
        "enabled": True,
    },
    {
        "id": "marpenoth",
        "term": "Marpenoth",
        "variants": [],
        "phonetic": "Mar-pen-oth",
        "ipa": "ˈmɑːrpɛnɒθ",
        "category": "Forgotten Realms",
        "notes": "Tenth month of the Calendar of Harptos (autumn leaf-fall).",
        "enabled": True,
    },
    {
        "id": "sannish",
        "term": "sannish",
        "variants": ["Sannish"],
        "phonetic": "san-ish",
        "ipa": "ˈsænɪʃ",
        "category": "Forgotten Realms",
        "notes": "Dock Ward wolf's-milk & desert-plant euphoric narcotic.",
        "enabled": True,
    },
    {
        "id": "khelben_arunsun",
        "term": "Khelben Arunsun",
        "variants": [],
        "phonetic": "Kel-ben Ah-run-sun",
        "ipa": "ˈkɛlbɛn əˈrʌnsʌn",
        "category": "Forgotten Realms",
        "notes": "Archmage and former Blackstaff of Waterdeep.",
        "enabled": True,
    },
    {
        "id": "eleah_lovari",
        "term": "Eleah Lovari",
        "variants": ["Eleah"],
        "phonetic": "Eh-lee-ah Loh-vah-ree",
        "ipa": "ɛˈliːə loʊˈvɑːri",
        "category": "Original Character (Editable)",
        "notes": "Tiefling sorceress; adjust phonetic to 'Eh-lay-ah' if you prefer!",
        "enabled": True,
    },
    {
        "id": "amakiir",
        "term": "Amakiir",
        "variants": [],
        "phonetic": "Ah-mah-keer",
        "ipa": "ˌɑːməˈkɪər",
        "category": "Original Character (Editable)",
        "notes": "Skye and Lady Reyn's noble Baldurian/elven house ('Gemflower').",
        "enabled": True,
    },
    {
        "id": "rhys",
        "term": "Rhys",
        "variants": [],
        "phonetic": "Reece",
        "ipa": "riːs",
        "category": "Original Character (Editable)",
        "notes": "Skye's drow father; classic Welsh 'Reece' reading.",
        "enabled": True,
    },
    {
        "id": "reyn",
        "term": "Reyn",
        "variants": [],
        "phonetic": "Rain",
        "ipa": "reɪn",
        "category": "Original Character (Editable)",
        "notes": "Lady Reyn Amakiir, Skye's mother.",
        "enabled": True,
    },
    {
        "id": "accretus",
        "term": "Accretus",
        "variants": [],
        "phonetic": "Ah-kree-tus",
        "ipa": "əˈkriːtəs",
        "category": "Original Character (Editable)",
        "notes": "Amakiir heirloom zalantar quarterstaff.",
        "enabled": True,
    },
    {
        "id": "elfae",
        "term": "el'fae",
        "variants": ["el’fae"],
        "phonetic": "el-fay",
        "ipa": "ɛlˈfeɪ",
        "category": "Original Lore (Editable)",
        "notes": "Elven heritage term in Ch. 1.",
        "enabled": True,
    },
]


class PronunciationLexicon:
    """Non-destructive render-time phonetic lexicon stored in MEDIA_PATH/project/."""

    def __init__(self, media_path: Path):
        self.file_path = media_path / "project" / "pronunciation_lexicon.json"
        self.file_path.parent.mkdir(parents=True, exist_ok=True)
        if not self.file_path.exists():
            self.save_entries(DEFAULT_LEXICON_ENTRIES)

    def list_entries(self) -> list[dict[str, Any]]:
        try:
            return json.loads(self.file_path.read_text(encoding="utf-8"))
        except Exception:
            return list(DEFAULT_LEXICON_ENTRIES)

    def save_entries(self, entries: list[dict[str, Any]]) -> list[dict[str, Any]]:
        self.file_path.write_text(json.dumps(entries, indent=2, ensure_ascii=False), encoding="utf-8")
        return entries

    def upsert_entry(self, entry: dict[str, Any]) -> list[dict[str, Any]]:
        entries = self.list_entries()
        eid = entry.get("id") or re.sub(r"[^a-z0-9]+", "_", entry["term"].lower()).strip("_")
        entry["id"] = eid
        replaced = False
        for i, existing in enumerate(entries):
            if existing.get("id") == eid:
                entries[i] = {**existing, **entry}
                replaced = True
                break
        if not replaced:
            entries.append(entry)
        return self.save_entries(entries)

    def delete_entry(self, entry_id: str) -> list[dict[str, Any]]:
        entries = [e for e in self.list_entries() if e.get("id") != entry_id]
        return self.save_entries(entries)

    def apply_to_text(self, text: str) -> tuple[str, list[str]]:
        """Substitute enabled lexicon entries strictly for the TTS request payload."""
        entries = [e for e in self.list_entries() if e.get("enabled", True) and e.get("phonetic")]
        applied: list[str] = []
        result = text

        # Expand multi-word terms first so "Eleah Lovari" replaces before bare "Eleah"
        pairs: list[tuple[str, str, str]] = []
        for entry in entries:
            phonetic = entry["phonetic"].strip()
            full_term = entry["term"].strip()
            pairs.append((full_term, phonetic, entry["term"]))
            # For single-word variants (like "Eleah" from "Eleah Lovari"), derive first-token phonetic if needed
            phon_parts = phonetic.split()
            term_parts = full_term.split()
            for v in entry.get("variants", []):
                v_clean = v.strip()
                if not v_clean:
                    continue
                if len(v_clean.split()) == 1 and len(term_parts) > 1 and len(phon_parts) == len(term_parts):
                    pairs.append((v_clean, phon_parts[0], entry["term"]))
                else:
                    pairs.append((v_clean, phonetic, entry["term"]))

        pairs.sort(key=lambda item: len(item[0]), reverse=True)

        for surface, replacement, label in pairs:
            pattern = re.compile(rf"(?<![A-Za-zÀ-ÿ]){re.escape(surface)}(?![A-Za-zÀ-ÿ])", re.IGNORECASE)
            if pattern.search(result):
                result = pattern.sub(replacement, result)
                if label not in applied:
                    applied.append(label)

        return result, applied
