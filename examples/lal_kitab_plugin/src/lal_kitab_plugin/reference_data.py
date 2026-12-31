"""SSOT reference-data adapter for Lal Kitab 1952 (validates lalkitab_reference_tables.yaml & lk_constants)."""

from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple
import yaml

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
