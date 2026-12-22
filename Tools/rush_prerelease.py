#!/usr/bin/env python3
"""Synchronize the authoritative Rush patch into translated, reproducible YPKs.

Workspace CDBs are translator inputs; completed locales publish independently.
Incomplete locales keep their last-good packages, with retired cards removed,
while updated workspaces and diagnostic reports remain available.
"""
from __future__ import annotations

import argparse
import hashlib
import io
import json
import re
import sqlite3
import subprocess
import sys
import tempfile
import time
import zipfile
from contextlib import closing
from datetime import date, datetime, time as day_time, timedelta, timezone
from pathlib import Path
from typing import NamedTuple

ROOT = Path(__file__).resolve().parents[1]
LANGS = {"en": ("EN", "en-US"), "de": ("DE", "de-DE"),
         "es": ("ES", "es-ES"), "fr": ("FR", "fr-FR"),
         "it": ("IT", "it-IT"), "jp": ("JP", "ja-JP"),
         "kr": ("KR", "ko-KR"), "pt": ("PT", "pt-PT"),
         "th": ("TH", "en-US"), "zh-cn": ("ZH-CN", "zh-CN"),
         "zh-tw": ("ZH-TW", "zh-TW")}
JAPAN_TIME = timezone(timedelta(hours=9))
DATA_FIELDS = "id ot alias setcode type atk def level race attribute category".split()
TEXT_FIELDS = ["id", "name", "desc"] + [f"str{i}" for i in range(1, 17)]
# Unambiguous Simplified forms frequently found in untranslated Rush effects.
# Shared Han characters are valid in both Chinese locales.
RUSH_SIMPLIFIED = re.compile("[这张对场发动兽从组阶选领级镜创还无]")
CJK = re.compile(r"[\u3400-\u9fff]")
SCRIPT_LOAD = re.compile(r'(?:LoadScript|dofile)\s*\(\s*["\']([^"\']+\.lua)["\']')
CARD_REFERENCE = re.compile(r"\bc(\d+)\s*[.\[]")
RUSH_PRINT_HEADER = re.compile(r"\ARD/[A-Z0-9]+-[A-Z]{2}[0-9]{3}(?:\r\n|\n|\r)")


