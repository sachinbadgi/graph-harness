#!/usr/bin/env python3
"""App-agnostic EoG Prototype for Multi-Layer CodeHow & Design Pattern Adherence.

Lives outside src/symphony_svts/ so core LOC budgets and zero-LLM rules stay untouched.
1. Extracts CodeIR + AST call/IMPLEMENTS linkages to build an enriched multi-layer
   CodeHow graph (Controller/Route -> Service -> DAO/Store -> Model).
2. Samples 1p..pi multi-hop paths across TestHow -> CodeHow -> IMPORTS/CALLS.
3. Prompts local Ollama (qwen4:35b-a3b-q4_K_M) to recommend:
   - TechStackGuard layer rules (should_not_import)
   - DesignPatternCheck rules (required_classes / required_base_classes / required_calls)
   - channel="code" functional unit-test bindings (inputs + expect_return/expect_raises)
4. Deterministically verifies via validate_code_how() and generate_unit_tests() + pytest,
   separating passing rules from architectural violations (refactoring targets).
"""

from __future__ import annotations

import argparse
import ast
import json
import os
import subprocess
import sys
import tempfile
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple

import yaml

sys.path.insert(0, str(Path(__file__).resolve().parent))
from eog_proposer import DEFAULT_MODEL, DEFAULT_OLLAMA_URL, _call_ollama, _run  # noqa: E402
from symphony_svts.reverse.bridge import eval_code_coverage  # noqa: E402
from symphony_svts.reverse.emitter import emit_how_specs  # noqa: E402
from symphony_svts.reverse.extractors import extract_code_ir  # noqa: E402
from symphony_svts.reverse.unit_codegen import generate_unit_tests  # noqa: E402
from symphony_svts.schema import BindingModel, DomainSpec  # noqa: E402
from symphony_svts.solver import sample_topologies  # noqa: E402
from symphony_svts.dual_graph import build_dual_kg  # noqa: E402
from symphony_svts.tooling.lint import validate_code_how  # noqa: E402


def _infer_layer(mod_name: str, file_path: str, has_routes: bool) -> str:
    low = f"{mod_name} {file_path}".lower()
    if has_routes or any(k in low for k in ("controller", "route", "api", "handler", "app")):
        return "Controller"
    if any(k in low for k in ("dao", "repo", "repository", "store", "db", "model")):
        return "DAO"
    if any(k in low for k in ("service", "engine", "logic", "usecase")):
        return "Service"
    return "DomainModule"


def _extract_calls_per_func(repo_root: Path, rel_file: str) -> Dict[str, List[str]]:
    fpath = repo_root / rel_file
    if not fpath.exists() or not rel_file.endswith(".py"):
        return {}
    try:
        tree = ast.parse(fpath.read_text(encoding="utf-8"))
    except SyntaxError:
        return {}
    calls_by_fn: Dict[str, List[str]] = {}
    for node in ast.walk(tree):
        if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)):
            callees = sorted({
                c.func.attr if isinstance(c.func, ast.Attribute) else getattr(c.func, "id", "")
                for c in ast.walk(node)
                if isinstance(c, ast.Call)
            } - {""})
            calls_by_fn[node.name] = callees
    return calls_by_fn


