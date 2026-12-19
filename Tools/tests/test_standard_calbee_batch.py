"""Standard MyCard 30.12 prompt variants used by the RC05 and PASO scripts."""
from pathlib import Path
import sys
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import PromptPatcher as patcher


class StandardPromptTests(unittest.TestCase):
    def test_new_choices_in_every_language(self):
        for lang in patcher._lang_strings():
            with self.subTest(lang=lang):
                pack = patcher.build_translation_pack(lang)
                for source in ("是否丢弃1张手卡并破坏对方场上1张卡？", "是否作为代替破坏全部怪兽？",
                               "卡组加入手卡", "是否破坏卡片？"):
                    result = patcher.patch_prompt(source, pack)
                    self.assertTrue(result.strip())
                    self.assertNotEqual(result, source)
                    self.assertNotIn("{CARD}", result)
                for source, equivalent in (("卡组加入手卡", "从卡组加入手卡"),
                                           ("是否破坏卡片？", "是否破坏1张卡？")):
                    self.assertEqual(patcher.patch_prompt(source, pack),
                                     patcher.patch_prompt(equivalent, pack))

    def test_choices_preserve_discard_and_opposing_field(self):
        self.assertEqual(patcher.patch_prompt("是否丢弃１张手卡并破坏对方场上１张卡？", "en"),
                         "Discard 1 card and destroy 1 card your opponent controls?")
        self.assertEqual(patcher.patch_prompt("是否作为代替破坏全部怪兽？", "en"),
                         "Destroy all monsters your opponent controls instead?")
        self.assertEqual(patcher.patch_prompt("这张卡特殊召唤", "de"),
                         "Diese Karte als Spezialbeschwörung beschwören")


if __name__ == "__main__":
    unittest.main()
