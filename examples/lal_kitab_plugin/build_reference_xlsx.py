#!/usr/bin/env python3
"""Design-time builder for the Lal Kitab 1952 Excel (.xlsx) reference workbook.

Reads all matrices from lal-kitab-v4/requirements/10-reference-dataset/lalkitab_reference_tables.yaml
(falling back to canonical Goswami 1952 constants if the YAML path is omitted or unavailable)
and writes examples/lal_kitab_plugin/data/lal_kitab_reference_tables.xlsx using stdlib OpenXML.
"""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path
from typing import Any, Dict, List, Optional, Set, Tuple

import yaml

_SRC_DIR = Path(__file__).resolve().parent / "src"
if str(_SRC_DIR) not in sys.path:
    sys.path.insert(0, str(_SRC_DIR))

from lal_kitab_plugin.reference_data import (  # noqa: E402
    CANONICAL_CYCLE_35YR,
    CANONICAL_DEBILITATION,
    CANONICAL_EXALTATION,
    CANONICAL_LAMP_HOUSES,
    CANONICAL_PAKKA_AAYU,
    CANONICAL_PAKKA_GHAR,
    DEFAULT_REF_XLSX_PATH,
)
from lal_kitab_plugin.xlsx_io import sanitize_sheet_name, write_xlsx  # noqa: E402

DEFAULT_SOURCE_YAML = Path(
    "/Users/sachinbadgi/code/lal-kitab-v4/requirements/10-reference-dataset/lalkitab_reference_tables.yaml"
)


def _canonical_fallback_matrices() -> Tuple[Dict[str, Any], str]:
    return (
        {
            "chirag_houses": list(CANONICAL_LAMP_HOUSES),
            "planet_effective_ages": dict(CANONICAL_PAKKA_AAYU),
            "bhagyodaya_ages": dict(CANONICAL_PAKKA_AAYU),
            "cycle_35_year_ranges": [list(row) for row in CANONICAL_CYCLE_35YR],
            "planet_pakka_ghar": dict(CANONICAL_PAKKA_GHAR),
            "exaltation": {k: list(v) for k, v in CANONICAL_EXALTATION.items()},
            "debilitation": {k: list(v) for k, v in CANONICAL_DEBILITATION.items()},
        },
        "LK-REF-DATASET-CANONICAL-FALLBACK",
    )


def _cell_value(val: Any) -> Any:
    if val is None or isinstance(val, (bool, int, float, str)):
        return val
    if isinstance(val, (list, tuple)):
        if all(isinstance(x, (bool, int, float, str)) for x in val):
            return ", ".join(str(x) for x in val)
        return json.dumps(val, ensure_ascii=False, sort_keys=True)
    return json.dumps(val, ensure_ascii=False, sort_keys=True)


def _flatten_matrix(matrix_key: str, value: Any) -> List[List[Any]]:
    if matrix_key == "cycle_35_year_ranges" and isinstance(value, list):
        rows: List[List[Any]] = [["start_age", "end_age", "ruler"]]
        for item in value:
            if isinstance(item, (list, tuple)) and len(item) >= 3:
                rows.append([int(item[0]), int(item[1]), str(item[2])])
            elif isinstance(item, dict):
                rows.append([item.get("start"), item.get("end"), item.get("planet") or item.get("ruler")])
        return rows
    if matrix_key == "planet_effective_ages" and isinstance(value, dict):
        return [["planet", "pakka_aayu_age"], *[[k, v] for k, v in value.items()]]
    if matrix_key == "bhagyodaya_ages" and isinstance(value, dict):
        return [["planet", "bhagyodaya_age"], *[[k, v] for k, v in value.items()]]
    if matrix_key == "maturity_age_pattern" and isinstance(value, dict):
        return [["planet", "maturity_age"], *[[k, v] for k, v in value.items()]]
    if matrix_key == "planet_pakka_ghar" and isinstance(value, dict):
        return [["planet", "house"], *[[k, v] for k, v in value.items()]]
    if matrix_key in ("exaltation", "debilitation") and isinstance(value, dict):
        return [["planet", "houses"], *[[k, _cell_value(v)] for k, v in value.items()]]

    if isinstance(value, list):
        if not value:
            return [["value"]]
        if all(isinstance(item, dict) for item in value):
            cols: List[str] = []
            for item in value:
                for col in item.keys():
                    if col not in cols:
                        cols.append(str(col))
            return [cols, *[[_cell_value(item.get(col)) for col in cols] for item in value]]
        if all(isinstance(item, (list, tuple)) for item in value):
            width = max(len(item) for item in value)
            headers = [f"col_{i}" for i in range(1, width + 1)]
            return [
                headers,
                *[[_cell_value(item[i]) if i < len(item) else "" for i in range(width)] for item in value],
            ]
        header = "house" if matrix_key.endswith("_houses") else "value"
        return [[header], *[[_cell_value(item)] for item in value]]

    if isinstance(value, dict):
        if not value:
            return [["key", "value"]]
        # 3-level nested mapping (e.g., dual_results_all_planets: planet -> house -> {benefic, malefic})
        if all(
            isinstance(v, dict) and v and all(isinstance(sv, dict) for sv in v.values())
            for v in value.values()
        ):
            cols = []
            for outer_v in value.values():
                for inner_v in outer_v.values():
                    for leaf_k in inner_v.keys():
                        if str(leaf_k) not in cols:
                            cols.append(str(leaf_k))
            rows = [["key", "subkey", *cols]]
            for outer_k, outer_v in value.items():
                for inner_k, inner_v in outer_v.items():
                    rows.append([str(outer_k), str(inner_k), *[_cell_value(inner_v.get(c)) for c in cols]])
            return rows
        # 2-level nested mapping (e.g., planet_periods, natural_relationships, domain_house_map)
        if all(isinstance(v, dict) for v in value.values()):
            cols = []
            for sub in value.values():
                for sub_k in sub.keys():
                    if str(sub_k) not in cols:
                        cols.append(str(sub_k))
            rows = [["key", *cols]]
            for k, sub in value.items():
                rows.append([str(k), *[_cell_value(sub.get(c)) for c in cols]])
            return rows
        return [["key", "value"], *[[str(k), _cell_value(v)] for k, v in value.items()]]

    return [["key", "value"], [matrix_key, _cell_value(value)]]


