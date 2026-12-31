"""Progressive SDLC depth audits (L1 onboarding, L2 data/readback, L3 rule vectors)."""

from collections import Counter
import json
from typing import Dict, List, Set

from symphony_svts.schema import DomainSpec

_VALID_DEPTHS = ("L1", "L2", "L3")
_MUTATING_METHODS = frozenset({"post", "put", "patch", "delete"})
_CONTENT_ORACLES = ("assert_payload", "expect_keys", "expect_text", "expect_alert")
_UI_TYPES = frozenset({"ScreenState", "ViewState", "ModalState"})
_UI_INTERACTIONS = ("form", "click", "click_link", "click_tab")


def audit_depth(spec: DomainSpec, depth: str = "L1") -> List[str]:
    """Audits a DomainSpec at progressive SDLC verification depth L1, L2, or L3."""
    if depth not in _VALID_DEPTHS:
        raise ValueError(f"Unsupported depth {depth!r}; expected one of {_VALID_DEPTHS}")
    if depth == "L1":
        return []

    findings: List[str] = []
    api_nodes: Dict[str, dict] = {
        n["id"]: n
        for n in spec.nodes
        if n.get("type") in ("Endpoint", "ApiEndpointState")
    }

    for nid, node in api_nodes.items():
        method = str(node.get("method", "")).lower()
        if method in _MUTATING_METHODS and not node.get("readback"):
            findings.append(
                f"L2: mutating API {nid!r} ({method.upper()}) missing readback verification"
            )

    for binding in spec.bindings:
        get_targets = [
            t
            for t in binding.how_targets
            if t in api_nodes and str(api_nodes[t].get("method", "")).lower() == "get"
        ]
        if get_targets:
            inv = binding.invariant or {}
            if not any(inv.get(k) for k in _CONTENT_ORACLES):
                findings.append(
                    f"L2: structural-only GET binding {binding.what_id!r} -> {get_targets} "
                    f"missing content oracle ({', '.join(_CONTENT_ORACLES)})"
                )

    ui_nodes = [
        n for n in spec.nodes
        if n.get("type") in _UI_TYPES and not n.get("deferred")
    ]
    snap_counts = Counter(
        s for n in ui_nodes if (s := str(n.get("aria_snapshot") or "").strip())
    )
    route_counts = Counter(
        r for n in ui_nodes if (r := str(n.get("route") or "").strip())
    )
    for node in ui_nodes:
        nid = node["id"]
        snap = str(node.get("aria_snapshot") or "").strip()
        route = str(node.get("route") or "").strip()
        if not snap or snap_counts[snap] >= 3:
            findings.append(
                f"L2: UI screen {nid!r} lacks unique aria_snapshot or interaction"
            )
        if (
            route
            and route_counts[route] >= 2
            and not any(node.get(k) for k in _UI_INTERACTIONS)
        ):
            findings.append(
                f"L2: UI screen {nid!r} is a generic duplicate screen on route {route!r} "
                f"(no {'/'.join(_UI_INTERACTIONS)})"
            )

    if depth == "L3":
        for node in spec.nodes:
            if node.get("type") != "Rule":
                continue
            rule_id = node["id"]
            vectors: Set[str] = {
                json.dumps(b.inputs, sort_keys=True, default=str)
                for b in spec.bindings
                if b.what_id == rule_id and b.inputs
            }
            if len(vectors) < 2:
                findings.append(
                    f"L3: single-vector Rule {rule_id!r} has {len(vectors)} distinct input vector(s); "
                    "expected >= 2"
                )
        for node in spec.nodes:
            kind = str(node.get("verification_kind") or "").lower()
            if kind not in ("benchmark", "fuzzer"):
                continue
            nid = node["id"]
            if not (node.get("evidence_schema") or node.get("required_calls") or node.get("execution")):
                findings.append(
                    f"L3: {kind} node {nid!r} missing structured execution/evidence_schema contract"
                )
            vectors = {
                json.dumps(b.inputs, sort_keys=True, default=str)
                for b in spec.bindings
                if nid in b.how_targets and b.inputs
            }
            if len(vectors) < 2:
                findings.append(
                    f"L3: {kind} node {nid!r} has {len(vectors)} distinct verification vector(s); expected >= 2"
                )

    return findings
