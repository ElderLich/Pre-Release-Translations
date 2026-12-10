"""Piña archetype prompts must not become unresolved card-name bindings."""
from pathlib import Path
import sys
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
sys.path.insert(0, str(Path(__file__).resolve().parents[2] / ".github" / "scripts"))
import PromptPatcher as patcher
from shared_mappings import load_locale_mappings_csv


class PinaPromptTests(unittest.TestCase):
    def test_overlay_keeps_archetype_and_level_without_a_card_binding(self):
        source = "是否在8星「皮呐」怪兽上面重叠？"
        for lang in patcher._lang_strings():
            with self.subTest(lang=lang):
                pack = patcher.build_translation_pack(lang)
                result = patcher.patch_prompt(source, pack)
                self.assertNotEqual(result, source)
                self.assertNotIn("{CARD}", result)
                self.assertNotIn("皮呐", result)
                self.assertIn("８" if lang == "ja" else "8", result)
                self.assertIn({"ja": "ピィニャ", "kr": "피냐"}.get(lang, "Piña"), result)
                self.assertEqual(patcher.patch_prompt(result, pack), result)
                self.assertEqual(patcher.patch_prompt(source.replace("？", "?"), pack), result)

    def test_max_satisfaction_new_status_slot_binds_its_own_name(self):
        path = Path(__file__).resolve().parents[2] / "Shared" / "Mappings.csv"
        for lang in patcher._lang_strings():
            with self.subTest(lang=lang):
                mapping = load_locale_mappings_csv(path, lang)[101308074]
                self.assertEqual(mapping["str3"], "self")
                self.assertEqual(mapping["str1"], "")
                self.assertEqual(mapping["str2"], "")


if __name__ == "__main__":
    unittest.main()
