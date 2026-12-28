"""Turn uploaded files into blocks of text that remember where they came from."""

from __future__ import annotations

import csv
import io
import json
import re
from pathlib import PurePath
from typing import Any

from .evidence import SourceBlock

SUPPORTED = (".pdf", ".docx", ".txt", ".md", ".csv", ".json")
MAX_CHARACTERS = 2_000_000


class UnreadableFile(ValueError):
    """The file cannot be used. The message is safe to show to the user."""


def _label(key: str) -> str:
    return re.sub(r"(?<=[a-z])(?=[A-Z])|_+", " ", str(key)).strip()


def _value(value: Any) -> str:
    if value is None or value == "":
        return "not recorded"
    if isinstance(value, bool):
        return "yes" if value else "no"
    return str(value)


def _flatten(data: Any, path: tuple[str, ...] = ()) -> list[str]:
    if isinstance(data, dict):
        return [line for k, v in data.items() for line in _flatten(v, (*path, _label(k)))]
    if isinstance(data, list) and any(isinstance(v, (dict, list)) for v in data):
        return [line for i, v in enumerate(data, 1) for line in _flatten(v, (*path, str(i)))]
    text = ", ".join(map(_value, data)) if isinstance(data, list) else _value(data)
    return [f"{' '.join(path)}: {text}" if path else text]


def from_text(name: str, text: str) -> list[SourceBlock]:
    paragraphs = [p.strip() for p in re.split(r"\n\s*\n", text) if p.strip()]
    return [SourceBlock(name, p, f"paragraph {i}") for i, p in enumerate(paragraphs, 1)]


def from_json(name: str, text: str) -> list[SourceBlock]:
    try:
        data = json.loads(text)
    except json.JSONDecodeError as error:
        raise UnreadableFile(f"{name} is not valid JSON (line {error.lineno}).") from error
    return [SourceBlock(name, line, f"entry {i}") for i, line in enumerate(_flatten(data), 1)]


def _from_csv(name: str, text: str) -> list[SourceBlock]:
    rows = list(csv.reader(io.StringIO(text)))
    if len(rows) < 2:
        raise UnreadableFile(f"{name} needs a header row and at least one data row.")
    header = [_label(h) for h in rows[0]]
    return [
        SourceBlock(name, "; ".join(f"{h}: {_value(v)}" for h, v in zip(header, row, strict=False)), f"row {i}")
        for i, row in enumerate(rows[1:], 2)
        if any(row)
    ]


def _from_pdf(name: str, data: bytes) -> list[SourceBlock]:
    from pypdf import PdfReader

    try:
        pages = [page.extract_text() or "" for page in PdfReader(io.BytesIO(data)).pages]
    except Exception as error:  # pypdf raises many unrelated types on damaged files
        raise UnreadableFile(f"{name} could not be opened. It may be damaged or locked.") from error
    if not any(p.strip() for p in pages):
        raise UnreadableFile(f"{name} has no selectable text. Run OCR on it first.")
    # PDF lines break mid-sentence, so join them unless the line clearly ended.
    joined = [re.sub(r"(?<![.!?:])\n(?=\S)", " ", p) for p in pages]
    return [SourceBlock(name, p, f"page {i}") for i, p in enumerate(joined, 1) if p.strip()]


def _from_docx(name: str, data: bytes) -> list[SourceBlock]:
    from docx import Document

    try:
        document = Document(io.BytesIO(data))
    except Exception as error:
        raise UnreadableFile(f"{name} could not be opened as a Word document.") from error
    blocks = [
        SourceBlock(name, p.text, f"paragraph {i}") for i, p in enumerate(document.paragraphs, 1) if p.text.strip()
    ]
    for t, table in enumerate(document.tables, 1):
        header = [c.text.strip() for c in table.rows[0].cells]
        for r, row in enumerate(table.rows[1:], 2):
            cells = zip(header, (c.text.strip() for c in row.cells), strict=False)
            blocks.append(SourceBlock(name, "; ".join(f"{h}: {_value(v)}" for h, v in cells), f"table {t}, row {r}"))
    return blocks


def read_source(filename: str, data: bytes) -> list[SourceBlock]:
    name = PurePath(filename.replace("\\", "/")).name or "source"
    suffix = PurePath(name).suffix.lower()
    if suffix not in SUPPORTED:
        raise UnreadableFile(f"{name} is not a supported type. Use {', '.join(SUPPORTED)}.")
    if suffix == ".pdf":
        blocks = _from_pdf(name, data)
    elif suffix == ".docx":
        blocks = _from_docx(name, data)
    else:
        text = data.decode("utf-8-sig", errors="replace")
        blocks = {".csv": _from_csv, ".json": from_json}.get(suffix, from_text)(name, text)
    if not blocks:
        raise UnreadableFile(f"{name} is empty.")
    if sum(len(b.text) for b in blocks) > MAX_CHARACTERS:
        raise UnreadableFile(f"{name} is too long. The limit is {MAX_CHARACTERS:,} characters.")
    return blocks
