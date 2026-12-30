"""Developer tooling: CI/CD JSON & HTML traceability report with min-cut diagnostics."""

import json, re, yaml
from jinja2 import Environment, FileSystemLoader
from pathlib import Path
from typing import Any, Dict, List, Optional

from symphony_svts.dual_graph import TypeRegistry, _ob_keys, build_code_how_kg, build_dual_kg, detect_anupalabdhi_samsaya, find_unbound_whats, load_plugins, match_binding
from symphony_svts.graph import build_kg, compute_query_coverage_subgraph, diagnose_failure, evaluate_pratipaksa
from symphony_svts.schema import DomainSpec, read_yaml
from symphony_svts.solver import TopologySkeleton, verify_state_observability, verify_trajectory_sod
from symphony_svts.tooling.drift import detect_openapi_drift, detect_schema_boundary_gaps
from symphony_svts.tooling.lint import validate_code_how


def _ui_depth_stats(spec: DomainSpec) -> tuple[int, int, List[str]]:
    """Computes (covered, total, todos) across ARIA controls (buttons, links, inputs) and UI binding assertions."""
    used = {c for n in spec.nodes for k in ("click", "click_link") for c in ([n[k]] if isinstance(n.get(k), str) else (n.get(k) or []))}
    used |= {(n.get("form") or {}).get("submit_button") for n in spec.nodes if (n.get("form") or {}).get("submit_button")}
    used |= {f["label"] for n in spec.nodes for f in (n.get("form") or {}).get("fields", []) if f.get("label")}
    used |= {k for n in spec.nodes for d in (n.get("fill") or {}, n.get("select") or {}) for k in d}
    ctrls = [(n["id"], lbl) for n in spec.nodes for lbl in re.findall(r'-\s+(?:button|link|textbox|spinbutton|combobox)\s+"([^"]+)"', n.get("aria_snapshot") or "")]
    ui_bs = [b for b in spec.bindings if b.channel in ("ui", "hybrid")]
    nmap = {n["id"]: n for n in spec.nodes}
    ui_ok = sum(1 for b in ui_bs if any((b.invariant or {}).get(k) for k in ("expect_text", "expect_alert", "assert_payload")) or any(nmap.get(t, {}).get("aria_snapshot") for t in b.how_targets))
    todos = [f"[UI Coverage] Control {lbl!r} on {nid} is in aria_snapshot but unexercised" for nid, lbl in ctrls if lbl not in used]
    return (len(ctrls) - len(todos) + ui_ok), (len(ctrls) + len(ui_bs)), todos


def _completeness_todos(g: Any, prefix: str, edges: List[Dict[str, Any]], bindings: List[Any], default_roles: tuple[str, ...] = ()) -> List[str]:
    """Shared completeness TODO collector for G_what and G_code_how subgraphs."""
    if g.number_of_nodes() == 0:
        return []
    has_w = any("witness_count" in e for e in edges)
    out = [f"[{prefix}:Gap] {d['node_id']} missing roles {d['missing_roles']}" for d in detect_anupalabdhi_samsaya(g, default_roles=(default_roles if has_w else ()), bindings=bindings)]
    if has_w:
        cov = compute_query_coverage_subgraph(g, list(g.nodes()), min_witness_depth=2)
        if not cov["is_unified"]: out.append(f"[{prefix}:Unification] G_{prefix.lower()} has disconnected islands (coverage_ratio={cov['coverage_ratio']})")
        out.extend(f"[{prefix}:Depth] Edge {u} -> {v} has witness_count={w} (< 2)" for u, v, w in cov["shallow_edges"])
    out.extend(f"[{prefix}:Conflict] {nid} has {tp['counter_claim_count']} inhibitory/ungrounded counter-claim(s)" for nid in sorted(g.nodes()) if not (tp := evaluate_pratipaksa(g, nid))["passes_tarka"])
    return out


def detect_pattern_signals(spec: DomainSpec) -> Dict[str, List[str]]:
    """Derives deterministic design-pattern signals from What/How/When structural complexity."""
    nmap = {n["id"]: n for n in spec.nodes}
    sigs: Dict[str, List[str]] = {}
    for b in spec.bindings:
        if b.policy == "all_variants": sigs.setdefault(b.what_id, []).append("Factory/Strategy")
        if any(nmap.get(t, {}).get("type") in ("ExternalService", "AsyncQueueState") for t in b.how_targets):
            sigs.setdefault(b.what_id, []).append("CircuitBreaker/Async")
    for n in spec.nodes:
        nid = n["id"]
        if n.get("factors") or n.get("derived_from"): sigs.setdefault(nid, []).append("Factory/Strategy")
        if n.get("type") == "ConvergenceGate": sigs.setdefault(nid, []).append("Specification/Gate")
        if n.get("when_id") or n.get("effective_window"): sigs.setdefault(nid, []).append("TemporalStrategy")
    return {k: sorted(set(v)) for k, v in sigs.items()}