def build_enriched_code_how(repo_root: Path, domain: str) -> Tuple[DomainSpec, Dict[str, Any]]:
    ir = extract_code_ir(repo_root)
    how_spec, code_how_spec = emit_how_specs(ir, domain=domain)
    route_files = {r.file for r in ir.routes}

    nodes = list(code_how_spec.nodes)
    edges = list(code_how_spec.edges)
    existing_ids = {n["id"] for n in nodes}

    mod_to_id = {n.get("module"): n["id"] for n in nodes if n.get("type") == "ArchModule"}
    file_to_mod_id = {n.get("file"): n["id"] for n in nodes if n.get("type") == "ArchModule"}

    for n in nodes:
        if n.get("type") == "ArchModule":
            n["layer"] = _infer_layer(n.get("module", ""), n.get("file", ""), n.get("file") in route_files)

    # Add FunctionNodes + CONTAINS/CALLS edges + TestHow->CodeHow IMPLEMENTS edges
    calls_cache: Dict[str, Dict[str, List[str]]] = {}
    func_nodes_summary: List[Dict[str, Any]] = []
    fn_name_to_id: Dict[str, str] = {}

    for fn in ir.functions:
        fid = f"Fn_{fn.module_name.replace('.', '_')}_{fn.qualname.replace('.', '_')}"
        if fid not in existing_ids:
            existing_ids.add(fid)
            calls_cache.setdefault(fn.file, _extract_calls_per_func(repo_root, fn.file))
            callees = calls_cache[fn.file].get(fn.qualname.split(".")[-1], [])
            fn_entry = {
                "id": fid,
                "type": "ArchModule",
                "kind": "function",
                "module": fn.module_name,
                "qualname": fn.qualname,
                "file": fn.file,
                "params": fn.params,
                "calls": callees[:15],
                "layer": _infer_layer(fn.module_name, fn.file, fn.file in route_files),
            }
            nodes.append(fn_entry)
            is_top_level = "." not in fn.qualname and (not fn.params or fn.params[0] != "self")
            if is_top_level:
                func_nodes_summary.append({k: fn_entry[k] for k in ("id", "module", "qualname", "params", "layer", "calls")})
            fn_name_to_id[fn.qualname.split(".")[-1]] = fid
            parent_id = mod_to_id.get(fn.module_name)
            if parent_id:
                edges.append({"source": parent_id, "target": fid, "relation": "CONTAINS", "edge_type": "CONTAINS"})

    for fn in ir.functions:
        fid = f"Fn_{fn.module_name.replace('.', '_')}_{fn.qualname.replace('.', '_')}"
        for callee in calls_cache.get(fn.file, {}).get(fn.qualname.split(".")[-1], []):
            target_fid = fn_name_to_id.get(callee)
            if target_fid and target_fid != fid:
                edges.append({"source": fid, "target": target_fid, "relation": "CALLS", "edge_type": "CALLS"})

    # Link TestHow routes -> CodeHow ArchModule via IMPLEMENTS
    test_nodes = [n for n in how_spec.nodes if n.get("type") in ("ApiEndpointState", "ViewState")]
    for tn in test_nodes:
        src_ref = str(tn.get("source_ref") or "")
        src_file = src_ref.split(":", 1)[0] if ":" in src_ref else tn.get("file", "")
        target_mod = file_to_mod_id.get(src_file)
        if target_mod:
            edges.append({"source": tn["id"], "target": target_mod, "relation": "IMPLEMENTS", "edge_type": "IMPLEMENTS"})

    merged = DomainSpec(
        domain=f"{domain}EnrichedCodeHow",
        nodes=how_spec.nodes + nodes,
        edges=how_spec.edges + edges,
    )
    _, g_how = build_dual_kg(merged)
    skeletons = sample_topologies(g_how, max_skeletons=40)
    motif_rank = {"pi": 0, "ip": 1, "2i": 2, "3p": 3, "2p": 4, "1p": 5}
    topo_paths = [
        {"topology": sk.topology.value, "path": sk.path}
        for sk in sorted(skeletons, key=lambda s: motif_rank.get(s.topology.value, 9))
    ][:20]

    context = {
        "layers": {n["id"]: {"layer": n.get("layer"), "module": n.get("module"), "file": n.get("file")} for n in nodes if n.get("kind") != "function"},
        "functions": func_nodes_summary[:25],
        "multi_hop_code_paths": topo_paths,
    }
    return merged, context


def _build_prompt(context: Dict[str, Any], prefix: str, max_rules: int, max_unit_tests: int) -> str:
    return (
        f"You are an EoG CodeHow Architect. Given this multi-layer CodeHow graph (Controller/Service/DAO/DomainModule, "
        f"extracted functions, and multi-hop paths), propose up to {max_rules} architectural guard/design rules AND "
        f"up to {max_unit_tests} functional channel='code' unit-test bindings.\n\n"
        "RULES:\n"
        "1. `guards` (TechStackGuard / DesignPatternCheck): use exact `module` and `file` from `layers`.\n"
        "   - TechStackGuard: `id`, `type: 'TechStackGuard'`, `module`, `file`, `should_not_import` (list of forbidden module prefixes).\n"
        "   - DesignPatternCheck: `id`, `type: 'DesignPatternCheck'`, `file`, `required_classes` / `required_base_classes` / `required_calls`.\n"
        "2. `unit_bindings`: each has `what_id` (`Req_Code_<name>`), `how_targets` (matching `Fn_*` or `Arch_*` id), "
        f"`channel: 'code'`, `policy: 'any_how'`, `inputs: {{'target': '{prefix}.<module>:<qualname>', 'args': [...], 'kwargs': {{...}}}}`, "
        "`invariant: {'expect_return': ...}` or `{'expect_raises': '<ExcName>'}` or `{'expect_true': true}`.\n"
        "   Only propose unit tests for top-level functions in `functions` where the return value or exception is clear.\n\n"
        'Return JSON: {"guards": [...], "unit_bindings": [...]}\n\n'
        f"CodeHow Context:\n{json.dumps(context, indent=2)}"
    )


