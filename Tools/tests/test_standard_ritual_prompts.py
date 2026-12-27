"""French Ritual Summon labels, including PASO-JP028 str2."""
from pathlib import Path
import sys
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import PromptPatcher as patcher


class RitualPromptTests(unittest.TestCase):
    def test_french_ritual_summon_wording(self):
        pack = patcher.build_translation_pack("fr")
        self.assertEqual(patcher.patch_prompt("仪式召唤", pack), "Invocation Rituelle")
        self.assertEqual(patcher.patch_prompt("是否仪式召唤？", pack), "Invocation Rituelle ?")
        for source in (
            "是否解放对方的1只怪兽来仪式召唤？",
            "使用场上的怪兽作仪式召唤",
            "仪式召唤使用的怪兽的属性是2种类以上",
            "是否作为仪式召唤需要的等级数值的解放使用？",
            "仪式召唤使用的怪兽的等级合计是2星以下",
            "除外的怪兽仪式召唤",
            "从卡组仪式召唤",
            "从手卡仪式召唤",
        ):
            with self.subTest(source=source):
                self.assertIn("Invocation Rituelle", patcher.patch_prompt(source, pack))
