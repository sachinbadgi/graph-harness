"""ArchUnit-Style Deterministic Architecture Tests for SYMPHONY-SVTS.

These tests enforce the architectural invariants and design constraints
established in docs/design.html:
1. Strict 3-Layer Decoupling (Layer 1 -> Layer 2 -> Layer 3).
2. Purity & Non-LLM Invariant (Zero LLM / banned libraries).
3. Contract Invariant (6 canonical EoG topology patterns).
4. Deterministic DAG validation (rejection of cyclic graphs).
5. Lean Glue Code Budget (preventing over-engineering).
"""

import inspect
from pathlib import Path
import pytest
from pytest_archon import archrule

import symphony_svts
from symphony_svts.graph import CycleDetectedError, build_kg, diagnose_failure
from symphony_svts.schema import DomainSpec
from symphony_svts.solver import TopologyPattern, minimize_tests, sample_topologies


# ─────────────────────────────────────────────────────────────────────────────
# 1. LAYER DEPENDENCY & ISOLATION RULES (pytest-archon)
# ─────────────────────────────────────────────────────────────────────────────

def test_layer1_graph_engine_must_not_depend_on_upper_layers():
    """Layer 1 (Graph Engine & Solver) must have no dependencies on Layer 2 or Layer 3."""
    (
        archrule("layer1_isolation")
        .match("symphony_svts.graph")
        .should_not_import(
            "symphony_svts.schema",
            "symphony_svts.codegen",
            "symphony_svts.plugin",
            "symphony_svts.runtime",
            "playwright.*",
        )
        .check("symphony_svts")
    )


def test_layer1_solver_must_not_depend_on_upper_layers():
    """Layer 1 SVTS Solver must not depend on Code Gen or Execution layers."""
    (
        archrule("layer1_solver_isolation")
        .match("symphony_svts.solver")
        .should_not_import(
            "symphony_svts.schema",
            "symphony_svts.codegen",
            "symphony_svts.plugin",
            "symphony_svts.runtime",
            "playwright.*",
        )
        .check("symphony_svts")
    )


def test_layer2_codegen_must_not_depend_on_execution_layer():
    """Layer 2 (Domain Schema & Code Gen) may import Layer 1, but must NOT depend on Layer 3."""
    (
        archrule("layer2_no_layer3_dependency")
        .match("symphony_svts.codegen", "symphony_svts.schema")
        .should_not_import(
            "symphony_svts.plugin",
            "symphony_svts.runtime",
        )
        .check("symphony_svts")
    )


# ─────────────────────────────────────────────────────────────────────────────
# 2. PURITY & NON-LLM INVARIANTS (Strict Zero-LLM Policy)
# ─────────────────────────────────────────────────────────────────────────────

@pytest.mark.parametrize(
    "banned_package",
    [
        "openai",
        "anthropic",
        "langchain",
        "llama_index",
        "transformers",
        "torch",
        "google.generativeai",
        "pyDatalog",   # Removed in v2.2 (unmaintained)
        "neo4j",       # Removed in v2.0
        "click",       # Removed in v2.2 (in favor of conftest plugin)
    ],
)
def test_no_banned_or_llm_dependencies(banned_package: str):
    """The entire codebase must remain strictly deterministic with NO LLMs or banned packages."""
    (
        archrule(f"no_{banned_package}")
        .match("symphony_svts.*")
        .should_not_import(f"{banned_package}*")
        .check("symphony_svts")
    )


# ─────────────────────────────────────────────────────────────────────────────
# 3. CANONICAL SPECIFICATION & CONTRACT INVARIANTS
# ─────────────────────────────────────────────────────────────────────────────

def test_six_canonical_topology_motifs():
    """The framework must support exactly the 6 canonical EoG reasoning topologies."""
    expected_topologies = {"1p", "2p", "3p", "2i", "ip", "pi"}
    actual_topologies = {p.value for p in TopologyPattern}
    assert actual_topologies == expected_topologies, (
        f"Topologies must strictly match EoG specification: {expected_topologies}"
    )


def test_dag_cycle_rejection():
    """Graph engine must reject cyclic requirement graphs deterministically."""
    cyclic_nodes = [{"id": "A"}, {"id": "B"}]
    cyclic_edges = [
        {"source": "A", "target": "B"},
        {"source": "B", "target": "A"},  # Cycle!
    ]
    with pytest.raises(CycleDetectedError):
        build_kg(cyclic_nodes, cyclic_edges)


def test_test_suite_minimization_contract():
    """Minimization algorithm must produce 100% edge coverage with minimal skeleton count."""
    nodes = [{"id": "s"}, {"id": "a"}, {"id": "b"}, {"id": "t"}]
    edges = [
        {"source": "s", "target": "a"},
        {"source": "a", "target": "t"},
        {"source": "s", "target": "b"},
        {"source": "b", "target": "t"},
    ]
    g = build_kg(nodes, edges)
    all_skeletons = sample_topologies(g)
    minimized = minimize_tests(g, all_skeletons)

    # All edges in g must be covered by the minimized test suite
    covered_edges = set().union(*(skel.edges for skel in minimized))
    assert covered_edges == set(g.edges()), "Minimized test suite must cover 100% of graph edges"
    assert len(minimized) <= len(all_skeletons), "Minimized suite must be <= total sampled skeletons"


# ─────────────────────────────────────────────────────────────────────────────
# 4. LEAN GLUE CODE BUDGET INVARIANT (< 350 Lines Total)
# ─────────────────────────────────────────────────────────────────────────────

def test_lean_glue_code_budget():
    """The entire framework's glue code must remain lean (< 350 lines across Python source)."""
    src_dir = Path(symphony_svts.__file__).parent
    py_files = list(src_dir.glob("*.py"))
    assert len(py_files) > 0

    total_lines = 0
    for py_file in py_files:
        lines = [line.strip() for line in py_file.read_text(encoding="utf-8").splitlines()]
        # Count non-empty, non-comment lines
        code_lines = [line for line in lines if line and not line.startswith("#")]
        total_lines += len(code_lines)

    assert total_lines < 350, (
        f"Glue code budget exceeded! Expected < 350 LOC, found {total_lines}. "
        "Do not over-engineer; keep standard open-source libraries doing the heavy lifting."
    )