def digest(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def json_bytes(value: object) -> bytes:
    return (json.dumps(value, ensure_ascii=False, indent=2, sort_keys=True) + "\n").encode("utf-8")


def write_changed(path: Path, data: bytes) -> bool:
    if path.is_file() and path.read_bytes() == data:
        return False
    path.parent.mkdir(parents=True, exist_ok=True)
    temporary = path.with_name(path.name + ".tmp")
    temporary.write_bytes(data)
    temporary.replace(path)
    return True


def read_json(path: Path, default: object = None):
    return json.loads(path.read_text(encoding="utf-8")) if path.is_file() else default


def read_cdb(path: Path, optional: bool = False) -> tuple[dict, dict]:
    if optional and not path.is_file():
        return {}, {}
    if not path.is_file():
        raise ValueError(f"Required database is missing: {path}")
    with closing(sqlite3.connect(path.resolve().as_uri() + "?mode=ro", uri=True)) as db:
        if db.execute("PRAGMA quick_check").fetchone()[0] != "ok":
            raise ValueError(f"Invalid database: {path}")
        result = []
        for table, fields in (("datas", DATA_FIELDS), ("texts", TEXT_FIELDS)):
            actual = [row[1] for row in db.execute(f"PRAGMA table_info({table})")]
            if actual != fields:
                raise ValueError(f"Unexpected {table} schema in {path}: {actual}")
            result.append({row[0]: tuple(row) for row in db.execute(f"SELECT * FROM {table}")})
    if result[0].keys() != result[1].keys():
        raise ValueError(f"datas/texts IDs differ in {path}")
    return result[0], result[1]


def cdb_bytes(datas: dict, texts: dict) -> bytes:
    with tempfile.TemporaryDirectory(prefix="rush-cdb-") as directory:
        path = Path(directory) / "cards.cdb"
        with closing(sqlite3.connect(path)) as db:
            for table, fields, rows in (("datas", DATA_FIELDS, datas), ("texts", TEXT_FIELDS, texts)):
                columns = ["id integer primary key"] + [
                    f'"{field}" {"integer" if table == "datas" else "text"}' for field in fields[1:]]
                db.execute(f'CREATE TABLE {table}({",".join(columns)})')
                db.executemany(f'INSERT INTO {table} VALUES({",".join("?" for _ in fields)})',
                               (rows[card_id] for card_id in sorted(rows)))
            db.commit()
        return path.read_bytes()


def revision(path: Path) -> str | None:
    receipt = path / ".rush-source-revision"
    if receipt.is_file() and not (path / ".git").exists():
        value = receipt.read_text(encoding="ascii").strip()
        if not re.fullmatch(r"[0-9a-f]{40}", value):
            raise ValueError(f"Invalid Rush archive revision: {receipt}")
        return value
    result = subprocess.run(["git", "-c", f"safe.directory={path.resolve().as_posix()}",
                             "-C", str(path), "rev-parse", "HEAD"],
                            capture_output=True, text=True, check=False)
    return result.stdout.strip() if result.returncode == 0 else None


def file_fingerprint(root: Path, paths: list[Path]) -> str:
    value = hashlib.sha256()
    for path in sorted(paths, key=lambda p: p.relative_to(root).as_posix()):
        value.update(path.relative_to(root).as_posix().encode("utf-8") + b"\0")
        data = path.read_bytes()
        if path.suffix in (".json", ".csv"):
            data = data.replace(b"\r\n", b"\n")
        value.update(hashlib.sha256(data).digest())
    return value.hexdigest()


def local_inputs_sha256(repo_root: Path | str) -> str:
    """Fingerprint the local release inputs that can start a daily Rush build."""
    root = Path(repo_root)
    paths = [root / "Shared/Rush/config.json", root / "Shared/Rush/Pre-Release Mappings.csv"]
    paths.extend(root.glob("*/Rush/Workspace/rush-pre-release.cdb"))
    paths.extend(path for path in (root / "Shared/Rush Artworks").glob("*")
                 if path.suffix.lower() in (".png", ".jpg", ".jpeg"))
    return file_fingerprint(root, [path for path in paths if path.is_file()])


def script_closure(source: Path, datas: dict) -> dict[str, bytes]:
    """Include active scripts, explicit dependencies and the shared RD modules.

    special.lua is the client's initializer and is intentionally not overridden.
    Standard/alias scripts may be dependencies without adding their CDB rows.
    """
    directory = source / "script"
    if not directory.is_dir():
        raise ValueError(f"Missing upstream script folder: {directory}")
    names = {path.name for path in directory.glob("RD*.lua")}
    for row in datas.values():
        for card_id in (row[0], row[2]):
            if card_id and (directory / f"c{card_id}.lua").is_file():
                names.add(f"c{card_id}.lua")
        # Normal monsters and name-only simulator helpers legitimately have no Lua.
        if (row[4] & 0x10) == 0 and row[4] and not any(
                (directory / f"c{card_id}.lua").is_file() for card_id in (row[0], row[2]) if card_id):
            raise ValueError(f"Missing effect script for patch card {row[0]}")
    files = {}
    while names:
        name = min(names)
        names.remove(name)
        if name in files:
            continue
        if Path(name).name != name or name == "special.lua":
            raise ValueError(f"Unsupported script dependency: {name}")
        path = directory / name
        if not path.is_file():
            raise ValueError(f"Missing script dependency: {name}")
        data = path.read_bytes()
        files[name] = data
        text = data.decode("utf-8-sig")
        dependencies = set(SCRIPT_LOAD.findall(text))
        dependencies.update(f"c{card_id}.lua" for card_id in CARD_REFERENCE.findall(text)
                            if (directory / f"c{card_id}.lua").is_file())
        # A printing pulled in as a Lua dependency can itself delegate to a
        # base script, even when its own database row is date-gated.
        dependencies.update(f"c{key}.lua" for key in re.findall(r"RD\.AlternateCard\s*\(\s*(\d+)\s*\)", text)
                            if (directory / f"c{key}.lua").is_file())
        # RD.GetCardData(code) loads the named existing script dynamically.
        dependencies.update(f"c{card_id}.lua" for card_id in re.findall(
            r"RD\.GetCardData\s*\(\s*(\d+)\s*\)", text))
        names.update(dependencies - files.keys())
    return {f"script/{name}": data for name, data in sorted(files.items())}


def shared_square(master: bytes, suffix: str) -> bytes:
    """Render a reviewed Workbench square at the package resolution."""
    from PIL import Image

    with Image.open(io.BytesIO(master)) as image:
        if image.width != image.height or image.width < 512:
            raise ValueError(f"Expected a square artwork master at least 512 pixels wide, got {image.size}.")
        square = image.convert("RGB").resize((512, 512), Image.Resampling.LANCZOS)
    output = io.BytesIO()
    if suffix.lower() == ".png":
        square.save(output, format="PNG", optimize=True)
    elif suffix.lower() in (".jpg", ".jpeg"):
        square.save(output, format="JPEG", quality=95, subsampling=0, optimize=True)
    else:
        raise ValueError(f"Unsupported shared artwork extension: {suffix}")
    return output.getvalue()


def art_files(root: Path, ids: set[int]) -> tuple[dict[str, bytes], list[int]]:
    from PIL import Image

    available = {}
    for path in sorted((root / "Shared/Rush Artworks").glob("*")):
        if path.suffix.lower() not in (".png", ".jpg", ".jpeg") or not path.stem.isdigit():
            continue
        card_id = int(path.stem)
        if card_id not in ids:
            continue
        if card_id in available:
            raise ValueError(f"More than one shared artwork for {card_id}")
        data = path.read_bytes()
        expected = "PNG" if path.suffix.lower() == ".png" else "JPEG"
        try:
            with Image.open(io.BytesIO(data)) as image:
                if image.format != expected or image.size != (512, 512):
                    raise ValueError(f"Shared artwork must be a 512 × 512 {expected}: {path} (got {image.format} {image.size})")
                image.load()
        except OSError as error:
            raise ValueError(f"Cannot read shared artwork: {path}") from error
        available[card_id] = (f"Picture/Rush_Arts/{card_id}{path.suffix.lower()}", data)
    return dict(available.values()), sorted(ids - available.keys())


def retired_artwork_paths(root: Path, previous_ids: set[int], active_ids: set[int]) -> list[Path]:
    """Find known retired IDs only, keeping artwork prepared ahead of an import."""
    directory = root / "Shared/Rush Artworks"
    resolved_directory = directory.resolve()
    if not resolved_directory.is_relative_to(root.resolve()):
        raise ValueError(f"Shared artwork directory escapes repository: {directory}")
    retired = previous_ids - active_ids
    paths = []
    for path in sorted(directory.glob("*")):
        if (not path.is_file() or path.suffix.lower() not in (".png", ".jpg", ".jpeg")
                or not path.stem.isdigit() or int(path.stem) not in retired):
            continue
        if path.resolve().parent != resolved_directory:
            raise ValueError(f"Retired artwork escapes shared directory: {path}")
        paths.append(path)
    return paths


def zip_bytes(files: dict[str, bytes]) -> bytes:
    buffer = io.BytesIO()
    with zipfile.ZipFile(buffer, "w", zipfile.ZIP_DEFLATED, compresslevel=9) as archive:
        for name in sorted(files):
            info = zipfile.ZipInfo(name, (1980, 1, 1, 0, 0, 0))
            info.compress_type = zipfile.ZIP_DEFLATED
            info.external_attr = 0o100644 << 16
            archive.writestr(info, files[name])
    return buffer.getvalue()


def translated_row(row: tuple, original: tuple, lang: str, system: bool) -> list[str]:
    errors = []
    for index, field in enumerate(TEXT_FIELDS[1:], 1):
        value, raw = row[index] or "", original[index] or ""
        if not value.strip() and (field == "name" or (raw.strip() and not system)):
            errors.append(field)
        elif lang not in ("zh-cn", "zh-tw", "jp") and CJK.search(value):
            errors.append(field)
        elif lang == "zh-tw" and RUSH_SIMPLIFIED.search(value):
            errors.append(field)
        elif lang == "jp" and value and value == raw and CJK.search(raw) and len(raw) > 8:
            errors.append(field)
        if re.search(r"\{(?:CARD|NUMBER)\}", value):
            errors.append(field)
    return sorted(set(errors))


def text_field_hashes(row: tuple) -> dict[str, str]:
    return {field: digest((row[index] or "").encode("utf-8"))
            for index, field in enumerate(TEXT_FIELDS[1:], 1) if row[index]}


def source_review_fields(row: tuple) -> dict[str, str]:
    """Print codes identify an edition; all effect and prompt text still needs review."""
    values = list(row)
    values[2] = RUSH_PRINT_HEADER.sub("", values[2] or "", count=1)
    return text_field_hashes(tuple(values))


def repair_self_prompt(value: str, row: tuple, source_row: tuple, field: str,
                       lang: str, mappings: dict, parse_ids) -> str:
    """Resolve one exact quoted source name in an otherwise translated self prompt."""
    if (lang in ("zh-cn", "zh-tw", "jp", "kr") or not CJK.search(value)
            or not source_row[1] or not CJK.search(source_row[1])
            or not row[1] or CJK.search(row[1])
            or parse_ids(mappings.get(row[0], {}).get(field)) != ["self"]):
        return value
    for left, right in ((chr(34), chr(34)), ("「", "」"), ("“", "”")):
        quoted = left + source_row[1] + right
        if value.count(quoted) == 1:
            repaired = value.replace(quoted, left + row[1] + right, 1)
            if not CJK.search(repaired):
                return repaired
    return value


def backfill_seed(row: tuple, source_row: tuple, seed: tuple | None) -> tuple:
    """Fill untouched import fields without replacing a translator's changes."""
    if seed is None:
        return row
    result = list(row)
    for index in range(1, len(TEXT_FIELDS)):
        # Source scripts own prompt slots. A removed prompt must not be restored
        # from an older full-card seed after a translator clears it for review.
        if index >= 3 and not source_row[index]:
            continue
        if (not result[index] or result[index] == source_row[index]) and seed[index]:
            result[index] = seed[index]
    return tuple(result)


def prompt_tools():
    # The same modules drive the existing standard prerelease translator flow.
    for directory in (ROOT / "Tools", ROOT / ".github/scripts"):
        if str(directory) not in sys.path:
            sys.path.insert(0, str(directory))
    import PromptPatcher
    from shared_mappings import load_locale_mappings_csv
    from tcg_autopr import parse_card_ids, replace_placeholders
    return PromptPatcher, load_locale_mappings_csv, parse_card_ids, replace_placeholders


def apply_prompt_translations(row: tuple, source_row: tuple, lang: str,
                              pack: dict, mappings: dict, names: dict,
                              name_repairs: dict | None = None) -> tuple:
    patcher, _, parse_ids, replace_tokens = prompt_tools()
    if lang == "jp":
        from ocg_autopr import replace_placeholders as replace_tokens
    result = list(row)
    for index in range(3, len(TEXT_FIELDS)):
        current = repair_self_prompt(result[index] or "", row, source_row,
                                     TEXT_FIELDS[index], lang, mappings, parse_ids)
        if lang == "jp" and current and "{CARD}" not in current:
            # Importers may already substitute Japanese names inside Chinese prompts.
            skeleton = lambda text: re.sub(r"「[^」]*」", "「CARD」", text)
            if skeleton(current) != skeleton(source_row[index] or ""):
                continue
        value = patcher.patch_prompt(current, pack)
        if "{CARD}" in value:
            tokens = parse_ids(mappings.get(row[0], {}).get(TEXT_FIELDS[index]))
            if len(tokens) == value.count("{CARD}"):
                localized = [row[1] if token == "self" else names.get(int(token), (None, None))[1]
                             for token in tokens]
                if all(localized):
                    # The locale formatter supplies its own pair of name quotes.
                    value = value.replace('"{CARD}"', "{CARD}").replace("「{CARD}」", "{CARD}")
                    value = replace_tokens(value, localized)
        if name_repairs is not None and current != (row[index] or "") and value == current:
            name_repairs[TEXT_FIELDS[index]] = row[index]
        result[index] = value
    return tuple(result)



def prepare_retired_releases(root: Path, languages: list[str], active_ids: set[int]) -> tuple[dict, dict]:
    """Remove retired IDs even while new untranslated additions block publication.

    Retained rows and scripts come from the last-good archive, not the changed
    upstream source. Thus pruning cannot ship a partially translated new effect.
    Preflight every archive before replacing any output.
    """
    outputs, removed = {}, {}
    for lang in languages:
        folder = LANGS[lang][0]
        package_path = root / folder / "rush-pre-release.ypk"
        if not package_path.is_file():
            continue
        with zipfile.ZipFile(package_path) as archive:
            files = {entry.filename: archive.read(entry) for entry in archive.infolist() if not entry.is_dir()}
        with tempfile.TemporaryDirectory(prefix="rush-retirement-") as temporary:
            temporary_root = Path(temporary)
            database = temporary_root / "cards.cdb"
            database.write_bytes(files["rush-pre-release.cdb"])
            old_datas, old_texts = read_cdb(database)
            retired = set(old_datas) - active_ids
            if not retired:
                continue
            datas = {key: row for key, row in old_datas.items() if key in active_ids}
            texts = {key: old_texts[key] for key in datas}
            script_dir = temporary_root / "script"
            script_dir.mkdir()
            for name, data in files.items():
                if name.startswith("script/") and Path(name).name == name[len("script/"):]:
                    (script_dir / Path(name).name).write_bytes(data)
            scripts = script_closure(temporary_root, datas)
            artwork = {name: data for name, data in files.items()
                       if name.startswith("Picture/Rush_Arts/") and Path(name).stem.isdigit()
                       and int(Path(name).stem) in datas}
            payload = {"rush-pre-release.cdb": cdb_bytes(datas, texts), **scripts, **artwork}
            outputs[package_path] = zip_bytes(payload)
            outputs[root / folder / "rush-pre-release.json"] = json_bytes({
                str(key): {**dict(zip(DATA_FIELDS, datas[key])), **dict(zip(TEXT_FIELDS[1:], texts[key][1:]))}
                for key in sorted(datas)})
            removed[folder] = sorted(retired)
    return outputs, removed


def prepare_versions(outputs: dict[Path, bytes]) -> list[str]:
    """Validate every version before any ready or retirement-only package is written."""
    versions, changed_locales = {}, []
    for path, data in outputs.items():
        if path.suffix != ".ypk":
            continue
        version = path.with_name("rush-version.txt")
        old_version = int(version.read_text().strip()) if version.exists() else 0
        if not path.is_file() or path.read_bytes() != data or not version.exists():
            versions[version] = str(max(int(time.time()), old_version + 1)).encode("ascii")
            changed_locales.append(path.parent.name)
    outputs.update(versions)
    return sorted(changed_locales)


def held_reprints(datas: dict, config: dict, today: date) -> dict[int, date]:
    """Only a reviewed native alternate with a future street date is held."""
    held = {}
    for key, record in config.get("reviewed_text_reprints", {}).items():
        password = int(key)
        if password not in datas or "release_date" not in record:
            continue
        if datas[password][2] != record["base_password"]:
            raise ValueError(f"Native alias changed for scheduled Rush printing {password}; review its release rule.")
        release = date.fromisoformat(record["release_date"])
        if today < release:
            held[password] = release
    return held


def approved_reprint_artwork(root: Path, workbench: Path | None, missing: list[int],
                             reprints: dict) -> dict[Path, bytes]:
    """Import an approved normal square for an eligible print when available locally."""
    files = {}
    if workbench is None:
        return files
    workbench = workbench.resolve()
    for password in missing:
        artwork = reprints.get(str(password), {}).get("approved_artwork")
        if not artwork:
            continue
        source = (workbench / artwork["path"]).resolve()
        if not source.is_relative_to(workbench):
            raise ValueError(f"Approved artwork path escapes the Workbench: {source}")
        data = source.read_bytes()
        if not data.startswith(b"\x89PNG\r\n\x1a\n") or digest(data) != artwork["sha256"]:
            raise ValueError(f"Approved normal artwork differs for {password}: {source}")
        files[root / "Shared/Rush Artworks" / f"{password}.png"] = shared_square(data, ".png")
    return files


class FieldReview(NamedTuple):
    """One manual review of an unchanged translation, bound to both complete text rows."""
    lang: str
    field: str
    source: tuple
    translation: tuple


def synchronize(root: Path, source: Path, translations_root: Path | None,
                languages: list[str], fetch_source_text: bool = False, *,
                artwork_workbench: Path | None = None,
                reviewed_fields: frozenset[FieldReview] = frozenset()) -> dict:
    config = read_json(root / "Shared/Rush/config.json", {})
    excluded = {int(card_id): int(target) for card_id, target in config.get("retired_redirects", {}).items()}
    source_datas, source_texts = read_cdb(source / "RD Patch.cdb")
    original_datas = {key: row for key, row in source_datas.items() if key not in excluded}
    original_texts = {key: source_texts[key] for key in original_datas}
    held = held_reprints(original_datas, config, datetime.now(JAPAN_TIME).date())
    datas = {key: row for key, row in original_datas.items() if key not in held}
    texts = {key: source_texts[key] for key in datas}
    ids = set(datas)
    system_ids = set(config.get("system_ids", []))
    patcher, load_mappings, _, _ = prompt_tools()
    from card_text_autofill import encode_rush_description
    from rush_source_text import fetch_rows, identity_map, verified_alias_prints
    from rush_exclusive import EXCLUSIVE_FILE, MAPPINGS_FILE, exclusive_bytes, mapping_update
    mapping_path = root / MAPPINGS_FILE
    if not mapping_path.is_file() and any(root.glob(f"*/Rush/{EXCLUSIVE_FILE}")):
        raise ValueError(f"Missing existing Rush CID mappings: {mapping_path}")
    original_csv = mapping_path.read_bytes() if mapping_path.is_file() else None
    scripts = script_closure(source, datas)
    artwork, missing_art = art_files(root, ids - system_ids)
    restored = approved_reprint_artwork(root, artwork_workbench, missing_art, config.get("reviewed_text_reprints", {}))
    if restored:
        artwork.update({f"Picture/Rush_Arts/{path.name}": data for path, data in restored.items()})
        missing_art = sorted(set(missing_art) - {int(path.stem) for path in restored})
    # Validate archive revision markers and read receipt inputs before any release
    # replacement or artwork deletion. A failed receipt must not leave a partial build.
    source_revision = revision(source)
    translations_revision = revision(translations_root.parents[1]) if translations_root else None
    patch_sha256 = digest((source / "RD Patch.cdb").read_bytes())
    base_paths = [source / name for name in ("RD Standard.cdb", "RD Alternate.cdb") if (source / name).is_file()]
    aliases = {row[2] for row in original_datas.values() if row[2]}
    base_texts = {}
    for path in base_paths:
        _, rows = read_cdb(path)
        for key in aliases & rows.keys():
            if key not in base_texts or base_texts[key] == rows[key]:
                base_texts[key] = rows[key]
            else:
                base_texts[key] = None  # The upstream databases disagree on this original.
    alias_prints = verified_alias_prints(original_datas, original_texts, base_texts)
    lookup = identity_map(original_datas, original_texts, alias_prints)
    source_fingerprint = file_fingerprint(source, [source / "RD Patch.cdb", *base_paths, *(source / "script").glob("*.lua")])
    previous_source = read_json(root / "Shared/Rush/source.json", {})
    previous_ids = (set(previous_source.get("card_ids", []))
                    | set(previous_source.get("excluded_ids", [])) | set(excluded))
    source_hashes = {str(key): digest(json_bytes(list(texts[key]))) for key in sorted(ids)}
    # Reuse an existing printing's localized text only for a reviewed native
    # alias and the exact source text/prompt revision that established parity.
    reprints = {
        int(key): record["base_password"] for key, record in config.get("reviewed_text_reprints", {}).items()
        if int(key) in datas and datas[int(key)][2] == record["base_password"]
        and source_hashes[key] == record["source_sha256"]
    }
    source_fields = {str(key): text_field_hashes(texts[key]) for key in sorted(ids)}
    review_fields = {str(key): source_review_fields(texts[key]) for key in sorted(ids)}
    outputs = dict(restored)
    formatted_workspaces = {}
    pending_workspaces = {}
    reports = {}
    publication_fields = {}
    pending_languages = []
    # Keep English and its Thai fallback together, including single-locale builds.
    selected = list(dict.fromkeys((["en", "th"] if {"en", "th"} & set(languages) else []) + languages))
    selected.sort(key=lambda key: (key != "en", key))
    english_rows = None
    english_pending = None
    exclusive_texts = {}
    for lang in selected:
        folder, locale = LANGS[lang]
        locale_root = root / folder / "Rush"
        workspace = locale_root / "Workspace/rush-pre-release.cdb"
        old_datas, old_texts = read_cdb(workspace, optional=True)
        previous_ids.update(old_datas)
        seed_datas, seeds = read_cdb(translations_root / locale / "rush_cards.cdb", optional=True) if translations_root else ({}, {})
        merged = {}
        unformatted_rows = {}
        pending_rows = {}
        unresolved = []
        previous_report = read_json(locale_root / "report.json", {})
        # Diagnostic row hashes change on pending runs. Review must compare against
        # the last successful publication, including across staggered locale edits.
        old_published_hashes = previous_report.get("published_text_sha256", previous_report.get("text_sha256", {}))
        old_source_hashes = previous_report.get("published_source_sha256", previous_source.get("text_sha256", {}))
        old_source_fields = previous_report.get("published_source_fields", {})
        old_review_fields = previous_report.get("published_source_review_fields", {})
        # Older reports contain only full source hashes. Recover their semantic
        # baseline only when the saved native row still matches that publication.
        legacy = old_source_fields.keys() - old_review_fields.keys()
        if legacy:
            _, snapshot = read_cdb(locale_root / "Base Files/rush-pre-release.cdb", optional=True)
            for key in legacy:
                previous = snapshot.get(int(key))
                if previous and text_field_hashes(previous) == old_source_fields[key]:
                    old_review_fields[key] = source_review_fields(previous)
        old_text_fields = previous_report.get("published_text_fields", {})
        pack = patcher.build_translation_pack(lang) if lang not in ("zh-cn", "zh-tw", "th") else None
        mappings = load_mappings(root / "Shared/Mappings.csv", lang)
        candidates = {key: backfill_seed(old_texts.get(key, seeds.get(key, texts[key])), texts[key], seeds.get(key))
                      for key in sorted(ids)}
        # Refresh the explicit manual-only report even for offline Korean builds.
        if fetch_source_text or lang == "kr":
            candidates, fetch_report = fetch_rows(root, lookup, texts, candidates, lang, system_ids)
            fetch_path = locale_root / "source_text.json"
            if fetch_report:
                write_changed(fetch_path, json_bytes(fetch_report))
        for card_id in sorted(ids):
            raw = texts[card_id]
            name_repairs = {}
            if lang == "th":
                row = english_rows[card_id]
            elif card_id in reprints:
                # The translator seed is already an input of the regular build.
                # A later seedless build retains its last localized working copy.
                base = seeds.get(reprints[card_id], old_texts.get(card_id, raw))
                row = (card_id, *base[1:])
            elif lang == "zh-cn":
                row = raw
            else:
                row = candidates[card_id]
                if pack:
                    row = apply_prompt_translations(row, raw, lang, pack, mappings,
                                                    {**seeds, **candidates, **merged}, name_repairs)
            merged[card_id] = row
            unformatted_rows[card_id] = row
            # A deterministic self-name repair is not review of changed prompt rules.
            # Keep its original field in pending workspaces too, so the next run
            # cannot mistake this automatic substitution for a translator edit.
            review_row = list(row)
            for field, original in name_repairs.items():
                review_row[TEXT_FIELDS.index(field)] = original
            review_row = tuple(review_row)
            pending_rows[card_id] = review_row
            fields = translated_row(row, raw, "en" if lang == "th" else lang, card_id in system_ids)
            old_source_hash = old_source_hashes.get(str(card_id))
            if old_source_hash and old_source_hash != source_hashes[str(card_id)] and lang not in ("zh-cn", "th"):
                if str(card_id) in old_source_fields and str(card_id) in old_text_fields:
                    current_fields = text_field_hashes(review_row)
                    semantic_baseline = str(card_id) in old_review_fields
                    before_fields = (old_review_fields if semantic_baseline else old_source_fields)[str(card_id)]
                    after_fields = (review_fields if semantic_baseline else source_fields)[str(card_id)]
                    changed_fields = {field for field in TEXT_FIELDS[1:]
                                      if before_fields.get(field) != after_fields.get(field)}
                    # A corrected source can leave a printed translation exactly right.
                    # Only explicit reviews of this precise pair count for this run.
                    needs_review = any(
                        old_text_fields[str(card_id)].get(field) == current_fields.get(field)
                        and FieldReview(lang, field, raw, review_row) not in reviewed_fields
                        for field in changed_fields
                    )
                else:
                    # Migration from receipts written before per-field review tracking.
                    needs_review = old_published_hashes.get(str(card_id)) == digest(json_bytes(list(review_row)))
                if needs_review:
                    fields.append("source_changed")
            if fields:
                unresolved.append({"id": card_id, "name": row[1], "fields": fields})
            # Presentation changes occur after source review, so reformatting an
            # old translation cannot falsely approve an upstream effect change.
            formatted = list(row)
            formatted[2] = encode_rush_description(row[2] or "", "en" if lang == "th" else lang)
            merged[card_id] = tuple(formatted)
        if lang == "en":
            english_rows = pending_rows if unresolved else unformatted_rows
            english_pending = unresolved
        elif lang == "th":
            # Thai is the English fallback, including review requirements. Its own
            # previous text must never approve an unreviewed English source change.
            unresolved = english_pending
        # Preserve the original upstream printing in the read-only source
        # snapshot while its playable row and every locale export are held.
        write_changed(locale_root / "Base Files/rush-pre-release.cdb", cdb_bytes(original_datas, original_texts))
        # A pending locale must not rewrite old text merely for presentation:
        # otherwise the next run could mistake formatting for translator review.
        pending_workspaces[workspace] = cdb_bytes(datas, pending_rows)
        formatted_workspaces[workspace] = cdb_bytes(datas, merged)
        report = {"source_cards": len(source_datas), "active_cards": len(ids),
                  "excluded_ids": sorted(set(source_datas) & excluded.keys()),
                  "removed_ids": sorted(set(old_datas) - ids),
                  "pending_translations": unresolved, "missing_artwork": missing_art,
                  "script_files": len(scripts), "artwork_files": len(artwork),
                  "published_text_sha256": old_published_hashes,
                  "published_source_sha256": old_source_hashes,
                  "published_source_fields": old_source_fields,
                  "published_source_review_fields": old_review_fields,
                  "published_text_fields": old_text_fields,
                  "text_sha256": {str(key): digest(json_bytes(list(merged[key]))) for key in sorted(ids)}}
        # Removal history belongs to git; keeping last-run counts would churn on a no-op run.
        report.pop("removed_ids")
        if held:
            # Even a pending last-good release is pruned of the held row. Its
            # published review baseline must reflect the remaining inventory.
            for field in ("published_text_sha256", "published_source_sha256", "published_source_fields",
                          "published_source_review_fields", "published_text_fields"):
                report[field] = {key: value for key, value in report[field].items() if int(key) not in held}
        write_changed(locale_root / "report.json", json_bytes(report))
        reports[folder] = report
        exclusive_texts[folder] = merged
        # Pending locales keep their own last-published review baselines.
        publication_fields[folder] = {str(key): text_field_hashes(merged[key]) for key in sorted(ids)}
        if unresolved:
            pending_languages.append(lang)
            continue
        card_json = {str(key): {**dict(zip(DATA_FIELDS, datas[key])),
                               **dict(zip(TEXT_FIELDS[1:], merged[key][1:]))} for key in sorted(ids)}
        package = {"rush-pre-release.cdb": cdb_bytes(datas, merged), **scripts, **artwork}
        outputs[root / folder / "rush-pre-release.ypk"] = zip_bytes(package)
        outputs[root / folder / "rush-pre-release.json"] = json_bytes(card_json)
    # Reserve new IDs once for every locale. An English workspace supplies the
    # display name when synced; the password always identifies the printing.
    known_english = english_rows
    if known_english is None:
        _, known_english = read_cdb(root / "EN/Rush/Workspace/rush-pre-release.cdb", optional=True)
    names = {key: (known_english.get(key, texts[key])[1] or texts[key][1] or str(key))
             for key in ids - system_ids}
    cid_by_password, updated_csv = mapping_update(mapping_path, original_csv, names)
    if updated_csv is not None:
        outputs[mapping_path] = updated_csv
    for folder, rows in exclusive_texts.items():
        outputs[root / folder / "Rush" / EXCLUSIVE_FILE] = exclusive_bytes(
            rows, cid_by_password, system_ids, reports[folder]["pending_translations"], folder.lower())
    pending_locales = {LANGS[lang][0]: len(reports[LANGS[lang][0]]["pending_translations"])
                       for lang in pending_languages}
    ready_locales = sorted(reports.keys() - pending_locales.keys())
    # Preflight all locale databases, retirement archives and version files before
    # replacing any release, so a real build error cannot publish a partial run.
    retired_outputs, retired = prepare_retired_releases(root, pending_languages, ids)
    withdrawn = {folder: sorted(set(values) & held.keys()) for folder, values in retired.items()}
    deferred = {folder: values for folder, values in withdrawn.items() if values}
    for folder in deferred:
        retired[folder] = sorted(set(retired[folder]) - held.keys())
        if not retired[folder]:
            del retired[folder]
    outputs.update(retired_outputs)
    updated_locales = prepare_versions(outputs)
    retired_artwork = retired_artwork_paths(root, previous_ids | held.keys(), ids)
    if (mapping_path.read_bytes() if mapping_path.is_file() else None) != original_csv:
        raise ValueError(f"Rush CID mappings changed during the build. Rerun with {mapping_path}.")
    for path, data in pending_workspaces.items():
        write_changed(path, data if path.parents[2].name in pending_locales else formatted_workspaces[path])
    for path, data in outputs.items():
        write_changed(path, data)
    for folder, report in reports.items():
        if folder in pending_locales:
            continue
        report["published_text_sha256"] = report["text_sha256"]
        report["published_source_sha256"] = source_hashes
        report["published_source_fields"] = source_fields
        report["published_source_review_fields"] = review_fields
        report["published_text_fields"] = publication_fields[folder]
        write_changed(root / folder / "Rush/report.json", json_bytes(report))
    # Delete only after all selected releases have passed validation and been saved.
    # The receipt fingerprint must describe the shared artwork after cleanup.
    for path in retired_artwork:
        path.unlink()
    receipt = {"version": 2, "source_revision": source_revision, "built_locales": ready_locales,
               "pending_locales": pending_locales,
               "translations_revision": translations_revision,
               "patch_sha256": patch_sha256,
               "source_fingerprint": source_fingerprint,
               "local_inputs_sha256": local_inputs_sha256(root),
               "card_ids": sorted(ids), "excluded_ids": sorted(set(source_datas) & excluded.keys()),
               "text_sha256": source_hashes,
               "alias_prints": {key: record for key, record in alias_prints.items() if key in source_hashes}}
    if held:
        receipt["next_reprint_release"] = datetime.combine(min(held.values()), day_time.min, JAPAN_TIME).isoformat()
    write_changed(root / "Shared/Rush/source.json", json_bytes(receipt))
    return {"status": "partial" if pending_locales and ready_locales else "pending_translations" if pending_locales else "ready",
            "source_cards": len(source_datas), "packaged_cards": len(ids) if ready_locales else 0,
            "locales": sorted(reports), "artworks": len(artwork), "missing_artwork": missing_art,
            "scripts": len(scripts), "pending_translations": sum(pending_locales.values()),
            "ready_locales": ready_locales, "updated_locales": updated_locales,
            "pending_locales": pending_locales, "retired_ids": retired, "deferred_ids": deferred,
            "removed_artwork": [path.relative_to(root).as_posix() for path in retired_artwork]}


def write_summary(path: Path, result: dict) -> None:
    pending = result.get("pending_locales", {})
    lines = ["## Rush translation update", "",
             "Completed locales publish independently. Translator workspaces and reports were saved.", "",
             "| Locale | Cards needing translation/review | Status |", "| --- | ---: | --- |"]
    for locale in result["locales"]:
        count = pending.get(locale, 0)
        if count:
            state = "Pending; publication withheld"
            if locale in result["retired_ids"]:
                state = "Pending; retired cards removed from last-good release"
            if locale in result.get("deferred_ids", {}):
                state += "; unreleased alternate printings withheld"
        else:
            state = "Published" if locale in result["updated_locales"] else "Ready; already current"
        lines.append(f"| {locale} | {count} | {state} |")
    if pending:
        lines += ["", "See each locale's `Rush/report.json` for card IDs and fields. "
                  "Edit `Rush/Workspace/rush-pre-release.cdb` to complete the pending translations."]
        if result.get("retired_ids"):
            lines += ["", "Retired cards were removed from the last-good packages in: " +
                      ", ".join(sorted(result["retired_ids"])) + ". Retained cards keep their published text and scripts."]
    if result.get("removed_artwork"):
        lines += ["", f"Removed {len(result['removed_artwork'])} shared artwork file(s) for inactive printings."]
    path.write_text("\n".join(lines) + "\n", encoding="utf-8")


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("command", choices=("sync",))
    parser.add_argument("--repo-root", type=Path, default=ROOT)
    parser.add_argument("--source-root", type=Path, required=True)
    parser.add_argument("--translations-root", type=Path)
    parser.add_argument("--artwork-workbench", type=Path, help="Import eligible approved Rush squares from this local Workbench")
    parser.add_argument("--lang", choices=("all", *LANGS), default="all")
    parser.add_argument("--offline", action="store_true", help="Use local translations only; skip automatic web source imports")
    parser.add_argument("--summary-file", type=Path, help="Write a Markdown build outcome for the Actions job summary")
    args = parser.parse_args()
    try:
        result = synchronize(args.repo_root.resolve(), args.source_root.resolve(),
                             args.translations_root.resolve() if args.translations_root else None,
                             list(LANGS) if args.lang == "all" else [args.lang], fetch_source_text=not args.offline,
                             artwork_workbench=args.artwork_workbench)
    except (ValueError, sqlite3.Error, OSError, zipfile.BadZipFile) as error:
        parser.exit(1, f"Rush sync failed: {error}\n")
    if args.summary_file:
        write_summary(args.summary_file, result)
    print(json.dumps(result, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
