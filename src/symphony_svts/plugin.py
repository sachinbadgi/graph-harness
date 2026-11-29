"""Layer 3: Pytest plugin hooks for specification-driven test compilation and execution."""

from typing import Any
import yaml

from symphony_svts.codegen import generate_tests
from symphony_svts.graph import build_kg
from symphony_svts.schema import DomainSpec
from symphony_svts.solver import minimize_tests, sample_topologies


def pytest_addoption(parser: Any) -> None:
    """Adds --spec, --generate-only, and --out options to pytest CLI."""
    parser.addoption(
        "--spec",
        action="store",
        default=None,
        help="Path to YAML requirements graph specification",
    )
    parser.addoption(
        "--generate-only",
        action="store_true",
        default=False,
        help="Generate test files without running them",
    )
    parser.addoption(
        "--out",
        action="store",
        default="tests/generated",
        help="Directory to save generated tests",
    )


def pytest_configure(config: Any) -> None:
    """Invoked when pytest starts: compiles spec into tests if --spec is provided."""
    spec_path = config.getoption("--spec")
    if spec_path:
        out_dir = config.getoption("--out")
        generate_tests(spec_path, output_dir=out_dir)
        if config.getoption("--generate-only"):
            config.option.collectonly = True


def load_spec_and_generate_skeletons(spec_path: str) -> Any:
    """Loads spec YAML, validates via Pydantic, builds KG, and synthesizes minimal topologies."""
    with open(spec_path, "r", encoding="utf-8") as f:
        data = yaml.safe_load(f)

    spec = DomainSpec(**data)
    g = build_kg(spec.nodes, spec.edges, allow_cycles=True)
    all_skeletons = sample_topologies(g)
    return minimize_tests(g, all_skeletons)
