"""Zero-runtime design-time advisors and rule-tightening governance."""

from __future__ import annotations

from collections.abc import Iterable, Mapping
from importlib.metadata import entry_points
import inspect
from pathlib import Path
from typing import Any, Dict, List, Optional, Protocol, Tuple, runtime_checkable

from symphony_svts.schema import DomainSpec

DESIGN_ENTRY_POINT_GROUP = "symphony_svts.design"


@runtime_checkable
class DesignAdvisor(Protocol):
    """Protocol implemented by opt-in design-time advisors."""

    def guide(self, spec: DomainSpec) -> List[str]:
        """Return advisory recommendations for the given spec."""

    def check(self, spec: DomainSpec, root: Optional[Path] = None) -> List[str]:
        """Return design-time finding messages for the given spec."""


def resolve_plugin_bindings(spec: DomainSpec, plugin_name: str) -> Dict[str, str]:
    """Read ``spec.params['design'][f'{plugin_name}_bindings']`` as a string map."""
    design = spec.params.get("design")
    if not isinstance(design, Mapping):
        return {}
    raw = design.get(f"{plugin_name}_bindings")
    if not isinstance(raw, Mapping):
        return {}
    return {str(k): str(v) for k, v in raw.items()}


def _is_number(val: Any) -> bool:
    return isinstance(val, (int, float)) and not isinstance(val, bool)


def _extract_rule_bounds(
    node: Mapping[str, Any], params: Mapping[str, Any]
) -> Tuple[Optional[str], Optional[float], Optional[float]]:
    constraint = node.get("constraint") if isinstance(node.get("constraint"), Mapping) else {}
    field = constraint.get("field") or node.get("field")
    c_min = constraint.get("min")
    c_max = constraint.get("max")
    op = node.get("op")
    if c_min is None and op == ">=":
        val = node.get("value")
        c_min = val if _is_number(val) else params.get(node.get("param") or f"{field}_min")
    if c_max is None and op == "<=":
        val = node.get("value")
        c_max = val if _is_number(val) else params.get(node.get("param") or f"{field}_max")
    return (
        str(field) if field is not None else None,
        float(c_min) if _is_number(c_min) else None,
        float(c_max) if _is_number(c_max) else None,
    )


def check_rule_tightens(spec: DomainSpec) -> List[str]:
    """Verify ``Rule.tightens`` monotonicity (Standard <= Global <= Jurisdiction).

    For ``>=`` bounds, child ``min`` must be ``>=`` parent ``min``.
    For ``<=`` bounds, child ``max`` must be ``<=`` parent ``max``.
    """
    nodes_by_id = {n["id"]: n for n in spec.nodes if "id" in n}
    findings: List[str] = []
    for node in spec.nodes:
        raw_parents = node.get("tightens")
        if not raw_parents:
            continue
        cid = node.get("id", "<unknown>")
        parents = [raw_parents] if isinstance(raw_parents, str) else list(raw_parents)
        c_field, c_min, c_max = _extract_rule_bounds(node, spec.params)
        for pid in parents:
            parent = nodes_by_id.get(pid)
            if parent is None:
                findings.append(f"Rule {cid!r} tightens unknown parent rule {pid!r}")
                continue
            p_field, p_min, p_max = _extract_rule_bounds(parent, spec.params)
            if c_field and p_field and c_field != p_field:
                findings.append(
                    f"Rule {cid!r} tightens {pid!r} on mismatched field {c_field!r} != {p_field!r}"
                )
                continue
            label = c_field or p_field or "value"
            if c_min is not None and p_min is not None and c_min < p_min:
                findings.append(
                    f"Rule {cid!r} relaxes parent {pid!r} min ({label}): {c_min} < {p_min}"
                )
            if c_max is not None and p_max is not None and c_max > p_max:
                findings.append(
                    f"Rule {cid!r} relaxes parent {pid!r} max ({label}): {c_max} > {p_max}"
                )
    return findings


def load_design_advisors(names: Iterable[str] = ()) -> List[Any]:
    """Load explicitly named ``symphony_svts.design`` entry points with offline fallback."""
    requested = list(dict.fromkeys(names))
    if not requested:
        return []
    try:
        available = {ep.name: ep for ep in entry_points(group=DESIGN_ENTRY_POINT_GROUP)}
    except Exception:
        return []
    loaded: List[Any] = []
    for name in requested:
        ep = available.get(name)
        if ep is None:
            continue
        try:
            obj = ep.load()
            has_api = callable(getattr(obj, "check", None)) and callable(getattr(obj, "guide", None))
            if inspect.isclass(obj) or (callable(obj) and not has_api):
                obj = obj()
        except Exception:
            continue
        loaded.append(obj)
    return loaded


def run_design_check(
    spec: DomainSpec,
    advisor_names: Iterable[str] = (),
    root: Optional[Path] = None,
) -> List[str]:
    """Run built-in ``check_rule_tightens`` plus explicitly requested design advisors."""
    findings = check_rule_tightens(spec)
    root_path = Path(root) if root is not None else None
    for advisor in load_design_advisors(advisor_names):
        findings.extend(advisor.check(spec, root=root_path))
    return findings


__all__ = [
    "DESIGN_ENTRY_POINT_GROUP",
    "DesignAdvisor",
    "check_rule_tightens",
    "load_design_advisors",
    "resolve_plugin_bindings",
    "run_design_check",
]