def main() -> int:
    parser = argparse.ArgumentParser(description="EoG Multi-Layer CodeHow & Design Pattern Prototype.")
    parser.add_argument("--repo-root", required=True, help="Target Python package/app dir (e.g. shopping_app)")
    parser.add_argument("--package-prefix", default=None, help="Python import prefix (e.g. shopping_app)")
    parser.add_argument("--model", default=DEFAULT_MODEL)
    parser.add_argument("--ollama-url", default=DEFAULT_OLLAMA_URL)
    parser.add_argument("--max-rules", type=int, default=4)
    parser.add_argument("--max-unit-tests", type=int, default=4)
    parser.add_argument("--out-dir", default=None)
    args = parser.parse_args()

    repo_root = Path(args.repo_root).resolve()
    domain = repo_root.name
    enriched_spec, context = build_enriched_code_how(repo_root, domain)

    prefix = args.package_prefix if args.package_prefix is not None else repo_root.name

    raw = _call_ollama(args.ollama_url, args.model, [
        {"role": "system", "content": "Respond ONLY with valid JSON. No markdown fences."},
        {"role": "user", "content": _build_prompt(context, prefix, args.max_rules, args.max_unit_tests)},
    ])

    guards = raw.get("guards") or []
    unit_bindings = raw.get("unit_bindings") or []

    # Deterministically verify each guard via validate_code_how()
    adherent_guards: List[Dict[str, Any]] = []
    violated_guards: List[Dict[str, Any]] = []
    for g in guards:
        if not g.get("id") or g.get("type") not in ("TechStackGuard", "DesignPatternCheck"):
            continue
        check_spec = DomainSpec(domain=f"{domain}GuardCheck", nodes=[g], edges=enriched_spec.edges)
        errs = validate_code_how(check_spec, repo_root)
        if errs:
            violated_guards.append({"guard": g, "violations": errs})
        else:
            adherent_guards.append(g)

    # Deterministically verify each unit_binding via generate_unit_tests() + pytest
    ir = extract_code_ir(repo_root)
    passing_units: List[Dict[str, Any]] = []
    failing_units: List[Dict[str, Any]] = []
    with tempfile.TemporaryDirectory(prefix="eog_code_how_") as tmp:
        tmp_path = Path(tmp)
        depth = len([p for p in prefix.split(".") if p]) if prefix else 1
        import_root = repo_root.parents[max(0, depth - 1)]
        py_env = {**os.environ, "PYTHONPATH": f"{import_root}{os.pathsep}{os.environ.get('PYTHONPATH', '')}".rstrip(os.pathsep)}
        for idx, b in enumerate(unit_bindings):
            wid = b.get("what_id")
            if not wid or not b.get("inputs") or not b.get("invariant"):
                continue
            target_str = str(b["inputs"].get("target") or "")
            if prefix and ":" in target_str and not target_str.startswith(f"{prefix}."):
                b["inputs"]["target"] = f"{prefix}.{target_str}"
            try:
                bm = BindingModel(
                    what_id=wid,
                    how_targets=b.get("how_targets") or ["Arch_root"],
                    channel="code",
                    policy="any_how",
                    inputs=b["inputs"],
                    invariant=b["invariant"],
                )
            except Exception:
                continue
            u_spec = DomainSpec(
                domain=f"{domain}UnitCheck",
                nodes=enriched_spec.nodes + [{"id": wid, "type": "Requirement"}],
                edges=enriched_spec.edges,
                bindings=[bm],
            )
            out_test = generate_unit_tests(ir, tmp_path / f"u_{idx}", package_prefix=prefix, spec=u_spec)
            res = subprocess.run(
                [sys.executable, "-m", "pytest", str(out_test), "-k", "test_functional_code_bindings", "-q"],
                text=True,
                capture_output=True,
                check=False,
                env=py_env,
            )
            if res.returncode == 0:
                passing_units.append(b)
            else:
                failing_units.append({"binding": b, "pytest_output": (res.stdout + res.stderr)[-600:]})

    out_dir = Path(args.out_dir) if args.out_dir else Path("build/eog_code_how") / domain
    out_dir.mkdir(parents=True, exist_ok=True)
    proposed_path = out_dir / "code_how_eog_proposed.yaml"
    violations_path = out_dir / "code_how_violations.yaml"

    proposed_doc = {
        "domain": f"{domain}CodeHowEog",
        "nodes": adherent_guards + [{"id": b["what_id"], "type": "Requirement"} for b in passing_units],
        "edges": [],
        "bindings": passing_units,
    }
    proposed_path.write_text(yaml.safe_dump(proposed_doc, sort_keys=False), encoding="utf-8")
    violations_path.write_text(yaml.safe_dump({"violated_guards": violated_guards, "failing_units": failing_units}, sort_keys=False), encoding="utf-8")

    cov_spec = DomainSpec(
        domain=f"{domain}Cov",
        nodes=enriched_spec.nodes + proposed_doc["nodes"],
        edges=enriched_spec.edges,
        bindings=[BindingModel(**b) for b in passing_units],
    )
    code_cov = eval_code_coverage(cov_spec, repo_root)

    print(json.dumps({
        "proposed_path": str(proposed_path),
        "violations_path": str(violations_path),
        "enriched_nodes": len(enriched_spec.nodes),
        "enriched_edges": len(enriched_spec.edges),
        "adherent_guards": len(adherent_guards),
        "violated_guards": len(violated_guards),
        "passing_unit_bindings": len(passing_units),
        "failing_unit_bindings": len(failing_units),
        "code_binding_satisfaction": code_cov["code_binding_satisfaction"],
        "ast_node_coverage": code_cov["ast_node_coverage"],
    }, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
