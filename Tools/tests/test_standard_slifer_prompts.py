"""Standard 30.4 Slifer prompt coverage and recovery-question semantics."""
from pathlib import Path
import sys
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import PromptPatcher as patcher


class SliferPromptTests(unittest.TestCase):
    def test_new_prompts_translate_in_every_supported_language(self):
        for lang in patcher._lang_strings():
            pack = patcher.build_translation_pack(lang)
            for source in ("作为3只解放作召唤", "抽2张"):
                with self.subTest(lang=lang, source=source):
                    result = patcher.patch_prompt(source, pack)
                    self.assertNotEqual(result, source)
                    self.assertNotIn("{CARD}", result)
                    self.assertTrue(result.strip())
                    self.assertIn("3" if source.startswith("作为") else "2", result)
        self.assertEqual(patcher.patch_prompt("抽2张", "de"), "Ziehe 2 Karten")
        self.assertIn("3 Tribute", patcher.patch_prompt("作为3只解放作召唤", "de"))

    def test_recovery_question_does_not_claim_to_recover_the_trap(self):
        # c100264006 uses this before selecting Slifer from the GY. The
        # source says "a card", not "this card" (the Continuous Trap).
        for lang in patcher._lang_strings():
            pack = patcher.build_translation_pack(lang)
            with self.subTest(lang=lang):
                self.assertEqual(patcher.patch_prompt("是否把卡加入手卡？", pack),
                                 patcher.patch_prompt("是否加入手卡？", pack))
        result = patcher.patch_prompt("是否把卡加入手卡？", "de")
        self.assertEqual(result, "Der Hand hinzufügen?")


if __name__ == "__main__":
    unittest.main()
