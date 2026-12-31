"""SSOT reference-data adapter for Lal Kitab 1952 (validates lalkitab_reference_tables.yaml & .xlsx)."""

import json
import zipfile
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple
import yaml

from lal_kitab_plugin.xlsx_io import read_xlsx

DEFAULT_REF_XLSX_PATH: Path = Path(__file__).resolve().parents[2] / "data" / "lal_kitab_reference_tables.xlsx"
REQUIRED_XLSX_TABLES: Tuple[str, ...] = (
    "chirag_houses",
    "planet_effective_ages",
    "bhagyodaya_ages",
    "cycle_35_year_ranges",
    "planet_pakka_ghar",
    "exaltation",
    "debilitation",
)

CANONICAL_LAMP_HOUSES: Tuple[int, ...] = (1, 7, 9)
CANONICAL_PAKKA_AAYU: Dict[str, int] = {
    "Jupiter": 16,
    "Sun": 22,
    "Moon": 24,
    "Venus": 25,
    "Mars": 28,
    "Mercury": 34,
    "Saturn": 36,
    "Rahu": 42,
    "Ketu": 48,
}
CANONICAL_CYCLE_35YR: Tuple[Tuple[int, int, str], ...] = (
    (1, 6, "Saturn"),
    (7, 12, "Rahu"),
    (13, 15, "Ketu"),
    (16, 21, "Jupiter"),
    (22, 23, "Sun"),
    (24, 24, "Moon"),
    (25, 27, "Venus"),
    (28, 33, "Mars"),
    (34, 35, "Mercury"),
)
CANONICAL_PAKKA_GHAR: Dict[str, int] = {
    "Sun": 1,
    "Jupiter": 2,
    "Mars": 3,
    "Moon": 4,
    "Venus": 7,
    "Saturn": 10,
    "Rahu": 12,
    "Ketu": 6,
    "Mercury": 7,
}
CANONICAL_EXALTATION: Dict[str, List[int]] = {
    "Sun": [1], "Moon": [2], "Mars": [10], "Mercury": [6],
    "Jupiter": [4], "Venus": [12], "Saturn": [7], "Rahu": [3, 6], "Ketu": [9, 12],
}
CANONICAL_DEBILITATION: Dict[str, List[int]] = {
    "Sun": [7], "Moon": [8], "Mars": [4], "Mercury": [12],
    "Jupiter": [10], "Venus": [6], "Saturn": [1], "Rahu": [9, 12], "Ketu": [3, 6],
}


def load_reference_tables(repo_root: Path) -> Optional[Dict[str, Any]]:
    """Loads requirements/10-reference-dataset/lalkitab_reference_tables.yaml if present."""
    path = Path(repo_root) / "requirements" / "10-reference-dataset" / "lalkitab_reference_tables.yaml"
    if not path.is_file():
        return None
    doc = yaml.safe_load(path.read_text(encoding="utf-8")) or {}
    return dict(doc.get("matrices") or {})


def validate_reference_data_alignment(repo_root: Path) -> List[str]:
    """Validates SSOT lalkitab_reference_tables.yaml matrices against canonical Goswami 1952 constants."""
    matrices = load_reference_tables(repo_root)
    if matrices is None:
        return []
    errs: List[str] = []
    if tuple(matrices.get("chirag_houses") or ()) != CANONICAL_LAMP_HOUSES:
        errs.append(f"Reference drift: chirag_houses={matrices.get('chirag_houses')!r} != {list(CANONICAL_LAMP_HOUSES)!r}")
    for key in ("planet_effective_ages", "bhagyodaya_ages"):
        if dict(matrices.get(key) or {}) != CANONICAL_PAKKA_AAYU:
            errs.append(f"Reference drift: {key} differs from canonical Pakka Aayu ages")
    raw_cycle = matrices.get("cycle_35_year_ranges") or ()
    norm_cycle = tuple(
        (int(row[0]), int(row[1]), str(row[2])) if isinstance(row, (list, tuple)) else (int(row["start"]), int(row["end"]), str(row["planet"]))
        for row in raw_cycle
    )
    if norm_cycle != CANONICAL_CYCLE_35YR:
        errs.append(f"Reference drift: cycle_35_year_ranges differs from canonical 35-year sequence")
    if dict(matrices.get("planet_pakka_ghar") or {}) != CANONICAL_PAKKA_GHAR:
        errs.append("Reference drift: planet_pakka_ghar differs from canonical Pakka Ghar table")
    for key, expected in (("exaltation", CANONICAL_EXALTATION), ("debilitation", CANONICAL_DEBILITATION)):
        if dict(matrices.get(key) or {}) != expected:
            errs.append(f"Reference drift: {key} differs from canonical Goswami 1952 table")
    return errs


def _parse_int_list(raw: str) -> List[int]:
    text = str(raw).strip()
    if not text:
        return []
    if text.startswith("["):
        parsed = json.loads(text)
        return [int(x) for x in parsed]
    return [int(part.strip()) for part in text.split(",") if part.strip()]


def _parse_cycle_rows(raw_cycle: Any) -> Tuple[Tuple[int, int, str], ...]:
    return tuple(
        (int(row[0]), int(row[1]), str(row[2]))
        if isinstance(row, (list, tuple))
        else (int(row["start"]), int(row["end"]), str(row.get("planet") or row["ruler"]))
        for row in (raw_cycle or ())
    )


def _xlsx_data_rows(sheets: Dict[str, List[List[str]]], name: str) -> List[List[str]]:
    rows = sheets.get(name) or []
    return rows[1:] if len(rows) > 1 else []


def _parse_xlsx_kv_ints(rows: List[List[str]]) -> Dict[str, int]:
    return {str(r[0]).strip(): int(r[1]) for r in rows if len(r) >= 2 and str(r[0]).strip()}


