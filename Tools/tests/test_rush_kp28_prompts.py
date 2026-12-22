"""Verify the KP28 choices and the two S264 partner searches."""
from pathlib import Path
import sys
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import rush_prerelease as rush


class RushKp28Tests(unittest.TestCase):
    def test_new_choices_and_card_bindings_in_each_patcher_language(self):
        patcher, load, _, _ = rush.prompt_tools()
        choices = (
            "是否从那之中选怪兽（风属性/念动力族）和装备魔法卡加入手卡？",
            "是否把手卡1只效果怪兽（7星/风属性/念动力族）特殊召唤？",
            "是否选对方场上1张表侧表示的魔法卡破坏？",
            "是否选自己墓地1只怪兽（7星/风属性/念动力族）加入手卡？",
            "装备", "是否把对方手卡确认？", "是否从那之中选1只怪兽在自己场上特殊召唤？",
        )
        search = "是否从那之中选1只怪兽（4星以下/念动力族）或者1张「念力装备融合」加入手卡？"
        for lang in ("en", "de", "es", "fr", "it", "jp", "kr", "pt"):
            with self.subTest(lang=lang):
                pack = patcher.build_translation_pack(lang)
                mapping = load(rush.ROOT / "Shared/Mappings.csv", lang)
                for choice in choices:
                    self.assertIn(patcher.normalize_rush_prompt(choice), patcher.RUSH_PROMPT_TRANSLATIONS)
                    self.assertNotEqual(patcher.patch_prompt(choice, pack), choice)
                source = (120313051, "Test", "Effect", "", "", search, *([""] * 13))
                translated = rush.apply_prompt_translations(
                    source, source, lang, pack, mapping, {120253051: (120253051, "Psyquip Fusion")})
                expected = '「Psyquip Fusion」' if lang == "jp" else '"Psyquip Fusion"'
                self.assertIn(expected, translated[5])
                self.assertNotIn('""', translated[5])
                self.assertNotIn("{CARD}", translated[5])
                for card_id, partner in ((120315001, 120315002), (120315002, 120315001)):
                    self.assertEqual(mapping[card_id]["str9"], str(partner))
                    self.assertEqual(mapping[card_id]["str11"], "self")
