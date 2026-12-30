"""Decoupled Maharashtra MLRC/MTAL/7-12 design-time advisor plugin for SYMPHONY-SVTS."""

from __future__ import annotations

from dataclasses import dataclass
from decimal import Decimal, InvalidOperation
import json
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple

DECIMAL_FIELDS: Dict[str, Tuple[str, bool]] = {
    # field_name: (canonical_op, strictly_positive)
    "rural_area_gunthas": (">=", True),
    "urban_area_gunthas": (">=", True),
    "public_notice_days_elapsed": (">=", False),
    "months_since_deed_execution": ("<=", False),
}

_OP_BOUND_KEY: Dict[str, str] = {
    ">=": "min",
    "<=": "max",
}

_DEFAULT_SNAPSHOT_NAME = "pune_sangli_kg_snapshot.json"


def _to_decimal(value: Any) -> Optional[Decimal]:
    """Parses a numeric value into a finite Decimal, rejecting booleans and non-finite floats."""
    if value is None or isinstance(value, bool):
        return None
    if isinstance(value, Decimal):
        return value if value.is_finite() else None
    if isinstance(value, (int, float)):
        try:
            d = Decimal(str(value))
        except InvalidOperation:
            return None
        return d if d.is_finite() else None
    if isinstance(value, str):
        raw = value.strip()
        if not raw:
            return None
        try:
            d = Decimal(raw)
        except InvalidOperation:
            return None
        return d if d.is_finite() else None
    return None


def _get_rule_bound(node: Dict[str, Any], op: str) -> Any:
    """Returns the bound value (min/max) for a rule node, checking constraint fallback."""
    key = _OP_BOUND_KEY.get(op)
    if not key:
        return None
    if key in node:
        return node[key]
    constraint = node.get("constraint")
    if isinstance(constraint, dict) and key in constraint:
        return constraint[key]
    return None


def _check_decimal_invariants(node: Dict[str, Any]) -> List[str]:
    """Validates Decimal/numeric invariants on Maharashtra MLRC/MTAL statutory fields."""
    errors: List[str] = []
    field = node.get("field")
    if field not in DECIMAL_FIELDS:
        return errors

    nid = node.get("id", "<unnamed>")
    expected_op, strictly_positive = DECIMAL_FIELDS[field]
    op = node.get("op")
    if op is not None and op not in _OP_BOUND_KEY:
        errors.append(
            f"Rule '{nid}' on '{field}' must use a numeric comparison op ('>=' or '<='), got {op!r}."
        )
        return errors

    bound_key = _OP_BOUND_KEY.get(op or expected_op, "min")
    raw_bound = _get_rule_bound(node, op or expected_op)
    if raw_bound is None:
        return errors

    dec = _to_decimal(raw_bound)
    if dec is None:
        errors.append(
            f"Rule '{nid}' on '{field}' has non-Decimal/non-finite {bound_key}={raw_bound!r}."
        )
        return errors

    if strictly_positive and dec <= Decimal("0"):
        errors.append(
            f"Rule '{nid}' on '{field}' requires strictly positive Decimal {bound_key} > 0, got {dec}."
        )
    elif not strictly_positive and dec < Decimal("0"):
        errors.append(
            f"Rule '{nid}' on '{field}' requires non-negative Decimal {bound_key} >= 0, got {dec}."
        )
    return errors


def _check_rule_tightens(
    node: Dict[str, Any], nodes_by_id: Dict[str, Dict[str, Any]]
) -> List[str]:
    """Enforces Rule.tightens monotonicity: >= child min >= parent min; <= child max <= parent max."""
    parent_id = node.get("tightens")
    if not parent_id:
        return []

    nid = node.get("id", "<unnamed>")
    parent = nodes_by_id.get(parent_id)
    if parent is None:
        return [f"Rule '{nid}' tightens unknown parent rule '{parent_id}'."]

    # Cycle detection along tightens chain.
    seen = {nid}
    cursor: Optional[Dict[str, Any]] = parent
    while cursor is not None:
        cid = cursor.get("id")
        if cid in seen:
            return [f"Rule '{nid}' forms a cyclic tightens chain involving '{cid}'."]
        if cid:
            seen.add(cid)
        next_id = cursor.get("tightens")
        cursor = nodes_by_id.get(next_id) if next_id else None

    errors: List[str] = []
    child_field = node.get("field")
    parent_field = parent.get("field")
    if child_field and parent_field and child_field != parent_field:
        errors.append(
            f"Rule '{nid}' tightens '{parent_id}' with mismatched field: "
            f"'{child_field}' != '{parent_field}'."
        )
        return errors

    child_op = node.get("op")
    parent_op = parent.get("op")
    if child_op and parent_op and child_op != parent_op:
        errors.append(
            f"Rule '{nid}' tightens '{parent_id}' with mismatched op: "
            f"{child_op!r} != {parent_op!r}."
        )
        return errors

    op = child_op or parent_op
    if op not in _OP_BOUND_KEY:
        return errors

    child_dec = _to_decimal(_get_rule_bound(node, op))
    parent_dec = _to_decimal(_get_rule_bound(parent, op))
    if child_dec is None or parent_dec is None:
        errors.append(
            f"Rule '{nid}' tightens '{parent_id}' on '{child_field or parent_field}' "
            f"with non-numeric bound for op {op!r}."
        )
        return errors

    field_label = child_field or parent_field or "<field>"
    if op == ">=" and child_dec < parent_dec:
        errors.append(
            f"Rule '{nid}' violates monotonicity: tightens '{parent_id}' on '{field_label}' "
            f"with min={child_dec} < parent min={parent_dec}."
        )
    elif op == "<=" and child_dec > parent_dec:
        errors.append(
            f"Rule '{nid}' violates monotonicity: tightens '{parent_id}' on '{field_label}' "
            f"with max={child_dec} > parent max={parent_dec}."
        )
    return errors


