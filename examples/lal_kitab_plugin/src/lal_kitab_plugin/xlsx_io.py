"""Zero-dependency OpenXML (.xlsx) reader and writer using Python stdlib only.

Designed strictly as a design-time utility for Lal Kitab reference-data workbooks.
Writes valid OOXML Transitional Excel 2007+ files using inline strings and numeric cells.
"""

from __future__ import annotations

import math
import os
import re
import tempfile
import xml.etree.ElementTree as ET
import zipfile
from pathlib import Path
from typing import Any, Dict, Iterable, List, Optional, Set
from xml.sax.saxutils import escape

_NS_MAIN = "http://schemas.openxmlformats.org/spreadsheetml/2006/main"
_NS_REL = "http://schemas.openxmlformats.org/officeDocument/2006/relationships"
_NS_PKG_REL = "http://schemas.openxmlformats.org/package/2006/relationships"

_INVALID_SHEET_CHARS_RE = re.compile(r"[:\\/?*\[\]]")
_ILLEGAL_XML_CHARS_RE = re.compile(r"[\x00-\x08\x0b\x0c\x0e-\x1f]")
_CELL_REF_RE = re.compile(r"^([A-Za-z]+)(\d+)$")


def col_letter(col_idx_1based: int) -> str:
    """Convert a 1-based column index (1 -> 'A', 27 -> 'AA') to an Excel column label."""
    if col_idx_1based < 1:
        raise ValueError(f"Column index must be >= 1, got {col_idx_1based}")
    letters: List[str] = []
    n = col_idx_1based
    while n > 0:
        n, rem = divmod(n - 1, 26)
        letters.append(chr(65 + rem))
    return "".join(reversed(letters))


def _col_index(col_label: str) -> int:
    """Convert an Excel column label ('A' -> 1, 'AA' -> 27) to a 1-based index."""
    idx = 0
    for ch in col_label.upper():
        idx = idx * 26 + (ord(ch) - 64)
    return idx


def sanitize_sheet_name(name: str, existing: Optional[Set[str]] = None) -> str:
    """Return an Excel-safe sheet name (<= 31 chars, stripped invalid chars, unique)."""
    cleaned = _INVALID_SHEET_CHARS_RE.sub("_", str(name or "Sheet")).strip().strip("'")
    if not cleaned:
        cleaned = "Sheet"
    base = cleaned[:31].rstrip("'") or "Sheet"
    if existing is None:
        return base
    candidate = base
    suffix_num = 2
    while candidate in existing:
        suffix = f"_{suffix_num}"
        candidate = f"{base[: 31 - len(suffix)]}{suffix}"
        suffix_num += 1
    existing.add(candidate)
    return candidate


def _clean_xml_text(value: str) -> str:
    return _ILLEGAL_XML_CHARS_RE.sub("", value)


def _format_cell_xml(ref: str, value: Any, style_idx: int = 0) -> Optional[str]:
    if value is None:
        return None
    style_attr = f' s="{style_idx}"' if style_idx else ""
    if isinstance(value, bool):
        return f'<c r="{ref}"{style_attr} t="b"><v>{1 if value else 0}</v></c>'
    if isinstance(value, int):
        return f'<c r="{ref}"{style_attr}><v>{value}</v></c>'
    if isinstance(value, float) and math.isfinite(value):
        return f'<c r="{ref}"{style_attr}><v>{value!r}</v></c>'
    text = escape(_clean_xml_text(str(value)))
    return f'<c r="{ref}"{style_attr} t="inlineStr"><is><t xml:space="preserve">{text}</t></is></c>'


def _build_worksheet_xml(rows: Iterable[Iterable[Any]]) -> bytes:
    row_xml_parts: List[str] = []
    for r_idx, row in enumerate(rows, start=1):
        style_idx = 1 if r_idx == 1 else 0
        cell_xml_parts: List[str] = []
        for c_idx, val in enumerate(row, start=1):
            ref = f"{col_letter(c_idx)}{r_idx}"
            cell_xml = _format_cell_xml(ref, val, style_idx=style_idx)
            if cell_xml is not None:
                cell_xml_parts.append(cell_xml)
        if cell_xml_parts:
            row_xml_parts.append(f'<row r="{r_idx}">{"".join(cell_xml_parts)}</row>')
        else:
            row_xml_parts.append(f'<row r="{r_idx}"/>')
    body = "".join(row_xml_parts)
    xml = (
        '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
        f'<worksheet xmlns="{_NS_MAIN}"><sheetData>{body}</sheetData></worksheet>'
    )
    return xml.encode("utf-8")


