"""Verify the KP28 choices and the two S264 partner searches."""
from pathlib import Path
import sys
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import rush_prerelease as rush


class RushKp28Tests(unittest.TestCase):
    def test_vampire_choices_use_the_correct_slots_and_local_names(self):
        patcher, load, _, _ = rush.prompt_tools()
        names = {120313019: (120313019, "Lord"), 120313067: (120313067, "Lady")}
        baby = (120313017, "红月之吸血鬼婴儿", "", "控制权", "这个回合，不能把「红月之吸血鬼婴儿」的效果发动")
        origin = (120313020, "吸血鬼原型", "", "把1只怪兽（暗属性）解放攻击表示上级召唤", "特殊召唤")
        eyes = (120313057, "吸血鬼的魔眼", "", "", "是否选自己墓地1只「吸血鬼领主」或者「吸血鬼女郎」特殊召唤？")
        for lang in ("en", "de", "es", "fr", "it", "jp", "kr", "pt"):
            with self.subTest(lang=lang):
                pack = patcher.build_translation_pack(lang)
                mapping = load(rush.ROOT / "Shared/Mappings.csv", lang)

                def translate(source, name):
                    row = (*source, *([""] * 14))
                    return rush.apply_prompt_translations(
                        (row[0], name, *row[2:]), row, lang, pack, mapping, names)

                restriction = translate(baby, "Baby")
                self.assertIn("Baby", restriction[4])
                self.assertNotEqual(restriction[3], baby[3])
                summon = translate(origin, "Origin")
                self.assertNotEqual(summon[3], origin[3])
                self.assertNotIn("(s)", summon[3])
                self.assertEqual(summon[4], patcher.patch_prompt("特殊召唤", pack))
                choice = translate(eyes, "Eyes")
                self.assertEqual(choice[3], "")
                self.assertLess(choice[4].index("Lord"), choice[4].index("Lady"))
                for prompt in (restriction[4], choice[4]):
                    self.assertNotIn("{CARD}", prompt)
                    self.assertNotIn('""', prompt)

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
