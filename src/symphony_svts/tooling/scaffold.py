"""Developer tooling: Generic OpenAPI -> How-Graph scaffolder."""

from pathlib import Path
import re
from typing import Any, Dict, List, Optional

from symphony_svts.schema import DomainSpec, read_yaml, write_spec_yaml


def _mbui_field_type(prop: Dict[str, Any], rules: List[Dict[str, Any]]) -> str:
    if prop.get("enum"): return next((r["cui_element"] for r in rules if "enum" in r.get("condition", "")), "select")
    return "number" if str(prop.get("type", "string")).lower() in ("number", "integer") and any("number" in r.get("condition", "") for r in rules) else "text"


def scaffold_from_openapi(openapi: Dict[str, Any], out_path: Optional[str] = None, domain: str = "Scaffolded", standards_dir: Optional[str] = None, include_ui: bool = False) -> DomainSpec:
    """Generates starter ApiEndpointState (and optional MBUI ViewState) nodes from OpenAPI paths."""
    nodes: List[Dict[str, Any]] = [{"id": "How_Session", "type": "AuthSessionState"}]; edges: List[Dict[str, Any]] = []
    mbui_rules = read_yaml(Path(standards_dir) / "ifml" / "mbui_controls.yaml").get("control_mappings", []) if standards_dir and (Path(standards_dir) / "ifml" / "mbui_controls.yaml").is_file() else []
    for path, ops in sorted(openapi.get("paths", {}).items()):
        for method, meta in sorted(ops.items()):
            if method.lower() not in ("get", "post", "put", "patch", "delete"): continue
            safe = re.sub(r"[^a-zA-Z0-9]+", "_", path).strip("_") or "root"
            nid = f"Api_{method.upper()}_{safe}"
            nodes.append({"id": nid, "type": "ApiEndpointState", "endpoint": path, "method": method.lower(), "expect_status": next((int(c) for c in (meta or {}).get("responses", {}) if str(c).isdigit() and 200 <= int(c) < 400), 200)})
            edges.append({"source": "How_Session", "target": nid, "edge_type": "ApiCallEdge"})
            props = (((meta or {}).get("requestBody") or {}).get("content") or {}).get("application/json", {}).get("schema", {}).get("properties", {})
            if include_ui and props:
                nodes.append({"id": f"Ui_{safe}", "type": "ViewState", "route": path, "form": {"fields": [{"name": fn, "label": fn.replace("_", " ").title(), "type": _mbui_field_type(fp, mbui_rules), "value": (fp.get("enum") or [""])[0]} for fn, fp in props.items()], "submit_button": "Submit"}})
    spec = DomainSpec(domain=domain, nodes=nodes, edges=edges)
    if out_path: write_spec_yaml(spec, out_path)
    return spec


from symphony_svts.reverse.bridge import scaffold_from_codebase  # noqa: E402,F401


def scaffold_what_from_how(how_spec: DomainSpec, out_path: Optional[str] = None, domain: str = "ScaffoldedWhat", standards_dir: Optional[str] = None) -> DomainSpec:
    """Generates a starter What graph + BindingModels, enriched with standards/ constraints when available."""
    targets = [n for n in how_spec.nodes if n.get("type", "ViewState") != "Role"]
    nodes = [{"id": f"Req_{n['id']}", "type": "Requirement"} for n in targets]
    bindings = [{"what_id": f"Req_{n['id']}", "how_targets": [n["id"]], "channel": "api" if n.get("type") in ("Endpoint", "ApiEndpointState") else "ui", "policy": "any_how"} for n in targets]
    if standards_dir and (Path(standards_dir) / "fibo").is_dir():
        from symphony_svts.finance.fibo import extract_standard_constraints
        nodes.extend({"id": f"Rule_{fn}", "type": "Rule", "field": fn, "op": "in" if "min_rating" in fm else ">=", "on_fail": {"expect_status": 422}} for fn, fm in extract_standard_constraints(standards_dir).get("fields", {}).items() if "min_rating" in fm or fm.get("type") == "number")
    for n in how_spec.nodes:
        for f in (f for f in n.get("form", {}).get("fields", []) if f.get("type") in ("select", "number") and not any(r.get("field") == f["name"] for r in nodes)):
            rid = f"Rule_{n['id']}_{f['name']}"; nodes.append({"id": rid, "type": "Rule", "field": f["name"], "op": "in" if f["type"] == "select" else ">=", "on_fail": {"expect_status": 422}})
            bindings.append({"what_id": rid, "how_targets": [n["id"]], "channel": "ui", "policy": "any_how"})
    spec = DomainSpec(domain=domain, nodes=nodes, edges=[], bindings=bindings)
    if out_path: write_spec_yaml(spec, out_path)
    return spec
