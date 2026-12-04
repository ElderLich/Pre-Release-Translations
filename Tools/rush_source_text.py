#!/usr/bin/env python3
"""Exact set-code source matching for the current Rush patch; never expands IDs."""
from __future__ import annotations

import json
import re
import sys
from pathlib import Path

SCRIPTS = Path(__file__).resolve().parents[1] / ".github/scripts"
if str(SCRIPTS) not in sys.path:
    sys.path.insert(0, str(SCRIPTS))
from card_text_autofill import fetch_ocg_cards, fetch_yugipedia_cards, manual_source_report, needs_source_text

SUPPORTED = {"en", "fr", "jp"}
PRINT_HEADER = re.compile(r"(RD/[A-Z0-9]+-JP(?:[A-Z]\d{2}|\d{3}))(?:[ \t]+(?:【[^】]+】|<[^>]+>))*")


def print_identity(row: tuple) -> tuple[str | None, tuple]:
    lines = (row[2] or "").splitlines()
    header = PRINT_HEADER.fullmatch(lines[0].strip()) if lines else None
    return (header[1] if header else None), (row[1], tuple(lines[1:]))


def verified_alias_prints(datas: dict, texts: dict, base_texts: dict) -> dict:
    """Bind the native alias only when the name and complete rules match the original."""
    result = {}
    for key, row in datas.items():
        alias = row[2]
        if alias and base_texts.get(alias):
            code, base_rules = print_identity(base_texts[alias])
            header, rules = print_identity(texts[key])
            if code and header and base_rules == rules:
                result[str(key)] = {"base_password": alias, "set_code": code}
    return result


def identity_map(datas: dict, texts: dict, alias_prints: dict) -> tuple[dict, dict]:
    """Resolve current native rows before filtering to this locale's missing fields."""
    resolved, issues, claims = {}, {}, {}
    for key, row in texts.items():
        code, rules = print_identity(row)
        if code:
            claims.setdefault(code, set()).add(rules)
        alias = datas[key][2]
        if alias:
            record = alias_prints.get(str(key), {})
            if record.get("base_password") != alias:
                issues[key] = "Native alias has no verified original printing"
                continue
            code = record["set_code"]
            claims.setdefault(code, set()).add(rules)
        if code:
            resolved[key] = code
        else:
            issues[key] = "No upstream printed code in the card description"
    for key, code in list(resolved.items()):
        if len(claims[code]) > 1:
            del resolved[key]
            issues[key] = f"Conflicting upstream card identities for {code}"
    return resolved, issues


def fetch_rows(root: Path, lookup: tuple[dict, dict], original: dict, rows: dict, lang: str,
               system_ids: set[int], log=print) -> tuple[dict, dict]:
    """Fill only blank/source-identical untranslated fields; existing edits win."""
    if lang in {"kr", "ko"}:
        report = manual_source_report(lang)
        log(f"[SourceText] {report['reason']}")
        return rows, report
    if lang not in SUPPORTED:
        return rows, {}
    ids = {card_id for card_id, row in rows.items() if card_id not in system_ids
           and any(needs_source_text(row[i] or "", original[card_id][i] or "", lang) for i in (1, 2))}
    path = root / "Shared/Rush/source_mappings.json"
    mappings = json.loads(path.read_text(encoding="utf-8")) if path.is_file() else {}
    slug_map = mappings.get("ocg_slugs", {})
    if not isinstance(slug_map, dict) or any(not isinstance(value, str) or not value for value in slug_map.values()):
        raise ValueError("Rush source_mappings.json ocg_slugs values must be nonempty strings")
    codes, failures = lookup
    identities = {key: codes[key] for key in sorted(ids) if key in codes}
    issues = {key: failures[key] for key in sorted(ids) if key in failures}
    diagnostics = {}
    if lang == "jp":
        sets = {code.split("/", 1)[1].split("-", 1)[0] for code in identities.values()}
        slugs = {slug_map.get(name, name.lower()) for name in sets}
        cards = fetch_ocg_cards(sorted(slugs), log, rush=True)
    else:
        cards = fetch_yugipedia_cards(list(identities.values()), log, lang=lang, rush=True, diagnostics=diagnostics)
    result, matches = dict(rows), {}
    for card_id, code in identities.items():
        card = cards.get(code)
        if not card:
            issues[card_id] = diagnostics.get(code, {}).get("reason", "No complete localized card text at the verified set code (or source unavailable)")
            continue
        row = list(rows[card_id])
        changed = []
        for index, value in ((1, card.name), (2, card.desc)):
            if value and needs_source_text(row[index] or "", original[card_id][index] or "", lang):
                if row[index] != value:
                    row[index] = value
                    changed.append("name" if index == 1 else "desc")
        result[card_id] = tuple(row)
        matches[str(card_id)] = {"set_code": code, "source": card.source, "fields": changed}
    report = {"language": lang, "requested_ids": sorted(ids), "matches": matches,
              "unresolved": [{"id": card_id, "set_code": identities.get(card_id),
                              **diagnostics.get(identities.get(card_id), {}), "reason": reason}
                             for card_id, reason in sorted(issues.items())]}
    return result, report
