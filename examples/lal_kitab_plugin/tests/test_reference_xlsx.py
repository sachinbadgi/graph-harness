"""Unit tests for the zero-dependency Lal Kitab OpenXML (.xlsx) reference workbook."""

from pathlib import Path
import sys
import zipfile
import xml.etree.ElementTree as ET

import yaml

_PLUGIN_DIR = Path(__file__).resolve().parents[1]
_PLUGIN_SRC = str(_PLUGIN_DIR / "src")
if _PLUGIN_SRC not in sys.path:
    sys.path.insert(0, _PLUGIN_SRC)

from lal_kitab_plugin import (  # noqa: E402
    DEFAULT_REF_XLSX_PATH,
    LalKitabAdvisor,
    validate_reference_xlsx_alignment,
)
from lal_kitab_plugin.xlsx_io import read_xlsx, sanitize_sheet_name, write_xlsx  # noqa: E402

_SIBLING_REPO = Path("/Users/sachinbadgi/code/lal-kitab-v4")
_SIBLING_YAML = _SIBLING_REPO / "requirements" / "10-reference-dataset" / "lalkitab_reference_tables.yaml"


def test_write_and_read_xlsx_roundtrip_unicode_xml_numbers_and_blanks(tmp_path: Path):
    """Round-trip write_xlsx -> read_xlsx preserves Unicode, XML specials, numbers, and empty cells."""
    out = tmp_path / "roundtrip.xlsx"
    long_bad_name = "A:B\\C/D?E*F[G]_extra_characters_beyond_thirty_one"
    sheets = {
        "Meta & Notes": [
            ["label", "number", "ratio", "empty", "flag"],
            ["Sun <H1> & Mars > H3", 42, 3.5, None, True],
            ["पक्का घर (Āyū) — H1→H7", -7, 0.25, "", False],
            [None, 0, None, "after_blanks", "ok"],
        ],
        long_bad_name: [["k", "v"], ["x", "y"]],
    }
    written = write_xlsx(out, sheets)
    assert written == out and out.is_file()

    # Verify ZIP integrity and required OOXML parts
    with zipfile.ZipFile(out, "r") as zf:
        assert zf.testzip() is None
        names = set(zf.namelist())
        assert {
            "[Content_Types].xml",
            "_rels/.rels",
            "xl/workbook.xml",
            "xl/_rels/workbook.xml.rels",
            "xl/styles.xml",
            "xl/worksheets/sheet1.xml",
            "xl/worksheets/sheet2.xml",
        }.issubset(names)
        for member in names:
            if member.endswith(".xml") or member.endswith(".rels"):
                ET.fromstring(zf.read(member))

    parsed = read_xlsx(out)
    assert list(parsed.keys()) == ["Meta & Notes", sanitize_sheet_name(long_bad_name)]
    assert len(list(parsed.keys())[1]) <= 31

    rows = parsed["Meta & Notes"]
    assert rows == [
        ["label", "number", "ratio", "empty", "flag"],
        ["Sun <H1> & Mars > H3", "42", "3.5", "", "TRUE"],
        ["पक्का घर (Āyū) — H1→H7", "-7", "0.25", "", "FALSE"],
        ["", "0", "", "after_blanks", "ok"],
    ]


def test_read_xlsx_supports_shared_strings_if_present(tmp_path: Path):
    """read_xlsx handles standard Excel sharedStrings.xml (<si><t> and rich <r><t>) cleanly."""
    out = tmp_path / "shared.xlsx"
    with zipfile.ZipFile(out, "w", compression=zipfile.ZIP_DEFLATED) as zf:
        zf.writestr(
            "xl/workbook.xml",
            '<workbook xmlns="http://schemas.openxmlformats.org/spreadsheetml/2006/main" '
            'xmlns:r="http://schemas.openxmlformats.org/officeDocument/2006/relationships">'
            '<sheets><sheet name="S1" sheetId="1" r:id="rId1"/></sheets></workbook>',
        )
        zf.writestr(
            "xl/_rels/workbook.xml.rels",
            '<Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships">'
            '<Relationship Id="rId1" Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/worksheet" '
            'Target="worksheets/sheet1.xml"/></Relationships>',
        )
        zf.writestr(
            "xl/sharedStrings.xml",
            '<sst xmlns="http://schemas.openxmlformats.org/spreadsheetml/2006/main" count="2" uniqueCount="2">'
            '<si><t>Planet</t></si>'
            '<si><r><t>Sun </t></r><r><t>&amp; Moon</t></r></si>'
            "</sst>",
        )
        zf.writestr(
            "xl/worksheets/sheet1.xml",
            '<worksheet xmlns="http://schemas.openxmlformats.org/spreadsheetml/2006/main"><sheetData>'
            '<row r="1"><c r="A1" t="s"><v>0</v></c><c r="B1" t="s"><v>1</v></c><c r="D1"><v>22</v></c></row>'
            "</sheetData></worksheet>",
        )
    parsed = read_xlsx(out)
    assert parsed == {"S1": [["Planet", "Sun & Moon", "", "22"]]}


