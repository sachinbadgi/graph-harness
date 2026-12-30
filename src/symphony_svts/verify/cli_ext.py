"""Unified CLI extensions for init-app, design advisors, evidence verify, and depth audits."""

from __future__ import annotations

import inspect
import json
from pathlib import Path
from typing import Any, Callable, Dict, List, Optional, Sequence, Union

from symphony_svts.advisors import check_rule_tightens, load_design_advisors
from symphony_svts.advisors.ux_ifml import register_ux_ifml_advisor
from symphony_svts.profiles.init_app import init_app
from symphony_svts.reverse.bridge import dispatch_reverse_cli, register_reverse_cli
from symphony_svts.schema import DomainSpec, load_spec
from symphony_svts.verify import audit_depth, verify_executed_evidence

_BUILTIN_ADVISORS: Dict[str, Callable[[], Any]] = {
    "ux_ifml": register_ux_ifml_advisor,
}
_EXT_CMDS = frozenset({
    "init-app",
    "design-guide",
    "design-check",
    "verify",
    "depth-check",
})


def _resolve_advisors(names: Sequence[str]) -> List[Any]:
    requested = list(dict.fromkeys(names))
    if not requested:
        return []
    loaded = load_design_advisors(requested)
    seen = {type(a).__name__ for a in loaded}
    for name in requested:
        factory = _BUILTIN_ADVISORS.get(name)
        if factory is None:
            continue
        inst = factory()
        if type(inst).__name__ not in seen:
            loaded.append(inst)
            seen.add(type(inst).__name__)
    return loaded


def depth_findings(spec_or_path: Union[DomainSpec, str, Path], depth: str = "L1") -> List[str]:
    """Run progressive SDLC depth audit when depth != 'L1'."""
    if depth == "L1":
        return []
    spec = spec_or_path if isinstance(spec_or_path, DomainSpec) else load_spec(spec_or_path)
    return audit_depth(spec, depth=depth)


def register_ext_cli(sub: Any) -> None:
    """Register reverse-engineering and v2.5 extension subcommands on the CLI parser."""
    register_reverse_cli(sub)
    p_ia = sub.add_parser("init-app")
    p_ia.add_argument("openapi")
    p_ia.add_argument("--repo-root", required=True)
    p_ia.add_argument("--out", required=True)
    p_ia.add_argument("--domain", default="App")

    for name in ("design-guide", "design-check"):
        p_d = sub.add_parser(name)
        p_d.add_argument("spec")
        p_d.add_argument("--advisor", action="append", default=[])
        p_d.add_argument("--root", default=None)

    p_vf = sub.add_parser("verify")
    p_vf.add_argument("spec")
    p_vf.add_argument("--evidence", required=True)
    p_vf.add_argument("--fail-on-unverified", action="store_true")

    p_dp = sub.add_parser("depth-check")
    p_dp.add_argument("spec")
    p_dp.add_argument("--depth", choices=["L1", "L2", "L3"], default="L1")


def dispatch_ext_cli(args: Any) -> Optional[int]:
    """Handle reverse and extension CLI subcommands, returning None for core commands."""
    if args.cmd not in _EXT_CMDS:
        return dispatch_reverse_cli(args)

    if args.cmd == "init-app":
        files = init_app(args.openapi, args.repo_root, args.out, domain=args.domain)
        print(json.dumps({"out": str(args.out), "files": files}, indent=2))
        return 0

    if args.cmd in ("design-guide", "design-check"):
        spec = load_spec(args.spec)
        root_path = Path(args.root) if args.root else None
        advisors = _resolve_advisors(args.advisor)
        if args.cmd == "design-guide":
            out: List[str] = []
            for adv in advisors:
                params = inspect.signature(adv.guide).parameters
                out.extend(adv.guide(spec, root=root_path) if "root" in params else adv.guide(spec))
            print("\n".join(out) if out else "OK")
            return 0
        findings = check_rule_tightens(spec)
        for adv in advisors:
            findings.extend(adv.check(spec, root=root_path))
        print("\n".join(findings) if findings else "OK")
        return 1 if findings else 0

    if args.cmd == "verify":
        res = verify_executed_evidence(
            load_spec(args.spec),
            args.evidence,
            fail_on_unverified=bool(args.fail_on_unverified),
        )
        print(json.dumps(res, indent=2))
        return 1 if (args.fail_on_unverified and not res["verified"]) else 0

    findings = depth_findings(args.spec, args.depth)
    print("\n".join(findings) if findings else "OK")
    return 1 if findings else 0
