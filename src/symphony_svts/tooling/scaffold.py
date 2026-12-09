"""Developer tooling: Generic OpenAPI -> How-Graph scaffolder."""

from pathlib import Path
import re
from typing import Any, Dict, List, Optional
import yaml

from symphony_svts.schema import DomainSpec


def scaffold_from_openapi(
    openapi: Dict[str, Any], out_path: Optional[str] = None, domain: str = "Scaffolded"
) -> DomainSpec:
    """Generates starter ApiEndpointState nodes and ApiCallEdge transitions from OpenAPI paths."""
    nodes: List[Dict[str, Any]] = [{"id": "How_Session", "type": "AuthSessionState"}]
    edges: List[Dict[str, Any]] = []
    for path, ops in sorted(openapi.get("paths", {}).items()):
        for method, meta in sorted(ops.items()):
            if method.lower() not in ("get", "post", "put", "patch", "delete"):
                continue
            safe = re.sub(r"[^a-zA-Z0-9]+", "_", path).strip("_") or "root"
            nid = f"Api_{method.upper()}_{safe}"
            codes = [int(c) for c in (meta or {}).get("responses", {}) if str(c).isdigit() and 200 <= int(c) < 400]
            nodes.append({"id": nid, "type": "ApiEndpointState", "endpoint": path, "method": method.lower(), "expect_status": codes[0] if codes else 200})
            edges.append({"source": "How_Session", "target": nid, "edge_type": "ApiCallEdge"})
    spec = DomainSpec(domain=domain, nodes=nodes, edges=edges)
    if out_path:
        target = Path(out_path)
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_text(yaml.safe_dump(spec.model_dump(exclude_none=True), sort_keys=False), encoding="utf-8")
    return spec


from symphony_svts.reverse.bridge import scaffold_from_codebase  # noqa: E402,F401


def scaffold_what_from_how(how_spec: DomainSpec, out_path: Optional[str] = None, domain: str = "ScaffoldedWhat") -> DomainSpec:
    """Generates a starter What graph + BindingModels covering all non-Role How targets."""
    targets = [n for n in how_spec.nodes if n.get("type", "ViewState") != "Role"]
    nodes = [{"id": f"Req_{n['id']}", "type": "Requirement"} for n in targets]
    bindings = [{"what_id": f"Req_{n['id']}", "how_targets": [n["id"]], "channel": "api" if n.get("type") in ("Endpoint", "ApiEndpointState") else "ui", "policy": "any_how"} for n in targets]
    spec = DomainSpec(domain=domain, nodes=nodes, edges=[], bindings=bindings)
    if out_path:
        target = Path(out_path)
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_text(yaml.safe_dump(spec.model_dump(exclude_none=True), sort_keys=False), encoding="utf-8")
    return spec


from symphony_svts.reverse.bridge import scaffold_from_codebase  # noqa: E402,F401