def test_generated_reference_xlsx_valid_and_covers_all_yaml_matrices():
    """Checked-in lal_kitab_reference_tables.xlsx is valid OOXML, covers every YAML matrix, and passes alignment."""
    assert DEFAULT_REF_XLSX_PATH.is_file(), f"Missing generated workbook: {DEFAULT_REF_XLSX_PATH}"
    with zipfile.ZipFile(DEFAULT_REF_XLSX_PATH, "r") as zf:
        assert zf.testzip() is None
        names = set(zf.namelist())
        assert "[Content_Types].xml" in names
        assert "xl/workbook.xml" in names
        assert "xl/styles.xml" in names
        for member in names:
            if member.endswith(".xml") or member.endswith(".rels"):
                ET.fromstring(zf.read(member))

    sheets = read_xlsx(DEFAULT_REF_XLSX_PATH)
    assert "README_Metadata" in sheets
    meta_rows = sheets["README_Metadata"]
    assert meta_rows[0][:4] == ["sheet_name", "matrix_key", "row_count", "source_requirement_id"]

    # Every sheet name obeys Excel limits and uniqueness
    assert len(sheets) == len(set(sheets.keys()))
    assert all(len(name) <= 31 for name in sheets.keys())

    # Validate canonical Goswami 1952 alignment (and cross-check against sibling YAML when present)
    assert validate_reference_xlsx_alignment() == []
    if _SIBLING_YAML.is_file():
        yaml_doc = yaml.safe_load(_SIBLING_YAML.read_text(encoding="utf-8")) or {}
        yaml_keys = list((yaml_doc.get("matrices") or {}).keys())
        meta_keys = {row[1] for row in meta_rows[1:] if len(row) > 1}
        missing = [k for k in yaml_keys if k not in meta_keys]
        assert missing == [], f"Missing YAML matrices in workbook: {missing}"
        assert len(meta_rows) - 1 == len(yaml_keys)
        assert validate_reference_xlsx_alignment(repo_root=_SIBLING_REPO) == []


def test_validate_reference_xlsx_alignment_catches_drift(tmp_path: Path):
    """Mutating chirag_houses -> [1, 4, 7] in a temp workbook copy is flagged by validate_reference_xlsx_alignment."""
    sheets = read_xlsx(DEFAULT_REF_XLSX_PATH)
    mutated = {name: [list(row) for row in rows] for name, rows in sheets.items()}
    mutated["chirag_houses"] = [["house"], [1], [4], [7]]
    tmp_xlsx = tmp_path / "drifted.xlsx"
    write_xlsx(tmp_xlsx, mutated)

    errs = validate_reference_xlsx_alignment(xlsx_path=tmp_xlsx)
    assert any("chirag_houses" in e for e in errs)

    missing_errs = validate_reference_xlsx_alignment(xlsx_path=tmp_path / "nonexistent.xlsx")
    assert any("missing" in e.lower() for e in missing_errs)


def test_advisor_mentions_xlsx_and_reports_clean_check():
    """LalKitabAdvisor.guide mentions the design-time .xlsx workbook and check() passes cleanly offline."""
    class _StubSpec:
        domain = "lal_kitab_v4"
        nodes = []

    advisor = LalKitabAdvisor()
    tips = advisor.guide(_StubSpec())
    assert any("lal_kitab_reference_tables.xlsx" in tip for tip in tips)
    assert advisor.check(_StubSpec()) == []
