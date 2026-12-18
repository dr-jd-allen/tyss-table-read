from pathlib import Path
import json
from tempfile import TemporaryDirectory
import unittest
from scripts.companion_auditions import anchors, build, CAST


class Auditions(unittest.TestCase):
    def test_local_catalog(self):
        with TemporaryDirectory() as tmp:
            root = Path(tmp)
            (root / "project").mkdir()
            clips = []
            for i in range(5):
                p = root / f"{i}.wav"
                p.touch()
                clips.append(dict(rel_media_path=p.name, clip_id=str(i), transcript="<bad>",
                                  moods=["urgent"], duration_sec=5))
            clips[0]["clip_id"] = next(iter(anchors()))
            (root / "project/clip_bank_index.json").write_text(json.dumps(
                {"by_character": {"astarion": clips, "eleah": clips}}))
            page = build(root, CAST)
            self.assertEqual(page.count("<audio"), 5)
            self.assertIn("More takes", page)
            self.assertIn("4 eligible", page)
            self.assertIn("pilot ·", page)
            self.assertNotIn("<bad>", page)
            self.assertNotIn("Eleah", page)
