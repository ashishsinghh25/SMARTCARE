"""Minimal, dependency-free reader for the first worksheet of an Excel .xlsx file (Stage 5 imports).

Why not a library: the hospital import only needs "first sheet, first row = column names, cell values
as text". An .xlsx file is a zip of XML parts, which Python's standard library can read, so no new
package has to be installed on the server.

Safety: the upload size is already capped by MAX_REQUEST_MB; here the total uncompressed size is
capped too (against zip bombs), the row count is limited, and XML is parsed with the standard library
parser, which does not fetch external entities. Formulas are not evaluated: the value Excel last
saved for the cell is used. Dates arrive as Excel serial numbers (the importer does not need dates).
"""
from __future__ import annotations

import io
import re
import zipfile
from typing import Optional
from xml.etree import ElementTree as ET

MAIN_NS = "http://schemas.openxmlformats.org/spreadsheetml/2006/main"
REL_NS = "http://schemas.openxmlformats.org/officeDocument/2006/relationships"
PKG_REL_NS = "http://schemas.openxmlformats.org/package/2006/relationships"
MAX_UNCOMPRESSED_BYTES = 40 * 1024 * 1024
DEFAULT_MAX_ROWS = 20000

_COLUMN = re.compile(r"^([A-Z]+)")


def _column_index(ref: str) -> Optional[int]:
    match = _COLUMN.match(ref or "")
    if not match:
        return None
    index = 0
    for ch in match.group(1):
        index = index * 26 + (ord(ch) - 64)
    return index - 1


def _text(element) -> str:
    return "".join(t.text or "" for t in element.iter(f"{{{MAIN_NS}}}t"))


def _first_sheet_path(zf: zipfile.ZipFile) -> str:
    default = "xl/worksheets/sheet1.xml"
    try:
        workbook = ET.fromstring(zf.read("xl/workbook.xml"))
        first = workbook.find(f"{{{MAIN_NS}}}sheets/{{{MAIN_NS}}}sheet")
        rel_id = first.get(f"{{{REL_NS}}}id") if first is not None else None
        rels = ET.fromstring(zf.read("xl/_rels/workbook.xml.rels"))
        for rel in rels.iter(f"{{{PKG_REL_NS}}}Relationship"):
            if rel.get("Id") == rel_id:
                target = rel.get("Target") or ""
                return target.lstrip("/") if target.startswith("/") else f"xl/{target}"
    except (KeyError, ET.ParseError):
        pass
    return default


def read_xlsx_rows(data: bytes, *, max_rows: int = DEFAULT_MAX_ROWS) -> tuple[list[dict[str, str]], Optional[str]]:
    """Return (rows as {column name: text}, error message or None)."""
    if not data:
        return [], "The Excel file is empty."
    try:
        zf = zipfile.ZipFile(io.BytesIO(data))
    except zipfile.BadZipFile:
        return [], "The file is not a valid .xlsx workbook (older .xls files are not supported; save as .xlsx or CSV)."
    if sum(info.file_size for info in zf.infolist()) > MAX_UNCOMPRESSED_BYTES:
        return [], "The Excel file is too large once unpacked. Split it into smaller files."
    names = set(zf.namelist())
    sheet_path = _first_sheet_path(zf)
    if sheet_path not in names:
        return [], "The workbook has no readable worksheet."

    try:
        shared: list[str] = []
        if "xl/sharedStrings.xml" in names:
            shared = [_text(si) for si in ET.fromstring(zf.read("xl/sharedStrings.xml")).iter(f"{{{MAIN_NS}}}si")]
        sheet = ET.fromstring(zf.read(sheet_path))
    except ET.ParseError:
        return [], "The workbook could not be read (damaged XML)."

    raw_rows: list[dict[int, str]] = []
    for row in sheet.iter(f"{{{MAIN_NS}}}row"):
        values: dict[int, str] = {}
        for position, cell in enumerate(row.iter(f"{{{MAIN_NS}}}c")):
            index = _column_index(cell.get("r") or "")
            index = position if index is None else index
            kind = cell.get("t")
            if kind == "inlineStr":
                text = _text(cell)
            else:
                value = cell.find(f"{{{MAIN_NS}}}v")
                text = value.text if value is not None and value.text else ""
                if kind == "s" and text:
                    try:
                        text = shared[int(text)]
                    except (ValueError, IndexError):
                        text = ""
                elif kind == "b":
                    text = "TRUE" if text == "1" else "FALSE"
            values[index] = (text or "").strip()
        raw_rows.append(values)
        if len(raw_rows) > max_rows + 1:
            return [], f"The worksheet has more than {max_rows} data rows. Split it into smaller files."

    if not raw_rows:
        return [], "The worksheet is empty."
    columns = {i: name for i, name in raw_rows[0].items() if name}
    if not columns:
        return [], "The first row must contain the column names (for example name, state, city, pincode)."
    rows = []
    for values in raw_rows[1:]:
        if not any(values.values()):
            continue
        rows.append({name: values.get(i, "") for i, name in columns.items()})
    return rows, None
