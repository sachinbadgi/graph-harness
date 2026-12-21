"""Bridge helpers connecting reverse-engineering AST checks to tooling (drift, scaffold, report)."""

from pathlib import Path
from typing import Any, Callable, Dict, List, Optional
import networkx as nx

from symphony_svts.dual_graph import API_TYPES, CODE_HOW_TYPES, UI_TYPES
from symphony_svts.reverse.emitter import emit_how_specs
from symphony_svts.reverse.extractors import extract_code_ir
from symphony_svts.reverse.indexer import index_repository
from symphony_svts.reverse.unit_codegen import generate_unit_tests
from symphony_svts.schema import BindingModel, DomainSpec, write_spec_yaml


def detect_ast_drift(spec: DomainSpec, repo_root: str | Path) -> Dict[str, Any]:
    """Compares live Python/Java AST units against ast_id/covered_ast_ids provenance on spec nodes."""
    idx = index_repository(repo_root)
    covered = {aid for n in spec.nodes for aid in ([n["ast_id"]] if n.get("ast_id") else []) + list(n.get("covered_ast_ids") or [])}
    uncovered = idx.uncovered_units(covered)
    cg = nx.DiGraph()
    for e in spec.edges:
        if "IMPORTS" in (e.get("relation"), e.get("edge_type")): cg.add_edge(e["source"], e["target"], label=e.get("relation", "IMPORTS"))
    return {
        "ast_node_coverage": idx.coverage_ratio(covered),
        "semantic_ast_units": len(idx.semantic_units()),
        "code_how_wl_hash": nx.weisfeiler_lehman_graph_hash(cg, edge_attr="label") if cg.number_of_edges() else None,
        "uncovered_ast_units": [
            {"ast_id": u.ast_id, "file": u.file, "kind": u.kind, "start_line": u.start_line, "end_line": u.end_line}
            for u in uncovered
        ],
        "has_ast_drift": bool(uncovered),
    }


def scaffold_from_codebase(repo_root: str | Path, out_dir: Optional[str | Path] = None, domain: str = "ReverseEngineered", what_scaffolder: Optional[Callable[..., DomainSpec]] = None) -> Dict[str, DomainSpec]:
    """Extracts Python/Java ASTs into how.yaml, code_how.yaml, and starter what.yaml."""
    ir = extract_code_ir(repo_root)
    how_spec, code_how_spec = emit_how_specs(ir, domain=domain, out_dir=out_dir)
    what_spec = what_scaffolder(how_spec, out_path=None, domain=f"{domain}What") if what_scaffolder else DomainSpec(domain=f"{domain}What", nodes=[], edges=[])
    targets = [] if what_scaffolder else [(n, "api" if n.get("type") in API_TYPES else ("ui" if n.get("type") in UI_TYPES else "hybrid")) for n in how_spec.nodes if n.get("type", "ViewState") != "Role"]
    targets += [(n, "code") for n in code_how_spec.nodes if n.get("type") in CODE_HOW_TYPES]
    for n, ch in targets:
        wid = f"Req_{n['id']}"
        what_spec.nodes.append({"id": wid, "type": "Requirement", "source_ref": n.get("source_ref")})
        what_spec.bindings.append(BindingModel(what_id=wid, how_targets=[n["id"]], channel=ch, policy="any_how"))
    if out_dir is not None:
        write_spec_yaml(what_spec, Path(out_dir) / "what.yaml")
    return {"how": how_spec, "code_how": code_how_spec, "what": what_spec}


def eval_code_coverage(spec: DomainSpec, repo_root: str | Path, validator: Optional[Callable[[DomainSpec, str], List[str]]] = None) -> Dict[str, Any]:
    """Evaluates code_how validation, functional code binding satisfaction, and AST span coverage."""
    code_nodes = [n for n in spec.nodes if n.get("type") in CODE_HOW_TYPES]
    code_ids = {n["id"] for n in code_nodes}
    ch_errs = validator(spec, str(repo_root)) if validator else []
    failed_ids = {e.split(":", 1)[0] for e in ch_errs} & code_ids
    ad = detect_ast_drift(spec, repo_root)
    code_bs = [b for b in spec.bindings if b.channel == "code"]
    oracles = {"expect_return", "expect_raises", "expect_true", "expect_keys"}
    unverified = [b.what_id for b in code_bs if not (b.inputs and b.invariant and (oracles & set(b.invariant)))]
    return {
        "code_how_errors": ch_errs,
        "code_how_edges": sum(1 for e in spec.edges if e.get("relation") == "IMPORTS" or e.get("edge_type") == "IMPORTS"),
        "code_how_coverage": max(0.0, (len(code_nodes) - len(failed_ids)) / len(code_nodes)) if code_nodes else 1.0,
        "code_binding_satisfaction": (len(code_bs) - len(unverified)) / len(code_bs) if code_bs else 1.0,
        "unverified_code_bindings": unverified,
        "ast_node_coverage": ad["ast_node_coverage"],
        "uncovered_ast_units": ad["uncovered_ast_units"],
    }


def register_reverse_cli(sub: Any) -> None:
    """Registers scaffold-code, ast-drift, and generate-units subcommands on the CLI parser."""
    p_sc = sub.add_parser("scaffold-code"); p_sc.add_argument("repo_root"); p_sc.add_argument("--out", default=None); p_sc.add_argument("--domain", default="ReverseEngineered")
    p_ad = sub.add_parser("ast-drift"); p_ad.add_argument("spec"); p_ad.add_argument("repo_root")
    p_gu = sub.add_parser("generate-units"); p_gu.add_argument("repo_root"); p_gu.add_argument("--out", default="build/generated_units"); p_gu.add_argument("--spec", default=None)


def dispatch_reverse_cli(args: Any) -> Optional[int]:
    """Handles scaffold-code, ast-drift, and generate-units CLI commands, or returns None."""
    import json
    from symphony_svts.schema import load_spec

    if args.cmd == "scaffold-code":
        scaffold_from_codebase(args.repo_root, out_dir=args.out, domain=args.domain)
        return 0
    if args.cmd == "ast-drift":
        res = detect_ast_drift(load_spec(args.spec), args.repo_root)
        print(json.dumps(res, indent=2))
        return 1 if res["has_ast_drift"] else 0
    if args.cmd == "generate-units":
        spec = load_spec(args.spec) if args.spec else None
        out_file = generate_unit_tests(extract_code_ir(args.repo_root), out_dir=args.out, spec=spec)
        print(out_file)
        return 0
    return None
