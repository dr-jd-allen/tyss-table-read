from __future__ import annotations

import json
import re
from pathlib import Path
from typing import Any

from app.voices.homographs import disambiguate_homographs_for_tts

# Crisp, single-token unhyphenated respellings tuned for Qwen3-TTS's BPE tokenizer
# so unfamiliar fantasy names glide at natural conversational speed without syllable drawl.
QWEN_COMPACT_DEFAULTS: dict[str, str] = {
    "faerun": "Fayroon",
    "chionthar": "Kionthar",
    "scornubel": "Skornubel",
    "zalantar": "zalantar",
    "laezel": "Layzel",
    "creche_kliir": "kresh Kleer",
    "creche": "kresh",
    "vlaakith": "Vlahkith",
    "kchakhi": "kachahki",
    "zaithisk": "zaythisk",
    "ghaik": "gayk",
    "istik": "istik",
    "tskva": "tiskvah",
    "kithrak": "kithrak",
    "szass_tam": "Zass Tam",
    "illithid": "illithid",
    "illithids": "illithids",
    "ceremorphosis": "seremorphosis",
    "marpenoth": "Marpenoth",
    "mordayn": "mordayn",
    "khelben_arunsun": "Kelben Arunsun",
    "selune": "Seloonuh",
    "mystryl": "Mistril",
    "elturel": "Elturel",
    "viconia_devir": "Viconia Deveer",
    "ancunin": "Ankooneen",
    "dekarios": "Dekarios",
    "wyll": "Will",
    "jenevelle": "Jenevel",
    "eleah_lovari": "Elya Lovaree",
    "amakiir": "Amakeer",
    "rhys": "Reece",
    "reyn": "Rain",
    "accretus": "Akreetus",
    "elfae": "elfay",
    "vijka": "veejkah",
}


def to_qwen_compact_respelling(phonetic: str, original_term: str) -> str:
    """
    Collapse syllable-guide hyphens and mid-word stress capitals (e.g. 'Kee-ON-thar' -> 'Keeonthar',
    'El-yah loh-Vah-ree' -> 'Elyah Lohvahree') so Qwen3's BPE tokenizer never splits a single name
    into multiple stressed words with intra-syllable micro-pauses.
    """
    phon_words = (phonetic or "").strip().split()
    orig_words = (original_term or "").strip().split()
    compact_words: list[str] = []
    for idx, pw in enumerate(phon_words):
        collapsed = pw.replace("-", "").replace("–", "").strip()
        if not collapsed:
            continue
        low = collapsed.lower()
        should_cap = (
            orig_words[idx][0].isupper()
            if idx < len(orig_words) and orig_words[idx]
            else (orig_words[0][0].isupper() if orig_words and orig_words[0] else collapsed[0].isupper())
        )
        if should_cap:
            compact_words.append(low[0].upper() + low[1:])
        else:
            compact_words.append(low)
    return " ".join(compact_words)


