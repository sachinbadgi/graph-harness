"""Unified CLI entrypoint (symphony-svts lint | schema | drift | scaffold)."""

import argparse
import json
from pathlib import Path
from typing import List, Optional
import yaml

from symphony_svts.schema import DomainSpec, load_spec_directory
from symphony_svts.tooling.drift import detect_openapi_drift
from symphony_svts.tooling.lint import generate_json_schema, lint_spec_directory
from symphony_svts.tooling.scaffold import scaffold_from_openapi


def main(argv: Optional[List[str]] = None) -> int:
    parser = argparse.ArgumentParser(prog="symphony-svts")
    sub = parser.add_subparsers(dest="cmd", required=True)
    p_lint = sub.add_parser("lint"); p_lint.add_argument("directory")
    p_sch = sub.add_parser("schema"); p_sch.add_argument("spec"); p_sch.add_argument("--out", default="build/spec-schema.json")
    p_dr = sub.add_parser("drift"); p_dr.add_argument("spec"); p_dr.add_argument("openapi")
    p_sc = sub.add_parser("scaffold"); p_sc.add_argument("openapi"); p_sc.add_argument("--out", default=None)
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
    scaffold_from_openapi(json.loads(Path(args.openapi).read_text(encoding="utf-8")), out_path=args.out)
    return 0