def build_reference_sheets(source_yaml: Optional[Path] = DEFAULT_SOURCE_YAML) -> Dict[str, List[List[Any]]]:
    """Load matrices from YAML (or canonical fallback) and construct workbook sheets."""
    if source_yaml is not None and Path(source_yaml).is_file():
        doc = yaml.safe_load(Path(source_yaml).read_text(encoding="utf-8")) or {}
        matrices: Dict[str, Any] = dict(doc.get("matrices") or {})
        req_id = str(doc.get("requirement_id") or "LK-REF-DATASET-MASTER")
        source_label = str(Path(source_yaml))
    else:
        matrices, req_id = _canonical_fallback_matrices()
        source_label = "canonical_constants"

    used_names: Set[str] = {"README_Metadata"}
    metadata_rows: List[List[Any]] = [
        ["sheet_name", "matrix_key", "row_count", "source_requirement_id", "table_type", "source"]
    ]
    data_sheets: Dict[str, List[List[Any]]] = {}

    for matrix_key, matrix_val in matrices.items():
        sheet_name = sanitize_sheet_name(str(matrix_key), used_names)
        table_rows = _flatten_matrix(str(matrix_key), matrix_val)
        data_row_count = max(len(table_rows) - 1, 0)
        metadata_rows.append(
            [sheet_name, str(matrix_key), data_row_count, req_id, type(matrix_val).__name__, source_label]
        )
        data_sheets[sheet_name] = table_rows

    return {"README_Metadata": metadata_rows, **data_sheets}


def build_reference_xlsx(
    output_path: Path = DEFAULT_REF_XLSX_PATH,
    source_yaml: Optional[Path] = DEFAULT_SOURCE_YAML,
) -> Path:
    """Build and atomically write the Lal Kitab reference-data Excel workbook."""
    sheets = build_reference_sheets(source_yaml=source_yaml)
    return write_xlsx(Path(output_path), sheets)


def main(argv: Optional[List[str]] = None) -> int:
    parser = argparse.ArgumentParser(description="Build Lal Kitab 1952 reference-data .xlsx workbook")
    parser.add_argument(
        "--source",
        type=Path,
        default=DEFAULT_SOURCE_YAML if DEFAULT_SOURCE_YAML.is_file() else None,
        help="Path to lalkitab_reference_tables.yaml (defaults to sibling lal-kitab-v4 repo; falls back to canonical constants)",
    )
    parser.add_argument(
        "--output",
        type=Path,
        default=DEFAULT_REF_XLSX_PATH,
        help="Output .xlsx path",
    )
    args = parser.parse_args(argv)
    out = build_reference_xlsx(output_path=args.output, source_yaml=args.source)
    sheets = build_reference_sheets(source_yaml=args.source)
    matrix_count = len(sheets) - 1
    print(f"Wrote {out} ({out.stat().st_size} bytes, {len(sheets)} sheets, {matrix_count} matrices)")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
