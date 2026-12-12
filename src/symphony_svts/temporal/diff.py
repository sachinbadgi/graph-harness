"""Cross-epoch structural/quality-rule diff and data-quality discrepancy tracking."""

from typing import Any, Dict, List, Set
import networkx as nx


def _extract_fields(g_how: nx.DiGraph) -> Set[str]:
    fields: Set[str] = set()
    for _, d in g_how.nodes(data=True):
        fields.update(str(f) for f in (d.get("fields") or []))
        for fld in (d.get("form") or {}).get("fields") or []:
            if isinstance(fld, dict) and (fld.get("name") or fld.get("label")):
                fields.add(str(fld.get("name") or fld.get("label")))
    return fields


def diff_epoch_constraints(
    g_what_old: nx.DiGraph,
    g_how_old: nx.DiGraph,
    g_what_new: nx.DiGraph,
    g_how_new: nx.DiGraph,
) -> Dict[str, Any]:
    """Computes added/removed/changed Rules and added/deprecated How fields across epochs."""
    old_rules = {n: d for n, d in g_what_old.nodes(data=True) if d.get("type") == "Rule"}
    new_rules = {n: d for n, d in g_what_new.nodes(data=True) if d.get("type") == "Rule"}
    changed = []
    for rid in sorted(old_rules.keys() & new_rules.keys()):
        o, nw = old_rules[rid], new_rules[rid]
        if any(o.get(k) != nw.get(k) for k in ("op", "min", "max", "allowed")):
            changed.append({
                "id": rid,
                "field": nw.get("field") or o.get("field"),
                "old_min": o.get("min"),
                "new_min": nw.get("min"),
                "old_max": o.get("max"),
                "new_max": nw.get("max"),
            })
    f_old, f_new = _extract_fields(g_how_old), _extract_fields(g_how_new)
    return {
        "added_rules": sorted(new_rules.keys() - old_rules.keys()),
        "removed_rules": sorted(old_rules.keys() - new_rules.keys()),
        "changed_rules": changed,
        "added_fields": sorted(f_new - f_old),
        "deprecated_fields": sorted(f_old - f_new),
    }


def _passes_rule(val: Any, rule: Dict[str, Any]) -> bool:
    op = rule.get("op")
    if op == "non_empty":
        return val is not None and str(val).strip() != ""
    if val is None:
        return False
    if op == "<=" and "max" in rule:
        return float(val) <= float(rule["max"])
    if op == ">=" and "min" in rule:
        return float(val) >= float(rule["min"])
    if op == "in" and "allowed" in rule:
        return val in rule["allowed"]
    return True


def bucketize_quality_discrepancies(
    records: List[Dict[str, Any]],
    target_rules: List[Dict[str, Any]],
) -> Dict[str, Any]:
    """Classifies legacy records against target quality rules into discrepancy buckets per epoch."""
    buckets = {"quarantined": 0, "coerced": 0, "defaulted": 0, "orphaned": 0}
    by_epoch: Dict[str, Dict[str, int]] = {}
    passed = 0
    for rec in records:
        epoch = str(rec.get("when_id") or "default")
        ep = by_epoch.setdefault(epoch, {"passed": 0, "quarantined": 0, "coerced": 0, "defaulted": 0, "orphaned": 0})
        if rec.get("_orphan"):
            buckets["orphaned"] += 1
            ep["orphaned"] += 1
            continue
        ok = True
        for rule in target_rules:
            if not _passes_rule(rec.get(rule.get("field", "")), rule):
                ok = False
                bname = str(rule.get("on_mismatch") or "quarantined")
                if bname not in buckets:
                    bname = "quarantined"
                buckets[bname] += 1
                ep[bname] += 1
        if ok:
            passed += 1
            ep["passed"] += 1
    return {"total": len(records), "passed": passed, "buckets": buckets, "by_epoch": by_epoch}
