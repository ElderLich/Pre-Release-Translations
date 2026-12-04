"""CID-keyed Rush translation exports shared with the Duel Links merge tool."""
from __future__ import annotations

import csv
import io
import json
import re
import unicodedata
from pathlib import Path
from typing import NamedTuple

MAPPINGS_FILE = Path("Shared/Rush/Pre-Release Mappings.csv")
EXCLUSIVE_FILE = "new_cards - exclusive.json"
FIELDS = ["Name", "Password", "Pre-CID", "CID"]


class Mapping(NamedTuple):
    name: str
    password: int | None
    pre_cid: int | None
    cid: int | None

    @property
    def export_id(self) -> int | None:
        return self.cid or self.pre_cid or self.password


def _validate(rows: list[Mapping]) -> None:
    owners = {}
    for number, row in enumerate(rows, 2):
        if not row.name or not row.export_id:
            raise ValueError(f"Mapping row {number} requires a Name and at least one ID")
        for value in {row.password, row.pre_cid, row.cid} - {None}:
            if value in owners:
                raise ValueError(f"Mapping ID {value} belongs to both rows {owners[value]} and {number}")
            owners[value] = number


def read_mappings(path: Path) -> list[Mapping]:
    return _parse_mappings(path, path.read_bytes())


def _parse_mappings(path: Path, data: bytes) -> list[Mapping]:
    with io.StringIO(data.decode("utf-8-sig"), newline="") as stream:
        reader = csv.reader(stream, strict=True)
        rows = []
        try:
            header = next(reader, None)
            records = list(reader)
        except csv.Error as error:
            raise ValueError(f"Invalid CSV in {path} line {reader.line_num}: {error}") from error
        if header != FIELDS:
            raise ValueError(f"{path} requires columns {', '.join(FIELDS)}")
        for number, cells in enumerate(records, 2):
            if not cells or not any(cell.strip() for cell in cells):
                continue
            if len(cells) != len(FIELDS):
                raise ValueError(f"Expected four columns in {path} row {number}")
            name, *values = (cell.strip() for cell in cells)
            if any(value and (not re.fullmatch(r"[0-9]+", value) or int(value) == 0) for value in values):
                raise ValueError(f"Expected positive numeric IDs in {path} row {number}")
            rows.append(Mapping(name, *(int(value) if value else None for value in values)))
    _validate(rows)
    return rows


def mapping_update(path: Path, original: bytes | None, names: dict[int, str]) -> tuple[dict[int, int], bytes | None]:
    rows = _parse_mappings(path, original) if original is not None else []
    by_password = {row.password: row.export_id for row in rows if row.password is not None}
    missing = sorted(names.keys() - by_password.keys())
    if not missing and original is not None:
        return by_password, None
    new_rows = [Mapping(names[password], password, password, None) for password in missing]
    _validate(rows + new_rows)
    by_password.update((row.password, row.export_id) for row in new_rows)
    stream = io.StringIO(newline="")
    previous = original or b""
    newline = "\r\n" if b"\r\n" in previous else "\n"
    writer = csv.writer(stream, lineterminator=newline)
    if original is None:
        writer.writerow(FIELDS)
    elif not previous.endswith((b"\r", b"\n")):
        previous += newline.encode("ascii")
    writer.writerows(new_rows)
    return by_password, previous + stream.getvalue().encode("utf-8")


def exclusive_bytes(texts: dict, export_ids: dict[int, int], system_ids: set[int], pending: list[dict],
                    lang: str) -> bytes:
    from card_text_autofill import normalize_rush_layout, RUSH_HEADER_KEYS

    held = {item["id"] for item in pending if {"name", "desc", "source_changed"} & set(item["fields"])}
    entries = []
    for password in texts.keys() - system_ids - held:
        _, name, desc, *_ = texts[password]
        # Upstream puts print code, type and Legend metadata on the first line.
        desc = re.sub(r"\ARD/[A-Z0-9]+-[A-Z]{2}[A-Z]?\d{2,3}(?:[ \t]+(?:【[^】\n]+】|<[^>\n]+>))*[ \t]*(?:\r\n|[\n\r]|$)", "", desc or "")
        lines = normalize_rush_layout(desc, lang).splitlines()
        result = []
        after_label = False
        for line in lines:
            label = unicodedata.normalize("NFKC", line[1:-1]).casefold()
            is_label = line.startswith(("[", "【", "［")) and label in RUSH_HEADER_KEYS
            if after_label and not is_label:
                result[-1] += ("" if lang in ("jp", "zh-cn", "zh-tw") else " ") + line
            else:
                result.append(line)
            after_label = is_label
        entries.append({"id": export_ids[password], "name": name.strip(), "effectText": "\n".join(result)})
    entries.sort(key=lambda entry: entry["id"])
    return (json.dumps(entries, indent=2, ensure_ascii=False) + "\n").encode("utf-8")
