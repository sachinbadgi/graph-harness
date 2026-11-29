"""Layer 3: Pytest plugin hooks for specification-driven test compilation and execution."""

from typing import Any, List

from symphony_svts.codegen import cardinality_cases, compile_spec, generate_tests
from symphony_svts.solver import TopologySkeleton


def pytest_addoption(parser: Any) -> None:
    """Adds --spec, --generate-only, --emit-tests, --strict-spec, and --out options to pytest CLI."""
    parser.addoption("--spec", action="store", default=None, help="Path to YAML requirements graph specification")
    parser.addoption("--generate-only", action="store_true", default=False, help="Generate test files without running them")
    parser.addoption("--emit-tests", action="store_true", default=False, help="Write standalone .py test files to --out")
    parser.addoption("--strict-spec", action="store_true", default=False, help="Fail if spec has silent transitions or liveness traps")
    parser.addoption("--out", action="store", default="tests/generated", help="Directory to save generated tests")


def pytest_configure(config: Any) -> None:
    """Invoked when pytest starts: compiles spec in-memory or emits test files if requested."""
    spec_path = config.getoption("--spec")
    if not spec_path:
        return
    strict = bool(config.getoption("--strict-spec"))
    if config.getoption("--generate-only") or config.getoption("--emit-tests"):
        generate_tests(spec_path, output_dir=config.getoption("--out"), strict=strict)
        if config.getoption("--generate-only"):
            config.option.collectonly = True
    else:
        spec, skeletons, roles = compile_spec(spec_path, strict=strict)
        config._svts_compiled = (spec, skeletons, roles)


def pytest_generate_tests(metafunc: Any) -> None:
    """Dynamically parameterizes svts_case fixture from compiled --spec without disk codegen."""
    if "svts_case" not in metafunc.fixturenames:
        return
    compiled = getattr(metafunc.config, "_svts_compiled", None)
    if not compiled:
        metafunc.parametrize("svts_case", [])
        return
    spec, skeletons, roles = compiled
    cases = []
    for skel in skeletons:
        card = cardinality_cases(skel.step_nodes[-1]) if skel.step_nodes else []
        for count, exp_ok in (card or [(1, True)]):
            cases.append({"skeleton": skel, "spec": spec, "roles": roles, "count": count, "expect_ok": exp_ok})
    metafunc.parametrize("svts_case", cases, ids=[f"{c['skeleton'].topology.value}_{c['skeleton'].name}_c{c['count']}" for c in cases])


def load_spec_and_generate_skeletons(spec_path: str) -> List[TopologySkeleton]:
    """Loads spec YAML, validates via Pydantic, builds KG, and synthesizes minimal topologies."""
    _, skeletons, _ = compile_spec(spec_path)
    return skeletons
