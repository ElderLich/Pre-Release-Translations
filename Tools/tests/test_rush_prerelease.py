import importlib.util
import io
import json
from contextlib import redirect_stdout, redirect_stderr
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch
import zipfile

spec = importlib.util.spec_from_file_location("rush_prerelease", Path(__file__).resolve().parents[1] / "rush_prerelease.py")
rush = importlib.util.module_from_spec(spec)
spec.loader.exec_module(rush)


class RushPrereleaseTests(unittest.TestCase):
    def setUp(self):
        self.temporary = tempfile.TemporaryDirectory()
        self.addCleanup(self.temporary.cleanup)
        base = Path(self.temporary.name)
        self.root, self.source, self.translations = base / "repo", base / "source", base / "data/Data/locales"
        (self.source / "script").mkdir(parents=True)
        (self.source / "script/RDBase.lua").write_text("RD = {}", encoding="utf-8")
        (self.root / "Shared/Rush Artworks").mkdir(parents=True)
        self.set_cards([100, 101])
        for card_id in (100, 101):
            (self.root / f"Shared/Rush Artworks/{card_id}.jpg").write_bytes(b"\xff\xd8\xfffixture")
        self.seed("en-US", [100, 101])
        self.seed("de-DE", [100, 101])

    def set_cards(self, ids):
        self.datas = {i: (i, 4, 0, 0, 33, 1000, 1000, 4, 1, 1, 0) for i in ids}
        self.texts = {i: (i, f"原始卡名{i}", "这是原始效果文字", *([""] * 16)) for i in ids}
        self.write_source()
        for card_id in ids:
            (self.source / f"script/c{card_id}.lua").write_text("local s,id=GetID()", encoding="utf-8")

    def write_source(self):
        rush.write_changed(self.source / "RD Patch.cdb", rush.cdb_bytes(self.datas, self.texts))

    def seed(self, locale, ids):
        texts = {i: (i, f"Translated {i}", "Translated effect.", *([""] * 16)) for i in ids}
        datas = {i: self.datas[i] for i in ids}
        rush.write_changed(self.translations / locale / "rush_cards.cdb", rush.cdb_bytes(datas, texts))

    def sync(self, languages=None):
        return rush.synchronize(self.root, self.source, self.translations, languages or ["en"])

    def package(self, language="EN"):
        return self.root / language / "rush-pre-release.ypk"

    def workspace(self, language="EN"):
        return self.root / language / "Rush/Workspace/rush-pre-release.cdb"

    def edit_text(self, path, card_id, text):
        datas, texts = rush.read_cdb(path)
        row = list(texts[card_id]); row[2] = text; texts[card_id] = tuple(row)
        rush.write_changed(path, rush.cdb_bytes(datas, texts))

    def test_package_uses_host_ids_and_all_required_components(self):
        self.sync()
        with zipfile.ZipFile(self.package()) as archive:
            self.assertEqual(set(archive.namelist()), {"rush-pre-release.cdb", "script/RDBase.lua",
                "script/c100.lua", "script/c101.lua", "Picture/Rush_Arts/100.jpg", "Picture/Rush_Arts/101.jpg"})
            self.assertIsNone(archive.testzip())

    def test_source_removal_prunes_every_locale_database_script_and_artwork(self):
        self.sync(["en", "de"])
        future_art = self.root / "Shared/Rush Artworks/999.png"
        future_art.write_bytes(b"\x89PNG\r\n\x1a\nfuture")
        self.set_cards([100])
        result = self.sync(["en", "de"])
        for locale in ("EN", "DE"):
            self.assertEqual(set(rush.read_cdb(self.workspace(locale))[0]), {100})
            with zipfile.ZipFile(self.package(locale)) as archive:
                self.assertNotIn("script/c101.lua", archive.namelist())
                self.assertNotIn("Picture/Rush_Arts/101.jpg", archive.namelist())
        self.assertFalse((self.root / "Shared/Rush Artworks/101.jpg").exists())
        self.assertTrue(future_art.exists())
        self.assertEqual(result["removed_artwork"], ["Shared/Rush Artworks/101.jpg"])
        receipt = rush.read_json(self.root / "Shared/Rush/source.json")
        self.assertEqual(receipt["local_inputs_sha256"], rush.local_inputs_sha256(self.root))
        self.assertEqual(self.sync(["en", "de"])["removed_artwork"], [])

    def test_exclusives_follow_source_mapping_and_localized_fields_while_package_is_pending(self):
        path = self.root / "Shared/Rush/Pre-Release Mappings.csv"
        header = "Name,Password,Pre-CID,CID\r\n"
        initial = header + 'Reserved,,77,\r\n"Card, 100",100,900,23\r\n'
        rush.write_changed(path, initial.encode("utf-8-sig"))
        self.sync()
        export = self.root / "EN/Rush/new_cards - exclusive.json"
        expected = [{"id": 23, "name": "Translated 100", "effectText": "Translated effect."},
                    {"id": 101, "name": "Translated 101", "effectText": "Translated effect."}]
        self.assertEqual(rush.read_json(export), expected)
        self.assertEqual(export.read_bytes(), (self.root / "TH/Rush" / export.name).read_bytes())
        self.assertTrue(path.read_bytes().startswith(initial.encode("utf-8-sig")))
        self.assertIn(b"Translated 101,101,101,\r\n", path.read_bytes())
        # A mapping edit promotes the same card without reintroducing a retired ID.
        path.write_bytes(path.read_bytes().replace(b"101,101,\r", b"101,101,12\r"))
        self.set_cards([101, 102])
        self.sync()
        self.assertEqual(rush.read_json(export), [{**expected[1], "id": 12}])
        self.assertIn(b"100,900,23", path.read_bytes())
        self.assertIn(b"102,102,", path.read_bytes())
        self.edit_text(self.workspace(), 101, "[REQUIREMENT]\nNone\n[EFFECT]\nDraw 1 card.")
        self.sync()
        self.assertEqual(rush.read_json(export)[0]["effectText"], "[REQUIREMENT] None\n[EFFECT] Draw 1 card.")

    def test_duplicate_mapping_reservation_stops_before_writing_exclusives(self):
        self.sync()
        path = self.root / "Shared/Rush/Pre-Release Mappings.csv"
        previous = (self.root / "EN/Rush/new_cards - exclusive.json").read_bytes()
        path.write_bytes(path.read_bytes() + b"Future,,101,\n")
        with self.assertRaisesRegex(ValueError, "belongs to both rows"):
            self.sync()
        self.assertEqual((self.root / "EN/Rush/new_cards - exclusive.json").read_bytes(), previous)

    def test_traditional_chinese_source_fallback_requires_translation(self):
        raw = (100, "吸血鬼领主", "这张卡的效果发动", *([""] * 16))
        translated = (100, "吸血鬼領主", "發動這張卡的效果", *([""] * 16))
        self.assertEqual(rush.translated_row(raw, raw, "zh-tw", False), ["desc", "name"])
        self.assertEqual(rush.translated_row(translated, raw, "zh-tw", False), [])

    def test_artwork_retirement_uses_receipt_even_when_selected_workspace_is_new(self):
        self.sync()
        self.set_cards([100])
        self.sync(["de"])
        self.assertFalse((self.root / "Shared/Rush Artworks/101.jpg").exists())

    def test_artwork_retirement_uses_workspace_when_receipt_is_missing(self):
        self.sync()
        (self.root / "Shared/Rush/source.json").unlink()
        self.set_cards([100])
        self.sync()
        self.assertFalse((self.root / "Shared/Rush Artworks/101.jpg").exists())

    def test_pending_translation_still_removes_retired_shared_artwork(self):
        self.sync()
        self.set_cards([100, 102])
        result = self.sync()
        self.assertIn("EN", result["pending_locales"])
        self.assertFalse((self.root / "Shared/Rush Artworks/101.jpg").exists())

    def test_empty_valid_patch_removes_all_previously_active_artwork(self):
        self.sync()
        self.set_cards([])
        result = self.sync()
        self.assertEqual(result["removed_artwork"], ["Shared/Rush Artworks/100.jpg", "Shared/Rush Artworks/101.jpg"])
        self.assertEqual(list((self.root / "Shared/Rush Artworks").iterdir()), [])

    def test_invalid_source_or_missing_script_does_not_delete_retired_artwork(self):
        self.sync()
        self.set_cards([100])
        (self.source / "script/c100.lua").unlink()
        with self.assertRaisesRegex(ValueError, "Missing effect script"):
            self.sync()
        self.assertTrue((self.root / "Shared/Rush Artworks/101.jpg").exists())
        (self.source / "RD Patch.cdb").write_bytes(b"invalid database")
        with self.assertRaises(rush.sqlite3.DatabaseError):
            self.sync()
        self.assertTrue((self.root / "Shared/Rush Artworks/101.jpg").exists())

    def test_invalid_archive_revision_preserves_release_workspace_and_retired_artwork(self):
        self.sync()
        before = {p: p.read_bytes() for p in self.root.rglob("*") if p.is_file()}
        self.set_cards([100])
        for directory in (self.source, self.translations.parents[1]):
            with self.subTest(directory=directory.name):
                marker = directory / ".rush-source-revision"
                marker.write_text("invalid\n", encoding="ascii")
                try:
                    with self.assertRaisesRegex(ValueError, "Invalid Rush archive revision"):
                        self.sync()
                    self.assertEqual(before, {p: p.read_bytes() for p in before})
                finally:
                    marker.unlink()

    def test_source_receipt_read_failure_preserves_release_and_retired_artwork(self):
        self.sync()
        before = {p: p.read_bytes() for p in self.root.rglob("*") if p.is_file()}
        self.set_cards([100])
        for target in (self.source / "RD Patch.cdb", self.source / "script/unused.lua"):
            with self.subTest(target=target.name):
                if not target.exists():
                    target.write_text("-- not a package dependency", encoding="utf-8")
                original_read = Path.read_bytes

                def read_bytes(path):
                    if path == target:
                        raise OSError("Source receipt input unavailable")
                    return original_read(path)

                with patch.object(Path, "read_bytes", read_bytes):
                    with self.assertRaisesRegex(OSError, "Source receipt input unavailable"):
                        self.sync()
                self.assertEqual(before, {p: p.read_bytes() for p in before})

    def test_seed_does_not_resurrect_removed_source_prompt(self):
        source = (100, "原名", "原文", *([""] * 16))
        translated = (100, "Name", "Effect", *([""] * 16))
        seed = (100, "Seed name", "Seed effect", "Obsolete choice", *([""] * 15))
        self.assertEqual(rush.backfill_seed(translated, source, seed), translated)
        current = list(source); current[3] = "当前选择"
        self.assertEqual(rush.backfill_seed(translated, tuple(current), seed)[3], "Obsolete choice")

    def test_reviewed_alternate_uses_base_text_without_changing_print_or_original(self):
        data = list(self.datas[101])
        data[2] = 100
        self.datas[101] = tuple(data)
        self.write_source()
        review = {"101": {"base_password": 100, "source_sha256": rush.digest(rush.json_bytes(list(self.texts[101])))}}
        rush.write_changed(self.root / "Shared/Rush/config.json", rush.json_bytes({"reviewed_text_reprints": review}))
        self.seed("zh-CN", [100, 101])
        self.sync(["en", "zh-cn"])
        for locale in ("EN", "TH", "ZH-CN"):
            datas, texts = rush.read_cdb(self.workspace(locale))
            self.assertEqual(texts[101][:3], (101, "Translated 100", "Translated effect."))
            self.assertEqual(datas[101][2], 100)
            original = self.root / locale / "Rush/Base Files/rush-pre-release.cdb"
            self.assertEqual(rush.read_cdb(original)[1][101], self.texts[101])
        rush.synchronize(self.root, self.source, None, ["en", "zh-cn"])
        self.assertEqual(rush.read_cdb(self.workspace("ZH-CN"))[1][101][1], "Translated 100")
        changed = list(self.texts[101])
        changed[2] = "Different official effect"
        self.texts[101] = tuple(changed)
        self.write_source()
        self.sync(["zh-cn"])
        self.assertEqual(rush.read_cdb(self.workspace("ZH-CN"))[1][101], self.texts[101])

    def test_alternate_waits_for_japanese_release_date_and_recovers_approved_square(self):
        # The printing was previously built. Preserve its mapping and original
        # while withdrawing every playable artifact, including the previous image.
        self.sync()
        data = list(self.datas[101])
        data[2] = 100
        self.datas[101] = tuple(data)
        self.write_source()
        workbench = self.source.parent / "Workbench"
        workbench.mkdir()
        image = b"\x89PNG\r\n\x1a\napproved original"
        (workbench / "square.png").write_bytes(image)
        review = {"101": {"base_password": 100, "source_sha256": rush.digest(rush.json_bytes(list(self.texts[101]))),
                          "release_date": "2027-02-13",
                          "approved_artwork": {"path": "square.png", "sha256": rush.digest(image)}}}
        rush.write_changed(self.root / "Shared/Rush/config.json", rush.json_bytes({"reviewed_text_reprints": review}))

        def sync_on(year, month, day):
            instant = rush.datetime(year, month, day, 0, 0, tzinfo=rush.JAPAN_TIME)
            with patch.object(rush, "datetime", wraps=rush.datetime) as clock:
                clock.now.return_value = instant
                return rush.synchronize(self.root, self.source, self.translations, ["en"], artwork_workbench=workbench)

        sync_on(2027, 2, 12)
        receipt_path = self.root / "Shared/Rush/source.json"
        self.assertEqual(rush.read_json(receipt_path)["next_reprint_release"], "2027-02-13T00:00:00+09:00")
        self.assertEqual(set(rush.read_cdb(self.workspace())[0]), {100})
        self.assertEqual(set(rush.read_cdb(self.root / "EN/Rush/Base Files/rush-pre-release.cdb")[0]), {100, 101})
        self.assertFalse((self.root / "Shared/Rush Artworks/101.jpg").exists())
        self.assertTrue((workbench / "square.png").exists())
        self.assertIn(b",101,101,", (self.root / "Shared/Rush/Pre-Release Mappings.csv").read_bytes())
        self.assertEqual([r["id"] for r in rush.read_json(self.root / "EN/Rush/new_cards - exclusive.json")], [100])
        with zipfile.ZipFile(self.package()) as z:
            self.assertNotIn("script/c101.lua", z.namelist())
            self.assertNotIn("Picture/Rush_Arts/101.jpg", z.namelist())
        # Freshly introducing the held shared art does not re-enable the card.
        (self.root / "Shared/Rush Artworks/101.png").write_bytes(image)
        sync_on(2027, 2, 12)
        self.assertFalse((self.root / "Shared/Rush Artworks/101.png").exists())
        (workbench / "square.png").write_bytes(b"unexpected change")
        with self.assertRaisesRegex(ValueError, "Approved normal artwork differs"):
            sync_on(2027, 2, 13)
        self.assertEqual(set(rush.read_cdb(self.workspace())[0]), {100})
        (workbench / "square.png").write_bytes(image)
        sync_on(2027, 2, 13)
        self.assertNotIn("next_reprint_release", rush.read_json(receipt_path))
        self.assertEqual(set(rush.read_cdb(self.workspace())[0]), {100, 101})
        self.assertEqual((self.root / "Shared/Rush Artworks/101.png").read_bytes(), image)
        with zipfile.ZipFile(self.package()) as z:
            self.assertEqual(z.read("Picture/Rush_Arts/101.png"), image)
        self.set_cards([100])
        sync_on(2027, 2, 14)
        self.assertEqual(set(rush.read_cdb(self.workspace())[0]), {100})
        self.assertFalse((self.root / "Shared/Rush Artworks/101.png").exists())

    def test_inactive_alternate_script_dependency_includes_its_base_without_extra_rows(self):
        for name, script in {"c100.lua": 'Duel.LoadScript("c101.lua")',
                             "c101.lua": "RD.AlternateCard(999)", "c999.lua": "return"}.items():
            (self.source / "script" / name).write_text(script, encoding="utf-8")
        scripts = rush.script_closure(self.source, {100: self.datas[100]})
        self.assertIn("script/c101.lua", scripts)
        self.assertIn("script/c999.lua", scripts)

    def test_existing_translation_survives_upstream_gameplay_change(self):
        self.sync()
        self.edit_text(self.workspace(), 100, "Translator correction.")
        row = list(self.datas[100]); row[5] = 1800; self.datas[100] = tuple(row); self.write_source()
        self.sync()
        datas, texts = rush.read_cdb(self.workspace())
        self.assertEqual(datas[100][5], 1800)
        self.assertEqual(texts[100][2], "Translator correction.")

    def test_retired_explicit_id_excluded_but_new_alias_not_inferred_duplicate(self):
        rush.write_changed(self.root / "Shared/Rush/config.json", rush.json_bytes({"retired_redirects": {"101": 100}}))
        row = list(self.datas[100]); row[2] = 99; self.datas[100] = tuple(row); self.write_source()
        result = self.sync()
        self.assertEqual(result["packaged_cards"], 1)
        self.assertEqual(set(rush.read_cdb(self.workspace())[0]), {100})
        self.assertFalse((self.root / "Shared/Rush Artworks/101.jpg").exists())

    def test_missing_translation_preserves_only_pending_locale_release_files(self):
        self.sync(["en", "de"])
        before = {p: p.read_bytes() for p in (self.root / "DE").glob("rush-*")}
        self.set_cards([100, 101, 102]); self.seed("en-US", [100, 101, 102])
        result = self.sync(["en", "de"])
        self.assertEqual(result["pending_locales"], {"DE": 1})
        self.assertEqual(before, {p: p.read_bytes() for p in before})
        self.assertEqual(set(rush.read_json(self.root / "EN/rush-pre-release.json")), {"100", "101", "102"})
        self.assertEqual(set(rush.read_cdb(self.workspace("DE"))[0]), {100, 101, 102})
        report = rush.read_json(self.root / "DE/Rush/report.json")
        self.assertEqual(report["pending_translations"][0]["id"], 102)

    def run_cli(self, *arguments):
        argv = ["rush_prerelease.py", "sync", "--repo-root", str(self.root),
                "--source-root", str(self.source), "--translations-root", str(self.translations),
                "--offline", *arguments]
        stdout, stderr = io.StringIO(), io.StringIO()
        with patch.object(rush.sys, "argv", argv), redirect_stdout(stdout), redirect_stderr(stderr):
            try:
                status = rush.main()
            except SystemExit as error:
                status = error.code
        return status, stdout.getvalue(), stderr.getvalue()

    def test_ci_publishes_spanish_independently_while_other_locales_remain_pending(self):
        self.seed("es-ES", [100, 101])
        self.sync(["en", "de", "es"])
        before = {p: p.read_bytes() for p in self.root.glob("*/rush-*") if p.parent.name != "ES"}
        self.edit_text(self.workspace("ES"), 100, "Spanish translator correction.")
        self.set_cards([100, 101, 102]); self.seed("es-ES", [100, 101, 102])
        summary = self.root / "summary.md"
        status, stdout, stderr = self.run_cli("--summary-file", str(summary))
        self.assertEqual(status, 0, stderr)
        result = json.loads(stdout[stdout.index("{"):])
        self.assertEqual(result["status"], "partial")
        self.assertIn("ES", result["updated_locales"])
        self.assertEqual(result["pending_locales"]["DE"], 1)
        self.assertEqual(before, {p: p.read_bytes() for p in before})
        published = rush.read_json(self.root / "ES/rush-pre-release.json")
        self.assertEqual(set(published), {"100", "101", "102"})
        self.assertEqual(published["100"]["desc"], "Spanish translator correction.")
        receipt = rush.read_json(self.root / "Shared/Rush/source.json")
        self.assertIn("ES", receipt["built_locales"])
        self.assertNotIn("DE", receipt["built_locales"])
        self.assertEqual(receipt["pending_locales"]["DE"], 1)
        self.assertIn("| ES | 0 | Published |", summary.read_text())
        self.assertIn("| DE | 1 | Pending; publication withheld |", summary.read_text())

    def test_cli_saves_pending_translations_without_reporting_build_failure(self):
        self.set_cards([100, 101, 102])
        status, stdout, stderr = self.run_cli("--lang", "en")
        self.assertEqual(status, 0, stderr)
        self.assertEqual(json.loads(stdout)["status"], "pending_translations")
        self.assertFalse(self.package().exists())

    def test_ci_still_fails_for_actual_build_errors(self):
        self.sync(); before = self.package().read_bytes()
        (self.source / "script/c100.lua").unlink()
        summary = self.root / "summary.md"
        status, _, stderr = self.run_cli("--lang", "en", "--summary-file", str(summary))
        self.assertEqual(status, 1)
        self.assertIn("Missing effect script", stderr)
        self.assertEqual(before, self.package().read_bytes())
        self.assertFalse(summary.exists())

    def test_ci_reports_successful_complete_batch(self):
        summary = self.root / "summary.md"
        status, _, stderr = self.run_cli("--lang", "en", "--summary-file", str(summary))
        self.assertEqual(status, 0, stderr)
        self.assertTrue(self.package().exists())
        self.assertIn("| EN | 0 | Published |", summary.read_text())
        self.assertIn("| TH | 0 | Published |", summary.read_text())

    def test_unchanged_run_preserves_all_bytes_and_versions(self):
        self.sync(["en", "de"])
        before = {p: p.read_bytes() for p in self.root.rglob("*") if p.is_file()}
        self.sync(["en", "de"])
        self.assertEqual(before, {p: p.read_bytes() for p in before})

    def test_thai_package_is_exactly_english(self):
        self.sync(["th"])
        self.assertEqual(self.package().read_bytes(), self.package("TH").read_bytes())

    def test_thai_waits_for_english_source_review_then_updates_with_english_only_build(self):
        self.sync(["en"])
        before = self.package().read_bytes()
        row = list(self.texts[100]); row[2] += "（修改）"; self.texts[100] = tuple(row); self.write_source()
        result = self.sync(["th"])
        self.assertEqual(result["pending_locales"], {"EN": 1, "TH": 1})
        self.assertEqual(before, self.package().read_bytes())
        self.assertEqual(before, self.package("TH").read_bytes())
        self.edit_text(self.workspace(), 100, "Reviewed English effect.")
        result = self.sync(["en"])
        self.assertEqual(result["pending_locales"], {})
        self.assertEqual(self.package().read_bytes(), self.package("TH").read_bytes())
        self.assertNotEqual(before, self.package().read_bytes())

    def test_changed_source_text_requires_translator_review(self):
        self.sync()
        row = list(self.texts[100]); row[2] += "（修改）"; self.texts[100] = tuple(row); self.write_source()
        self.assertEqual(self.sync()["pending_locales"], {"EN": 1, "TH": 1})
        self.assertIn("source_changed", rush.read_json(self.root / "EN/Rush/report.json")["pending_translations"][0]["fields"])
        self.edit_text(self.workspace(), 100, "Reviewed updated effect.")
        self.sync()

    def test_staggered_locale_reviews_publish_each_ready_locale_and_preserve_pending_baselines(self):
        self.sync(["en", "de"])
        old_german_report = rush.read_json(self.root / "DE/Rush/report.json")
        row = list(self.texts[100]); row[2] += "（修改）"; self.texts[100] = tuple(row); self.write_source()
        self.assertEqual(self.sync(["en", "de"])["pending_locales"], {"EN": 1, "DE": 1, "TH": 1})
        self.edit_text(self.workspace("EN"), 100, "Reviewed English effect.")
        self.assertEqual(self.sync(["en", "de"])["pending_locales"], {"DE": 1})
        report = rush.read_json(self.root / "DE/Rush/report.json")
        self.assertEqual(report["published_source_fields"], old_german_report["published_source_fields"])
        self.assertEqual(report["published_text_fields"], old_german_report["published_text_fields"])
        self.assertEqual(rush.read_json(self.root / "EN/rush-pre-release.json")["100"]["desc"], "Reviewed English effect.")
        self.assertEqual(self.sync(["en", "de"])["pending_locales"], {"DE": 1})
        self.edit_text(self.workspace("DE"), 100, "Reviewed German effect.")
        self.sync(["en", "de"])
        self.assertEqual(rush.read_json(self.root / "EN/Rush/report.json")["pending_translations"], [])
        self.assertEqual(rush.read_json(self.root / "DE/Rush/report.json")["pending_translations"], [])

    def test_later_translated_seed_fills_pending_card_and_preserves_human_edit(self):
        self.sync(["en", "de"])
        self.edit_text(self.workspace("DE"), 100, "Human correction.")
        self.set_cards([100, 101, 102]); self.seed("en-US", [100, 101, 102])
        self.assertEqual(self.sync(["en", "de"])["pending_locales"], {"DE": 1})
        self.seed("de-DE", [100, 101, 102])
        self.sync(["en", "de"])
        _, texts = rush.read_cdb(self.workspace("DE"))
        self.assertEqual(texts[100][2], "Human correction.")
        self.assertEqual(texts[102][2], "Translated effect.")

    def test_unrelated_seed_backfill_does_not_approve_changed_effect(self):
        self.sync()
        row = list(self.texts[100]); row[2] += "（修改）"; self.texts[100] = tuple(row); self.write_source()
        seed_path = self.translations / "en-US/rush_cards.cdb"
        datas, texts = rush.read_cdb(seed_path)
        row = list(texts[100]); row[3] = "A newly supplied prompt"; texts[100] = tuple(row)
        rush.write_changed(seed_path, rush.cdb_bytes(datas, texts))
        self.assertEqual(self.sync()["pending_locales"], {"EN": 1, "TH": 1})
        report = rush.read_json(self.root / "EN/Rush/report.json")
        self.assertIn("source_changed", report["pending_translations"][0]["fields"])

    def test_automatic_sources_fill_new_cards_then_remove_them_in_all_locales(self):
        languages = list(rush.LANGS)
        for lang, (_, locale) in rush.LANGS.items():
            if lang not in ("zh-cn", "th"):
                self.seed(locale, [100, 101])
        self.sync(languages)
        self.set_cards([100, 101, 102])
        # Other locales still arrive via their normal reviewed translated seeds.
        for lang, (_, locale) in rush.LANGS.items():
            if lang not in ("en", "fr", "jp", "th", "zh-cn"):
                self.seed(locale, [100, 101, 102])
        def web_fill(root, source, original, rows, lang, system_ids):
            if lang in ("en", "fr", "jp"):
                rows = dict(rows)
                rows[102] = (102, "Web translated name", "Web translated effect", *([""] * 16))
            return rows, {}
        with patch("rush_source_text.fetch_rows", side_effect=web_fill):
            rush.synchronize(self.root, self.source, self.translations, languages, fetch_source_text=True)
        for folder, _ in rush.LANGS.values():
            self.assertEqual(set(rush.read_cdb(self.workspace(folder))[0]), {100, 101, 102})
        self.set_cards([100])
        rush.synchronize(self.root, self.source, self.translations, languages, fetch_source_text=True)
        for folder, _ in rush.LANGS.values():
            self.assertEqual(set(rush.read_cdb(self.workspace(folder))[0]), {100})
            with zipfile.ZipFile(self.package(folder)) as archive:
                self.assertNotIn("script/c102.lua", archive.namelist())
        self.assertEqual(self.package("TH").read_bytes(), self.package("EN").read_bytes())

    def test_missing_yugipedia_keeps_new_chinese_entry_and_holds_localized_package(self):
        self.sync()
        published = self.package().read_bytes()
        self.set_cards([100, 101, 102])
        row = list(self.texts[102]); row[3] = '是否发动效果？'; self.texts[102] = tuple(row)
        self.write_source()
        rush.write_changed(self.root / 'Shared/Rush/source_mappings.json', rush.json_bytes({
            'cards': {'102': {'set_code': 'RD/KP27-JP060', 'evidence': 'Fixture printed source'}}}))
        with patch('rush_source_text.fetch_yugipedia_cards', return_value={}):
            result = rush.synchronize(self.root, self.source, self.translations, ['en', 'zh-cn'], fetch_source_text=True)
        self.assertEqual(result['pending_locales'], {'EN': 1, 'TH': 1})
        datas, texts = rush.read_cdb(self.workspace())
        self.assertEqual(datas[102], self.datas[102])
        self.assertEqual(texts[102][1:3], self.texts[102][1:3])
        self.assertIn(102, rush.read_json(self.root / 'Shared/Rush/source.json')['card_ids'])
        self.assertEqual(self.package().read_bytes(), published)
        self.assertEqual(rush.read_cdb(self.root / 'EN/Rush/Base Files/rush-pre-release.cdb')[1][102], self.texts[102])
        with zipfile.ZipFile(self.package('ZH-CN')) as archive:
            self.assertEqual(archive.read('script/c102.lua'), (self.source / 'script/c102.lua').read_bytes())

    def test_formatting_does_not_approve_changed_source_after_pending_run(self):
        self.sync()
        # Emulate a last-good package produced by the old inline formatter.
        inline = "【REQUIREMENT】 None. 【EFFECT】 Draw."
        self.edit_text(self.workspace(), 100, inline)
        report_path = self.root / "EN/Rush/report.json"
        report = rush.read_json(report_path)
        report["published_text_fields"]["100"]["desc"] = rush.digest(inline.encode("utf-8"))
        rush.write_changed(report_path, rush.json_bytes(report))
        row = list(self.texts[100]); row[2] += "（修改）"; self.texts[100] = tuple(row); self.write_source()
        for _ in range(2):
            self.assertEqual(self.sync()["pending_locales"], {"EN": 1, "TH": 1})
            self.assertEqual(rush.read_cdb(self.workspace())[1][100][2], inline)
            self.assertIn("source_changed", rush.read_json(report_path)["pending_translations"][0]["fields"])

    def test_mixed_pending_addition_still_retires_removed_rows_from_all_packages(self):
        languages = list(rush.LANGS)
        for lang, (_, locale) in rush.LANGS.items():
            if lang not in ("zh-cn", "th"):
                self.seed(locale, [100, 101])
        self.sync(languages)
        self.set_cards([100, 102])
        for lang, (_, locale) in rush.LANGS.items():
            if lang not in ("fr", "zh-cn", "th"):
                self.seed(locale, [100, 102])
        result = self.sync(languages)
        self.assertEqual(result["pending_locales"], {"FR": 1})
        self.assertEqual(result["retired_ids"], {"FR": [101]})
        for folder, _ in rush.LANGS.values():
            self.assertEqual(set(rush.read_cdb(self.workspace(folder))[0]), {100, 102})
            with zipfile.ZipFile(self.package(folder)) as archive:
                self.assertNotIn("script/c101.lua", archive.namelist())
                self.assertEqual("script/c102.lua" in archive.namelist(), folder != "FR")
                self.assertNotIn("Picture/Rush_Arts/101.jpg", archive.namelist())
            data = rush.read_json(self.root / folder / "rush-pre-release.json")
            self.assertEqual(set(data), {"100"} if folder == "FR" else {"100", "102"})
        before = {p: p.read_bytes() for p in self.root.glob("*/rush-*")}
        self.assertEqual(self.sync(languages)["pending_locales"], {"FR": 1})
        self.assertEqual(before, {p: p.read_bytes() for p in before})
        self.assertEqual(self.package("TH").read_bytes(), self.package("EN").read_bytes())

    def test_retirement_keeps_old_script_dependency_for_retained_card(self):
        (self.source / "script/c100.lua").write_text('Duel.LoadScript("c101.lua")', encoding="utf-8")
        self.sync()
        self.set_cards([100, 102])
        self.assertEqual(self.sync()["retired_ids"], {"EN": [101], "TH": [101]})
        with zipfile.ZipFile(self.package()) as archive:
            self.assertEqual(archive.read("script/c100.lua"), b'Duel.LoadScript("c101.lua")')
            self.assertIn("script/c101.lua", archive.namelist())
            self.assertNotIn("script/c102.lua", archive.namelist())
        self.assertEqual(set(rush.read_json(self.root / "EN/rush-pre-release.json")), {"100"})

    def test_empty_patch_clears_the_old_package(self):
        self.sync()
        self.set_cards([])
        result = self.sync()
        self.assertEqual(result["packaged_cards"], 0)
        with zipfile.ZipFile(self.package()) as archive:
            self.assertNotIn("script/c100.lua", archive.namelist())
            self.assertNotIn("Picture/Rush_Arts/100.jpg", archive.namelist())

    def test_literal_script_dependencies_are_closed(self):
        (self.source / "script/c100.lua").write_text('Duel.LoadScript("c900.lua")\nc901.operation()', encoding="utf-8")
        (self.source / "script/c900.lua").write_text("-- dependency", encoding="utf-8")
        (self.source / "script/c901.lua").write_text("-- dependency", encoding="utf-8")
        self.sync()
        with zipfile.ZipFile(self.package()) as archive:
            self.assertIn("script/c900.lua", archive.namelist())
            self.assertIn("script/c901.lua", archive.namelist())
            self.assertNotIn("special.lua", archive.namelist())

    def test_missing_required_script_fails_without_replacing_packages(self):
        self.sync(); before = self.package().read_bytes()
        (self.source / "script/c100.lua").unlink()
        with self.assertRaisesRegex(ValueError, "Missing effect script"):
            self.sync()
        self.assertEqual(before, self.package().read_bytes())

    def test_invalid_later_locale_database_prevents_ready_locale_publication(self):
        self.sync(["en", "de"])
        before = {p: p.read_bytes() for p in self.root.glob("*/rush-*")}
        self.edit_text(self.workspace(), 100, "English correction.")
        self.workspace("DE").write_bytes(b"invalid database")
        with self.assertRaises(rush.sqlite3.DatabaseError):
            self.sync(["en", "de"])
        self.assertEqual(before, {p: p.read_bytes() for p in before})

    def test_invalid_version_prevents_any_package_replacement(self):
        self.sync(["en", "de"])
        self.edit_text(self.workspace(), 100, "English correction.")
        (self.root / "DE/rush-version.txt").write_text("invalid", encoding="utf-8")
        before = {p: p.read_bytes() for p in self.root.glob("*/rush-*")}
        with self.assertRaises(ValueError):
            self.sync(["en", "de"])
        self.assertEqual(before, {p: p.read_bytes() for p in before})

    def test_invalid_pending_retirement_archive_prevents_ready_locale_publication(self):
        self.sync(["en", "de"])
        self.set_cards([100, 102]); self.seed("en-US", [100, 102])
        self.package("DE").write_bytes(b"invalid archive")
        before = {p: p.read_bytes() for p in self.root.glob("*/rush-*")}
        with self.assertRaises(zipfile.BadZipFile):
            self.sync(["en", "de"])
        self.assertEqual(before, {p: p.read_bytes() for p in before})

    def test_duplicate_artwork_is_rejected(self):
        (self.root / "Shared/Rush Artworks/100.png").write_bytes(b"\x89PNG\r\n\x1a\nfixture")
        with self.assertRaisesRegex(ValueError, "More than one shared artwork"):
            self.sync()

    def test_dispatcher_fingerprint_covers_artwork_config_and_workspace(self):
        self.sync(); previous = rush.local_inputs_sha256(self.root)
        self.edit_text(self.workspace(), 100, "Another translation.")
        self.assertNotEqual(previous, rush.local_inputs_sha256(self.root))
        previous = rush.local_inputs_sha256(self.root)
        rush.write_changed(self.root / "Shared/Rush/config.json", b"{}")
        self.assertNotEqual(previous, rush.local_inputs_sha256(self.root))
        previous = rush.local_inputs_sha256(self.root)
        rush.write_changed(self.root / "Shared/Rush Artworks/123.JPEG", b"new artwork")
        self.assertNotEqual(previous, rush.local_inputs_sha256(self.root))
        previous = rush.local_inputs_sha256(self.root)
        for path in ("Tools/PromptPatcher.py", "Tools/rush_prerelease.py", "Shared/Mappings.csv",
                     "Tools/rush_prompt_catalog.json", "Shared/Rush/source_mappings.json",
                     "Shared/Rush Artworks/prepare.py", "EN/Rush/Workspace/import.py"):
            rush.write_changed(self.root / path, b"maintenance")
            self.assertEqual(previous, rush.local_inputs_sha256(self.root), path)

    def test_japanese_translator_prompt_is_not_overwritten(self):
        raw = (100, "原名", "原始", "这个回合不能攻击", *([""] * 15))
        translated = (100, "日本語名", "効果", "このターンは攻撃できない。", *([""] * 15))
        patcher, _, _, _ = rush.prompt_tools()
        pack = patcher.build_translation_pack("jp")
        self.assertEqual(translated, rush.apply_prompt_translations(translated, raw, "jp", pack, {}, {}))

    def test_existing_prompt_patcher_and_shared_mapping_resolve_names(self):
        raw = (100, "原名", "原始", "这个回合不能表侧表示的特殊召唤「原名」", *([""] * 15))
        translated = (100, "Translated card", "Effect", raw[3], *([""] * 15))
        patcher, _, _, _ = rush.prompt_tools()
        result = rush.apply_prompt_translations(translated, raw, "en", patcher.build_translation_pack("en"),
                                               {100: {"str1": "self"}}, {100: translated})
        self.assertNotIn("{CARD}", result[3])
        self.assertIn('"Translated card"', result[3])
        self.assertFalse(rush.CJK.search(result[3]))
        self.assertEqual(translated[:3], result[:3])

    def test_unresolved_shared_mapping_blocks_release(self):
        row = list(self.texts[100]); row[3] = "这个回合不能表侧表示的特殊召唤「原名」"
        self.texts[100] = tuple(row); self.write_source()
        datas, texts = rush.read_cdb(self.translations / "en-US/rush_cards.cdb")
        row = list(texts[100]); row[3] = self.texts[100][3]; texts[100] = tuple(row)
        rush.write_changed(self.translations / "en-US/rush_cards.cdb", rush.cdb_bytes(datas, texts))
        self.assertEqual(self.sync()["pending_locales"], {"EN": 1, "TH": 1})
        self.assertFalse(self.package().exists())

    def test_standard_english_sync_preserves_shared_rush_mappings(self):
        rush.prompt_tools()
        import tcg_autopr
        from shared_mappings import save_locale_mappings_csv, load_locale_mappings_csv
        path = self.root / "Shared/Mappings.csv"
        save_locale_mappings_csv(path, {120309048: {"id": "120309048", "name": "Rush card", "str1": "self"},
                                      100268021: {"id": "100268021", "name": "Old standard card"}})
        tcg_autopr.CONFIG = tcg_autopr.LANG_CONFIGS["en"]
        tcg_autopr.save_mappings_csv(path, {101000001: {"id": "101000001", "name": "New standard card"}})
        rows = load_locale_mappings_csv(path)
        self.assertEqual(set(rows), {120309048, 101000001})
        self.assertEqual(rows[120309048]["str1"], "self")



    def test_korean_manual_translation_survives_gameplay_update_and_retirement(self):
        self.seed("ko-KR", [100, 101])
        self.sync(["kr"])
        self.edit_text(self.workspace("KR"), 100, "번역자가 수정한 효과.")
        self.set_cards([100, 102])
        row = list(self.datas[100]); row[5] = 1900; self.datas[100] = tuple(row); self.write_source()
        with patch("card_text_autofill.request_url", side_effect=AssertionError("Korean web fetch")) as request:
            result = rush.synchronize(self.root, self.source, self.translations, ["kr"], fetch_source_text=True)
            self.assertEqual(result["pending_locales"], {"KR": 1})
            request.assert_not_called()
        datas, texts = rush.read_cdb(self.workspace("KR"))
        self.assertEqual(set(datas), {100, 102})
        self.assertEqual(datas[100][5], 1900)
        self.assertEqual(texts[100][2], "번역자가 수정한 효과.")
        self.assertEqual(texts[102], self.texts[102])
        report = rush.read_json(self.root / "KR/Rush/source_text.json")
        self.assertEqual(report["mode"], "manual")
        with zipfile.ZipFile(self.package("KR")) as archive:
            self.assertNotIn("script/c101.lua", archive.namelist())
            self.assertNotIn("script/c102.lua", archive.namelist())
        # The translator can later supply a reviewed Korean seed, with no web fetch.
        self.seed("ko-KR", [100, 102])
        rush.synchronize(self.root, self.source, self.translations, ["kr"], fetch_source_text=True)
        self.assertEqual(rush.read_cdb(self.workspace("KR"))[1][100][2], "번역자가 수정한 효과.")


    def set_source_description(self, value):
        row = list(self.texts[100]); row[2] = value; self.texts[100] = tuple(row)
        self.write_source()

    def use_legacy_review_baselines(self):
        for locale in ("EN", "TH"):
            path = self.root / locale / "Rush/report.json"
            report = rush.read_json(path)
            report.pop("published_source_review_fields")
            rush.write_changed(path, rush.json_bytes(report))

    def approve_metadata_pair(self, before, after, card_id=100):
        rush.write_changed(self.root / "Shared/Rush/config.json", rush.json_bytes({
            "source_metadata_reviews": [{"id": card_id, "before": before, "after": after}]}))

    def test_print_code_change_keeps_reviewed_effect_and_creates_semantic_baseline(self):
        before = "RD/KP27-JP062\r\n这是原始效果文字"
        self.set_source_description(before); self.sync()
        package = self.package().read_bytes()
        self.set_source_description(before.replace("JP062", "JP063"))
        self.assertEqual(self.sync()["pending_locales"], {})
        self.assertEqual(package, self.package().read_bytes())
        report = rush.read_json(self.root / "EN/Rush/report.json")
        self.assertEqual(report["published_source_review_fields"]["100"]["desc"],
                         rush.digest("这是原始效果文字".encode("utf-8")))
        files = {p: p.read_bytes() for p in self.root.rglob("*") if p.is_file()}
        self.sync()
        self.assertEqual(files, {p: p.read_bytes() for p in files})

    def test_print_code_plus_rule_change_still_waits_for_review_across_runs(self):
        before = "RD/KP27-JP062\r\n这是原始效果文字"
        self.set_source_description(before); self.sync()
        package = self.package().read_bytes()
        self.set_source_description(before.replace("JP062", "JP063") + "（修改）")
        for _ in range(2):
            self.assertEqual(self.sync()["pending_locales"], {"EN": 1, "TH": 1})
            self.assertEqual(package, self.package().read_bytes())
        self.edit_text(self.workspace(), 100, "Reviewed changed rule.")
        self.assertEqual(self.sync()["pending_locales"], {})

    def test_legacy_metadata_migration_uses_exact_review_not_overwritten_base_file(self):
        before = "RD/KP27-JP062\r\n这是原始效果文字"
        after = before.replace("JP062", "JP063")
        self.set_source_description(before); self.sync(); self.use_legacy_review_baselines()
        baseline = rush.read_json(self.root / "EN/Rush/report.json")["published_source_fields"]
        self.set_source_description(after)
        for _ in range(2):
            self.assertEqual(self.sync()["pending_locales"], {"EN": 1, "TH": 1})
            self.assertEqual(rush.read_cdb(self.root / "EN/Rush/Base Files/rush-pre-release.cdb")[1][100][2], after)
            self.assertEqual(rush.read_json(self.root / "EN/Rush/report.json")["published_source_fields"], baseline)
        self.approve_metadata_pair(before, after)
        self.assertEqual(self.sync()["pending_locales"], {})
        report = rush.read_json(self.root / "EN/Rush/report.json")
        self.assertEqual(report["published_source_fields"]["100"]["desc"], rush.digest(after.encode("utf-8")))
        self.assertIn("100", report["published_source_review_fields"])

    def test_legacy_review_must_match_card_old_hash_and_current_hash(self):
        before = "RD/KP27-JP062\r\n这是原始效果文字"
        after = before.replace("JP062", "JP063")
        self.set_source_description(before); self.sync(); self.use_legacy_review_baselines()
        self.set_source_description(after)
        for old, new, identity in ((before, after, 101),
                                   (before.replace("JP062", "JP061"), after, 100),
                                   (before, after.replace("JP063", "JP064"), 100)):
            with self.subTest(identity=identity, old=old, new=new):
                self.approve_metadata_pair(old, new, identity)
                self.assertEqual(self.sync()["pending_locales"], {"EN": 1, "TH": 1})
        self.approve_metadata_pair(before, after)
        self.set_source_description(after + "（修改）")
        self.assertEqual(self.sync()["pending_locales"], {"EN": 1, "TH": 1})

    def test_reviewed_metadata_does_not_approve_other_name_or_prompt_changes(self):
        before = "RD/KP27-JP062\r\n这是原始效果文字"
        after = before.replace("JP062", "JP063")
        row = list(self.texts[100]); row[2] = before; row[3] = "原始选项"; self.texts[100] = tuple(row)
        self.write_source()
        seed_path = self.translations / "en-US/rush_cards.cdb"
        datas, texts = rush.read_cdb(seed_path)
        row = list(texts[100]); row[3] = "Translated option"; texts[100] = tuple(row)
        rush.write_changed(seed_path, rush.cdb_bytes(datas, texts))
        self.sync(); self.use_legacy_review_baselines(); self.approve_metadata_pair(before, after)
        for field in (1, 3):
            row = list(self.texts[100]); row[2] = after; row[field] += "修改"; self.texts[100] = tuple(row)
            self.write_source()
            self.assertEqual(self.sync()["pending_locales"], {"EN": 1, "TH": 1})
            row[field] = row[field].removesuffix("修改"); self.texts[100] = tuple(row)
        self.write_source()
        self.assertEqual(self.sync()["pending_locales"], {})

    def test_metadata_review_rejects_effect_changes_and_non_header_edits(self):
        before = "RD/KP27-JP062\r\n这是原始效果文字"
        for invalid in (before + "修改", before.replace("JP062", "JP063") + "修改",
                        "Note RD/KP27-JP063\r\n这是原始效果文字",
                        "RD/KP27-JP063 inline 这是原始效果文字", before):
            with self.subTest(after=invalid), self.assertRaises(ValueError):
                rush.source_metadata_reviews({"source_metadata_reviews": [
                    {"id": 100, "before": before, "after": invalid}]})
        for description in ("Note RD/KP27-JP062\nRule.", "RD/KP27-JP062 inline rule.",
                            "Rule.\nRD/KP27-JP062\nRule.", "RD/KP27-JP062\nRule.\nRD/KP27-JP063\n"):
            row = (100, "Name", description, *([""] * 16))
            expected = description.removeprefix("RD/KP27-JP062\n")
            self.assertEqual(rush.source_review_fields(row)["desc"], rush.digest(expected.encode("utf-8")))

    def test_italian_mapped_self_prompt_repairs_only_quoted_name_and_publishes(self):
        self.seed("it-IT", [100, 101])
        raw = list(self.texts[100]); raw[1] = "双子的见习魔女"; raw[5] = "这个回合，不能把「双子的见习魔女」的效果发动"
        self.texts[100] = tuple(raw); self.write_source()
        seed_path = self.translations / "it-IT/rush_cards.cdb"
        datas, texts = rush.read_cdb(seed_path)
        row = list(texts[100]); row[1] = "Le Due Streghe Apprendiste"
        row[5] = 'Azione che non puoi compiere: attivare gli effetti di "双子的见习魔女" in questo turno'
        texts[100] = tuple(row); rush.write_changed(seed_path, rush.cdb_bytes(datas, texts))
        rush.prompt_tools()
        from shared_mappings import save_locale_mappings_csv
        save_locale_mappings_csv(self.root / "Shared/Mappings.csv", {100: {"id": "100", "str3": "self"}})
        self.assertEqual(self.sync(["it"])["pending_locales"], {})
        current = rush.read_cdb(self.workspace("IT"))[1][100]
        self.assertEqual(current[5], row[5].replace("双子的见习魔女", "Le Due Streghe Apprendiste"))
        self.assertEqual(current[1:3], tuple(row[1:3]))
        before = self.package("IT").read_bytes(); self.sync(["it"])
        self.assertEqual(self.package("IT").read_bytes(), before)

    def test_self_prompt_repair_preserves_unmapped_ambiguous_and_untranslated_text(self):
        raw = (100, "原名", "原始", *([""] * 16))
        row = (100, "Localized name", "Effect", *([""] * 16))
        _, _, parse_ids, _ = rush.prompt_tools()
        original = 'Reviewed prompt "原名" stays in this exact wording.'
        for value, mapping in ((original, {}), (original, {100: {"str3": "101"}}),
                               (original, {100: {"str2": "self"}}),
                               (original, {100: {"str3": "self,self"}}),
                               (original + "额外文字", {100: {"str3": "self"}}),
                               ('Unquoted 原名', {100: {"str3": "self"}}),
                               (original + ' "原名"', {100: {"str3": "self"}}),
                               ('Reviewed "不同名称"', {100: {"str3": "self"}})):
            with self.subTest(value=value, mapping=mapping):
                self.assertEqual(rush.repair_self_prompt(value, row, raw, "str3", "it", mapping, parse_ids), value)
        self.assertEqual(rush.repair_self_prompt(original, row, raw, "str3", "it", {100: {"str3": "self"}}, parse_ids),
                         original.replace("原名", "Localized name"))


    def test_automatic_self_name_repair_never_approves_changed_prompt_rules(self):
        self.seed("it-IT", [100, 101])
        raw = list(self.texts[100]); raw[1] = "原名"; raw[5] = "原始限制"; self.texts[100] = tuple(raw)
        self.write_source()
        seed_path = self.translations / "it-IT/rush_cards.cdb"
        datas, texts = rush.read_cdb(seed_path)
        row = list(texts[100]); row[1] = "Nome locale"; row[5] = 'Restrizione "Nome locale".'
        texts[100] = tuple(row); rush.write_changed(seed_path, rush.cdb_bytes(datas, texts))
        self.sync(["it"])
        # A legacy published receipt can contain an unresolved name. Its exact
        # raw field remains the review baseline even after an automatic repair.
        datas, texts = rush.read_cdb(self.workspace("IT"))
        row = list(texts[100]); row[5] = 'Restrizione "原名".'; texts[100] = tuple(row)
        rush.write_changed(self.workspace("IT"), rush.cdb_bytes(datas, texts))
        report_path = self.root / "IT/Rush/report.json"
        report = rush.read_json(report_path)
        report["published_text_fields"]["100"]["str3"] = rush.digest(row[5].encode("utf-8"))
        rush.write_changed(report_path, rush.json_bytes(report))
        rush.prompt_tools()
        from shared_mappings import save_locale_mappings_csv
        save_locale_mappings_csv(self.root / "Shared/Mappings.csv", {100: {"id": "100", "str3": "self"}})
        raw[5] = "改变后的限制"; self.texts[100] = tuple(raw); self.write_source()
        package = self.package("IT").read_bytes()
        for _ in range(2):
            self.assertEqual(self.sync(["it"])["pending_locales"], {"IT": 1})
            self.assertEqual(rush.read_cdb(self.workspace("IT"))[1][100][5], row[5])
            self.assertEqual(self.package("IT").read_bytes(), package)
        datas, texts = rush.read_cdb(self.workspace("IT"))
        reviewed = list(texts[100]); reviewed[5] = 'Nuova restrizione "原名".'; texts[100] = tuple(reviewed)
        rush.write_changed(self.workspace("IT"), rush.cdb_bytes(datas, texts))
        self.assertEqual(self.sync(["it"])["pending_locales"], {})
        self.assertEqual(rush.read_cdb(self.workspace("IT"))[1][100][5], 'Nuova restrizione "Nome locale".')


if __name__ == "__main__":
    unittest.main()
