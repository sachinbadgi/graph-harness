"""Developer tooling: OpenAPI contract drift detector for Endpoint nodes."""

from typing import Any, Dict, List

from symphony_svts.schema import DomainSpec


def detect_openapi_drift(spec: DomainSpec, openapi: Dict[str, Any]) -> Dict[str, Any]:
    """Compares spec Endpoint nodes and edge-bound endpoints against an OpenAPI paths dictionary."""
    paths: Dict[str, Dict[str, Any]] = openapi.get("paths", {})
    missing_paths: List[str] = []
    method_mismatches: List[Dict[str, Any]] = []
    spec_paths = set()
    seen_pairs = set()

    items = [n for n in spec.nodes if n.get("type") == "Endpoint"] + [e for e in spec.edges if e.get("endpoint")]
    for item in items:
        if item.get("deferred"):
            continue
        ep = item.get("endpoint")
        if not ep:
            continue
        # Edge-bound endpoints in UI/POST flows default to post if method is omitted, Endpoint nodes default to get
        default_method = "get" if "type" in item else "post"
        method = str(item.get("method", default_method)).lower()
        if (ep, method) in seen_pairs:
            continue
        seen_pairs.add((ep, method))
        spec_paths.add(ep)
        if ep not in paths:
            if ep not in missing_paths:
                missing_paths.append(ep)
        elif method not in {m.lower() for m in paths[ep]}:
            method_mismatches.append(
                {"endpoint": ep, "expected": method, "available": sorted(m.lower() for m in paths[ep])}
            )

    undocumented = sorted(p for p in paths if p not in spec_paths)
    return {
        "has_drift": bool(missing_paths or method_mismatches),
        "missing_paths": missing_paths,
        "method_mismatches": method_mismatches,
        "undocumented_paths": undocumented,
    }
