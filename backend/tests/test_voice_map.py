from pathlib import Path
import tempfile
import unittest

from voice_map import report, scan, suggest, vocabulary

MAP = vocabulary(Path(__file__).resolve().parents[1] / "voice_map.json")


class TestMap(unittest.TestCase):
    def match(self, style, speaker="Astarion"):
        return suggest(dict(speaker=speaker, style=style), MAP)

    def test_no_cross_cast(self):
        self.assertEqual(self.match("cool menace")["status"], "unmapped")
        self.assertIsNone(self.match("sardonic", "NARRATOR"))
        self.assertEqual(self.match("low intimate", "Lae’zel")["status"], "matched")

    def test_conflicts(self):
        self.assertEqual(self.match("not sardonic")["status"], "check negation")
        self.assertEqual(self.match("sardonic, barely concealing panic")["status"], "partial")
        self.assertEqual(self.match("sardonic then honeyed urgency")["status"], "mixed")

    def test_real_parser(self):
        with tempfile.TemporaryDirectory() as folder:
            p = Path(folder) / "chapter.md"
            p.write_text("""**ASTARION**: [Honeyed urgency] Help!

**ASTARION**: Velvet menace.

**SHADOWHEART**: [Cool, edged with menace] Stop.

**LAE'ZEL**: [Furious] <script>alert(1)</script>

**LAE'ZEL**: [Furious] Again!""", encoding="utf-8")
            rows = scan([p], MAP)
            self.assertEqual([r["status"] for r in rows],
                             ["matched", "default", "matched", "unmapped", "unmapped"])
            self.assertIn("sh_cool_menace", rows[2]["matches"])
            page = report(rows)
            self.assertNotIn("<script>", page)
            self.assertIn("2 × LAE", page)
