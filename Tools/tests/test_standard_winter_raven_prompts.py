"""Standard Winter Raven prompts for PASO-JP033 and PASO-JP062."""
from pathlib import Path
import sys
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import PromptPatcher as patcher


class WinterRavenPromptTests(unittest.TestCase):
    def test_summon_refers_to_the_card_just_placed(self):
        expected = {
            "en": "Special Summon the placed card?",
            "fr": "Invoquer Spécialement la carte placée ?",
            "de": "Die soeben platzierte Karte als Spezialbeschwörung beschwören?",
            "es": "¿Invocar de Modo Especial la carta que acabas de colocar?",
            "pt": "Invocar o card colocado por Invocação-Especial?",
            "it": "Evocare Specialmente la carta appena messa sul Terreno?",
            "ja": "置いたカードを特殊召喚しますか？",
            "kr": "놓은 카드를 특수 소환하시겠습니까?",
        }
        for lang in patcher._lang_strings():
            with self.subTest(lang=lang):
                pack = patcher.build_translation_pack(lang)
                for end in ("?", "？"):
                    question = patcher.patch_prompt("是否把放置的卡特殊召唤" + end, pack)
                    self.assertEqual(question, expected[lang])
                self.assertNotEqual(patcher.patch_prompt("是否把这张卡特殊召唤？", pack),
                                    expected[lang])
                hint = patcher.patch_prompt("「白鸦森林的幻妖」效果适用中", pack)
                self.assertEqual(hint.count("{CARD}"), 1)
                self.assertNotIn("白鸦", hint)