def _build_content_types_xml(sheet_count: int) -> bytes:
    overrides = [
        '<Override PartName="/xl/workbook.xml" '
        'ContentType="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet.main+xml"/>',
        '<Override PartName="/xl/styles.xml" '
        'ContentType="application/vnd.openxmlformats-officedocument.spreadsheetml.styles+xml"/>',
    ]
    for i in range(1, sheet_count + 1):
        overrides.append(
            f'<Override PartName="/xl/worksheets/sheet{i}.xml" '
            'ContentType="application/vnd.openxmlformats-officedocument.spreadsheetml.worksheet+xml"/>'
        )
    xml = (
        '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
        '<Types xmlns="http://schemas.openxmlformats.org/package/2006/content-types">'
        '<Default Extension="rels" ContentType="application/vnd.openxmlformats-package.relationships+xml"/>'
        '<Default Extension="xml" ContentType="application/xml"/>'
        f'{"".join(overrides)}'
        "</Types>"
    )
    return xml.encode("utf-8")


def _build_root_rels_xml() -> bytes:
    xml = (
        '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
        f'<Relationships xmlns="{_NS_PKG_REL}">'
        f'<Relationship Id="rId1" Type="{_NS_REL}/officeDocument" Target="xl/workbook.xml"/>'
        "</Relationships>"
    )
    return xml.encode("utf-8")


def _build_workbook_xml(sheet_names: List[str]) -> bytes:
    sheets_xml = "".join(
        f'<sheet name="{escape(name, entities={chr(34): "&quot;"})}" sheetId="{i}" r:id="rId{i}"/>'
        for i, name in enumerate(sheet_names, start=1)
    )
    xml = (
        '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
        f'<workbook xmlns="{_NS_MAIN}" xmlns:r="{_NS_REL}">'
        f"<sheets>{sheets_xml}</sheets>"
        "</workbook>"
    )
    return xml.encode("utf-8")


def _build_workbook_rels_xml(sheet_count: int) -> bytes:
    rels = [
        f'<Relationship Id="rId{i}" Type="{_NS_REL}/worksheet" Target="worksheets/sheet{i}.xml"/>'
        for i in range(1, sheet_count + 1)
    ]
    rels.append(
        f'<Relationship Id="rId{sheet_count + 1}" Type="{_NS_REL}/styles" Target="styles.xml"/>'
    )
    xml = (
        '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
        f'<Relationships xmlns="{_NS_PKG_REL}">{"".join(rels)}</Relationships>'
    )
    return xml.encode("utf-8")


def _build_styles_xml() -> bytes:
    xml = (
        '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
        f'<styleSheet xmlns="{_NS_MAIN}">'
        '<fonts count="2">'
        '<font><sz val="11"/><name val="Calibri"/></font>'
        '<font><b/><sz val="11"/><name val="Calibri"/></font>'
        "</fonts>"
        '<fills count="3">'
        '<fill><patternFill patternType="none"/></fill>'
        '<fill><patternFill patternType="gray125"/></fill>'
        '<fill><patternFill patternType="solid"><fgColor rgb="FFE8EEF5"/><bgColor indexed="64"/></patternFill></fill>'
        "</fills>"
        '<borders count="1"><border><left/><right/><top/><bottom/><diagonal/></border></borders>'
        '<cellStyleXfs count="1"><xf numFmtId="0" fontId="0" fillId="0" borderId="0"/></cellStyleXfs>'
        '<cellXfs count="2">'
        '<xf numFmtId="0" fontId="0" fillId="0" borderId="0" xfId="0"/>'
        '<xf numFmtId="0" fontId="1" fillId="2" borderId="0" xfId="0" applyFont="1" applyFill="1"/>'
        "</cellXfs>"
        '<cellStyles count="1"><cellStyle name="Normal" xfId="0" builtinId="0"/></cellStyles>'
        "</styleSheet>"
    )
    return xml.encode("utf-8")


def write_xlsx(path: Path, sheets: Dict[str, List[List[Any]]]) -> Path:
    """Atomically write a dict of {sheet_name: rows} to a valid OpenXML .xlsx workbook."""
    if not sheets:
        raise ValueError("Cannot write an .xlsx workbook with zero sheets")
    target = Path(path)
    target.parent.mkdir(parents=True, exist_ok=True)

    seen_names: Set[str] = set()
    normalized: List[tuple[str, List[List[Any]]]] = [
        (sanitize_sheet_name(raw_name, seen_names), rows) for raw_name, rows in sheets.items()
    ]
    sheet_names = [name for name, _ in normalized]

    fd, tmp_name = tempfile.mkstemp(prefix=f".{target.stem}_", suffix=".xlsx.tmp", dir=str(target.parent))
    os.close(fd)
    tmp_path = Path(tmp_name)
    try:
        with zipfile.ZipFile(tmp_path, mode="w", compression=zipfile.ZIP_DEFLATED) as zf:
            zf.writestr("[Content_Types].xml", _build_content_types_xml(len(normalized)))
            zf.writestr("_rels/.rels", _build_root_rels_xml())
            zf.writestr("xl/workbook.xml", _build_workbook_xml(sheet_names))
            zf.writestr("xl/_rels/workbook.xml.rels", _build_workbook_rels_xml(len(normalized)))
            zf.writestr("xl/styles.xml", _build_styles_xml())
            for idx, (_, rows) in enumerate(normalized, start=1):
                zf.writestr(f"xl/worksheets/sheet{idx}.xml", _build_worksheet_xml(rows))
        os.replace(tmp_path, target)
    except Exception:
        if tmp_path.exists():
            tmp_path.unlink()
        raise
    return target


