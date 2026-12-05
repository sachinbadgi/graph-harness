"""Unified CLI entrypoint (symphony-svts lint | schema | drift | scaffold)."""

import argparse
import json
from pathlib import Path
from typing import List, Optional
import yaml

from symphony_svts.codegen import compile_spec, generate_tests
from symphony_svts.schema import DomainSpec, load_spec_directory
from symphony_svts.tooling.drift import detect_openapi_drift
from symphony_svts.tooling.lint import generate_json_schema, lint_spec_directory
from symphony_svts.tooling.report import compute_dual_coverage, write_svts_report
from symphony_svts.tooling.scaffold import scaffold_from_openapi, scaffold_what_from_how


def main(argv: Optional[List[str]] = None) -> int:
    parser = argparse.ArgumentParser(prog="symphony-svts")
    sub = parser.add_subparsers(dest="cmd", required=True)
    p_lint = sub.add_parser("lint"); p_lint.add_argument("directory")
    p_sch = sub.add_parser("schema"); p_sch.add_argument("spec"); p_sch.add_argument("--out", default="build/spec-schema.json")
    p_dr = sub.add_parser("drift"); p_dr.add_argument("spec"); p_dr.add_argument("openapi")
    p_sc = sub.add_parser("scaffold"); p_sc.add_argument("openapi"); p_sc.add_argument("--out", default=None)
    p_sw = sub.add_parser("scaffold-what"); p_sw.add_argument("how_spec"); p_sw.add_argument("--out", default=None)
    p_cov = sub.add_parser("coverage"); p_cov.add_argument("spec"); p_cov.add_argument("--report-dir", default=None); p_cov.add_argument("--coverage", default="edge", choices=["edge", "prime", "full"])
    p_gen = sub.add_parser("generate"); p_gen.add_argument("spec"); p_gen.add_argument("--out", default="tests/generated"); p_gen.add_argument("--coverage", default="edge", choices=["edge", "prime", "full"]); p_gen.add_argument("--strict", action="store_true")
    args = parser.parse_args(argv)
    if args.cmd == "lint":
        errs = lint_spec_directory(args.directory)
        print("\n".join(errs) if errs else "OK")
        return 1 if errs else 0
    if args.cmd == "schema":
        p = Path(args.spec)
        spec = load_spec_directory(str(p)) if p.is_dir() else DomainSpec(**(yaml.safe_load(p.read_text(encoding="utf-8")) or {}))
        print(generate_json_schema(spec, out_path=args.out))
        return 0
    if args.cmd == "drift":
        spec = DomainSpec(**(yaml.safe_load(Path(args.spec).read_text(encoding="utf-8")) or {}))
        res = detect_openapi_drift(spec, json.loads(Path(args.openapi).read_text(encoding="utf-8")))
        print(json.dumps(res, indent=2))
        return 1 if res["has_drift"] else 0
    if args.cmd == "coverage":
        spec, skels, _ = compile_spec(args.spec, coverage=args.coverage)
        cov = compute_dual_coverage(spec, skels)
        if args.report_dir:
            write_svts_report(spec, skels, out_dir=args.report_dir)
        print(json.dumps(cov, indent=2))
        return 0
    if args.cmd == "scaffold-what":
        how_spec = DomainSpec(**(yaml.safe_load(Path(args.how_spec).read_text(encoding="utf-8")) or {}))
        scaffold_what_from_how(how_spec, out_path=args.out)
        return 0
    if args.cmd == "generate":
        generate_tests(args.spec, output_dir=args.out, strict=args.strict, coverage=args.coverage)
        return 0
    scaffold_from_openapi(json.loads(Path(args.openapi).read_text(encoding="utf-8")), out_path=args.out)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
