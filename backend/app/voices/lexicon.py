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
        "notes": "River running through Elturel and Baldur's Gate.",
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
        "id": "creche",
        "term": "crèche",
        "variants": ["crèches"],
        "phonetic": "kresh",
        "ipa": "krɛʃ",
        "category": "Githyanki",
        "notes": "Githyanki hatchery fortress.",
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
        "id": "zaithisk",
        "term": "zaith'isk",
        "variants": ["zaith’isk", "zaithisk", "Zaith'isk"],
        "phonetic": "zay-thisk",
        "ipa": "ˈzeɪθɪsk",
        "category": "Githyanki",
        "notes": "Githyanki extraction device.",
        "enabled": True,
    },
    {
        "id": "ghaik",
        "term": "ghaik",
        "variants": ["Ghaik"],
        "phonetic": "gayk",
        "ipa": "ɡeɪk",
        "category": "Githyanki",
        "notes": "Githyanki term for illithids/mind flayers.",
        "enabled": True,
    },
    {
        "id": "istik",
        "term": "istik",
        "variants": ["Istik"],
        "phonetic": "iss-tik",
        "ipa": "ˈɪstɪk",
        "category": "Githyanki",
        "notes": "Githyanki term for outsiders/foreigners.",
        "enabled": True,
    },
    {
        "id": "tskva",
        "term": "tsk'va",
        "variants": ["tsk’va", "Tsk'va", "Tsk’va"],
        "phonetic": "tisk-vah",
        "ipa": "tɪskˈvɑː",
        "category": "Githyanki",
        "notes": "Githyanki exclamation.",
        "enabled": True,
    },
    {
        "id": "kithrak",
        "term": "kith'rak",
        "variants": ["kith’rak", "Kith'rak"],
        "phonetic": "kith-rak",
        "ipa": "ˈkɪθræk",
        "category": "Githyanki",
        "notes": "Githyanki dragon-rider commander rank.",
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
        "variants": ["Illithid", "illithids"],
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
        "id": "mordayn",
        "term": "mordayn",
        "variants": ["Mordayn"],
        "phonetic": "mor-dayn",
        "ipa": "ˈmɔːrdeɪn",
        "category": "Forgotten Realms",
        "notes": "Dock Ward dreammist narcotic powder (settled per Canon Lock 2026-10-01; supersedes retired sannish).",
        "enabled": True,
    },
    {
        "id": "khelben_arunsun",
        "term": "Khelben Arunsun",
        "variants": ["Arunsun"],
        "phonetic": "Kel-ben Ah-run-sun",
        "ipa": "ˈkɛlbɛn əˈrʌnsʌn",
        "category": "Forgotten Realms",
        "notes": "Archmage and former Blackstaff of Waterdeep.",
        "enabled": True,
    },
    {
        "id": "selune",
        "term": "Selûne",
        "variants": ["Selune"],
        "phonetic": "Seh-loo-nay",
        "ipa": "sɛˈluːneɪ",
        "category": "Forgotten Realms",
        "notes": "Moonmaiden goddess.",
        "enabled": True,
    },
    {
        "id": "mystryl",
        "term": "Mystryl",
        "variants": [],
        "phonetic": "Miss-tril",
        "ipa": "ˈmɪstrɪl",
        "category": "Forgotten Realms",
        "notes": "Netherese goddess of magic prior to Karsus's Folly.",
        "enabled": True,
    },
    {
        "id": "elturel",
        "term": "Elturel",
        "variants": [],
        "phonetic": "El-tuh-rel",
        "ipa": "ˌɛltəˈrɛl",
        "category": "Forgotten Realms",
        "notes": "Holy city of Elturgard.",
        "enabled": True,
    },
    {
        "id": "viconia_devir",
        "term": "Viconia DeVir",
        "variants": ["Viconia"],
        "phonetic": "Vih-koh-nee-ah Deh-veer",
        "ipa": "vɪˈkoʊniə dɛˈvɪər",
        "category": "BG3 Canon",
        "notes": "Mother Superior of the House of Grief.",
        "enabled": True,
    },
    {
        "id": "ancunin",
        "term": "Ancunín",
        "variants": ["Ancunin"],
        "phonetic": "An-koo-neen",
        "ipa": "ænˈkuːniːn",
        "category": "BG3 Canon",
        "notes": "Astarion's surname.",
        "enabled": True,
    },
    {
        "id": "dekarios",
        "term": "Dekarios",
        "variants": [],
        "phonetic": "Deh-kar-ee-ohs",
        "ipa": "dɛˈkɑːrioʊs",
        "category": "BG3 Canon",
        "notes": "Gale's surname.",
        "enabled": True,
    },
    {
        "id": "jenevelle",
        "term": "Jenevelle",
        "variants": [],
        "phonetic": "Jen-eh-vel",
        "ipa": "ˈdʒɛnəvɛl",
        "category": "BG3 Canon",
        "notes": "Shadowheart's birth name.",
        "enabled": True,
    },
    {
        "id": "eleah_lovari",
        "term": "Eleah Lovari",
        "variants": ["Eleah"],
        "phonetic": "El-yah loh-Vah-ree",
        "ipa": "ˈɛljə loʊˈvɑːri",
        "category": "Original Character (Editable)",
        "notes": "2-syllable El/ia ('El-yah') + 3-syllable Lo/va/ree ('loh-Vah-ree').",
        "enabled": True,
    },
    {
        "id": "amakiir",
        "term": "Amakiir",
        "variants": [],
        "phonetic": "amah-keer",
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
        else:
            self._migrate_canon_entries()

    def _migrate_canon_entries(self) -> None:
        """Ensure retired Canon Lock terms (sannish) are replaced with mordayn and new BG3/Gith entries exist."""
        entries = self.list_entries()
        changed = False
        filtered = []
        for e in entries:
            if e.get("id") == "sannish":
                changed = True
                continue
            filtered.append(e)
        existing_ids = {e.get("id") for e in filtered}
        for d in DEFAULT_LEXICON_ENTRIES:
            if d["id"] not in existing_ids:
                filtered.append(dict(d))
                changed = True
        if changed:
            self.save_entries(filtered)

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

        pairs: list[tuple[str, str, str]] = []
        for entry in entries:
            phonetic = entry["phonetic"].strip()
            full_term = entry["term"].strip()
            pairs.append((full_term, phonetic, entry["term"]))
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
                def _repl(m: re.Match[str], rep: str = replacement) -> str:
                    # Handle plural 'illithids' -> 'ih-lith-ids' if variant matched
                    if m.group(0).lower().endswith("s") and not rep.lower().endswith("s") and m.group(0).lower() == "illithids":
                        return rep + "s"
                    return rep

                result = pattern.sub(_repl, result)
                if label not in applied:
                    applied.append(label)

        return result, applied
