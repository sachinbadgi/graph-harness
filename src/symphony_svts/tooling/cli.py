"""Unified CLI entrypoint (symphony-svts lint | schema | drift | scaffold)."""

import argparse
import json
from pathlib import Path
import sys
from typing import List, Optional

from symphony_svts.codegen import compile_spec, generate_tests
from symphony_svts.schema import load_spec
from symphony_svts.tooling.drift import detect_openapi_drift, detect_schema_boundary_gaps
from symphony_svts.tooling.lint import generate_arch_tests, generate_json_schema, lint_spec_directory, validate_code_how
from symphony_svts.tooling.report import collect_po_todos, compute_dual_coverage, write_svts_report
from symphony_svts.tooling.scaffold import scaffold_from_openapi, scaffold_what_from_how


def main(argv: Optional[List[str]] = None) -> int:
    parser = argparse.ArgumentParser(prog="symphony-svts")
    sub = parser.add_subparsers(dest="cmd", required=True)
    p_lint = sub.add_parser("lint"); p_lint.add_argument("directory"); p_lint.add_argument("--strict-completeness", action="store_true"); p_lint.add_argument("--depth", choices=["L1", "L2", "L3"], default="L1")
    p_sch = sub.add_parser("schema"); p_sch.add_argument("spec"); p_sch.add_argument("--out", default="build/spec-schema.json"); p_sch.add_argument("--generic", action="store_true")
    p_dr = sub.add_parser("drift"); p_dr.add_argument("spec"); p_dr.add_argument("openapi")
    p_sc = sub.add_parser("scaffold"); p_sc.add_argument("openapi"); p_sc.add_argument("--out", default=None)
    p_sw = sub.add_parser("scaffold-what"); p_sw.add_argument("how_spec"); p_sw.add_argument("--out", default=None)
    p_cov = sub.add_parser("coverage"); p_cov.add_argument("spec"); p_cov.add_argument("--report-dir", default=None); p_cov.add_argument("--coverage", default="edge", choices=["edge", "prime", "full"]); p_cov.add_argument("--openapi", default=None); p_cov.add_argument("--repo-root", default=None); p_cov.add_argument("--registry", action="append", default=[]); p_cov.add_argument("--allow-untrusted-plugins", action="store_true"); p_cov.add_argument("--fail-on-gap", action="store_true"); p_cov.add_argument("--depth", choices=["L1", "L2", "L3"], default="L1")
    p_mut = sub.add_parser("mutate"); p_mut.add_argument("repo_root"); p_mut.add_argument("--target", action="append", required=True); p_mut.add_argument("--test", action="append", required=True); p_mut.add_argument("--min-score", type=float, default=1.0); p_mut.add_argument("--max-mutants", type=int, default=20)
    p_gen = sub.add_parser("generate"); p_gen.add_argument("spec"); p_gen.add_argument("--out", default="tests/generated"); p_gen.add_argument("--coverage", default="edge", choices=["edge", "prime", "full"]); p_gen.add_argument("--strict", action="store_true"); p_gen.add_argument("--parametrize", action="store_true"); p_gen.add_argument("--registry", action="append", default=[]); p_gen.add_argument("--allow-untrusted-plugins", action="store_true")
    p_cc = sub.add_parser("code-check"); p_cc.add_argument("spec"); p_cc.add_argument("--root", default="."); p_cc.add_argument("--allow-untrusted-adapters", action="store_true")
    p_ga = sub.add_parser("generate-arch", aliases=["generate-arch-tests"]); p_ga.add_argument("spec"); p_ga.add_argument("--root", default="."); p_ga.add_argument("--out", default="build/generated_arch")
    raw = argv if argv is not None else sys.argv[1:]
    rev_dispatch = None
    if any(k in ("scaffold-code", "ast-drift", "generate-units", "init-app", "design-guide", "design-check", "verify", "depth-check", "-h", "--help") or k.startswith("--depth") for k in raw):
        from symphony_svts.verify.cli_ext import depth_findings, dispatch_ext_cli as rev_dispatch, register_ext_cli
        register_ext_cli(sub)
    args = parser.parse_args(argv)
    if rev_dispatch is not None and (rc := rev_dispatch(args)) is not None: return rc
    if args.cmd == "code-check": errs = validate_code_how(load_spec(args.spec), repo_root=args.root, **({"allow_untrusted_adapters": True} if args.allow_untrusted_adapters else {})); print("\n".join(errs) if errs else "OK"); return 1 if errs else 0
    if args.cmd in ("generate-arch", "generate-arch-tests"): print(generate_arch_tests(args.spec, repo_root=args.root, out_dir=args.out)); return 0
    if args.cmd == "lint": errs = lint_spec_directory(args.directory, strict_completeness=args.strict_completeness) + (depth_findings(args.directory, args.depth) if args.depth != "L1" else []); print("\n".join(errs) if errs else "OK"); return 1 if errs else 0
    if args.cmd == "schema": print(generate_json_schema(load_spec(args.spec), out_path=args.out, include_node_enums=not args.generic)); return 0
    if args.cmd == "drift":
        res = {**detect_openapi_drift(s := load_spec(args.spec), o := json.loads(Path(args.openapi).read_text(encoding="utf-8"))), **detect_schema_boundary_gaps(s, o)}; print(json.dumps(res, indent=2)); return 1 if (res["has_drift"] or res["has_gaps"]) else 0
    if args.cmd == "coverage":
        spec, skels, _ = compile_spec(args.spec, coverage=args.coverage, **({"allow_untrusted_plugins": True} if args.allow_untrusted_plugins else {}), **({"extra_plugins": tuple(args.registry)} if args.registry else {}))
        cov = compute_dual_coverage(spec, skels, openapi=(json.loads(Path(args.openapi).read_text(encoding="utf-8")) if args.openapi else None), spec_dir=args.spec, repo_root=args.repo_root); cov.update({"depth": args.depth, "depth_findings": depth_findings(spec, args.depth)} if args.depth != "L1" else {})
        if args.report_dir: write_svts_report(spec, skels, out_dir=args.report_dir, cov=cov)
        print(json.dumps(cov, indent=2))
        if cov["todo_items"]: print("\n=== Product Owner TODOs ===\n" + "\n".join(f"- [ ] {t}" for t in cov["todo_items"]), file=sys.stderr)
        return 1 if args.fail_on_gap and (cov["what_nodes"] == 0 or any(cov.get(k) for k in ("unbound_whats", "unsatisfied_bindings", "uncovered_how_nodes", "uncovered_how_edges", "rbac_gaps", "auth_gaps", "state_gaps", "todo_items", "depth_findings"))) else 0
    if args.cmd == "mutate":
        from symphony_svts.mutation import run_mutation_audit
        res = run_mutation_audit(args.repo_root, args.target, args.test, max_mutants_per_file=args.max_mutants); print(json.dumps(res, indent=2)); return 1 if res["mutation_score"] < args.min_score else 0
    if args.cmd == "scaffold-what": scaffold_what_from_how(load_spec(args.how_spec), out_path=args.out); return 0
    if args.cmd == "generate":
        generate_tests(args.spec, output_dir=args.out, strict=args.strict, coverage=args.coverage, **({"allow_untrusted_plugins": True} if args.allow_untrusted_plugins else {}), **({"parametrize": True} if args.parametrize else {}), **({"extra_plugins": tuple(args.registry)} if args.registry else {}))
        if (todos := collect_po_todos(load_spec(args.spec), spec_dir=args.spec)): print("\n=== Product Owner TODOs ===\n" + "\n".join(f"- [ ] {t}" for t in todos))
        return 0
    scaffold_from_openapi(json.loads(Path(args.openapi).read_text(encoding="utf-8")), out_path=args.out); return 0

if __name__ == "__main__": raise SystemExit(main())
