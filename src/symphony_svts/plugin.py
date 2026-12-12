"""Layer 3: Pytest plugin hooks for specification-driven test compilation and execution."""

from pathlib import Path
from typing import Any, List
import pytest

from symphony_svts.codegen import TOPOLOGY_MARKERS, compile_spec, expand_skeleton_cases, generate_tests
from symphony_svts.runtime import ExecutionTraceLogger
from symphony_svts.schema import DomainSpec, detect_openapi_drift, read_yaml
from symphony_svts.solver import TopologySkeleton


def ensure_storage_states(spec: DomainSpec, playwright: Any, browser_type: Any = None) -> List[Path]:
    """Logs in once per Role/AuthSessionState missing its storage_state file."""
    created: List[Path] = []
    for n in spec.nodes:
        ss = n.get("storage_state")
        if n.get("type") in ("Role", "AuthSessionState") and ss and n.get("login_url") and n.get("login_button") and not Path(ss).exists():
            Path(ss).parent.mkdir(parents=True, exist_ok=True)
            browser = (browser_type or playwright.chromium).launch()
            try:
                ctx = browser.new_context(base_url=spec.base_url); page = ctx.new_page()
                page.goto(n["login_url"]); page.get_by_role("button", name=n["login_button"]).click()
                ctx.storage_state(path=ss); created.append(Path(ss))
            finally: browser.close()
    return created


@pytest.fixture(scope="session", autouse=True)
def _svts_storage_states(request: Any) -> None:
    compiled = getattr(request.config, "_svts_compiled", None)
    if compiled and any(n.get("type") in ("Role", "AuthSessionState") and n.get("storage_state") and not Path(n["storage_state"]).exists() for n in compiled[0].nodes):
        ensure_storage_states(compiled[0], request.getfixturevalue("playwright"), browser_type=request.getfixturevalue("browser_type"))


def filter_skeletons_by_story(skeletons: List[TopologySkeleton], story_path: str) -> List[TopologySkeleton]:
    """Filters synthesized skeletons to those covering edges introduced in a story YAML."""
    raw = read_yaml(story_path)
    story_edges = {(e["source"], e["target"]) for e in raw.get("edges", []) if "source" in e and "target" in e}
    return [s for s in skeletons if s.edges & story_edges]


def pytest_addoption(parser: Any) -> None:
    """Adds --spec, --story, --generate-only, --emit-tests, --strict-spec, and --out options to pytest CLI."""
    parser.addoption("--spec", action="store", default=None, help="Path to YAML requirements graph specification")
    parser.addoption("--story", action="store", default=None, help="Filter tests to edges from a story YAML")
    parser.addoption("--generate-only", action="store_true", default=False, help="Generate test files without running them")
    parser.addoption("--emit-tests", action="store_true", default=False, help="Write standalone .py test files to --out")
    parser.addoption("--strict-spec", action="store_true", default=False, help="Fail if spec has silent transitions or liveness traps")
    parser.addoption("--coverage", action="store", default="edge", choices=["edge", "prime", "full"], help="Coverage policy: edge, prime, or full")
    parser.addoption("--check-drift", action="store", default=None, help="Path to OpenAPI JSON/YAML to check endpoint drift")
    parser.addoption("--out", action="store", default="tests/generated", help="Directory to save generated tests")
    parser.addoption("--trace-out", action="store", default=None, help="Path to write JSONL execution trace logs")
    parser.addoption("--registry", action="append", default=[], help="Plugin module:func ref(s) to register handlers/types")
    parser.addoption("--allow-untrusted-plugins", action="store_true", default=False, help="Allow --registry plugins outside symphony_svts.*")


@pytest.fixture(scope="session")
def svts_trace_logger(request: Any) -> ExecutionTraceLogger: return ExecutionTraceLogger(out_path=request.config.getoption("--trace-out"))


def pytest_configure(config: Any) -> None:
    """Invoked when pytest starts: compiles spec in-memory or emits test files if requested."""
    for m in TOPOLOGY_MARKERS.values(): config.addinivalue_line("markers", f"{m}: SVTS topology marker")
    if not (spec_path := config.getoption("--spec")): return
    strict, coverage, openapi_path = bool(config.getoption("--strict-spec")), config.getoption("--coverage"), config.getoption("--check-drift")
    extra_plugins, allow_untrusted = tuple(config.getoption("--registry") or ()), bool(config.getoption("--allow-untrusted-plugins"))
    if openapi_path:
        import json
        spec_obj, _, _ = compile_spec(spec_path, strict=False, coverage=coverage, extra_plugins=extra_plugins, allow_untrusted_plugins=allow_untrusted)
        drift = detect_openapi_drift(spec_obj, json.loads(Path(openapi_path).read_text(encoding="utf-8")))
        if drift["has_drift"] and strict: raise ValueError(f"OpenAPI drift detected: {drift}")
    if config.getoption("--generate-only") or config.getoption("--emit-tests"):
        generate_tests(spec_path, output_dir=config.getoption("--out"), strict=strict, coverage=coverage, extra_plugins=extra_plugins, allow_untrusted_plugins=allow_untrusted)
        if config.getoption("--generate-only"): config.option.collectonly = True
    else:
        spec, skeletons, roles = compile_spec(spec_path, strict=strict, coverage=coverage, extra_plugins=extra_plugins, allow_untrusted_plugins=allow_untrusted)
        if (story_path := config.getoption("--story")): skeletons = filter_skeletons_by_story(skeletons, story_path)
        config._svts_compiled = (spec, skeletons, roles, coverage)


def pytest_generate_tests(metafunc: Any) -> None:
    """Dynamically parameterizes svts_case fixture from compiled --spec without disk codegen."""
    if "svts_case" not in metafunc.fixturenames:
        return
    compiled = getattr(metafunc.config, "_svts_compiled", None)
    if not compiled:
        metafunc.parametrize("svts_case", [])
        return
    spec, skeletons, roles, coverage = compiled
    cases = []
    for skel in skeletons:
        for case in expand_skeleton_cases(skel, coverage=coverage, temporal_baselines=spec.temporal_baselines):
            cases.append({"skeleton": skel, "spec": spec, "roles": roles, **case})
    metafunc.parametrize("svts_case", cases, ids=[f"{c['skeleton'].topology.value}_{c['skeleton'].name}_c{c['count']}" for c in cases])


def load_spec_and_generate_skeletons(spec_path: str) -> List[TopologySkeleton]:
    """Loads spec YAML, validates via Pydantic, builds KG, and synthesizes minimal topologies."""
    _, skeletons, _ = compile_spec(spec_path)
    return skeletons
