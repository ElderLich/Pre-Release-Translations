"""PASO-JP080 activates in str1 and asks about banishing in str2."""
from pathlib import Path
import sys
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import PromptPatcher as patcher


class SpiritualismPromptTests(unittest.TestCase):
    def test_banish_choice_and_variant_in_each_language(self):
        for language, expected in {
            "en": "Banish?", "fr": "Bannir ?", "de": "Verbannen?", "es": "¿Desterrar?",
            "pt": "Banir?", "it": "Bandire?", "ja": "除外しますか？", "kr": "제외하시겠습니까?",
        }.items():
            with self.subTest(language=language):
                pack = patcher.build_translation_pack(language)
                activation = patcher.patch_prompt("发动", pack)
                self.assertNotIn(activation, ("", "发动", expected))
                for prompt in ("是否除外？", "是否要除外?", expected):
                    self.assertEqual(patcher.patch_prompt(prompt, pack), expected)
