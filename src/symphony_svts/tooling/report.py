"""Developer tooling: CI/CD JSON & HTML traceability report with min-cut diagnostics."""

import html
import json
from pathlib import Path
from typing import Any, Dict, List, Optional

from symphony_svts.dual_graph import _skeleton_channel, build_dual_kg, find_unbound_whats
from symphony_svts.graph import build_kg, diagnose_failure
from symphony_svts.schema import DomainSpec
from symphony_svts.solver import TopologySkeleton


def compute_dual_coverage(spec: DomainSpec, skeletons: List[TopologySkeleton]) -> Dict[str, Any]:
    """Computes high-signal dual-graph coverage: What bindings, How nodes/edges, and RBAC matrix."""
    g_what, g_how = build_dual_kg(spec)
    unsat = [
        {"what_id": b.what_id, "channel": b.channel, "how_targets": b.how_targets}
        for b in spec.bindings
        if not (
            all(any(t in s.path and (b.channel in (_skeleton_channel(s), "hybrid") or _skeleton_channel(s) == "hybrid") for s in skeletons) for t in b.how_targets)
            if b.policy == "all_variants"
            else any(set(b.how_targets).issubset(set(s.path)) and (b.channel in (_skeleton_channel(s), "hybrid") or _skeleton_channel(s) == "hybrid") for s in skeletons)
        )
    ]
    cov_nodes = ({n for s in skeletons for n in s.path} & set(g_how.nodes())) if skeletons else set()
    cov_edges = ({e for s in skeletons for e in s.edges} & set(g_how.edges())) if skeletons else set()
    roles = [n.get("role") or n["id"] for n in spec.nodes if n.get("type") == "Role"]
    restricted = [n["id"] for n in spec.nodes if n.get("type") in ("Endpoint", "ApiEndpointState") and n.get("allowed_roles")]
    rbac_pairs = {(r, ep) for r in roles for ep in restricted}
    rbac_cov = {(r, ep) for s in skeletons for r in {n.get("role") or n["id"] for n in s.step_nodes if n.get("type") == "Role"} for ep in {n["id"] for n in s.step_nodes if n.get("type") in ("Endpoint", "ApiEndpointState")} if (r, ep) in rbac_pairs}
    n_b, n_n, n_e, n_r = len(spec.bindings), g_how.number_of_nodes(), g_how.number_of_edges(), len(rbac_pairs)
    return {
        "what_nodes": g_what.number_of_nodes(), "unbound_whats": find_unbound_whats(g_what, spec.bindings),
        "binding_satisfaction": (n_b - len(unsat)) / n_b if n_b else 1.0, "unsatisfied_bindings": unsat,
        "how_node_coverage": len(cov_nodes) / n_n if n_n else 1.0, "uncovered_how_nodes": sorted(set(g_how.nodes()) - cov_nodes),
        "how_edge_coverage": len(cov_edges) / n_e if n_e else 1.0, "uncovered_how_edges": sorted(list(set(g_how.edges()) - cov_edges)),
        "rbac_matrix_coverage": len(rbac_cov) / n_r if n_r else 1.0, "rbac_gaps": sorted(list(rbac_pairs - rbac_cov)),
    }


def write_svts_report(
    spec: DomainSpec,
    skeletons: List[TopologySkeleton],
    failed_nodes: Optional[List[str]] = None,
    out_dir: str = "build/reports",
) -> Dict[str, Path]:
    """Writes svts-report.json and svts-report.html with Story/Binding <-> Edge <-> Test traceability."""
    g = build_kg(spec.nodes, spec.edges, allow_cycles=True)
    roots = [n for n in g if g.in_degree(n) == 0]
    diags = {fn: diagnose_failure(g, fn, roots[0]) for fn in (failed_nodes or []) if roots and fn in g}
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
