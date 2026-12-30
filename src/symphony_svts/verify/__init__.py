"""Fail-closed execution evidence verification and progressive SDLC depth audits."""

import json
from pathlib import Path
from typing import Any, Dict, List, Set

from symphony_svts.schema import DomainSpec
from symphony_svts.verify.depth import audit_depth

_FAIL_STATUSES = frozenset({"fail", "error", "skipped"})


def verify_executed_evidence(
    spec: DomainSpec,
    evidence_path: str | Path,
    fail_on_unverified: bool = True,
) -> Dict[str, Any]:
    """Cross-checks required bindings and local stubs against JSONL execution trace events."""
    required_bindings = list(dict.fromkeys(
        t for b in spec.bindings if b.channel != "code" for t in b.how_targets
    ))
    required_stubs = list(dict.fromkeys(
        n["id"]
        for n in spec.nodes
        if n.get("type") == "ExternalService" and bool(n.get("local_stub"))
    ))

    path = Path(evidence_path)
    if not path.is_file():
        return {
            "verified": False,
            "unverified_bindings": required_bindings,
            "unverified_stubs": required_stubs,
            "failed_targets": [],
            "executed_count": 0,
            "fail_on_unverified": fail_on_unverified,
        }

    ok_targets: Set[str] = set()
    bad_targets: Set[str] = set()
    executed_count = 0

    for lineno, raw in enumerate(path.read_text(encoding="utf-8").splitlines(), start=1):
        line = raw.strip()
        if not line:
            continue
        try:
            event = json.loads(line)
        except json.JSONDecodeError:
            bad_targets.add(f"<malformed_line:{lineno}>")
            continue
        if not isinstance(event, dict):
            bad_targets.add(f"<malformed_line:{lineno}>")
            continue
        executed_count += 1
        target = str(event.get("target") or "")
        status = str(event.get("status") or "").lower()
        if status == "ok" and target:
            ok_targets.add(target)
        elif status in _FAIL_STATUSES:
            bad_targets.add(target or f"<unnamed_line:{lineno}>")

    unverified_bindings: List[str] = [
        t for t in required_bindings if t not in ok_targets or t in bad_targets
    ]
    unverified_stubs: List[str] = [
        t for t in required_stubs if t not in ok_targets or t in bad_targets
    ]
    failed_targets = sorted(bad_targets)
    verified = not unverified_bindings and not unverified_stubs and not failed_targets

    return {
        "verified": verified,
        "unverified_bindings": unverified_bindings,
        "unverified_stubs": unverified_stubs,
        "failed_targets": failed_targets,
        "executed_count": executed_count,
        "fail_on_unverified": fail_on_unverified,
    }


__all__ = ["verify_executed_evidence", "audit_depth"]