def collect_po_todos(spec: DomainSpec, spec_dir: Optional[str] = None, type_reg: Optional[TypeRegistry] = None) -> List[str]:
    """Collects non-blocking Product Owner review TODOs from silent transitions, ARIA controls, and co-located standards."""
    todos: List[str] = []
    for u, v in verify_state_observability(spec.nodes, spec.edges)["silent_transitions"]:
        todos.append(f"[Observability] Silent transition {u} -> {v} has no observable_delta or invariant")
    todos.extend(_ui_depth_stats(spec)[2])
    g_what, _ = build_dual_kg(spec, types=type_reg)
    todos.extend(_completeness_todos(g_what, "What", spec.edges, spec.bindings, default_roles=("actor", "invariant")))
    g_code = build_code_how_kg(spec)
    todos.extend(_completeness_todos(g_code, "CodeHow", spec.edges, spec.bindings))
    if g_code.number_of_nodes() > 0:
        pat_ids = {n for n, d in g_code.nodes(data=True) if d.get("type") == "DesignPatternCheck"}
        pat_bound = {b.what_id for b in spec.bindings if b.channel == "code" and set(b.how_targets) & pat_ids}
        todos.extend(f"[CodeHow:Signal] {wid} warrants {'/'.join(reasons)} DesignPatternCheck" for wid, reasons in sorted(detect_pattern_signals(spec).items()) if wid not in pat_bound)
    if spec_dir and Path(spec_dir).is_dir():
        d = Path(spec_dir)
        for p in sorted([*d.glob("openapi.json"), *d.glob("bian_*.yml"), *d.glob("bian_*.yaml")]):
            doc = json.loads(p.read_text(encoding="utf-8")) if p.suffix == ".json" else read_yaml(p)
            todos.extend(f"[Standard:{p.name}] Standard path {up!r} not in spec" for up in detect_openapi_drift(spec, doc)["undocumented_paths"])
            gaps = detect_schema_boundary_gaps(spec, doc)
            todos.extend(f"[Standard:{p.name}] {mg['method'].upper()} {mg['endpoint']} missing {mg['status']} guard" for mg in gaps["missing_error_codes"])
            todos.extend(f"[Standard:{p.name}] {rf['method'].upper()} {rf['endpoint']} response field {rf['field']!r} unasserted" for rf in gaps["missing_response_fields"])
        for p in sorted(d.glob("cdm_*.json")):
            if (json.loads(p.read_text(encoding="utf-8")).get("eligibleCollateralSpecification") or {}).get("criteria") and not any(n.get("type") == "Rule" for n in spec.nodes):
                todos.append(f"[Standard:{p.name}] CDM criteria defined without What Rule nodes")
    return todos


