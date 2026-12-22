"""Choices used by PASO-JP041 and PASO-JP064."""
from pathlib import Path
import sys
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import PromptPatcher as patcher


class RaiseMoonTests(unittest.TestCase):
    def test_prompts_and_japanese_digit_variants(self):
        groups = ("7星怪兽2只", "同名卡3张", "卡名不同的卡5张")
        for language in patcher._lang_strings():
            with self.subTest(language=language):
                pack = patcher.build_translation_pack(language)
                for key in (*groups, "是否把手卡的卡作为超量素材？", "对方卡回到卡组最下面"):
                    choice = patcher.patch_prompt(key, pack)
                    self.assertTrue(choice)
                    self.assertNotEqual(choice, key)
                    self.assertNotIn("{CARD}", choice)
                for normal, wide in zip(groups, ("７星怪兽２只", "同名卡３张", "卡名不同的卡５张")):
                    self.assertEqual(patcher.patch_prompt(normal, pack), patcher.patch_prompt(wide, pack))
        english = patcher.build_translation_pack("en")
        self.assertEqual([patcher.patch_prompt(key, english) for key in groups],
                         ["2 Level 7 monsters", "3 cards with the same name", "5 cards with different names"])
