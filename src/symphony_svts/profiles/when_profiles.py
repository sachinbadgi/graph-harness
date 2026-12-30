"""Default composable When lifecycle profiles, SoD expansion, and temporal DAG validation."""

from __future__ import annotations

import copy
from pathlib import Path
from typing import Any, Dict, List, Mapping, Optional

from symphony_svts.graph import CycleDetectedError, build_kg
from symphony_svts.profiles.how_profiles import expand_how_profiles
from symphony_svts.schema import DomainSpec, read_yaml

DEFAULT_WHEN_PROFILES_PATH = Path(__file__).resolve().parents[3] / "standards" / "profiles" / "when.yaml"


def load_when_profiles(path: Optional[Path] = None) -> Dict[str, Dict[str, Any]]:
    raw = read_yaml(path or DEFAULT_WHEN_PROFILES_PATH)
    return dict(raw.get("lifecycles") or {})


def validate_temporal_dag(temporal: Mapping[str, Any]) -> Dict[str, Any]:
    """Validates a monotonic temporal epoch DAG and its default_epoch / after references."""
    epochs = dict(temporal.get("epochs") or {})
    default_epoch = temporal.get("default_epoch")
    if default_epoch is not None and default_epoch not in epochs:
        raise ValueError(f"default_epoch {default_epoch!r} not in epochs")
    edges: List[Dict[str, Any]] = []
    for eid, meta in epochs.items():
        after = meta.get("after") if isinstance(meta, Mapping) else None
        parents = [after] if isinstance(after, str) else list(after or ())
        for parent in parents:
            if parent not in epochs:
                raise ValueError(f"Epoch {eid!r} references unknown parent epoch {parent!r}")
            edges.append({"source": parent, "target": eid, "relation": "BEFORE"})
    try:
        build_kg([{"id": eid} for eid in epochs], edges, allow_cycles=False)
    except CycleDetectedError as exc:
        raise ValueError("Temporal epoch DAG cycle (must be monotonic)") from exc
    return {"epochs": list(epochs.keys()), "default_epoch": default_epoch, "as_of_header": temporal.get("as_of_header")}


def expand_when_lifecycle(spec: DomainSpec, profiles: Optional[Dict[str, Dict[str, Any]]] = None) -> DomainSpec:
    """Expands lifecycle.uses profiles, SoD config, and missing Role x State x Action matrix edges."""
    lc = spec.lifecycle or {}
    pname = lc.get("uses")
    if not pname:
        return spec
    catalog = profiles if profiles is not None else load_when_profiles()
    if pname not in catalog:
        raise ValueError(f"Lifecycle references unknown profile {pname!r}")
    tpl = copy.deepcopy(catalog[pname])
    states = list(lc.get("states") or tpl.get("states") or [])
    action_map = dict(lc.get("actions") or {})
    transitions = {
        str(action_map.get(act, act)): {
            "from": tr["from"],
            "to": tr["to"],
            "allowed_roles": list(tr.get("allowed_roles") or []),
        }
        for act, tr in (tpl.get("transitions") or {}).items()
    }
    sod = {
        **(spec.sod_config or {}),
        "self_approval_forbidden": bool(lc.get("self_approval_forbidden", tpl.get("self_approval_forbidden", False))),
        "maker_roles": list(lc.get("maker_roles") or tpl.get("maker_roles") or []),
        "checker_roles": list(lc.get("checker_roles") or tpl.get("checker_roles") or []),
    }
    new_edges = list(spec.edges)
    existing_409 = {
        (e.get("source"), e.get("target"), e.get("state_precondition") or (e.get("invariant") or {}).get("state_precondition"))
        for e in new_edges
        if e.get("relation") == "BLOCKED_BY" and (e.get("invariant") or {}).get("expect_status") == 409
    }
    existing_blocked = {(e.get("source"), e.get("target")) for e in new_edges if e.get("relation") == "BLOCKED_BY"}
    existing_pairs = {(e.get("source"), e.get("target")) for e in new_edges}
    roles = [(n["id"], n.get("role") or n["id"]) for n in spec.nodes if n.get("type") == "Role"]
    for act_id, tr in transitions.items():
        for st in states:
            if st != tr["from"] and (act_id, act_id, st) not in existing_409:
                new_edges.append({
                    "source": act_id,
                    "target": act_id,
                    "relation": "BLOCKED_BY",
                    "state_precondition": st,
                    "invariant": {"expect_status": 409, "state_precondition": st},
                })
                existing_409.add((act_id, act_id, st))
        allowed = set(tr["allowed_roles"])
        for role_nid, role_val in roles:
            if role_val not in allowed:
                if (role_nid, act_id) not in existing_blocked:
                    new_edges.append({"source": role_nid, "target": act_id, "relation": "BLOCKED_BY", "invariant": {"expect_status": 403}})
                    existing_blocked.add((role_nid, act_id))
            elif (role_nid, act_id) not in existing_pairs:
                new_edges.append({"source": role_nid, "target": act_id, "relation": "TRANSITIONS_TO"})
                existing_pairs.add((role_nid, act_id))
    new_lc = {**{k: v for k, v in lc.items() if k not in ("uses", "actions")}, "states": states, "transitions": transitions}
    return spec.model_copy(update={"lifecycle": new_lc, "sod_config": sod, "edges": new_edges})


def expand_profiles(spec: DomainSpec) -> DomainSpec:
    """Expands How and When profiles and validates any declared temporal epoch DAG."""
    temporal = (spec.model_extra or {}).get("temporal") or (spec.params or {}).get("temporal")
    if isinstance(temporal, Mapping):
        validate_temporal_dag(temporal)
    return expand_when_lifecycle(expand_how_profiles(spec))
