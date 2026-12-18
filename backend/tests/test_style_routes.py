"""Run without installing TTS or initializing GPU dependencies."""
import ast
from pathlib import Path
import re
import unittest

ROOT = Path(__file__).resolve().parents[1] / "app"
source = (ROOT / "director/director_engine.py").read_text(encoding="utf-8")
fn = next(node for node in ast.parse(source).body if isinstance(node, ast.FunctionDef)
          and node.name == "infer_pilot_prototype_from_style")
env = {"re": re}
exec(compile(ast.Module(body=[fn], type_ignores=[]), "<selector>", "exec"), env)
pick = env[fn.name]


class StyleTests(unittest.TestCase):
    def test_catalog(self):
        catalog = (ROOT / "affect/prototypes.py").read_text(encoding="utf-8")
        ids = set(re.findall(r'prototype_id="(.*?)"', catalog))
        actual = {node.value.value for node in ast.walk(fn) if isinstance(node, ast.Return)
                  and isinstance(node.value, ast.Constant) and node.value.value}
        self.assertEqual(actual, ids)

    def test_urgency(self):
        self.assertEqual(pick("laezel", "urgency"), "lae_existential_urgency")
        self.assertEqual(pick("shadowheart", "shock"), "sh_acute_distress")

    def test_style_first(self):
        self.assertEqual(pick("astarion", "sardonic", "Follow me."), "ast_sardonic_deflection")
        self.assertEqual(pick("astarion", "slow, honeyed urgency"), "ast_honeyed_entreaty")
        self.assertEqual(pick("astarion", "hollow"), "ast_unmasked_trauma")
        self.assertEqual(pick("shadowheart", "warm", "I hate the cold."), "sh_reluctant_warmth")
        self.assertEqual(pick("laezel", "slow, furious"), "lae_imperious_threat")
