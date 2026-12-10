"""Piña archetype prompts must not become unresolved card-name bindings."""
from pathlib import Path
from contextlib import closing
import json
import sqlite3
import sys
import tempfile
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
sys.path.insert(0, str(Path(__file__).resolve().parents[2] / ".github" / "scripts"))
import PromptPatcher as patcher
from shared_mappings import load_locale_mappings_csv


class PinaPromptTests(unittest.TestCase):
    source = "是否在8星「皮呐」怪兽上面重叠？"

    def setUp(self):
        temporary = tempfile.TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        self.root = Path(temporary.name)
        self.strings = self.root / "test-strings.conf"

    def make_database(self, lang):
        directory = self.root / lang.upper()
        directory.mkdir(exist_ok=True)
        db = directory / "test-release.cdb"
        with closing(sqlite3.connect(db)) as conn:
            conn.execute("CREATE TABLE datas (id INTEGER PRIMARY KEY, atk INTEGER)")
            conn.execute("INSERT INTO datas VALUES (101308040, 2700)")
            conn.execute("CREATE TABLE texts (id INTEGER PRIMARY KEY, name TEXT, desc TEXT, "
                         + ", ".join(f"str{i} TEXT" for i in range(1, 17)) + ")")
            conn.execute("INSERT INTO texts VALUES (" + ",".join("?" for _ in range(19)) + ")",
                         (101308040, "Reviewed name", "Reviewed effect", "Manual prompt", self.source, *([""] * 14)))
            conn.commit()
        return db

    def test_overlay_keeps_archetype_and_level_without_a_card_binding(self):
        for lang in patcher._lang_strings():
            with self.subTest(lang=lang):
                name = "Translator's archetype " + lang
                self.strings.write_text(f"!setname 0x2f5 {name}\n", encoding="utf-8-sig")
                pack = patcher.build_translation_pack(lang, strings_path=self.strings)
                result = patcher.patch_prompt(self.source, pack)
                self.assertNotEqual(result, self.source)
                self.assertNotIn("{CARD}", result)
                self.assertNotIn("{SETNAME:", result)
                self.assertNotIn("皮呐", result)
                self.assertIn("８" if lang == "ja" else "8", result)
                self.assertIn(name, result)
                self.assertEqual(patcher.patch_prompt(result, pack), result)
                self.assertEqual(patcher.patch_prompt(self.source.replace("？", "?"), pack), result)
                self.assertEqual(patcher.patch_prompt(self.source.replace("8", "８"), pack), result)

    def test_string_edits_and_locale_files_are_read_without_cached_names(self):
        for name in ("First local name", "New local name"):
            self.strings.write_text(f"!SETNAME 0X2F5 {name}\n", encoding="utf-8")
            self.assertEqual(patcher.patch_prompt(self.source, "en", strings_path=self.strings),
                             f'Xyz Summon using a Level 8 "{name}" monster as material?')
        other_strings = self.root / "other.conf"
        other_strings.write_text("!setname 757 Another workspace\n", encoding="utf-8")
        self.assertIn("Another workspace", patcher.patch_prompt(self.source, "en", strings_path=other_strings))
        self.assertIn("New local name", patcher.patch_prompt(self.source, "en", strings_path=self.strings))

    def test_missing_blank_or_duplicate_names_do_not_fall_back_to_card_bindings(self):
        self.assertEqual(patcher.patch_prompt(self.source, "en"), self.source)
        self.assertEqual(patcher.patch_prompt(self.source, "en", strings_path=self.strings), self.source)
        for content in ("!counter 0x2f5 Counter name\n", "!setname 0x2f4 Other archetype\n",
                        "!setname 0x2f5\n", "!setname 0x2f5 # pending\n",
                        "!setname 0x2f5 First\n!SETNAME 757 Second\n!setname 0x2f5 Third\n"):
            self.strings.write_text(content, encoding="utf-8")
            for lang in patcher._lang_strings():
                with self.subTest(content=content, lang=lang):
                    result = patcher.patch_prompt(self.source, lang, strings_path=self.strings)
                    self.assertEqual(result, self.source)

    def test_database_and_reports_use_sibling_strings_in_all_locales(self):
        for lang in patcher._lang_strings():
            with self.subTest(lang=lang):
                folder_lang = "JP" if lang == "ja" else lang.upper()
                db = self.make_database(folder_lang)
                strings = db.with_name("test-strings.conf")
                name = "翻訳した名前" if lang == "ja" else "Local name " + lang
                strings.write_text(f"!setname 0x2f5 {name}\n", encoding="utf-8")
                patcher.patch_cdb(db, lang, log_fn=lambda message: None)
                report_path = db.parent / "Reports/remaining_cn.json"
                patcher.export_remaining_cn(db, report_path, log_fn=lambda message: None)
                self.assertEqual(json.loads(report_path.read_text(encoding="utf-8"))["meta"]["rows_in_report"], 0)
                with closing(sqlite3.connect(db)) as conn:
                    self.assertEqual(conn.execute("SELECT * FROM datas").fetchall(), [(101308040, 2700)])
                    row = conn.execute("SELECT name, desc, str1, str2 FROM texts").fetchone()
                self.assertEqual(row[:3], ("Reviewed name", "Reviewed effect", "Manual prompt"))
                self.assertIn(name, row[3])
                before = db.read_bytes()
                patcher.patch_cdb(db, lang, log_fn=lambda message: None)
                self.assertEqual(db.read_bytes(), before)

    def test_missing_name_stays_reported_and_explicit_file_can_resolve_it(self):
        db = self.make_database("JP")
        report_path = db.parent / "Reports/remaining_cn.json"
        patcher.patch_cdb(db, "jp", log_fn=lambda message: None)
        patcher.export_remaining_cn(db, report_path, log_fn=lambda message: None)
        report = json.loads(report_path.read_text(encoding="utf-8"))
        self.assertEqual(report["meta"]["rows_in_report"], 1)
        self.assertEqual(report["cards"][0]["flagged_cells"][0]["value"], self.source)
        # A JP sync may widen the still-untranslated source before the name is filled.
        with closing(sqlite3.connect(db)) as conn, conn:
            conn.execute("UPDATE texts SET str2=?", (self.source.replace("8", "８"),))
        self.strings.write_text("!setname 0x2f5 翻訳した名前\n", encoding="utf-8")
        patcher.patch_cdb(db, "jp", log_fn=lambda message: None, strings_path=self.strings)
        patcher.export_remaining_cn(db, report_path, log_fn=lambda message: None, strings_path=self.strings)
        self.assertEqual(json.loads(report_path.read_text(encoding="utf-8"))["meta"]["rows_in_report"], 0)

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