def _local_tag(tag: str) -> str:
    return tag.rsplit("}", 1)[-1] if "}" in tag else tag


def _read_shared_strings(zf: zipfile.ZipFile) -> List[str]:
    if "xl/sharedStrings.xml" not in zf.namelist():
        return []
    root = ET.fromstring(zf.read("xl/sharedStrings.xml"))
    strings: List[str] = []
    for si in root:
        if _local_tag(si.tag) != "si":
            continue
        texts = [el.text or "" for el in si.iter() if _local_tag(el.tag) == "t"]
        strings.append("".join(texts))
    return strings


def _resolve_target(target: str) -> str:
    cleaned = target.lstrip("/")
    if cleaned.startswith("xl/"):
        return cleaned
    return f"xl/{cleaned}"


def _read_sheet_targets(zf: zipfile.ZipFile) -> List[tuple[str, str]]:
    rels_root = ET.fromstring(zf.read("xl/_rels/workbook.xml.rels"))
    rel_map: Dict[str, str] = {}
    for rel in rels_root:
        if _local_tag(rel.tag) != "Relationship":
            continue
        rid = rel.attrib.get("Id", "")
        target = rel.attrib.get("Target", "")
        if rid and target:
            rel_map[rid] = _resolve_target(target)

    wb_root = ET.fromstring(zf.read("xl/workbook.xml"))
    sheets: List[tuple[str, str]] = []
    for el in wb_root.iter():
        if _local_tag(el.tag) != "sheet":
            continue
        name = el.attrib.get("name", "")
        rid = el.attrib.get(f"{{{_NS_REL}}}id", "") or el.attrib.get("r:id", "")
        if rid in rel_map:
            sheets.append((name, rel_map[rid]))
    return sheets


def _extract_cell_text(cell: ET.Element, shared_strings: List[str]) -> str:
    cell_type = cell.attrib.get("t", "")
    if cell_type == "inlineStr":
        return "".join(el.text or "" for el in cell.iter() if _local_tag(el.tag) == "t")
    val_text = ""
    for child in cell:
        if _local_tag(child.tag) == "v":
            val_text = child.text or ""
            break
    if cell_type == "s":
        try:
            idx = int(val_text)
        except ValueError:
            return ""
        return shared_strings[idx] if 0 <= idx < len(shared_strings) else ""
    if cell_type == "b":
        return "TRUE" if val_text == "1" else "FALSE"
    return val_text


def read_xlsx(path: Path) -> Dict[str, List[List[str]]]:
    """Read an OpenXML .xlsx workbook into {sheet_name: list_of_rows_of_strings}."""
    result: Dict[str, List[List[str]]] = {}
    with zipfile.ZipFile(Path(path), mode="r") as zf:
        shared_strings = _read_shared_strings(zf)
        for sheet_name, target in _read_sheet_targets(zf):
            if target not in zf.namelist():
                result[sheet_name] = []
                continue
            ws_root = ET.fromstring(zf.read(target))
            rows_by_idx: Dict[int, Dict[int, str]] = {}
            max_row = 0
            max_col = 0
            for el in ws_root.iter():
                if _local_tag(el.tag) != "row":
                    continue
                r_num = int(el.attrib.get("r", max_row + 1))
                max_row = max(max_row, r_num)
                row_cells = rows_by_idx.setdefault(r_num, {})
                next_col = 1
                for cell in el:
                    if _local_tag(cell.tag) != "c":
                        continue
                    ref = cell.attrib.get("r", "")
                    match = _CELL_REF_RE.match(ref)
                    if match:
                        c_num = _col_index(match.group(1))
                    else:
                        c_num = next_col
                    next_col = c_num + 1
                    max_col = max(max_col, c_num)
                    row_cells[c_num] = _extract_cell_text(cell, shared_strings)
            matrix: List[List[str]] = []
            for r_num in range(1, max_row + 1):
                cells = rows_by_idx.get(r_num, {})
                matrix.append([cells.get(c_num, "") for c_num in range(1, max_col + 1)])
            result[sheet_name] = matrix
    return result
