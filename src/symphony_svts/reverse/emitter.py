"""Emits deterministic how.yaml and code_how.yaml DomainSpecs from extracted CodeIR."""

from pathlib import Path
import re
from typing import Any, Dict, List, Optional, Tuple
import yaml

from symphony_svts.reverse.extractors import CodeIR
from symphony_svts.schema import DomainSpec


def _safe_id(text: str) -> str:
    return re.sub(r"[^a-zA-Z0-9]+", "_", text).strip("_") or "root"


def emit_how_specs(
    ir: CodeIR, domain: str = "ReverseEngineered", out_dir: Optional[str | Path] = None
) -> Tuple[DomainSpec, DomainSpec]:
    """Converts CodeIR into (how_spec, code_how_spec) with AST provenance pointers."""
    how_nodes: List[Dict[str, Any]] = [{"id": "How_Session", "type": "AuthSessionState"}] if (ir.routes or ir.views) else []
    how_edges: List[Dict[str, Any]] = []

    roles = sorted({r for route in ir.routes for r in route.allowed_roles})
    if roles:
        how_nodes.append({"id": "Role_ANONYMOUS", "type": "Role", "role": "ANONYMOUS"})
    for role in roles:
        how_nodes.append({"id": f"Role_{_safe_id(role)}", "type": "Role", "role": role})

    for route in ir.routes:
        ep_id = f"Api_{route.method.upper()}_{_safe_id(route.endpoint)}"
        node: Dict[str, Any] = {
            "id": ep_id, "type": "ApiEndpointState", "endpoint": route.endpoint,
            "method": route.method, "expect_status": 200, "ast_id": route.ast_id,
            "source_ref": route.source_ref, "covered_ast_ids": route.covered_ast_ids,
        }
        if route.allowed_roles:
            node["allowed_roles"] = route.allowed_roles
        how_nodes.append(node)
        how_edges.append({"source": "How_Session", "target": ep_id, "edge_type": "ApiCallEdge"})
        for role in route.allowed_roles:
            how_edges.append({"source": f"Role_{_safe_id(role)}", "target": ep_id, "edge_type": "GuardEdge"})

    for view in ir.views:
        vid = f"View_{_safe_id(view.view_id)}"
        how_nodes.append({
            "id": vid, "type": "ViewState", "file": view.file, "controls": view.controls,
            "api_calls": view.api_calls, "ast_id": view.ast_id, "source_ref": view.source_ref,
            "covered_ast_ids": view.covered_ast_ids,
        })
        how_edges.append({"source": "How_Session", "target": vid, "edge_type": "UiActionEdge"})

    code_nodes: List[Dict[str, Any]] = []
    for mod in ir.modules:
        mod_id = f"Arch_{_safe_id(mod.module_name)}"
        code_nodes.append({
            "id": mod_id, "type": "ArchModule", "module": mod.module_name, "file": mod.file,
            "ast_id": mod.ast_id, "source_ref": mod.source_ref, "covered_ast_ids": mod.covered_ast_ids,
        })
        if mod.classes:
            code_nodes.append({
                "id": f"Pattern_{_safe_id(mod.module_name)}", "type": "DesignPatternCheck",
                "file": mod.file, "required_classes": mod.classes, "required_calls": mod.calls,
                "ast_id": mod.ast_id, "source_ref": mod.source_ref,
            })

    how_spec = DomainSpec(domain=domain, nodes=how_nodes, edges=how_edges)
    code_how_spec = DomainSpec(domain=f"{domain}CodeHow", nodes=code_nodes, edges=[])
    if out_dir is not None:
        target = Path(out_dir)
        target.mkdir(parents=True, exist_ok=True)
        (target / "how.yaml").write_text(yaml.safe_dump(how_spec.model_dump(exclude_none=True), sort_keys=False), encoding="utf-8")
        (target / "code_how.yaml").write_text(yaml.safe_dump(code_how_spec.model_dump(exclude_none=True), sort_keys=False), encoding="utf-8")
    return how_spec, code_how_spec
