"""Progressive SDLC depth audits (L1 onboarding, L2 data/readback, L3 rule vectors)."""

import json
from typing import Dict, List, Set

from symphony_svts.schema import DomainSpec

_VALID_DEPTHS = ("L1", "L2", "L3")
_MUTATING_METHODS = frozenset({"post", "put", "patch", "delete"})
_CONTENT_ORACLES = ("assert_payload", "expect_keys", "expect_text", "expect_alert")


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

    return findings