def _parse_xlsx_kv_int_lists(rows: List[List[str]]) -> Dict[str, List[int]]:
    return {str(r[0]).strip(): _parse_int_list(r[1]) for r in rows if len(r) >= 2 and str(r[0]).strip()}


def _parse_xlsx_houses(rows: List[List[str]]) -> Tuple[int, ...]:
    houses: List[int] = []
    for row in rows:
        if not row or not str(row[0]).strip():
            continue
        houses.extend(_parse_int_list(row[0]))
    return tuple(houses)


def _parse_xlsx_cycle(rows: List[List[str]]) -> Tuple[Tuple[int, int, str], ...]:
    return tuple(
        (int(r[0]), int(r[1]), str(r[2]).strip())
        for r in rows
        if len(r) >= 3 and str(r[0]).strip()
    )


def _available_matrix_keys(sheets: Dict[str, List[List[str]]]) -> set[str]:
    keys = set(sheets.keys()) - {"README_Metadata"}
    meta_rows = sheets.get("README_Metadata") or []
    if len(meta_rows) > 1 and "matrix_key" in meta_rows[0]:
        col_idx = meta_rows[0].index("matrix_key")
        for row in meta_rows[1:]:
            if col_idx < len(row) and row[col_idx].strip():
                keys.add(row[col_idx].strip())
    return keys


def validate_reference_xlsx_alignment(
    xlsx_path: Optional[Path] = None,
    repo_root: Optional[Path] = None,
) -> List[str]:
    """Validate design-time Lal Kitab .xlsx workbook against canonical Goswami 1952 tables (and YAML if repo_root given)."""
    target = Path(xlsx_path) if xlsx_path is not None else DEFAULT_REF_XLSX_PATH
    if not target.is_file():
        return [f"Reference XLSX missing: {target}"]
    try:
        sheets = read_xlsx(target)
    except (zipfile.BadZipFile, OSError, ValueError, KeyError) as exc:
        return [f"Reference XLSX unreadable ({target}): {exc}"]

    errs: List[str] = []
    missing_tables = [name for name in REQUIRED_XLSX_TABLES if name not in sheets]
    for name in missing_tables:
        errs.append(f"Reference XLSX missing required sheet: {name}")
    if missing_tables:
        return errs

    parsed_tables: Dict[str, Any] = {}
    try:
        parsed_tables["chirag_houses"] = _parse_xlsx_houses(_xlsx_data_rows(sheets, "chirag_houses"))
        if parsed_tables["chirag_houses"] != CANONICAL_LAMP_HOUSES:
            errs.append(
                f"XLSX reference drift: chirag_houses={list(parsed_tables['chirag_houses'])!r} != {list(CANONICAL_LAMP_HOUSES)!r}"
            )
        for key in ("planet_effective_ages", "bhagyodaya_ages"):
            parsed_tables[key] = _parse_xlsx_kv_ints(_xlsx_data_rows(sheets, key))
            if parsed_tables[key] != CANONICAL_PAKKA_AAYU:
                errs.append(f"XLSX reference drift: {key} differs from canonical Pakka Aayu ages")
        parsed_tables["cycle_35_year_ranges"] = _parse_xlsx_cycle(_xlsx_data_rows(sheets, "cycle_35_year_ranges"))
        if parsed_tables["cycle_35_year_ranges"] != CANONICAL_CYCLE_35YR:
            errs.append("XLSX reference drift: cycle_35_year_ranges differs from canonical 35-year sequence")
        parsed_tables["planet_pakka_ghar"] = _parse_xlsx_kv_ints(_xlsx_data_rows(sheets, "planet_pakka_ghar"))
        if parsed_tables["planet_pakka_ghar"] != CANONICAL_PAKKA_GHAR:
            errs.append("XLSX reference drift: planet_pakka_ghar differs from canonical Pakka Ghar table")
        for key, expected in (("exaltation", CANONICAL_EXALTATION), ("debilitation", CANONICAL_DEBILITATION)):
            parsed_tables[key] = _parse_xlsx_kv_int_lists(_xlsx_data_rows(sheets, key))
            if parsed_tables[key] != expected:
                errs.append(f"XLSX reference drift: {key} differs from canonical Goswami 1952 table")
    except (ValueError, json.JSONDecodeError) as exc:
        errs.append(f"XLSX reference parse error: {exc}")
        return errs

    if repo_root is not None:
        yaml_matrices = load_reference_tables(repo_root)
        if yaml_matrices is not None:
            present_keys = _available_matrix_keys(sheets)
            for key in yaml_matrices.keys():
                if str(key) not in present_keys:
                    errs.append(f"XLSX reference missing matrix key from YAML: {key}")
            if "chirag_houses" in yaml_matrices and tuple(yaml_matrices["chirag_houses"] or ()) != parsed_tables["chirag_houses"]:
                errs.append("XLSX vs YAML drift: chirag_houses mismatch")
            for key in ("planet_effective_ages", "bhagyodaya_ages", "planet_pakka_ghar"):
                if key in yaml_matrices and dict(yaml_matrices[key] or {}) != parsed_tables[key]:
                    errs.append(f"XLSX vs YAML drift: {key} mismatch")
            if "cycle_35_year_ranges" in yaml_matrices and _parse_cycle_rows(yaml_matrices["cycle_35_year_ranges"]) != parsed_tables["cycle_35_year_ranges"]:
                errs.append("XLSX vs YAML drift: cycle_35_year_ranges mismatch")
            for key in ("exaltation", "debilitation"):
                if key in yaml_matrices and dict(yaml_matrices[key] or {}) != parsed_tables[key]:
                    errs.append(f"XLSX vs YAML drift: {key} mismatch")

    return errs
