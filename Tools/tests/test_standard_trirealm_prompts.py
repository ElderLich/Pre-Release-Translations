"""Standard prompts for choices involving more than one card."""
from pathlib import Path
import sys
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import PromptPatcher as patcher


class TrirealmPromptTests(unittest.TestCase):
    def test_crusade_asks_before_selecting_any_number_of_monsters(self):
        expected = {
            "en": "Return monsters to the Deck?",
            "fr": "Renvoyer des monstres au Deck ?",
            "de": "Monster ins Deck zurücklegen?",
            "es": "¿Devolver monstruos al Deck?",
            "pt": "Devolver monstros ao Deck?",
            "it": "Rimettere dei mostri nel Deck?",
            "ja": "モンスターをデッキに戻しますか？",
            "kr": "몬스터를 덱으로 되돌리시겠습니까?",
        }
        for lang in patcher._lang_strings():
            with self.subTest(lang=lang):
                pack = patcher.build_translation_pack(lang)
                for end in ("?", "？"):
                    question = patcher.patch_prompt("是否让怪兽回到卡组" + end, pack)
                    self.assertEqual(question, expected[lang])
                hint = patcher.patch_prompt("因「异解△圣战」被里侧除外", pack)
                self.assertEqual(hint.count("{CARD}"), 1)
                self.assertNotIn("异解", hint)

    def test_cielo_detaches_a_group_without_changing_the_single_material_action(self):
        pack = patcher.build_translation_pack("fr")
        self.assertEqual(patcher.patch_prompt("是否取除超量素材？", pack),
                         "Détacher des Matériels Xyz ?")
        self.assertEqual(patcher.patch_prompt("取除超量素材", pack),
                         "Détacher un Matériel Xyz")