def compute_dual_coverage(spec: DomainSpec, skeletons: List[TopologySkeleton], openapi: Optional[Dict[str, Any]] = None, spec_dir: Optional[str] = None, repo_root: Optional[str] = None, type_reg: Optional[TypeRegistry] = None) -> Dict[str, Any]:
    """Computes high-signal dual-graph coverage: What bindings, How nodes/edges, and RBAC matrix."""
    treg = type_reg or load_plugins(spec.plugins, trusted_prefixes=("symphony_svts.",))[1]
    g_what, g_how = build_dual_kg(spec, types=treg)
    unsat = [
        {"what_id": b.what_id, "channel": b.channel, "how_targets": b.how_targets}
        for b in spec.bindings
        if b.channel != "code" and not (_ob_keys(b) <= set().union(*(match_binding(b, s) for s in skeletons)))
    ]
    how_nodes, how_edges = set(g_how.nodes()), set(g_how.edges())
    cov_nodes = {n for s in skeletons for n in s.path} & how_nodes
    cov_edges = {e for s in skeletons for e in s.edges} & how_edges
    roles = [n.get("role") or n["id"] for n in spec.nodes if n.get("type") == treg.role_type]
    restricted = [n["id"] for n in spec.nodes if n.get("type") in treg.api_types and n.get("allowed_roles")]
    rbac_pairs = {(r, ep) for r in roles for ep in restricted}
    rbac_cov = ({(n.get("role") or n["id"], ep["id"]) for s in skeletons for n in s.step_nodes if n.get("type") == "Role" for ep in s.step_nodes}
                | {(e["actor"], e["target"]) for s in skeletons for e in s.step_edges if e.get("actor")}) & rbac_pairs
    n_b, n_n, n_e, n_r = sum(1 for b in spec.bindings if b.channel != "code"), len(how_nodes), len(how_edges), len(rbac_pairs)
    ui_edges = {(u, v) for u, v, d in g_how.edges(data=True) if d.get("edge_type") == "UiActionEdge"}
    anon_roles = [n.get("role") or n["id"] for n in spec.nodes if n.get("type") == treg.role_type and str(n.get("role", "")).upper() == "ANONYMOUS"]
    auth_pairs = {(r, ep) for r in anon_roles for ep in restricted}
    auth_cov = rbac_cov & auth_pairs
    lc = spec.lifecycle or {}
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
    ui_cov, ui_tot, _ = _ui_depth_stats(spec)
    ap_kw = (spec.sod_config or {}).get("approval_keywords", ("Approv", "Disburs"))
    ap_skels = [s for s in skeletons if any(any(k in n for k in ap_kw) for n in s.path)]
    sod_ok = sum(1 for s in ap_skels if verify_trajectory_sod(s.path, g_how, **(spec.sod_config or {}))["is_sod_compliant"])
    con_whats = [n for n in spec.nodes if n.get("type") in ("Rule", "Requirement") and (n.get("constraint") or n.get("constraints") or (n.get("field") and n.get("op")))]
    b_cov = sum(1 for n in con_whats if len({bool((b.invariant or {}).get("expect_status", 200) < 400) for b in spec.bindings if b.what_id == n["id"]}) >= 2 or ((n.get("oracle") or n.get("on_fail")) and any((b.invariant or {}).get("expect_status", 200) < 400 for b in spec.bindings if b.what_id == n["id"])))
    ext_nodes = [n["id"] for n in spec.nodes if n.get("type") == "ExternalService" and n.get("expect_resilience")]
    ext_cov = sum(1 for eid in ext_nodes if any(eid in s.path and ((s.answer_set.get("invariant") or {}).get("expect_status", 200) >= 500 or any((c.get("invariant") or {}).get("expect_status", 200) >= 500 for c in s.answer_set.get("what_cases", []))) for s in skeletons))
    tb = spec.temporal_baselines or {}
    cov_epochs = {c["when_id"] for s in skeletons for c in (s.answer_set.get("what_cases") or []) if c.get("when_id")} | {n["when_id"] for s in skeletons for n in s.step_nodes if n.get("when_id")}
    t_gaps = sorted(set(tb) - cov_epochs)
    api_200 = [b for b in spec.bindings if b.channel in ("api", "hybrid") and int((b.invariant or {}).get("expect_status", 200)) == 200 and not any(n["id"] == b.what_id and n.get("type") == "Rule" for n in spec.nodes)]
    od_ok = [b for b in api_200 if any((b.invariant or {}).get(k) for k in ("assert_payload", "expect_text", "expect_alert", "expect_keys"))]
    ref_ids = sorted({n["id"] for n in spec.nodes if n.get("type") in ("ReferenceData", "DataTable")} | set((spec.params or {}).get("reference_datasets") or ()))
    rd_gaps = sorted(rid for rid in ref_ids if not (any(b.what_id == rid and (b.policy == "all_variants" or b.inputs) for b in spec.bindings) or sum(1 for b in spec.bindings if b.what_id == rid) >= 2))
    res: Dict[str, Any] = {
        "what_nodes": g_what.number_of_nodes(), "unbound_whats": find_unbound_whats(g_what, spec.bindings), "unbound_hows": sorted(n for n, d in g_how.nodes(data=True) if d.get("type") != "Role" and n not in {t for b in spec.bindings for t in b.how_targets}),
        "binding_satisfaction": (n_b - len(unsat)) / n_b if n_b else 1.0, "unsatisfied_bindings": unsat,
        "how_node_coverage": len(cov_nodes) / n_n if n_n else 1.0, "uncovered_how_nodes": sorted(how_nodes - cov_nodes), "how_edge_coverage": len(cov_edges) / n_e if n_e else 1.0, "uncovered_how_edges": sorted(how_edges - cov_edges),
        "ui_edge_coverage": len(cov_edges & ui_edges) / len(ui_edges) if ui_edges else 1.0, "ui_depth_coverage": ui_cov / ui_tot if ui_tot else 1.0, "all_variants_bindings": sum(1 for b in spec.bindings if b.policy == "all_variants"),
        "rbac_matrix_coverage": len(rbac_cov) / n_r if n_r else 1.0, "rbac_gaps": sorted(rbac_pairs - rbac_cov), "auth_matrix_coverage": len(auth_cov) / len(auth_pairs) if auth_pairs else 1.0, "auth_gaps": sorted(auth_pairs - auth_cov),
        "state_matrix_coverage": len(lc_cov) / len(lc_pairs) if lc_pairs else 1.0, "state_gaps": sorted(lc_pairs - lc_cov), "sod_matrix_coverage": sod_ok / len(ap_skels) if (spec.sod_config and ap_skels) else 1.0,
        "boundary_coverage": b_cov / len(con_whats) if con_whats else 1.0, "resilience_coverage": ext_cov / len(ext_nodes) if ext_nodes else 1.0,
        "oracle_depth_coverage": len(od_ok) / len(api_200) if api_200 else 0.0, "oracle_depth_gaps": sorted({b.what_id for b in api_200 if b not in od_ok}), "reference_dataset_coverage": (len(ref_ids) - len(rd_gaps)) / len(ref_ids) if ref_ids else 1.0, "reference_dataset_gaps": rd_gaps,
        "temporal_matrix_coverage": (len(tb) - len(t_gaps)) / len(tb) if tb else 1.0, "temporal_gaps": t_gaps, "todo_items": collect_po_todos(spec, spec_dir=spec_dir, type_reg=treg),
    }
    if openapi is not None:
        sg = detect_schema_boundary_gaps(spec, openapi); tot = sg["total_contract_checks"]
        res["schema_boundary_gaps"], res["api_contract_depth_coverage"] = sg, (sg["covered_contract_checks"] / tot if tot else 1.0)
    if repo_root is not None:
        from symphony_svts.reverse.bridge import eval_code_coverage
        res.update(eval_code_coverage(spec, repo_root, validator=validate_code_how))
    return res