DEFAULT_LEXICON_ENTRIES: list[dict[str, Any]] = [
    {
        "id": "faerun",
        "term": "Faerûn",
        "variants": ["Faerun"],
        "phonetic": "Fay-roon",
        "qwen_phonetic": "Fayroon",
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
        "qwen_phonetic": "Kionthar",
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
        "qwen_phonetic": "Skornubel",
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
        "qwen_phonetic": "zalantar",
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
        "qwen_phonetic": "Layzel",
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
        "qwen_phonetic": "kresh Kleer",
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
        "qwen_phonetic": "kresh",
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
        "qwen_phonetic": "Vlahkith",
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
        "qwen_phonetic": "kachahki",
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
        "qwen_phonetic": "zaythisk",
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
        "qwen_phonetic": "gayk",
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
        "qwen_phonetic": "istik",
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
        "qwen_phonetic": "tiskvah",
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
        "qwen_phonetic": "kithrak",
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
        "qwen_phonetic": "Zass Tam",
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
        "qwen_phonetic": "illithid",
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
        "qwen_phonetic": "seremorphosis",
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
        "qwen_phonetic": "Marpenoth",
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
        "qwen_phonetic": "mordayn",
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
        "qwen_phonetic": "Kelben Arunsun",
        "ipa": "ˈkɛlbɛn əˈrʌnsʌn",
        "category": "Forgotten Realms",
        "notes": "Archmage and former Blackstaff of Waterdeep.",
        "enabled": True,
    },
    {
        "id": "selune",
        "term": "Selûne",
        "variants": ["Selune"],
        "phonetic": "Seh-loo-nuh",
        "qwen_phonetic": "Seloonuh",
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
        "qwen_phonetic": "Mistril",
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
        "qwen_phonetic": "Elturel",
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
        "qwen_phonetic": "Viconia Deveer",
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
        "qwen_phonetic": "Ankooneen",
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
        "qwen_phonetic": "Dekarios",
        "ipa": "dɛˈkɑːrioʊs",
        "category": "BG3 Canon",
        "notes": "Gale's surname.",
        "enabled": True,
    },
    {
        "id": "wyll",
        "term": "Wyll",
        "variants": [],
        "phonetic": "Will",
        "qwen_phonetic": "Will",
        "ipa": "wɪl",
        "category": "BG3 Canon",
        "notes": "Wyll Ravengard ('Will', preventing Qwen 'Wile' diphthong).",
        "enabled": True,
    },
    {
        "id": "jenevelle",
        "term": "Jenevelle",
        "variants": [],
        "phonetic": "Jen-eh-vel",
        "qwen_phonetic": "Jenevel",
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
        "qwen_phonetic": "Elya Lovaree",
        "ipa": "ˈɛljə loʊˈvɑːri",
        "category": "Original Character (Editable)",
        "notes": "2-syllable El/ia ('El-yah') + 3-syllable Lo/va/ree ('loh-Vah-ree').",
        "enabled": True,
    },
    {
        "id": "amakiir",
        "term": "Amakiir",
        "variants": ["Amakiirs"],
        "phonetic": "amah-keer",
        "qwen_phonetic": "Amakeer",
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
        "qwen_phonetic": "Reece",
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
        "qwen_phonetic": "Rain",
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
        "qwen_phonetic": "Akreetus",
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
        "qwen_phonetic": "elfay",
        "ipa": "ɛlˈfeɪ",
        "category": "Original Lore (Editable)",
        "notes": "Elven heritage term in Ch. 1.",
        "enabled": True,
    },
    {
        "id": "vijka",
        "term": "vijka",
        "variants": ["Vijka"],
        "phonetic": "veej-kah",
        "qwen_phonetic": "veejkah",
        "ipa": "ˈviːʒkɑː",
        "category": "Githyanki",
        "notes": "Githyanki anatomical expletive in Ch. 7.",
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
        """Ensure retired Canon Lock terms are removed and compact single-token qwen_phonetic mappings exist."""
        entries = self.list_entries()
        changed = False
        filtered: list[dict[str, Any]] = []
        for e in entries:
            if e.get("id") == "sannish":
                changed = True
                continue
            eid = str(e.get("id") or "")
            if not e.get("qwen_phonetic"):
                if eid in QWEN_COMPACT_DEFAULTS:
                    e["qwen_phonetic"] = QWEN_COMPACT_DEFAULTS[eid]
                else:
                    e["qwen_phonetic"] = to_qwen_compact_respelling(
                        str(e.get("phonetic") or ""),
                        str(e.get("term") or ""),
                    )
                changed = True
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
        # Automatically synthesize compact unhyphenated qwen_phonetic whenever user edits phonetic
        if "phonetic" in entry and "qwen_phonetic" not in entry:
            entry["qwen_phonetic"] = to_qwen_compact_respelling(entry["phonetic"], entry["term"])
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

    def apply_to_text(self, text: str, provider: str = "qwen_clone") -> tuple[str, list[str]]:
        """
        Substitute enabled lexicon entries + contextual English homographs strictly for the outbound TTS payload.
        Uses compact single-token unhyphenated respellings (`qwen_phonetic`) when targeting Qwen3-TTS so unfamiliar
        fantasy names are never drawn out syllable-by-syllable.
        """
        use_qwen_compact = provider.startswith("qwen")
        entries = [e for e in self.list_entries() if e.get("enabled", True) and e.get("phonetic")]
        applied: list[str] = []
        result = text

        pairs: list[tuple[str, str, str]] = []
        for entry in entries:
            full_term = entry["term"].strip()
            if use_qwen_compact:
                phonetic = (
                    str(entry.get("qwen_phonetic") or "").strip()
                    or QWEN_COMPACT_DEFAULTS.get(str(entry.get("id") or ""), "")
                    or to_qwen_compact_respelling(entry["phonetic"], full_term)
                )
            else:
                phonetic = entry["phonetic"].strip()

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
                    raw_tok = m.group(0)
                    if raw_tok.lower().endswith("s") and not rep.lower().endswith("s"):
                        if raw_tok.lower() in ("illithids", "crèches", "creches", "amakiirs"):
                            return rep + ("es" if rep.endswith("sh") else "s")
                    return rep

                result = pattern.sub(_repl, result)
                if label not in applied:
                    applied.append(label)

        result, homo_applied = disambiguate_homographs_for_tts(result, provider=provider)
        for h in homo_applied:
            if h not in applied:
                applied.append(h)

        return result, applied