def _load_optional_corpus(corpus_path: Optional[str | Path]) -> Optional[Dict[str, Any]]:
    """Loads an optional KG snapshot JSON if present; returns None offline without crashing."""
    if not corpus_path:
        return None
    p = Path(corpus_path)
    if p.is_dir():
        p = p / _DEFAULT_SNAPSHOT_NAME
    if not p.is_file():
        return None
    try:
        data = json.loads(p.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None
    return data if isinstance(data, dict) else None


def _check_corpus_alignment(
    spec: Any, corpus: Dict[str, Any]
) -> List[str]:
    """Performs lightweight offline alignment check against an optional KG snapshot."""
    known_ids = {
        n.get("id")
        for n in corpus.get("nodes", [])
        if isinstance(n, dict) and n.get("id")
    }
    if not known_ids:
        return []
    errors: List[str] = []
    for node in getattr(spec, "nodes", []):
        if not isinstance(node, dict):
            continue
        kg_ref = node.get("kg_ref")
        if kg_ref and kg_ref not in known_ids:
            errors.append(
                f"Rule '{node.get('id', '<unnamed>')}' references unknown corpus kg_ref '{kg_ref}'."
            )
    return errors


def check_property_spec(
    spec: Any, corpus_path: Optional[str | Path] = None
) -> List[str]:
    """Validates Maharashtra MLRC/MTAL/7-12 title rules and Rule.tightens monotonicity.

    Works fully offline: if ``corpus_path`` is omitted or points to a missing/unreadable
    snapshot JSON, corpus validation is skipped cleanly with zero crashes.
    """
    nodes = [n for n in getattr(spec, "nodes", []) if isinstance(n, dict)]
    nodes_by_id = {n["id"]: n for n in nodes if n.get("id")}
    errors: List[str] = []

    for node in nodes:
        if node.get("type") != "Rule":
            continue
        errors.extend(_check_decimal_invariants(node))
        errors.extend(_check_rule_tightens(node, nodes_by_id))

    corpus = _load_optional_corpus(corpus_path)
    if corpus is not None:
        errors.extend(_check_corpus_alignment(spec, corpus))

    return errors


def guide_property_spec(spec: Any) -> List[str]:
    """Returns authoring guidance hints for Maharashtra MLRC/MTAL/7-12 specifications."""
    nodes = [n for n in getattr(spec, "nodes", []) if isinstance(n, dict)]
    rules = [n for n in nodes if n.get("type") == "Rule"]
    rule_fields = {r.get("field") for r in rules if r.get("field")}
    standards = {str(n.get("standard", "")) for n in nodes if n.get("standard")}
    hints: List[str] = []

    missing_fields = [f for f in DECIMAL_FIELDS if f not in rule_fields]
    if missing_fields:
        hints.append(
            "Consider materializing concrete Decimal Rule nodes for: "
            + ", ".join(missing_fields)
            + "."
        )

    if rules and not any(r.get("tightens") for r in rules):
        hints.append(
            "Use Rule.tightens on local/jurisdiction overrides so Standard <= Global <= Jurisdiction "
            "monotonicity is enforced at design-check time."
        )

    recommended_standards = (
        ("MTAL_1948_SEC63", "MTAL Sec. 63 agricultural-buyer eligibility"),
        ("FRAGMENTATION_ACT_1947", "Bombay Prevention of Fragmentation Act minimum area"),
        ("CEILING_ACT_1961", "Maharashtra Agricultural Lands Ceiling Act cap"),
        ("HINDU_SUCCESSION_2005", "All coparcener consent / 7-12 title chain"),
    )
    for code, desc in recommended_standards:
        if not any(code in s for s in standards):
            hints.append(f"Missing standard tag '{code}' ({desc}).")

    return hints


@dataclass(frozen=True)
class PropertySearchAdvisor:
    """DesignAdvisor-compatible wrapper for the property_search plugin."""

    name: str = "property_search"

    def guide(self, spec: Any) -> List[str]:
        return guide_property_spec(spec)

    def check(self, spec: Any, root: Optional[str | Path] = None) -> List[str]:
        return check_property_spec(spec, corpus_path=root)


def register_property_advisor() -> PropertySearchAdvisor:
    """Entry-point factory for ``symphony_svts.design``."""
    return PropertySearchAdvisor()


__all__ = [
    "DECIMAL_FIELDS",
    "PropertySearchAdvisor",
    "check_property_spec",
    "guide_property_spec",
    "register_property_advisor",
]