def write_svts_report(spec: DomainSpec, skeletons: List[TopologySkeleton], failed_nodes: Optional[List[str]] = None, out_dir: str = "build/reports", cov: Optional[Dict[str, Any]] = None, type_reg: Optional[TypeRegistry] = None) -> Dict[str, Path]:
    """Writes svts-report.json and svts-report.html with Story/Binding <-> Edge <-> Test traceability."""
    diags: Dict[str, Any] = {}
    if failed_nodes:
        g = build_kg(spec.nodes, spec.edges, allow_cycles=True)
        if (roots := [n for n in g if g.in_degree(n) == 0]): diags = {fn: diagnose_failure(g, fn, roots[0]) for fn in failed_nodes if fn in g}
    cov = cov or compute_dual_coverage(spec, skeletons)
    rows = [{"test": f"test_svts_{s.topology.value}_{s.name}", "topology": s.topology.value, "path": s.path, "edges": [list(e) for e in s.edges]} for s in skeletons]
    payload = {"domain": spec.domain, "bindings": len(spec.bindings), "coverage": cov, "tests": rows, "diagnostics": diags}
    out = Path(out_dir); out.mkdir(parents=True, exist_ok=True)
    json_path, html_path = out / "svts-report.json", out / "svts-report.html"
    json_path.write_text(json.dumps(payload, indent=2), encoding="utf-8")
    g_what, _ = build_dual_kg(spec)
    b_tests = {wid: sorted({f"test_svts_{s.topology.value}_{s.name}" for b in spec.bindings if b.what_id == wid for s in skeletons if match_binding(b, s)}) for wid in g_what.nodes()}
    tpl = Environment(loader=FileSystemLoader(Path(__file__).parent), autoescape=True).get_template("report_template.html")
    html_path.write_text(tpl.render(spec=spec, cov=cov, what_nodes=sorted(g_what.nodes(data=True)), b_tests=b_tests, tests=[{**r, "steps": s.step_nodes} for r, s in zip(rows, skeletons)], diagnostics=diags), encoding="utf-8")
    return {"json": json_path, "html": html_path}
