"""Rush prompts for the two Saikyo Jump promotions."""
from pathlib import Path
import sys
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import rush_prerelease as rush


class SaikyoJumpPromptTests(unittest.TestCase):
    def test_felt_and_enemy_controller_in_all_patcher_languages(self):
        patcher, _, _, _ = rush.prompt_tools()
        felt = (120109071, "善良的羔羊 菲鲁特", "", "伤害抗性", "这张卡的战斗不会让双方受到战斗伤害",
                "是否选双方墓地1张陷阱卡在自己场上盖放？", "这个回合，只能有1次攻击宣言", *([""] * 12))
        control = ("选自己场上1只怪兽送去墓地。那之后，选不在极大模式的对方场上1只表侧表示怪兽，"
                   "那个控制权直到结束阶段得到。这个回合，那只怪兽不能攻击")
        for lang in ("en", "fr", "de", "es", "pt", "it", "jp", "kr"):
            with self.subTest(lang=lang):
                pack = patcher.build_translation_pack(lang)
                translated = rush.apply_prompt_translations(felt, felt, lang, pack, {}, {})
                for index in range(3, 7):
                    self.assertTrue(translated[index])
                    self.assertNotEqual(translated[index], felt[index])
                    self.assertNotIn("{CARD}", translated[index])
                if lang == "en":
                    self.assertIn("Neither player", translated[4])
                    self.assertIn("non-Legend Trap Card from either Graveyard", translated[5])
                    self.assertIn("only declare 1 attack", translated[6])
                choice = patcher.patch_prompt(control, pack)
                self.assertNotEqual(choice, control)
                self.assertEqual(choice, patcher.patch_prompt(control + "。", pack))
