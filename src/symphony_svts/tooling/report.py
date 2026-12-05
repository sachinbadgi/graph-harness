"""Developer tooling: CI/CD JSON & HTML traceability report with min-cut diagnostics."""

import html
import json
from pathlib import Path
from typing import Any, Dict, List, Optional

from symphony_svts.dual_graph import _ob_keys, build_dual_kg, find_unbound_whats, match_binding
from symphony_svts.graph import build_kg, diagnose_failure
from symphony_svts.schema import DomainSpec
from symphony_svts.solver import TopologySkeleton
from symphony_svts.tooling.drift import detect_schema_boundary_gaps


def compute_dual_coverage(spec: DomainSpec, skeletons: List[TopologySkeleton], openapi: Optional[Dict[str, Any]] = None) -> Dict[str, Any]:
    """Computes high-signal dual-graph coverage: What bindings, How nodes/edges, and RBAC matrix."""
    g_what, g_how = build_dual_kg(spec)
    unsat = [
        {"what_id": b.what_id, "channel": b.channel, "how_targets": b.how_targets}
        for b in spec.bindings
        if not (_ob_keys(b) <= set().union(*(match_binding(b, s) for s in skeletons)))
    ]
    how_nodes, how_edges = set(g_how.nodes()), set(g_how.edges())
    cov_nodes = {n for s in skeletons for n in s.path} & how_nodes
    cov_edges = {e for s in skeletons for e in s.edges} & how_edges
    roles = [n.get("role") or n["id"] for n in spec.nodes if n.get("type") == "Role"]
    restricted = [n["id"] for n in spec.nodes if n.get("type") in ("Endpoint", "ApiEndpointState") and n.get("allowed_roles")]
    rbac_pairs = {(r, ep) for r in roles for ep in restricted}
    rbac_cov = ({(n.get("role") or n["id"], ep["id"]) for s in skeletons for n in s.step_nodes if n.get("type") == "Role" for ep in s.step_nodes}
                | {(e["actor"], e["target"]) for s in skeletons for e in s.step_edges if e.get("actor")}) & rbac_pairs
    n_b, n_n, n_e, n_r = len(spec.bindings), len(how_nodes), len(how_edges), len(rbac_pairs)
    ui_edges = {(u, v) for u, v, d in g_how.edges(data=True) if d.get("edge_type") == "UiActionEdge"}
    anon_roles = [n.get("role") or n["id"] for n in spec.nodes if n.get("type") == "Role" and str(n.get("role", "")).upper() == "ANONYMOUS"]
    auth_pairs = {(r, ep) for r in anon_roles for ep in restricted}
    auth_cov = rbac_cov & auth_pairs
    lc = (spec.model_extra or {}).get("lifecycle") or {}
    lc_pairs = {(st, act) for act, tr in (lc.get("transitions") or {}).items() for st in (lc.get("states") or []) if st != tr.get("from")}
    skel_409 = {
        (n.get("state_precondition") or (s.answer_set.get("invariant") or {}).get("state_precondition"), n.get("action_target") or n["id"])
        for s in skeletons for n in s.step_nodes
        if n.get("expect_status") == 409 or (s.answer_set.get("invariant") or {}).get("expect_status") == 409
    } | {
        ((e.get("invariant") or {}).get("state_precondition") or e.get("state_precondition"), e.get("target"))
        for s in skeletons for e in s.step_edges
        if (e.get("invariant") or {}).get("expect_status") == 409
    }
    skel_nodes = {n["id"] for s in skeletons for n in s.step_nodes}
    lc_cov = {(st, act) for st, act in lc_pairs if (st, act) in skel_409 or f"{act}_{st}_Blocked" in skel_nodes or (len(lc.get("states") or []) <= 2 and ((None, act) in skel_409 or f"{act}Premature" in skel_nodes))}
    res: Dict[str, Any] = {
        "what_nodes": g_what.number_of_nodes(), "unbound_whats": find_unbound_whats(g_what, spec.bindings),
        "binding_satisfaction": (n_b - len(unsat)) / n_b if n_b else 1.0, "unsatisfied_bindings": unsat,
        "how_node_coverage": len(cov_nodes) / n_n if n_n else 1.0, "uncovered_how_nodes": sorted(how_nodes - cov_nodes),
        "how_edge_coverage": len(cov_edges) / n_e if n_e else 1.0, "uncovered_how_edges": sorted(how_edges - cov_edges),
        "ui_edge_coverage": len(cov_edges & ui_edges) / len(ui_edges) if ui_edges else 1.0,
        "all_variants_bindings": sum(1 for b in spec.bindings if b.policy == "all_variants"),
        "rbac_matrix_coverage": len(rbac_cov) / n_r if n_r else 1.0, "rbac_gaps": sorted(rbac_pairs - rbac_cov),
        "auth_matrix_coverage": len(auth_cov) / len(auth_pairs) if auth_pairs else 1.0, "auth_gaps": sorted(auth_pairs - auth_cov),
        "state_matrix_coverage": len(lc_cov) / len(lc_pairs) if lc_pairs else 1.0, "state_gaps": sorted(lc_pairs - lc_cov),
    }
    if openapi is not None:
        res["schema_boundary_gaps"] = detect_schema_boundary_gaps(spec, openapi)
    return res


def write_svts_report(
    spec: DomainSpec,
    skeletons: List[TopologySkeleton],
    failed_nodes: Optional[List[str]] = None,
    out_dir: str = "build/reports",
) -> Dict[str, Path]:
    """Writes svts-report.json and svts-report.html with Story/Binding <-> Edge <-> Test traceability."""
    diags: Dict[str, Any] = {}
    if failed_nodes:
        g = build_kg(spec.nodes, spec.edges, allow_cycles=True)
        roots = [n for n in g if g.in_degree(n) == 0]
        if roots:
            diags = {fn: diagnose_failure(g, fn, roots[0]) for fn in failed_nodes if fn in g}
    cov = compute_dual_coverage(spec, skeletons)
    rows = [
        {"test": f"test_svts_{s.topology.value}_{s.name}", "topology": s.topology.value, "path": s.path, "edges": [list(e) for e in s.edges]}
        for s in skeletons
    ]
    payload = {"domain": spec.domain, "bindings": len(spec.bindings), "coverage": cov, "tests": rows, "diagnostics": diags}
    out = Path(out_dir)
    out.mkdir(parents=True, exist_ok=True)
    json_path, html_path = out / "svts-report.json", out / "svts-report.html"
    json_path.write_text(json.dumps(payload, indent=2), encoding="utf-8")
    summary = (
        f"<p>Binding Satisfaction: {cov['binding_satisfaction']:.1%} | "
        f"How Node Coverage: {cov['how_node_coverage']:.1%} | "
        f"How Edge Coverage: {cov['how_edge_coverage']:.1%} | "
        f"RBAC Matrix: {cov['rbac_matrix_coverage']:.1%}</p>"
    )
    tr = "".join(f"<tr><td>{html.escape(r['test'])}</td><td>{r['topology']}</td><td>{' -> '.join(map(html.escape, r['path']))}</td></tr>" for r in rows)
    html_path.write_text(f"<html><body><h1>{html.escape(spec.domain)}</h1>{summary}<table>{tr}</table></body></html>", encoding="utf-8")
    return {"json": json_path, "html": html_path}
