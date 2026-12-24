"""Standard Zenet return-to-hand choice (PASO-JP063, str3)."""
from pathlib import Path
import sys
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import PromptPatcher as patcher


class ZenetPromptTests(unittest.TestCase):
    def test_optional_return_can_follow_returning_your_own_card(self):
        # The first return may be your own Zenet card. Only the additional
        # return is restricted to a card the opponent controls.
        expected = {
            "en": "Also return 1 card your opponent controls to the hand?",
            "fr": "Renvoyer aussi 1 carte contrôlée par votre adversaire à la main ?",
            "de": "Zusätzlich 1 Karte, die dein Gegner kontrolliert, auf die Hand zurückgeben?",
            "es": "¿Devolver también a la mano 1 carta que controle tu adversario?",
            "pt": "Devolver também para a mão 1 card que seu oponente controla?",
            "it": "Far tornare in mano anche 1 carta controllata dal tuo avversario?",
            "ja": "さらに相手フィールドのカード１枚を手札に戻しますか？",
            "kr": "추가로 상대 필드의 카드 1장을 패로 되돌리시겠습니까?",
        }
        for lang in patcher._lang_strings():
            with self.subTest(lang=lang):
                pack = patcher.build_translation_pack(lang)
                for end in ("?", "？"):
                    question = patcher.patch_prompt("是否再让对方场上的卡回到手卡" + end, pack)
                    self.assertEqual(question, expected[lang])
                self.assertNotEqual(patcher.patch_prompt("是否把对方的卡回到手卡？", pack),
                                    expected[lang])
