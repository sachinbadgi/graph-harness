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
        .may_import("networkx", "networkx.*")
        .should_not_import(
            "symphony_svts.schema",
            "symphony_svts.dual_graph",
            "symphony_svts.codegen",
            "symphony_svts.behavior",
            "symphony_svts.temporal",
            "symphony_svts.temporal.*",
            "symphony_svts.finance.*",
            "symphony_svts.plugin",
            "symphony_svts.runtime",
            "playwright.*",
            "pytest.*",
        )
        .check("symphony_svts")
    )


def test_layer1_solver_must_not_depend_on_upper_layers():
    """Layer 1 SVTS Solver must not depend on Code Gen or Execution layers."""
    (
        archrule("layer1_solver_isolation")
        .match("symphony_svts.solver")
        .may_import("networkx", "networkx.*")
        .should_not_import(
            "symphony_svts.schema",
            "symphony_svts.dual_graph",
            "symphony_svts.codegen",
            "symphony_svts.behavior",
            "symphony_svts.temporal",
            "symphony_svts.temporal.*",
            "symphony_svts.finance.*",
            "symphony_svts.plugin",
            "symphony_svts.runtime",
            "playwright.*",
            "pytest.*",
        )
        .check("symphony_svts")
    )


def test_layer2_codegen_must_not_depend_on_execution_layer():
    """Layer 2 (Domain Schema & Code Gen) may import Layer 1, but must NOT depend on Layer 3 or test runners."""
    (
        archrule("layer2_no_layer3_dependency")
        .match("symphony_svts.codegen", "symphony_svts.schema", "symphony_svts.behavior", "symphony_svts.dual_graph")
        .should_not_import(
            "symphony_svts.plugin",
            "symphony_svts.runtime",
            "playwright.*",
            "pytest.*",
        )
        .check("symphony_svts")
    )


def test_layer2_internal_dag_ordering():
    """Layer 2 internal DAG: schema -> dual_graph/behavior -> codegen."""
    (
        archrule("layer2_schema_dag")
        .match("symphony_svts.schema")
        .should_not_import("symphony_svts.dual_graph", "symphony_svts.behavior", "symphony_svts.codegen")
        .check("symphony_svts")
    )
    (
        archrule("layer2_dual_graph_behavior_dag")
        .match("symphony_svts.dual_graph", "symphony_svts.behavior")
        .should_not_import("symphony_svts.codegen")
        .check("symphony_svts")
    )


def test_core_must_not_depend_on_finance_subpackage():
    """Core SVTS framework must remain domain-agnostic and never import finance.*."""
    (
        archrule("core_no_finance_dependency")
        .match(
            "symphony_svts.graph",
            "symphony_svts.solver",
            "symphony_svts.schema",
            "symphony_svts.behavior",
            "symphony_svts.codegen",
            "symphony_svts.dual_graph",
            "symphony_svts.plugin",
            "symphony_svts.runtime",
        )
        .should_not_import("symphony_svts.finance*", "symphony_svts.tooling.*", "symphony_svts.reverse*", "symphony_svts.ayurveda*")
        .check("symphony_svts")
    )


def test_tooling_subpackage_isolation():
    """Developer tooling subpackage must not depend on Layer 3, pytest, playwright, or sample apps."""
    (
        archrule("tooling_isolation")
        .match("symphony_svts.tooling", "symphony_svts.tooling.*")
        .should_not_import(
            "symphony_svts.plugin",
            "symphony_svts.runtime",
            "pytest.*",
            "playwright.*",
            "example_app.*",
            "lending_app.*",
            "shopping_app.*",
        )
        .check("symphony_svts")
    )


def test_finance_subpackage_isolation():
    """Finance standards subpackage must not depend on runtime, plugin, playwright, or apps."""
    (
        archrule("finance_isolation")
        .match("symphony_svts.finance.*")
        .should_not_import(
            "symphony_svts.plugin",
            "symphony_svts.runtime",
            "playwright.*",
            "pytest.*",
            "example_app.*",
            "lending_app.*",
            "shopping_app.*",
        )
        .check("symphony_svts")
    )


def test_layer3_plugin_isolation():
    """Layer 3 pytest plugin must remain decoupled from finance subpackage."""
    (
        archrule("layer3_plugin_isolation")
        .match("symphony_svts.plugin")
        .should_not_import("symphony_svts.finance.*")
        .check("symphony_svts")
    )


def test_temporal_subpackage_isolation():
    """Temporal subpackage must stay isolated from Layer 3 runtime, tooling, domains, and apps."""
    (
        archrule("temporal_isolation")
        .match("symphony_svts.temporal", "symphony_svts.temporal.*")
        .should_not_import(
            "symphony_svts.plugin",
            "symphony_svts.runtime",
            "symphony_svts.codegen",
            "symphony_svts.behavior",
            "symphony_svts.dual_graph",
            "symphony_svts.tooling.*",
            "symphony_svts.finance*",
            "symphony_svts.ayurveda*",
            "symphony_svts.reverse*",
            "playwright.*",
            "pytest.*",
            "example_app.*",
            "lending_app.*",
            "shopping_app.*",
        )
        .check("symphony_svts")
    )


def test_new_subpackages_layer_isolation():
    """profiles/, advisors/, verify/, and fixtures/ stay isolated from sample apps, LLMs, and each other's forbidden layers."""
    src_dir = Path(symphony_svts.__file__).parent
    if (src_dir / "profiles").exists():
        (
            archrule("profiles_isolation")
            .match("symphony_svts.profiles", "symphony_svts.profiles.*")
            .should_not_import("symphony_svts.plugin", "symphony_svts.runtime", "symphony_svts.finance*", "playwright.*", "pytest.*", "lending_app.*", "shopping_app.*")
            .check("symphony_svts")
        )
    if (src_dir / "advisors").exists():
        (
            archrule("advisors_zero_runtime_coupling")
            .match("symphony_svts.advisors", "symphony_svts.advisors.*")
            .should_not_import("symphony_svts.behavior", "symphony_svts.codegen", "symphony_svts.plugin", "symphony_svts.runtime", "playwright.*", "pytest.*")
            .check("symphony_svts")
        )
    if (src_dir / "verify").exists():
        (
            archrule("verify_isolation")
            .match("symphony_svts.verify", "symphony_svts.verify.*")
            .should_not_import("symphony_svts.plugin", "symphony_svts.finance*", "playwright.*", "lending_app.*", "shopping_app.*")
            .check("symphony_svts")
        )
    if (src_dir / "fixtures").exists():
        (
            archrule("fixtures_isolation")
            .match("symphony_svts.fixtures", "symphony_svts.fixtures.*")
            .should_not_import("symphony_svts.finance*", "symphony_svts.tooling.*", "lending_app.*", "shopping_app.*")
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


@pytest.mark.parametrize(
    "unapproved_dep",
    [
        "jsonref",
        "dirty_equals",
        "json_logic",
        "asteval",
        "simpleeval",
        "requests",
        "httpx",
        "fastapi",
        "flask",
        "sqlalchemy",
    ],
)
def test_no_unapproved_third_party_dependencies(unapproved_dep: str):
    """Enforce lean dependency budget: zero new third-party packages beyond the core 5."""
    (
        archrule(f"no_{unapproved_dep}")
        .match("symphony_svts.*")
        .should_not_import(f"{unapproved_dep}*")
        .check("symphony_svts")
    )


def test_framework_must_be_strictly_domain_agnostic():
    """Framework core (Layer 1, Layer 2, Layer 3) must never import domain-specific code."""
    (
        archrule("domain_agnosticism")
        .match("symphony_svts.*")
        .should_not_import("example_app.*", "lending_app.*", "shopping_app.*", "lalkitab.*")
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


def test_svts_synthesis_determinism_contract():
    """SVTS topology synthesis and code generation must be 100% deterministic and idempotent."""
    from symphony_svts.codegen import render_skeleton_test
    nodes = [{"id": "r", "type": "Actor"}, {"id": "p", "type": "ViewState", "route": "/"}]
    edges = [{"source": "r", "target": "p", "relation": "VISITS"}]
    g = build_kg(nodes, edges)
    skels1 = sample_topologies(g)
    skels2 = sample_topologies(g)
    assert [s.name for s in skels1] == [s.name for s in skels2]
    assert render_skeleton_test(skels1[0]) == render_skeleton_test(skels2[0])


def test_behavior_registry_extensibility_contract():
    """Behavior registry must allow dynamic extension without mutating Layer 1 engine."""
    from symphony_svts.behavior import register_node_handler, get_node_behavior, NODE_HANDLERS

    @register_node_handler("CustomWidget")
    def custom_handler(node, ctx):
        return f'# CustomWidget: {node.get("widget_id")}'

    try:
        assert "CustomWidget" in NODE_HANDLERS
        rendered = get_node_behavior({"id": "w1", "type": "CustomWidget", "widget_id": "test_id"})
        assert rendered == "# CustomWidget: test_id"
    finally:
        NODE_HANDLERS.pop("CustomWidget", None)


def test_zero_flake_semantic_locators_invariant():
    """Default ViewState behavior must emit semantic aria or url checks, never raw brittle CSS selectors."""
    from symphony_svts.behavior import get_node_behavior
    code = get_node_behavior({"id": "home", "type": "ViewState", "aria_snapshot": "- heading 'Home'"})
    assert "to_match_aria_snapshot" in code
    assert "#" not in code and "//" not in code


def test_min_cut_fault_isolation_contract():
    """Diagnose failure must partition graph such that root cannot reach failed node across critical edges."""
    nodes = [{"id": "root"}, {"id": "mid"}, {"id": "fail"}]
    edges = [{"source": "root", "target": "mid"}, {"source": "mid", "target": "fail"}]
    g = build_kg(nodes, edges)
    diag = diagnose_failure(g, "fail", "root")
    assert "critical_edges" in diag
    assert ("mid", "fail") in diag["critical_edges"]
    assert "fail" in diag["isolated_nodes"]


# ─────────────────────────────────────────────────────────────────────────────
# 4. LEAN GLUE CODE BUDGET INVARIANT (< 1090 Lines Core)
# ─────────────────────────────────────────────────────────────────────────────

def test_lean_glue_code_budget():
    """The entire framework's glue code must remain lean (< 1380 lines across core Python source)."""
    src_dir = Path(symphony_svts.__file__).parent
    py_files = list(src_dir.glob("*.py"))
    assert len(py_files) > 0

    total_lines = 0
    for py_file in py_files:
        lines = [line.strip() for line in py_file.read_text(encoding="utf-8").splitlines()]
        # Count non-empty, non-comment lines
        code_lines = [line for line in lines if line and not line.startswith("#")]
        total_lines += len(code_lines)

    assert total_lines < 1380, (
        f"Glue code budget exceeded! Expected < 1380 LOC, found {total_lines}. "
        "Do not over-engineer; keep standard open-source libraries doing the heavy lifting."
    )

    finance_lines = sum(
        1
        for py_file in (src_dir / "finance").rglob("*.py")
        for line in py_file.read_text(encoding="utf-8").splitlines()
        if line.strip() and not line.strip().startswith("#")
    )
    assert finance_lines < 985, f"Finance extension budget exceeded! Expected < 985 LOC, found {finance_lines}."

    tooling_dir = src_dir / "tooling"
    if tooling_dir.exists():
        tooling_lines = sum(
            1
            for py_file in tooling_dir.rglob("*.py")
            for line in py_file.read_text(encoding="utf-8").splitlines()
            if line.strip() and not line.strip().startswith("#")
        )
        assert tooling_lines < 560, f"Tooling budget exceeded! Expected < 560 LOC, found {tooling_lines}."

    for sub, cap in (("ayurveda", 2100), ("reverse", 680), ("temporal", 220), ("profiles", 420), ("advisors", 320), ("verify", 300), ("fixtures", 220)):
        if (src_dir / sub).exists():
            loc = sum(1 for p in (src_dir / sub).rglob("*.py") for l in p.read_text(encoding="utf-8").splitlines() if l.strip() and not l.strip().startswith("#"))
            assert loc < cap, f"{sub} budget exceeded! Expected < {cap} LOC, found {loc}."


def test_sample_topologies_prioritizes_security_barriers_under_max_skeletons():
    """Tight max_skeletons budgets must never starve PI or RBAC 403 security barriers."""
    g = build_kg(
        [
            {"id": "R_Admin", "type": "Role", "role": "ADMIN"},
            {"id": "R_Guest", "type": "Role", "role": "GUEST"},
            {"id": "R_User", "type": "Role", "role": "USER"},
            {"id": "S1", "type": "ViewState"},
            {"id": "Ep_Admin", "type": "ApiEndpointState", "endpoint": "/admin", "allowed_roles": ["ADMIN"]},
        ],
        [
            {"source": "R_Admin", "target": "S1"},
            {"source": "S1", "target": "Ep_Admin"},
            {"source": "R_Guest", "target": "Ep_Admin", "relation": "BLOCKED_BY"},
        ],
    )
    skels = sample_topologies(g, max_skeletons=2)
    assert len(skels) == 2
    assert all(s.topology == TopologyPattern.PI for s in skels)


def test_dominator_guards_and_pairwise_covering_arrays():
    """verify_dominator_guards proves chokepoints; synthesize_pairwise_cases covers all 2-way pairs."""
    from symphony_svts.graph import verify_dominator_guards
    from symphony_svts.solver import synthesize_pairwise_cases

    g = build_kg(
        [{"id": "Entry"}, {"id": "Auth"}, {"id": "Secret"}, {"id": "Bypass"}],
        [{"source": "Entry", "target": "Auth"}, {"source": "Auth", "target": "Secret"}],
    )
    assert verify_dominator_guards(g, "Entry", ["Auth"], ["Secret"])["is_guarded"]
    g.add_edge("Entry", "Bypass")
    g.add_edge("Bypass", "Secret")
    res = verify_dominator_guards(g, "Entry", ["Auth"], ["Secret"])
    assert not res["is_guarded"] and res["unguarded"] == ["Secret"]

    rows = synthesize_pairwise_cases({"role": ["ADMIN", "USER"], "state": ["DRAFT", "OPEN"], "amt": [0, 100]})
    pairs = {(r["role"], r["state"]) for r in rows}
    assert len(pairs) == 4 and len(rows) <= 4


# ─────────────────────────────────────────────────────────────────────────────
# 5. CORE OBJECTIVE & LAYER RESPONSIBILITY TESTS
# ─────────────────────────────────────────────────────────────────────────────

def test_requirements_schema_pure_why_and_what_contract():
    """Layer 2 Schema must strictly capture 'Why & What' semantics without operational code."""
    (
        archrule("schema_pure_semantics")
        .match("symphony_svts.schema")
        .should_not_import("playwright.*", "pytest.*")
        .check("symphony_svts")
    )

    spec_data = {
        "domain": "SampleWhyWhatDomain",
        "base_url": "http://127.0.0.1:8000",
        "nodes": [
            {"id": "user", "type": "Actor", "role": "customer"},
            {"id": "catalog", "type": "ViewState", "route": "/catalog", "aria_snapshot": "- heading 'Catalog'"},
        ],
        "edges": [
            {"source": "user", "target": "catalog", "relation": "VIEWS_CATALOG"}
        ],
    }
    spec = DomainSpec(**spec_data)
    assert spec.domain == "SampleWhyWhatDomain"
    assert len(spec.nodes) == 2
    dumped = spec.model_dump()
    assert "nodes" in dumped and "edges" in dumped


def test_codegen_adds_operational_how_contract():
    """Layer 2 Codegen must translate semantic topology skeletons into valid, executable Playwright tests."""
    import ast
    from symphony_svts.codegen import render_skeleton_test

    nodes = [
        {"id": "actor", "type": "Actor"},
        {"id": "page_home", "type": "ViewState", "route": "/home", "aria_snapshot": "- heading 'Welcome'"},
    ]
    edges = [{"source": "actor", "target": "page_home", "relation": "OPENS"}]
    g = build_kg(nodes, edges)
    skel = sample_topologies(g)[0]

    code = render_skeleton_test(skel)

    # 1. Must parse as valid Python AST without syntax errors
    parsed_ast = ast.parse(code)
    assert isinstance(parsed_ast, ast.Module)

    # 2. Must inject operational Playwright fixtures and test runner markers
    assert "import pytest" in code
    assert "from playwright.sync_api import Page, expect" in code
    assert "@pytest.mark.one_p" in code or f"@pytest.mark.{skel.topology.value}" in code
    assert "def test_svts_" in code
    assert "(page: Page)" in code

    # 3. Must contain operational execution and assertion logic
    assert 'page.goto("/home")' in code
    assert 'expect(page.locator("body")).to_match_aria_snapshot' in code


def test_behavior_extension_tiers_generic_and_app_specific():
    """Behavior registry must support both generic defaults and app-specific extensions with fallback."""
    from symphony_svts.behavior import (
        get_node_behavior,
        get_relation_behavior,
        register_node_handler,
        register_relation_handler,
        NODE_HANDLERS,
        RELATION_HANDLERS,
    )

    # Tier 1: Generic level default dispatch
    generic_node = {"id": "v1", "type": "ViewState", "route": "/generic"}
    generic_code = get_node_behavior(generic_node)
    assert 'page.goto("/generic")' in generic_code

    # Tier 2: App-specific extension registration
    @register_node_handler("CustomDomainWidget")
    def custom_domain_handler(node, ctx):
        return 'page.locator("#widget").wait_for(state="attached")'

    @register_relation_handler("EXECUTES_CUSTOM_STEP")
    def custom_rel_handler(edge, ctx):
        return f'# Custom step iteration: {edge.get("step", 1)}'

    try:
        assert "CustomDomainWidget" in NODE_HANDLERS
        assert "EXECUTES_CUSTOM_STEP" in RELATION_HANDLERS

        app_node = {"id": "widget_view", "type": "CustomDomainWidget"}
        app_code = get_node_behavior(app_node)
        assert 'page.locator("#widget").wait_for(state="attached")' in app_code

        app_edge = {"source": "a", "target": "b", "relation": "EXECUTES_CUSTOM_STEP", "step": 5}
        app_edge_code = get_relation_behavior(app_edge)
        assert "# Custom step iteration: 5" in app_edge_code
    finally:
        NODE_HANDLERS.pop("CustomDomainWidget", None)
        RELATION_HANDLERS.pop("EXECUTES_CUSTOM_STEP", None)

    # Tier 3: Unhandled custom node gracefully falls back to ViewState default
    unknown_node = {"id": "unknown_box", "type": "NonExistentNodeType", "route": "/fallback"}
    fallback_code = get_node_behavior(unknown_node)
    assert 'page.goto("/fallback")' in fallback_code


# ─────────────────────────────────────────────────────────────────────────────
# 6. ARCHITECTURAL CAPABILITY CONTRACT TESTS (v2.3 Enterprise Extensions)
# ─────────────────────────────────────────────────────────────────────────────

def test_gap1_contract_viewstate_form_interaction_codegen():
    """GAP 1: ViewState with form fields must emit semantic Playwright fill and click actions."""
    from symphony_svts.behavior import get_node_behavior
    node = {
        "id": "scr_input",
        "type": "ViewState",
        "route": "/form/new",
        "form": {
            "fields": [
                {"label": "Full Name", "value": "Subject A"},
                {"label": "Date of Birth", "value": "1985-05-15"},
            ],
            "submit_button": "Submit Registration",
        },
    }
    code = get_node_behavior(node)
    assert 'page.goto("/form/new")' in code
    assert 'page.get_by_label("Full Name").fill("Subject A")' in code
    assert 'page.get_by_label("Date of Birth").fill("1985-05-15")' in code
    assert 'page.get_by_role("button", name="Submit Registration").click()' in code


def test_gap2_contract_modular_spec_directory_aggregation(tmp_path):
    """GAP 2: Spec loader must aggregate modular YAML files into one unified DomainSpec."""
    from symphony_svts.schema import load_spec_directory
    (tmp_path / "01_screens.yaml").write_text("""
nodes:
  - id: screen_a
    type: ViewState
    route: "/a"
edges: []
""")
    (tmp_path / "02_apis.yaml").write_text("""
nodes:
  - id: api_b
    type: Endpoint
    endpoint: "/b"
edges:
  - source: screen_a
    target: api_b
    relation: CALLS
""")
    spec = load_spec_directory(str(tmp_path), domain="ModularDomain")
    assert spec.domain == "ModularDomain"
    assert len(spec.nodes) == 2
    assert len(spec.edges) == 1


def test_gap3_contract_negative_guardrail_invariant_barrier():
    """GAP 3: Negative guardrails on pi barrier edges must emit semantic alert assertions."""
    from symphony_svts.behavior import get_relation_behavior
    edge = {
        "source": "resource_panel",
        "target": "resource_panel",
        "relation": "BLOCKED_BY",
        "invariant": {
            "expect_alert": "Anti-Pattern Guardrail: Action forbidden under current security policy"
        },
    }
    code = get_relation_behavior(edge)
    assert 'expect(page.get_by_role("alert")).to_contain_text("Anti-Pattern Guardrail: Action forbidden under current security policy")' in code


def test_gap4_contract_endpoint_payload_assertions():
    """GAP 4: Endpoint nodes with assert_payload must emit structured JSON validation code."""
    from symphony_svts.behavior import get_node_behavior
    node = {
        "id": "api_calc",
        "type": "Endpoint",
        "method": "post",
        "endpoint": "/api/calculate",
        "assert_payload": {
            "status": "success",
            "score": 100,
        },
    }
    code = get_node_behavior(node)
    assert "expect(response).to_be_ok()" in code
    assert 'payload = response.json()' in code
    assert 'assert payload.get("status") == "success"' in code
    assert 'assert payload.get("score") == 100' in code


def test_gap5_contract_state_graph_cycles_produce_acyclic_trajectories():
    """GAP 5: State graphs with user loops must be accepted and synthesized into acyclic simple paths."""
    nodes = [
        {"id": "scr_input", "type": "ViewState", "route": "/input"},
        {"id": "scr_review", "type": "ViewState", "route": "/review"},
    ]
    edges = [
        {"source": "scr_input", "target": "scr_review", "relation": "PROCEEDS"},
        {"source": "scr_review", "target": "scr_input", "relation": "EDITS_INPUT"},  # Cycle!
    ]
    # In v2.3, build_kg allows state machine cycles when allow_cycles=True
    g = build_kg(nodes, edges, allow_cycles=True)
    skels = sample_topologies(g)
    assert len(skels) > 0
    # Every synthesized execution skeleton must be strictly acyclic (simple path)
    for skel in skels:
        assert len(skel.path) == len(set(skel.path)), f"Trajectory {skel.path} must be strictly acyclic!"


# ─────────────────────────────────────────────────────────────────────────────
# 7. v2.4 FORMAL REQUIREMENTS COMPLETENESS & STATE OBSERVABILITY INVARIANTS
# ─────────────────────────────────────────────────────────────────────────────

def test_v24_state_observability_invariant_contract():
    """v2.4 Invariant: Chow's W-Method State Observability.
    
    A state transition e = (u, v) is invalid if Omega(u) == Omega(v) without an explicit
    observable_delta or invariant, which leads to silent stuttering transitions.
    """
    from symphony_svts.solver import verify_state_observability

    nodes = [
        {"id": "screen_loan", "type": "ViewState", "route": "/dashboard", "aria_snapshot": "- heading 'Cockpit'"},
        {"id": "screen_loan_silent", "type": "ViewState", "route": "/dashboard", "aria_snapshot": "- heading 'Cockpit'"},
        {"id": "screen_loan_cured", "type": "ViewState", "route": "/dashboard", "aria_snapshot": "- status 'Cured'"},
    ]
    edges = [
        # Edge 1: Silent transition (same route, same snapshot, no delta)
        {"source": "screen_loan", "target": "screen_loan_silent", "relation": "PROPOSES_COLLATERAL"},
        # Edge 2: Observable transition via distinct aria_snapshot
        {"source": "screen_loan", "target": "screen_loan_cured", "relation": "CURES_BREACH"},
        # Edge 3: Observable transition via explicit observable_delta
        {
            "source": "screen_loan",
            "target": "screen_loan_silent",
            "relation": "PROPOSES_COLLATERAL_OBSERVABLE",
            "observable_delta": {"role": "status", "contains": "Pending Verification"},
        },
    ]

    report = verify_state_observability(nodes, edges)
    assert report["total_edges"] == 3
    assert report["observable_edges"] == 2
    assert report["silent_transitions"] == [("screen_loan", "screen_loan_silent")]
    assert report["observability_score"] == pytest.approx(2 / 3, 0.01)


def test_v24_cartesian_completeness_tensor_contract():
    """v2.4 Invariant: Cartesian Interaction Tensor Completeness (|R| x |S| x |A|).
    
    Validates that every role-state-action triple in the domain is either explicitly
    modeled or flagged as an unspecified requirements gap.
    """
    from symphony_svts.solver import analyze_cartesian_completeness

    roles = ["MAKER", "CHECKER"]
    states = ["INITIAL", "ACTIVE", "BREACH"]
    actions = ["DRAWDOWN", "PROPOSE_COLLATERAL", "AUTHORIZE_DISBURSEMENT"]
    # Total combinations = 2 * 3 * 3 = 18

    edges = [
        {"source": "INITIAL", "action": "DRAWDOWN", "role": "MAKER"},
        {"source": "INITIAL", "action": "DRAWDOWN", "role": "CHECKER"},
        {"source": "ACTIVE", "action": "PROPOSE_COLLATERAL"},  # Applies to both roles
    ]

    report = analyze_cartesian_completeness(roles, states, actions, edges)
    assert report["total_combinations"] == 18
    # MAKER-INITIAL-DRAWDOWN (1) + CHECKER-INITIAL-DRAWDOWN (1) + MAKER-ACTIVE-PROPOSE (1) + CHECKER-ACTIVE-PROPOSE (1) = 4
    assert report["specified_combinations"] == 4
    assert len(report["gaps"]) == 14
    assert ("MAKER", "BREACH", "AUTHORIZE_DISBURSEMENT") in report["gaps"]
    assert report["density_score"] == pytest.approx(4 / 18, 0.01)


def test_v24_prime_path_maximality_and_coverage():
    """v2.4 Invariant: Ammann-Offutt Prime Path Synthesis.
    
    Prime paths must represent all maximal simple paths and subsume 100% edge coverage,
    guaranteeing exhaustive traversal of loops and recovery paths.
    """
    from symphony_svts.solver import compute_prime_paths

    nodes = [{"id": "Start"}, {"id": "Breach"}, {"id": "Cure"}]
    edges = [
        {"source": "Start", "target": "Breach"},
        {"source": "Breach", "target": "Cure"},
        {"source": "Cure", "target": "Breach"},  # Cycle!
    ]
    g = build_kg(nodes, edges, allow_cycles=True)
    prime_paths = compute_prime_paths(g)

    # Prime paths must include the loop recovery trajectory
    assert ["Start", "Breach", "Cure"] in prime_paths
    assert ["Breach", "Cure", "Breach"] in prime_paths or ["Cure", "Breach", "Cure"] in prime_paths

    # Verify that all edges in g are covered by the prime paths
    covered_edges = {
        (path[i], path[i + 1])
        for path in prime_paths
        for i in range(len(path) - 1)
    }
    assert covered_edges == set(g.edges()), "Prime paths must cover 100% of graph edges"


def test_v24_graph_liveness_and_scc_reversibility():
    """v2.4 Invariant: Graph Liveness & Absence of Dead-End Trap States.
    
    Proves that all non-terminal states can reach a compliant state, eliminating
    irreversible trap states.
    """
    from symphony_svts.graph import verify_liveness

    # Graph 1: Unrecoverable trap state
    nodes_trap = [{"id": "Compliant"}, {"id": "Breach"}, {"id": "DeadEnd"}]
    edges_trap = [
        {"source": "Compliant", "target": "Breach"},
        {"source": "Breach", "target": "DeadEnd"},
    ]
    g_trap = build_kg(nodes_trap, edges_trap)
    res_trap = verify_liveness(g_trap, compliant_state="Compliant")
    assert res_trap["is_live"] is False
    assert "DeadEnd" in res_trap["sink_nodes"]
    assert "Breach" in res_trap["unrecoverable_states"]

    # Graph 2: Fully reversible restorable workflow
    nodes_live = [{"id": "Compliant"}, {"id": "Breach"}]
    edges_live = [
        {"source": "Compliant", "target": "Breach"},
        {"source": "Breach", "target": "Compliant"},  # Remediated!
    ]
    g_live = build_kg(nodes_live, edges_live, allow_cycles=True)
    res_live = verify_liveness(g_live, compliant_state="Compliant")
    assert res_live["is_live"] is True
    assert len(res_live["sink_nodes"]) == 0
    assert len(res_live["unrecoverable_states"]) == 0


def test_v24_differential_aria_codegen_contract():
    """v2.4 Invariant: Observable Delta Code Generation.
    
    Codegen must emit differential UI checks (status/alert percept locators) when
    an edge defines an observable_delta.
    """
    from symphony_svts.behavior import get_relation_behavior

    edge = {
        "source": "dashboard",
        "target": "dashboard",
        "relation": "PROPOSES_COLLATERAL",
        "observable_delta": {
            "role": "status",
            "contains": "Collateral proposed: Pending Verification",
        },
    }
    code = get_relation_behavior(edge)
    assert 'expect(page.get_by_role("status").filter(has_text="Collateral proposed: Pending Verification")).to_be_visible()' in code


def test_v24_chow_fsm_output_percept_law():
    """v2.4 Contract: Chow's FSM Output Percept Law lambda(q, a) != empty.
    
    Proves that a transition is valid if and only if it produces:
    1. Structural Landmark Delta (Heading(u) != Heading(v)), OR
    2. Event Percept (role='status' / role='alert' observable_delta), OR
    3. Control State Mutation (button becomes [disabled]).
    """
    from symphony_svts.solver import verify_state_observability

    nodes = [
        {"id": "Login", "type": "ViewState", "route": "/login", "aria_snapshot": "- heading 'Sign In' [level=1]\n- button 'Submit'"},
        {"id": "Dashboard", "type": "ViewState", "route": "/dashboard", "aria_snapshot": "- heading 'Cockpit' [level=1]\n- button 'Drawdown'"},
        {"id": "Dashboard_Same", "type": "ViewState", "route": "/dashboard", "aria_snapshot": "- heading 'Cockpit' [level=1]\n- button 'Drawdown'"},
    ]
    edges = [
        # Case 1: Structural Landmark Delta (Login -> Dashboard) -> Valid
        {"source": "Login", "target": "Dashboard", "action": "LOGIN"},
        # Case 2: Ghost Transition on same screen without delta -> Invalid!
        {"source": "Dashboard", "target": "Dashboard_Same", "action": "PROPOSE"},
        # Case 3: Same screen with explicit Event Percept -> Valid
        {
            "source": "Dashboard",
            "target": "Dashboard_Same",
            "action": "PROPOSE_VALID",
            "observable_delta": {"role": "status", "contains": "Pending Verification"},
        },
    ]

    report = verify_state_observability(nodes, edges)
    assert report["total_edges"] == 3
    assert report["observable_edges"] == 2
    assert ("Dashboard", "Dashboard_Same") in report["silent_transitions"]


def test_v24_query_parameter_escape_hatch_rejection():
    """v2.4 ArchUnit Invariant (FAILS until implemented): Query-Parameter Escape Hatch Rejection.
    
    A transition that only alters URL query parameters (e.g. ?status=collateral_proposed)
    without mutating the ARIA tree or emitting an event percept MUST be rejected
    as an unobservable ghost transition.
    """
    from symphony_svts.solver import verify_state_observability

    nodes = [
        {
            "id": "Dash_Base",
            "type": "ViewState",
            "route": "/dashboard",
            "aria_snapshot": "- heading 'Cockpit' [level=1]\n- text: Value $2.94M",
        },
        {
            "id": "Dash_QueryParamOnly",
            "type": "ViewState",
            "route": "/dashboard?status=collateral_proposed",  # Query param changed!
            "aria_snapshot": "- heading 'Cockpit' [level=1]\n- text: Value $2.94M",  # Viewport DOM unchanged!
        },
    ]
    edges = [
        {"source": "Dash_Base", "target": "Dash_QueryParamOnly", "action": "SUBMIT_PROPOSAL"}
    ]

    report = verify_state_observability(nodes, edges)
    # Must fail because query-param update without DOM change or observable_delta is a ghost click!
    assert report["observability_score"] == 0.0, (
        "Query-param change without DOM/event delta was incorrectly permitted! "
        "Must enforce Chow's FSM Output Law."
    )
    assert ("Dash_Base", "Dash_QueryParamOnly") in report["silent_transitions"]


def test_v24_two_graph_decoupling_invariant():
    """v2.4 Contract: Zero Layer Leakage between UI and Backend Service graphs.

    UI ViewStates must navigate between ViewStates; Backend ServiceDomains must call
    ServiceDomains. The two graphs must remain decoupled, linking via the endpoint attribute.
    """
    from symphony_svts.schema import load_spec_directory

    spec = load_spec_directory("examples/commercial_lending")
    nmap = {n["id"]: n.get("type") for n in spec.nodes}
    leaked = [
        (e["source"], e["target"])
        for e in spec.edges
        if {nmap.get(e["source"]), nmap.get(e["target"])} == {"ViewState", "ServiceDomain"}
    ]
    assert leaked == [], f"UI and ServiceDomain graphs must remain decoupled, found direct edges: {leaked}"


# ─────────────────────────────────────────────────────────────────────────────
# 8. SPECIFIC v2.4 RED ARCHUNIT TESTS (Targeting Unimplemented Enhancements)
# ─────────────────────────────────────────────────────────────────────────────

def test_v24_archunit_commercial_lending_spec_must_have_zero_ghost_transitions():
    """v2.4 ArchUnit Invariant: Real spec must have 100% Observability.

    Validates that every single mutation in examples/commercial_lending
    satisfies Chow's FSM Output Percept Law with non-empty lambda(q, a).
    """
    from symphony_svts.schema import load_spec_directory
    from symphony_svts.solver import verify_state_observability

    spec = load_spec_directory("examples/commercial_lending")
    report = verify_state_observability(spec.nodes, spec.edges)
    assert report["silent_transitions"] == [], (
        f"Specification contains {len(report['silent_transitions'])} unobservable ghost transitions: "
        f"{report['silent_transitions']}. Every state mutation must declare an observable_delta!"
    )
    assert report["observability_score"] == 1.0


def test_v24_archunit_multidimensional_health_analyzer_api():
    """v2.4 ArchUnit Invariant: Slicing API must evaluate both UI observability and SoD soundness."""
    from symphony_svts.solver import analyze_multidimensional_health

    nodes = [{"id": "s1", "type": "ViewState"}, {"id": "b1", "type": "ServiceDomain"}]
    edges = [{"source": "s1", "target": "s1", "action": "CLICK", "observable_delta": {"role": "status"}}]
    report = analyze_multidimensional_health(nodes, edges)
    assert "ui_perspective" in report
    assert "governance_perspective" in report

    # Unguarded Maker -> Approved bypass must fail governance soundness
    bad_nodes = [{"id": "MakerScreen"}, {"id": "ApprovedScreen"}]
    bad_edges = [{"source": "MakerScreen", "target": "ApprovedScreen"}]
    assert analyze_multidimensional_health(bad_nodes, bad_edges)["governance_perspective"]["is_four_eyes_sound"] is False

    # Maker -> Checker -> Approved must pass governance soundness
    good_nodes = [{"id": "MakerScreen"}, {"id": "CheckerScreen"}, {"id": "ApprovedScreen"}]
    good_edges = [{"source": "MakerScreen", "target": "CheckerScreen"}, {"source": "CheckerScreen", "target": "ApprovedScreen"}]
    assert analyze_multidimensional_health(good_nodes, good_edges)["governance_perspective"]["is_four_eyes_sound"] is True


def test_v24_archunit_trajectory_based_sod_enforcement():
    """v2.4 ArchUnit Invariant: Trajectory-level Separation of Duties."""
    from symphony_svts.solver import verify_trajectory_sod

    # Trajectory where same actor proposes and approves
    bad_path = ["MakerScreen", "PendingScreen", "ApprovedScreen"]
    assert verify_trajectory_sod(bad_path)["is_sod_compliant"] is False

    # Compliant Four-Eyes trajectory
    good_path = ["MakerScreen", "CheckerScreen", "ApprovedScreen"]
    assert verify_trajectory_sod(good_path)["is_sod_compliant"] is True

    # Graph-backed role metadata enforcement
    g = build_kg(
        [{"id": "Step1", "role": "MAKER"}, {"id": "Step2", "role": "CHECKER"}, {"id": "Approved"}],
        [{"source": "Step1", "target": "Step2"}, {"source": "Step2", "target": "Approved"}],
    )
    assert verify_trajectory_sod(["Step1", "Step2", "Approved"], g)["is_sod_compliant"] is True
    assert verify_trajectory_sod(["Step1", "Approved"], g)["is_sod_compliant"] is False


# ─────────────────────────────────────────────────────────────────────────────
# 9. SPEC, CODEGEN & COVERAGE CONTRACT COMPLETENESS
# ─────────────────────────────────────────────────────────────────────────────

@pytest.mark.parametrize("spec_file", sorted(Path("examples").glob("*.yaml")), ids=lambda p: p.name)
def test_all_example_specs_validate_and_decouple(spec_file: Path):
    """Every example spec must validate against DomainSpec, build a KG, and decouple ViewState/ServiceDomain."""
    import yaml

    data = yaml.safe_load(spec_file.read_text(encoding="utf-8"))
    spec = DomainSpec(**data)
    g = build_kg(spec.nodes, spec.edges, allow_cycles=True)
    assert g.number_of_nodes() == len(spec.nodes)

    nmap = {n["id"]: n.get("type") for n in spec.nodes}
    leaked = [
        (e["source"], e["target"])
        for e in spec.edges
        if {nmap.get(e["source"]), nmap.get(e["target"])} == {"ViewState", "ServiceDomain"}
    ]
    assert leaked == [], f"{spec_file.name} leaks ViewState<->ServiceDomain edges: {leaked}"


def test_codegen_emits_valid_ast_for_all_six_motifs():
    """Codegen must emit syntactically valid Python for every canonical EoG motif (1p, 2p, 3p, 2i, ip, pi)."""
    import ast
    from symphony_svts.codegen import render_skeleton_test

    nodes = [
        {"id": "n1", "type": "ViewState", "route": "/1"},
        {"id": "n2", "type": "ViewState", "route": "/2"},
        {"id": "n3", "type": "ViewState", "route": "/3"},
        {"id": "n4", "type": "ViewState", "route": "/4"},
        {"id": "gate", "type": "ViewState", "route": "/gate"},
    ]
    edges = [
        {"source": "n1", "target": "n2", "relation": "NEXT"},
        {"source": "n2", "target": "n3", "relation": "NEXT"},
        {"source": "n3", "target": "n4", "relation": "NEXT"},
        {"source": "n1", "target": "gate", "relation": "CONVERGE"},
        {"source": "n2", "target": "gate", "relation": "CONVERGE"},
        {"source": "gate", "target": "n4", "relation": "PROCEED"},
        {"source": "n1", "target": "n4", "relation": "BLOCKED_BY", "invariant": {"expect_alert": "Denied"}},
    ]
    g = build_kg(nodes, edges)
    skels = sample_topologies(g)
    assert {s.topology.value for s in skels} == {"1p", "2p", "3p", "2i", "ip", "pi"}
    for skel in skels:
        ast.parse(render_skeleton_test(skel))


def test_compute_coverage_and_boundary_values_contract():
    """Coverage calculator must report 100% after minimization; boundary generator must be ordered."""
    from symphony_svts.codegen import generate_boundary_values
    from symphony_svts.solver import compute_coverage

    nodes = [{"id": "a"}, {"id": "b"}, {"id": "c"}]
    edges = [{"source": "a", "target": "b"}, {"source": "b", "target": "c"}]
    g = build_kg(nodes, edges)
    cov = compute_coverage(g, minimize_tests(g, sample_topologies(g)))
    assert cov["edge_coverage"] == 1.0
    assert cov["node_coverage"] == 1.0

    vals = generate_boundary_values({"boundary": 100.0, "epsilon": 0.5, "min": 0.0, "max": 200.0})
    assert vals == [0.0, 99.5, 100.0, 100.5, 200.0]


def test_nested_properties_normalization_contract():
    """ViewState nodes with nested properties must work in both behavior codegen and observability."""
    from symphony_svts.behavior import get_node_behavior
    from symphony_svts.solver import verify_state_observability

    nodes = [
        {"id": "v1", "type": "ViewState", "properties": {"route": "/a", "aria_snapshot": "- heading 'A'"}},
        {"id": "v2", "type": "ViewState", "properties": {"route": "/b", "aria_snapshot": "- heading 'B'"}},
    ]
    assert 'page.goto("/a")' in get_node_behavior(nodes[0])
    assert verify_state_observability(nodes, [{"source": "v1", "target": "v2"}])["observability_score"] == 1.0


def test_multi_role_parallel_browser_contexts_contract():
    """Codegen must emit isolated browser.new_context(base_url=base_url) pages per Role when >= 2 Roles exist."""
    import ast
    from symphony_svts.codegen import render_skeleton_test

    nodes = [
        {"id": "RoleA", "type": "Role", "login_url": "/login", "login_button": "Login A", "post_login_route": "/dash"},
        {"id": "ScreenA", "type": "ViewState", "route": "/dash", "click": "Submit"},
        {"id": "RoleB", "type": "Role", "login_url": "/login", "login_button": "Login B", "post_login_route": "/dash"},
        {"id": "ScreenB", "type": "ViewState", "route": "/dash", "click": "Approve"},
    ]
    edges = [
        {"source": "RoleA", "target": "ScreenA"},
        {"source": "ScreenA", "target": "RoleB"},
        {"source": "RoleB", "target": "ScreenB", "observable_delta": {"role": "status", "contains": "Approved"}},
    ]
    g = build_kg(nodes, edges)
    skel = next(s for s in sample_topologies(g) if s.topology.value == "3p")
    code = render_skeleton_test(skel, reset_endpoint="/reset")
    ast.parse(code)
    assert "new_context, page: Page" in code
    assert "page_rolea = new_context().new_page()" in code
    assert "page_roleb = new_context().new_page()" in code
    assert 'page_rolea.get_by_role("button", name="Submit").click()' in code
    assert 'page_roleb.get_by_role("button", name="Approve").click()' in code
    assert 'page.request.post("/reset")' in code

    # Trailing barrier_code and RoleA revisit must use the active actor's page variable
    from symphony_svts.behavior import get_node_behavior, get_relation_behavior
    revisit_ctx = {"actor": "page", "routes": {}, "pages": set(), "multi_role": True}
    assert "new_context" in get_node_behavior(nodes[0], revisit_ctx)
    assert "new_context" not in get_node_behavior(nodes[0], revisit_ctx)
    assert "page_rolea.get_by_role" in get_relation_behavior(edges[2], revisit_ctx)

    single_skel = next(s for s in sample_topologies(g) if s.path == ["RoleA", "ScreenA"])
    single_code = render_skeleton_test(single_skel)
    assert "(page: Page):" in single_code
    assert "new_context" not in single_code


def test_route_deduplication_and_negative_endpoint_status_contract():
    """render_skeleton_test must share ctx for route deduplication; Endpoints must forward headers/data/expect_status."""
    from symphony_svts.behavior import get_node_behavior
    from symphony_svts.codegen import render_skeleton_test

    g = build_kg(
        [{"id": "s1", "type": "ViewState", "route": "/dash", "click": "Next"}, {"id": "s2", "type": "ViewState", "route": "/dash", "click": "Done"}],
        [{"source": "s1", "target": "s2"}],
    )
    code = render_skeleton_test(sample_topologies(g)[0])
    assert code.count('page.goto("/dash")') == 1

    ep_code = get_node_behavior({"id": "ep403", "type": "Endpoint", "method": "post", "endpoint": "/x", "data": {"a": "1"}, "headers": {"Cookie": "role=C"}, "expect_status": 403})
    assert "assert response.status == 403" in ep_code
    assert "data={'a': '1'}" in ep_code and "headers={'Cookie': 'role=C'}" in ep_code
    assert "to_be_ok" not in ep_code

    scoped = get_node_behavior({"id": "rel", "type": "ViewState", "within": "UST-5Y-001", "click": "Propose Release"})
    assert 'page.get_by_role("listitem").filter(has_text="UST-5Y-001").get_by_role("button", name="Propose Release").click()' in scoped


def test_merge_specs_and_cyclic_codegen_contract(tmp_path):
    """merge_specs must deduplicate nodes by id and preserve cardinality/edges; generate_tests must emit valid AST for cycles."""
    import ast
    from pathlib import Path as _P
    from symphony_svts.codegen import generate_tests
    from symphony_svts.schema import merge_specs

    s1 = DomainSpec(domain="Std", nodes=[{"id": "ep1", "type": "Endpoint", "cardinality": "1:N", "min_items": 0}], edges=[])
    s2 = DomainSpec(domain="UI", nodes=[{"id": "ep1", "endpoint": "/items"}, {"id": "v1", "type": "ViewState", "route": "/"}], edges=[{"source": "v1", "target": "ep1"}])
    merged = merge_specs(s1, s2, domain="Merged")
    assert len(merged.nodes) == 2 and len(merged.edges) == 1
    ep = next(n for n in merged.nodes if n["id"] == "ep1")
    assert ep["cardinality"] == "1:N" and ep["endpoint"] == "/items"

    spec_file = tmp_path / "cyclic.yaml"
    spec_file.write_text("domain: Cyclic\nnodes:\n  - id: a\n    type: ViewState\n    route: /a\n  - id: b\n    type: ViewState\n    route: /b\nedges:\n  - source: a\n    target: b\n  - source: b\n    target: a\n", encoding="utf-8")
    out_files = generate_tests(str(spec_file), str(tmp_path / "out"))
    assert len(out_files) >= 1
    for f in out_files:
        ast.parse(_P(f).read_text(encoding="utf-8"))

    from symphony_svts.schema import load_spec_directory
    dir_path = tmp_path / "modular"
    dir_path.mkdir()
    (dir_path / "01.yaml").write_text("nodes:\n  - id: shared\n    type: ViewState\n    route: /s\nedges: []\n", encoding="utf-8")
    (dir_path / "02.yaml").write_text("nodes:\n  - id: shared\n    click: Go\nedges: []\n", encoding="utf-8")
    loaded = load_spec_directory(str(dir_path), domain="Dir")
    assert len(loaded.nodes) == 1 and loaded.nodes[0]["route"] == "/s" and loaded.nodes[0]["click"] == "Go"


def test_cardinality_pyramid_contract(tmp_path):
    """Cardinality unrolling must skip idempotent GETs, unroll mutating 1:1/1:N Endpoints, and cap ViewState at 2."""
    import ast
    from pathlib import Path as _P
    from symphony_svts.codegen import cardinality_cases, generate_tests

    assert cardinality_cases({"type": "Endpoint", "method": "get", "cardinality": "1:1"}) == []
    assert cardinality_cases({"type": "Endpoint", "method": "post", "cardinality": "1:1"}) == [(1, True), (2, False)]
    assert cardinality_cases({"type": "Endpoint", "method": "put", "cardinality": "1:N"}) == [(1, True), (2, True)]
    assert cardinality_cases({"type": "ViewState", "cardinality": "1:N"}) == [(2, True)]

    spec_file = tmp_path / "card.yaml"
    spec_file.write_text("domain: Card\nnodes:\n  - id: r\n    type: Role\n  - id: ep\n    type: Endpoint\n    method: post\n    endpoint: /item\n    cardinality: '1:1'\nedges:\n  - source: r\n    target: ep\n", encoding="utf-8")
    files = generate_tests(str(spec_file), str(tmp_path / "out"))
    assert len(files) == 2
    dup_code = _P(next(f for f in files if "_card_2" in f)).read_text(encoding="utf-8")
    ast.parse(dup_code)
    assert "assert not response.ok" in dup_code
    assert "page.goto" not in dup_code

    n_spec = tmp_path / "card_n.yaml"
    n_spec.write_text("domain: CardN\nnodes:\n  - id: r\n    type: Role\n  - id: ep\n    type: Endpoint\n    method: put\n    endpoint: /item\n    cardinality: '1:N'\nedges:\n  - source: r\n    target: ep\n", encoding="utf-8")
    n_files = generate_tests(str(n_spec), str(tmp_path / "out_n"))
    n2_code = _P(next(f for f in n_files if "_card_2" in f)).read_text(encoding="utf-8")
    ast.parse(n2_code)
    assert n2_code.count('page.request.put("/item")') == 2
    assert "assert not response.ok" not in n2_code and "page.goto" not in n2_code

    from symphony_svts.behavior import get_relation_behavior
    assert get_relation_behavior({"source": "a", "target": "b", "invariant": None}) == ""


def test_edge_actor_guard_switches_context_without_role_vertex():
    """State-machine transitions with actor guards must switch browser contexts without Role vertices in the path."""
    import ast
    from symphony_svts.codegen import render_skeleton_test

    roles = {
        "MAKER": {"id": "RoleMaker", "type": "Role", "role": "MAKER", "login_url": "/login", "login_button": "Sign In Maker", "post_login_route": "/dash"},
        "CHECKER": {"id": "RoleChecker", "type": "Role", "role": "CHECKER", "login_url": "/login", "login_button": "Sign In Checker", "post_login_route": "/dash"},
    }
    g = build_kg(
        [
            {"id": "StateProposed", "type": "ViewState", "actor": "MAKER", "route": "/dash", "click": "Propose"},
            {"id": "StateApproved", "type": "ViewState", "actor": "CHECKER", "route": "/dash", "click": "Approve"},
        ],
        [{"source": "StateProposed", "target": "StateApproved", "actor": "CHECKER"}],
    )
    code = render_skeleton_test(sample_topologies(g)[0], roles=roles)
    ast.parse(code)
    assert "new_context, page: Page" in code
    assert "page_maker = new_context().new_page()" in code
    assert "page_checker = new_context().new_page()" in code
    assert 'page_maker.get_by_role("button", name="Propose").click()' in code
    assert 'page_checker.get_by_role("button", name="Approve").click()' in code


def test_unit_domain_nodes_must_not_emit_playwright_or_page():
    """Pyramid Purity (RED until needs_browser implemented): pure domain/unit nodes must not emit Playwright or page: Page."""
    import ast
    from symphony_svts.codegen import render_skeleton_test

    g = build_kg(
        [{"id": "s0", "type": "ContractState"}, {"id": "e1", "type": "ContractEvent", "acronym": "IED"}],
        [{"source": "s0", "target": "e1"}],
    )
    code = render_skeleton_test(sample_topologies(g)[0], reset_endpoint="/reset")
    ast.parse(code)
    assert "playwright" not in code
    assert "page: Page" not in code
    assert "page.request" not in code


def test_composed_standards_pipeline_emits_valid_ast(tmp_path):
    """Composed BIAN + CDM + ACTUS pipeline must generate syntactically valid Python without crashes."""
    import ast
    import yaml
    from pathlib import Path as _P
    from symphony_svts.codegen import generate_tests
    from symphony_svts.finance.actus import load_actus_event_spec
    from symphony_svts.finance.bian import parse_bian_openapi
    from symphony_svts.finance.cdm import load_cdm_schedule_spec
    from symphony_svts.schema import merge_specs

    merged = merge_specs(
        parse_bian_openapi("standards/bian/CorporateLoan.yaml").to_symphony_spec(),
        load_cdm_schedule_spec("standards/cdm/eligible-collateral-schedule-1.json"),
        load_actus_event_spec("standards/actus/actus-dictionary-event.json"),
        domain="ComposedStandards",
    )
    spec_path = tmp_path / "composed.yaml"
    spec_path.write_text(yaml.safe_dump(merged.model_dump()), encoding="utf-8")
    files = generate_tests(str(spec_path), str(tmp_path / "out"))
    assert len(files) >= 10
    for f in files:
        ast.parse(_P(f).read_text(encoding="utf-8"))


# ─────────────────────────────────────────────────────────────────────────────
# 8. ENHANCED TRUSTABLE ARCHUNIT INVARIANTS (v2.5)
# ─────────────────────────────────────────────────────────────────────────────

def test_all_pyproject_dependencies_are_used_and_no_dead_core_modules():
    """Every runtime dep in pyproject.toml (except pytest plugins) must be imported, and no dead core modules may exist."""
    import ast
    import re
    import tomllib

    root = Path(__file__).resolve().parent.parent
    pyproject = tomllib.loads((root / "pyproject.toml").read_text(encoding="utf-8"))
    deps = pyproject["project"]["dependencies"]

    pkg_to_import = {"pyyaml": "yaml", "jinja2": "jinja2", "networkx": "networkx", "pydantic": "pydantic", "pytest": "pytest"}
    plugin_deps = {"pytest-playwright", "pytest-archon"}

    src_dir = Path(symphony_svts.__file__).parent
    all_py = list(src_dir.rglob("*.py")) + list((root / "tests").glob("test_*.py"))
    imported_roots = set()
    for py_file in all_py:
        tree = ast.parse(py_file.read_text(encoding="utf-8"))
        for node in ast.walk(tree):
            if isinstance(node, ast.Import):
                imported_roots.update(alias.name.split(".")[0].lower() for alias in node.names)
            elif isinstance(node, ast.ImportFrom) and node.module:
                imported_roots.add(node.module.split(".")[0].lower())

    for dep in deps:
        pkg = re.split(r"[<>=!~;\[]", dep, maxsplit=1)[0].strip().lower()
        if pkg in plugin_deps:
            continue
        mod = pkg_to_import.get(pkg, pkg.replace("-", "_"))
        assert mod in imported_roots, f"Unused dependency in pyproject.toml: {dep}"

    core_texts = "\n".join(p.read_text(encoding="utf-8") for p in all_py)
    core_texts += "\n" + (root / "pyproject.toml").read_text(encoding="utf-8")
    for mod_file in src_dir.glob("*.py"):
        if mod_file.name == "__init__.py":
            continue
        mod_name = f"symphony_svts.{mod_file.stem}"
        assert mod_name in core_texts, f"Dead/unreferenced core module detected: {mod_name}"


def test_minimize_tests_greedy_optimality_and_pi_preservation():
    """minimize_tests must beat static sorting on asymmetric overlaps and always retain PI/invariant barriers."""
    from symphony_svts.solver import TopologySkeleton

    # Asymmetric graph: skel_x covers {e1,e2,e3}, skel_y covers {e1,e4}, skel_z covers {e4,e5}.
    # Static sort sees x(3), y(2), z(2) -> picks x, then y (1 new), then z (1 new) = 3 non-PI skeletons.
    # Dynamic greedy picks x, then sees y(1) < z(2) -> picks z and finishes in 2 non-PI skeletons (+1 PI = 3).
    g = build_kg(
        [{"id": "n1"}, {"id": "n2"}, {"id": "n3"}, {"id": "n4"}, {"id": "n5"}, {"id": "n6"}],
        [
            {"source": "n1", "target": "n2"},
            {"source": "n2", "target": "n3"},
            {"source": "n3", "target": "n4"},
            {"source": "n4", "target": "n5"},
            {"source": "n5", "target": "n6"},
            {"source": "n1", "target": "n6", "relation": "BLOCKED_BY", "invariant": {"expect_alert": "Denied"}},
        ],
    )
    skel_x = TopologySkeleton(TopologyPattern.THREE_P, "x", ["n1", "n2", "n3", "n4"], {("n1", "n2"), ("n2", "n3"), ("n3", "n4")}, {})
    skel_y = TopologySkeleton(TopologyPattern.TWO_P, "y", ["n1", "n2", "n5"], {("n1", "n2"), ("n4", "n5")}, {})
    skel_z = TopologySkeleton(TopologyPattern.TWO_P, "z", ["n4", "n5", "n6"], {("n4", "n5"), ("n5", "n6")}, {})
    skel_pi = TopologySkeleton(TopologyPattern.PI, "pi", ["n1", "n6"], {("n1", "n6")}, {"invariant": {"expect_alert": "Denied"}})

    minimized = minimize_tests(g, [skel_x, skel_y, skel_z, skel_pi])
    assert skel_pi in minimized, "PI / invariant barrier skeletons must never be dropped"
    covered = set().union(*(s.edges for s in minimized))
    assert covered == set(g.edges())
    assert minimized == [skel_pi, skel_x, skel_z]


def test_codegen_escaping_adversarial_strings():
    """Codegen and behavior handlers must safely escape quotes, newlines, backslashes, and braces."""
    import ast
    from symphony_svts.codegen import render_skeleton_test
    from symphony_svts.solver import TopologySkeleton

    nasty = 'He said "hello" & \'bye\' \\ {0}\nline2'
    skel = TopologySkeleton(
        TopologyPattern.PI,
        "escape_test",
        ["RoleA", "ViewB", "EpC"],
        {("RoleA", "ViewB"), ("ViewB", "EpC")},
        {"invariant": {"expect_alert": nasty, "expect_text": nasty}},
        step_nodes=[
            {"id": "RoleA", "type": "Role", "login_url": "/login?next='a'", "login_button": 'Sign "In"'},
            {"id": "ViewB", "type": "ViewState", "route": "/b", "within": nasty, "click": 'Go "Now"', "expect_text": nasty},
            {"id": "EpC", "type": "Endpoint", "method": "post", "endpoint": '/api/"test"', "assert_payload": {"msg": nasty}},
        ],
        step_edges=[
            {"source": "RoleA", "target": "ViewB"},
            {"source": "ViewB", "target": "EpC", "observable_delta": {"role": "status", "contains": nasty}},
        ],
    )
    code = render_skeleton_test(skel, roles={"RoleA": skel.step_nodes[0]})
    ast.parse(code)


def test_all_motifs_populate_step_nodes_and_step_edges():
    """Every synthesized skeleton across all 6 motifs must carry consistent step_nodes and step_edges."""
    g = build_kg(
        [{"id": "r1"}, {"id": "r2"}, {"id": "a"}, {"id": "b"}, {"id": "c"}, {"id": "d"}],
        [
            {"source": "r1", "target": "a"},
            {"source": "r2", "target": "a"},
            {"source": "a", "target": "b"},
            {"source": "b", "target": "c"},
            {"source": "c", "target": "d"},
            {"source": "r1", "target": "d", "relation": "BLOCKED_BY", "invariant": {"expect_alert": "Blocked"}},
        ],
    )
    skeletons = sample_topologies(g)
    motifs_seen = {s.topology.value for s in skeletons}
    assert motifs_seen == {"1p", "2p", "3p", "2i", "ip", "pi"}
    for skel in skeletons:
        assert len(skel.step_nodes) >= 2
        assert len(skel.step_edges) == len(skel.edges), f"step_edges mismatch for {skel.topology.value}:{skel.name}"


def test_domain_spec_rejects_malformed_edges_via_edge_model():
    """DomainSpec must enforce EdgeModel validation rather than accepting arbitrary unvalidated dicts."""
    from pydantic import ValidationError

    with pytest.raises(ValidationError):
        DomainSpec(domain="BadSpec", nodes=[{"id": "a"}], edges=[{"source": "a"}])  # missing target

    with pytest.raises(ValidationError):
        DomainSpec(domain="BadSpec2", nodes=[{"id": "a"}], edges=["not_a_dict"])


def test_compile_spec_strict_gate_and_plugin_options(tmp_path):
    """compile_spec(strict=True) must fail on silent transitions/liveness traps; plugin must expose all CLI flags."""
    from symphony_svts.codegen import compile_spec
    from symphony_svts.plugin import pytest_addoption

    spec_file = tmp_path / "silent.yaml"
    spec_file.write_text(
        "domain: Silent\nnodes:\n  - id: v1\n    type: ViewState\n    route: /a\n  - id: v2\n    type: ViewState\n    route: /a\nedges:\n  - source: v1\n    target: v2\n",
        encoding="utf-8",
    )
    with pytest.warns(UserWarning, match="silent transitions"):
        compile_spec(str(spec_file), strict=False)
    with pytest.raises(ValueError, match="silent transitions"):
        compile_spec(str(spec_file), strict=True)

    registered = []

    class DummyParser:
        def addoption(self, flag, **kwargs):
            registered.append(flag)

    pytest_addoption(DummyParser())
    for required in ("--spec", "--generate-only", "--emit-tests", "--strict-spec", "--out"):
        assert required in registered


def test_all_core_modules_must_not_hardcode_domain_terms():
    """All core modules (not just codegen/behavior) must remain free of domain/app-specific identifiers."""
    src_dir = Path(symphony_svts.__file__).parent
    forbidden = ("lending_app", "example_app", "cr-reference-id", "bq-reference-id", "ActusPAM", "CdmCollateral")
    for py_file in src_dir.glob("*.py"):
        text = py_file.read_text(encoding="utf-8")
        for term in forbidden:
            assert term not in text, f"{py_file.name} must remain domain-agnostic (found {term})"


def test_edge_actor_does_not_leak_across_steps():
    """Unconsumed ctx['edge_actor'] must be cleared after get_node_behavior() so it never bleeds to later steps."""
    from symphony_svts.behavior import get_node_behavior

    ctx = {"actor": "page", "edge_actor": "MAKER", "roles": {}}
    get_node_behavior({"id": "ev1", "type": "ContractEvent"}, ctx)
    assert "edge_actor" not in ctx


def test_api_only_codegen_never_emits_page_reference():
    """ApiEndpointState codegen (including reset & teardown) must never emit browser `page.` references."""
    from symphony_svts.codegen import render_skeleton_test
    from symphony_svts.solver import TopologyPattern, TopologySkeleton

    skel = TopologySkeleton(
        TopologyPattern.ONE_P, "api_arch", ["E1"], set(), {},
        [{"id": "E1", "type": "ApiEndpointState", "method": "post", "endpoint": "/items"}],
        [{"source": "E1", "target": "E1", "teardown_endpoint": "/teardown"}],
    )
    code = render_skeleton_test(skel, reset_endpoint="/reset")
    assert "page." not in code and "api.post(" in code


def test_plugin_lazy_loads_playwright_without_eager_fixtures():
    """plugin.py must not import playwright or declare eager browser fixtures in _svts_storage_states."""
    from symphony_svts.plugin import _svts_storage_states

    (archrule("plugin_no_eager_playwright").match("symphony_svts.plugin").should_not_import("playwright", "playwright.*").check("symphony_svts"))
    params = set(inspect.signature(_svts_storage_states.__wrapped__).parameters)
    assert params.isdisjoint({"playwright", "page", "base_url"})


def test_behavior_uses_accessibility_primitives_and_no_sleep():
    """behavior.py must rely on W3C/Playwright accessibility primitives and never use time.sleep or XPath."""
    text = (Path(symphony_svts.__file__).parent / "behavior.py").read_text(encoding="utf-8")
    assert "time.sleep" not in text and "xpath=" not in text
    for primitive in ("get_by_role", "get_by_label", "to_match_aria_snapshot"):
        assert primitive in text


def test_pyproject_enforces_playwright_failure_artifacts():
    """pyproject.toml must retain tracing and screenshot capture on test failures."""
    import tomllib

    data = tomllib.loads(Path("pyproject.toml").read_text(encoding="utf-8"))
    addopts = data.get("tool", {}).get("pytest", {}).get("ini_options", {}).get("addopts", [])
    assert "--tracing=retain-on-failure" in addopts and "--screenshot=only-on-failure" in addopts


def test_compile_spec_supports_directory_and_single_dual_kg_build(tmp_path, monkeypatch):
    """compile_spec() must accept a spec directory and build the dual KG only once."""
    from symphony_svts import codegen

    (tmp_path / "how.yaml").write_text(
        "domain: DirApp\nnodes:\n  - {id: R1, type: Role, role: USER}\n  - {id: H1, type: ApiEndpointState, method: get, endpoint: /ok}\nedges:\n  - {source: R1, target: H1, edge_type: ApiCallEdge}\n",
        encoding="utf-8",
    )
    (tmp_path / "what.yaml").write_text(
        "nodes:\n  - {id: W1, type: Requirement}\nedges: []\nbindings:\n  - {what_id: W1, how_targets: [H1], channel: api}\n",
        encoding="utf-8",
    )
    calls = 0
    orig = codegen.build_dual_kg

    def counted(spec):
        nonlocal calls
        calls += 1
        return orig(spec)

    monkeypatch.setattr(codegen, "build_dual_kg", counted)
    spec, skels, _ = codegen.compile_spec(str(tmp_path), strict=True)
    assert len(skels) == 1 and calls == 1 and any(n["id"] == "H1" for n in spec.nodes)


def test_invariant_handler_supports_dot_path_assert_payload():
    """default_invariant_handler must support nested dot-path keys in assert_payload."""
    from symphony_svts.behavior import default_invariant_handler

    code = default_invariant_handler({"invariant": {"assert_payload": {"info.name": "playwright"}}}, {"request_client": "api"})
    assert '["info", "name"]' in code and '== "playwright"' in code


def test_cli_generate_and_coverage_expose_coverage_and_strict_flags(tmp_path, monkeypatch):
    """CLI generate and coverage must forward --coverage and --strict flags."""
    from symphony_svts.tooling import cli

    spec_file = tmp_path / "spec.yaml"
    spec_file.write_text("domain: CliApp\nnodes:\n  - {id: H1, type: ApiEndpointState, method: get, endpoint: /ok}\nedges: []\n", encoding="utf-8")
    seen = {}
    monkeypatch.setattr(cli, "generate_tests", lambda s, output_dir, strict, coverage: seen.update({"gen": (strict, coverage, output_dir)}) or [])
    assert cli.main(["generate", str(spec_file), "--out", str(tmp_path / "out"), "--coverage", "prime", "--strict"]) == 0
    assert seen["gen"] == (True, "prime", str(tmp_path / "out"))

    orig_compile = cli.compile_spec
    monkeypatch.setattr(cli, "compile_spec", lambda s, coverage="edge": seen.update({"cov": coverage}) or orig_compile(s, coverage=coverage))
    assert cli.main(["coverage", str(spec_file), "--coverage", "full"]) == 0
    assert seen["cov"] == "full"


def test_async_queue_api_only_codegen_never_emits_page():
    """ApiEndpointState -> AsyncQueueState must run api_only using api.get() without browser page."""
    from symphony_svts.codegen import render_skeleton_test
    from symphony_svts.solver import TopologyPattern, TopologySkeleton

    skel = TopologySkeleton(
        TopologyPattern.TWO_P, "api_async", ["E1", "Q1"], {("E1", "Q1")}, {},
        [
            {"id": "E1", "type": "ApiEndpointState", "method": "post", "endpoint": "/jobs"},
            {"id": "Q1", "type": "AsyncQueueState", "poll_endpoint": "/jobs/1", "expect_status_text": "completed"},
        ],
        [{"source": "E1", "target": "Q1"}],
    )
    code = render_skeleton_test(skel)
    assert "page." not in code and "api.get(" in code and "for _ in range(" in code


def test_local_stub_external_service_codegen():
    """ExternalService with local_stub=True must emit svts_local_stub.set_route() and run api_only."""
    from symphony_svts.codegen import render_skeleton_test
    from symphony_svts.solver import TopologyPattern, TopologySkeleton

    skel = TopologySkeleton(
        TopologyPattern.TWO_P, "local_stub", ["S1", "E1"], {("S1", "E1")}, {},
        [
            {"id": "S1", "type": "ExternalService", "local_stub": True, "method": "get", "intercept_url": "/ext/quote", "status": 200, "response": {"price": 42}},
            {"id": "E1", "type": "ApiEndpointState", "method": "post", "endpoint": "/orders"},
        ],
        [{"source": "S1", "target": "E1"}],
    )
    code = render_skeleton_test(skel)
    assert "svts_local_stub" in code and "svts_local_stub.set_route(" in code and "page." not in code


def test_dynamic_schema_propagates_generated_inputs():
    """expand_skeleton_cases must synthesize dynamic_schema inputs from what_meta."""
    from symphony_svts.codegen import expand_skeleton_cases
    from symphony_svts.solver import TopologyPattern, TopologySkeleton

    skel = TopologySkeleton(
        TopologyPattern.ONE_P, "dyn_case", ["E1"], set(),
        {"what_meta": [{"id": "Entity_Order", "dynamic_schema": {"order_id": "uuid", "customer_email": "email"}}]},
        [{"id": "E1", "type": "ApiEndpointState", "method": "post", "endpoint": "/orders"}], [],
    )
    cases = expand_skeleton_cases(skel)
    assert len(cases) == 1 and "inputs" in cases[0]
    assert "@" in cases[0]["inputs"]["customer_email"] and len(cases[0]["inputs"]["order_id"]) >= 32


def test_viewstate_handler_applies_case_vars_inputs_to_fill_and_form():
    """default_viewstate_handler must apply case_vars.inputs to fill and form fields for UI-only parameterization."""
    from symphony_svts.behavior import get_node_behavior

    fill_code = get_node_behavior(
        {"id": "V1", "type": "ScreenState", "fill": {"Promo Code": ""}},
        {"case_vars": {"inputs": {"V1": {"Promo Code": "PROMO10"}}}},
    )
    assert 'get_by_label("Promo Code").fill("PROMO10")' in fill_code

    form_code = get_node_behavior(
        {"id": "V2", "type": "ScreenState", "form": {"fields": [{"label": "Product Name", "value": "Old"}], "submit_button": "Save"}},
        {"case_vars": {"inputs": {"Product Name": "Dynamic Item"}}},
    )
    assert 'get_by_label("Product Name").fill("Dynamic Item")' in form_code and form_code.count("fill(") == 1


def test_all_how_types_have_registered_handlers():
    """Every declared HOW_TYPES entry must have an explicit NODE_HANDLERS registration."""
    from symphony_svts.behavior import NODE_HANDLERS
    from symphony_svts.dual_graph import HOW_TYPES

    assert HOW_TYPES <= set(NODE_HANDLERS.keys())


def test_runtime_isolation():
    """Layer 3 runtime trace logger must not depend on plugin, codegen, finance, or playwright."""
    (
        archrule("runtime_isolation")
        .match("symphony_svts.runtime")
        .should_not_import("symphony_svts.plugin", "symphony_svts.codegen", "symphony_svts.finance.*", "playwright.*")
        .check("symphony_svts")
    )


def test_plugin_wires_execution_trace_logger():
    """Layer 3 pytest plugin must wire ExecutionTraceLogger from runtime."""
    import symphony_svts.plugin as plugin_mod

    assert hasattr(plugin_mod, "svts_trace_logger") and hasattr(plugin_mod, "ExecutionTraceLogger")


def test_lint_enforces_what_how_separation_and_referential_integrity(tmp_path: Path):
    """lint_spec_directory must catch What/How mixing and dangling edge/binding references."""
    from symphony_svts.tooling.lint import lint_spec_directory

    (tmp_path / "how.yaml").write_text("nodes:\n  - {id: R1, type: Requirement}\n  - {id: V1, type: ViewState}\nedges:\n  - {source: V1, target: Missing}\n", encoding="utf-8")
    (tmp_path / "what.yaml").write_text("nodes:\n  - {id: V2, type: ScreenState}\nedges: []\nbindings:\n  - {what_id: MissingWhat, how_targets: [V1]}\n", encoding="utf-8")
    errs = lint_spec_directory(str(tmp_path))
    assert any("What node 'R1'" in e for e in errs)
    assert any("How node 'V2'" in e for e in errs)
    assert any("Dangling edge" in e for e in errs)
    assert any("Dangling binding" in e for e in errs)


def test_no_manual_sample_app_tests():
    """Enforce that no manual sample-app tests exist in tests/; app E2E tests must be spec-generated."""
    import ast

    tests_dir = Path(__file__).parent
    banned_modules = {"lending_app", "shopping_app", "credit_app"}
    violations = []
    for py_file in sorted(tests_dir.glob("test_*.py")):
        tree = ast.parse(py_file.read_text(encoding="utf-8"), filename=str(py_file))
        for node in ast.walk(tree):
            if isinstance(node, ast.Import):
                for alias in node.names:
                    if alias.name.split(".")[0] in banned_modules:
                        violations.append(f"{py_file.name}: imports {alias.name}")
            elif isinstance(node, ast.ImportFrom) and node.module:
                if node.module.split(".")[0] in banned_modules:
                    violations.append(f"{py_file.name}: imports from {node.module}")
    assert not violations, "Manual sample-app tests are banned; generate them from YAML specs:\n" + "\n".join(violations)


def test_lint_auth_and_lifecycle_matrix_checks(tmp_path):
    """lint_spec_directory enforces strict auth barriers and per-pair lifecycle 409 guards."""
    from symphony_svts.tooling.lint import lint_spec_directory

    (tmp_path / "how.yaml").write_text(
        "domain: TestHow\nlifecycle:\n  states: [APPLIED, UNDERWRITTEN, APPROVED]\n  transitions:\n    How_Approve:\n      from: UNDERWRITTEN\n      to: APPROVED\nnodes:\n"
        "  - id: How_Approve\n    type: ApiEndpointState\n    endpoint: /approve\n    method: post\n    allowed_roles: [CHECKER]\n"
        "  - id: How_Approve_APPLIED_Blocked\n    type: ApiEndpointState\n    endpoint: /approve\n    method: post\n    expect_status: 409\nedges: []\n",
        encoding="utf-8",
    )
    errs = lint_spec_directory(str(tmp_path), strict_completeness=True)
    assert any("ANONYMOUS Role" in e for e in errs)
    assert any("(APPROVED, How_Approve)" in e for e in errs)
    assert not any("(APPLIED, How_Approve)" in e for e in errs)

    (tmp_path / "how.yaml").write_text(
        "domain: TestHow\nlifecycle:\n  states: [APPLIED, UNDERWRITTEN, APPROVED]\n  transitions:\n    How_Approve:\n      from: UNDERWRITTEN\n      to: APPROVED\nnodes:\n"
        "  - id: Role_Anon\n    type: Role\n    role: ANONYMOUS\n"
        "  - id: How_Approve\n    type: ApiEndpointState\n    endpoint: /approve\n    method: post\n    allowed_roles: [CHECKER]\n"
        "  - id: How_Approve_APPLIED_Blocked\n    type: ApiEndpointState\n    endpoint: /approve\n    method: post\n    expect_status: 409\n"
        "  - id: How_Approve_APPROVED_Blocked\n    type: ApiEndpointState\n    endpoint: /approve\n    method: post\n    expect_status: 409\n"
        "edges:\n  - source: Role_Anon\n    target: How_Approve\n    relation: BLOCKED_BY\n    invariant:\n      expect_status: 401\n",
        encoding="utf-8",
    )
    assert lint_spec_directory(str(tmp_path), strict_completeness=True) == []


def test_openapi_drift_and_schema_boundary_gaps(tmp_path):
    """detect_schema_boundary_gaps resolves $ref schemas and checks per-field boundaries."""
    from symphony_svts.schema import DomainSpec
    from symphony_svts.tooling.cli import main as cli_main
    from symphony_svts.tooling.drift import detect_schema_boundary_gaps

    openapi = {
        "components": {
            "schemas": {
                "ApplyReq": {
                    "required": ["id"],
                    "properties": {"id": {"type": "string"}, "amount": {"type": "number", "minimum": 1}, "asset": {"type": "string", "enum": ["CASH"]}},
                }
            }
        },
        "paths": {
            "/apply": {
                "post": {
                    "requestBody": {"content": {"application/json": {"schema": {"$ref": "#/components/schemas/ApplyReq"}}}},
                    "responses": {"200": {}, "401": {}, "422": {}},
                }
            }
        },
    }
    partial = DomainSpec(
        domain="D",
        nodes=[
            {"id": "Ep_Apply", "type": "ApiEndpointState", "endpoint": "/apply", "method": "post", "expect_status": 200},
            {"id": "Ep_Apply_BadAmt", "type": "ApiEndpointState", "endpoint": "/apply", "method": "post", "expect_status": 422, "data": {"id": "1", "amount": 0, "asset": "CASH"}},
        ],
        edges=[],
    )
    gaps = detect_schema_boundary_gaps(partial, openapi)
    assert gaps["has_gaps"] is True
    assert {b["field"] for b in gaps["missing_schema_boundaries"]} == {"id", "asset"}

    complete = DomainSpec(
        domain="D",
        nodes=[
            *partial.nodes,
            {"id": "Ep_Apply_401", "type": "ApiEndpointState", "endpoint": "/apply", "method": "post", "expect_status": 401},
            {"id": "Ep_Apply_BadId", "type": "ApiEndpointState", "endpoint": "/apply", "method": "post", "expect_status": 422, "data": {"id": "", "amount": 10, "asset": "CRYPTO"}},
        ],
        edges=[],
    )
    assert detect_schema_boundary_gaps(complete, openapi)["has_gaps"] is False

    oapi_path = tmp_path / "openapi.json"
    oapi_path.write_text(__import__("json").dumps(openapi), encoding="utf-8")
    assert cli_main(["coverage", "examples/commercial_lending", "--openapi", str(oapi_path)]) == 0
    assert cli_main(["drift", "examples/commercial_lending", str(oapi_path)]) == 1

    ui_missing = DomainSpec(
        domain="D",
        nodes=[*complete.nodes, {"id": "Home", "type": "ScreenState", "route": "/", "aria_snapshot": '- textbox "Id"\n- spinbutton "Amount"'}],
        edges=[],
    )
    ui_gaps = detect_schema_boundary_gaps(ui_missing, openapi)
    assert ui_gaps["has_gaps"] is True
    assert [f["field"] for f in ui_gaps["missing_ui_fields"]] == ["asset"]


def test_report_includes_auth_and_state_matrix_coverage(tmp_path):
    """compute_dual_coverage reports auth_matrix_coverage, state_matrix_coverage, and schema_boundary_gaps."""
    from symphony_svts.codegen import compile_spec
    from symphony_svts.tooling.report import compute_dual_coverage

    spec, skels, _ = compile_spec("examples/commercial_lending")
    cov = compute_dual_coverage(spec, skels, openapi={"paths": {}})
    assert cov["auth_matrix_coverage"] == 1.0
    assert cov["auth_gaps"] == []
    assert cov["state_matrix_coverage"] == 1.0
    assert cov["schema_boundary_gaps"]["has_gaps"] is False


def test_lifecycle_propagates_and_detects_state_matrix_gaps(tmp_path):
    """DomainSpec and merge_specs must preserve lifecycle so compute_dual_coverage catches missing 409 guards."""
    from symphony_svts.codegen import compile_spec
    from symphony_svts.tooling.report import compute_dual_coverage

    (tmp_path / "how.yaml").write_text(
        "domain: LcTest\n"
        "lifecycle:\n"
        "  states: [APPLIED, UNDERWRITTEN]\n"
        "  transitions:\n"
        "    How_Approve:\n"
        "      from: UNDERWRITTEN\n"
        "      to: APPROVED\n"
        "nodes:\n"
        "  - id: How_Start\n"
        "    type: AuthSessionState\n"
        "  - id: How_Approve\n"
        "    type: ApiEndpointState\n"
        "    endpoint: /approve\n"
        "edges:\n"
        "  - source: How_Start\n"
        "    target: How_Approve\n",
        encoding="utf-8",
    )
    spec, skels, _ = compile_spec(str(tmp_path))
    assert spec.lifecycle is not None
    cov = compute_dual_coverage(spec, skels)
    assert cov["state_matrix_coverage"] == 0.0
    assert cov["state_gaps"] == [("APPLIED", "How_Approve")]


def test_api_contract_depth_coverage_and_dynamic_matchers():
    """detect_schema_boundary_gaps & compute_dual_coverage track 2xx response fields and $exists/$number matchers."""
    from symphony_svts.behavior import get_node_behavior
    from symphony_svts.schema import DomainSpec
    from symphony_svts.tooling.report import compute_dual_coverage

    code = get_node_behavior({"id": "ep", "type": "ApiEndpointState", "endpoint": "/items", "assert_payload": {"id": "$exists", "price": "$number"}})
    assert 'assert payload.get("id") is not None' in code
    assert 'assert isinstance(payload.get("price"), (int, float))' in code
    spec = DomainSpec(domain="D", nodes=[{"id": "ep", "type": "ApiEndpointState", "endpoint": "/items", "method": "get", "expect_status": 200, "assert_payload": {"id": "$exists"}}], edges=[])
    oapi = {"paths": {"/items": {"get": {"responses": {"200": {"content": {"application/json": {"schema": {"properties": {"id": {"type": "string"}, "price": {"type": "number"}}}}}}}}}}}
    cov = compute_dual_coverage(spec, [], openapi=oapi)
    assert cov["api_contract_depth_coverage"] == 0.5
    assert [r["field"] for r in cov["schema_boundary_gaps"]["missing_response_fields"]] == ["price"]


def test_ui_depth_coverage_tracks_inputs_and_assertions():
    """ui_depth_coverage tracks ARIA buttons/inputs and UI binding expect_text/expect_alert assertions."""
    from symphony_svts.schema import BindingModel, DomainSpec
    from symphony_svts.tooling.report import compute_dual_coverage

    spec = DomainSpec(
        domain="UiDepth",
        nodes=[{"id": "S1", "type": "ScreenState", "route": "/", "aria_snapshot": '- textbox "Email"\n- button "Save"', "fill": {"Email": "a@b.com"}}],
        edges=[],
        bindings=[BindingModel(what_id="R1", how_targets=["S1"], channel="ui", policy="any_how", invariant={"expect_text": "Saved"})],
    )
    cov = compute_dual_coverage(spec, [])
    assert round(cov["ui_depth_coverage"], 2) == 0.67
    assert any("Save" in t for t in cov["todo_items"])


def test_ayurveda_and_reverse_isolation():
    """Ayurveda domain and reverse subpackages must respect strict DAG isolation."""
    if any((Path(symphony_svts.__file__).parent / "ayurveda").glob("*.py")):
        (
            archrule("ayurveda_isolation")
            .match("symphony_svts.ayurveda", "symphony_svts.ayurveda.*")
            .should_not_import("symphony_svts.plugin", "symphony_svts.runtime", "symphony_svts.tooling.*", "symphony_svts.finance*", "symphony_svts.reverse*", "pytest.*", "playwright.*", "lending_app.*", "shopping_app.*")
            .check("symphony_svts")
        )
    if any((Path(symphony_svts.__file__).parent / "reverse").glob("*.py")):
        (
            archrule("reverse_isolation")
            .match("symphony_svts.reverse", "symphony_svts.reverse.*")
            .should_not_import("symphony_svts.plugin", "symphony_svts.runtime", "symphony_svts.tooling.*", "playwright.*", "lending_app.*", "shopping_app.*")
            .check("symphony_svts")
        )


def test_rule_intent_infers_boundary_cases_under_default_coverage(tmp_path):
    """Rule(field, op, on_fail) resolves DomainSpec.params and emits negative boundary cases under default coverage."""
    from symphony_svts.codegen import compile_spec, expand_skeleton_cases

    spec_file = tmp_path / "spec.yaml"
    spec_file.write_text(
        "domain: InferTest\n"
        "params:\n  subtotal_min: 100.0\n"
        "nodes:\n"
        "  - {id: Rule_Min, type: Rule, field: subtotal, op: '>=', on_fail: {expect_status: 400}}\n"
        "  - {id: How_Cart, type: ApiEndpointState, endpoint: /cart, method: get, expect_status: 200}\n"
        "  - {id: How_Checkout, type: ApiEndpointState, endpoint: /checkout, method: post, expect_status: 200}\n"
        "edges:\n"
        "  - {source: How_Cart, target: How_Checkout, relation: TRANSITIONS_TO}\n"
        "bindings:\n"
        "  - {what_id: Rule_Min, how_targets: [How_Cart, How_Checkout], channel: api, policy: any_how, invariant: {expect_status: 200}}\n",
        encoding="utf-8",
    )
    _, skels, _ = compile_spec(str(spec_file), coverage="edge")
    cases = [c for s in skels for c in expand_skeleton_cases(s, coverage="edge")]
    assert any(c.get("expect_ok") is False and c.get("boundary_value") == 99.99 and c.get("inputs") == {"subtotal": 99.99} and c.get("case_invariant") == {"expect_status": 400} for c in cases)


def test_strict_lint_enforces_rule_intent_and_boundary_coverage_counts_inferred(tmp_path):
    """strict_completeness=True flags opaque Rule nodes; field+op+on_fail passes and gets 1.0 boundary_coverage."""
    from symphony_svts.tooling.lint import lint_spec_directory
    from symphony_svts.tooling.report import compute_dual_coverage
    from symphony_svts.schema import load_spec

    (tmp_path / "how.yaml").write_text(
        "domain: H\n"
        "lifecycle: {states: [INIT], transitions: {}}\n"
        "nodes:\n"
        "  - {id: How_Cart, type: ApiEndpointState, endpoint: /cart, method: get, expect_status: 200}\n"
        "edges: []\n",
        encoding="utf-8",
    )
    what_p = tmp_path / "what.yaml"
    what_p.write_text(
        "domain: W\n"
        "nodes:\n"
        "  - {id: Rule_Opaque, type: Rule}\n"
        "edges: []\n"
        "bindings:\n"
        "  - {what_id: Rule_Opaque, how_targets: [How_Cart], channel: api, policy: any_how, invariant: {expect_status: 200}}\n",
        encoding="utf-8",
    )
    errs = lint_spec_directory(str(tmp_path), strict_completeness=True)
    assert any("Rule completeness gap" in e and "Rule_Opaque" in e for e in errs)

    what_p.write_text(
        "domain: W\n"
        "nodes:\n"
        "  - {id: Rule_Typed, type: Rule, field: subtotal, op: '>=', on_fail: {expect_status: 400}}\n"
        "edges: []\n"
        "bindings:\n"
        "  - {what_id: Rule_Typed, how_targets: [How_Cart], channel: api, policy: any_how, invariant: {expect_status: 200}}\n",
        encoding="utf-8",
    )
    assert lint_spec_directory(str(tmp_path), strict_completeness=True) == []
    cov = compute_dual_coverage(load_spec(str(tmp_path)), [])
    assert cov["boundary_coverage"] == 1.0


def test_headless_api_vs_e2e_channel_routing():
    """ApiEndpointState boundary checks emit headless API tests; ScreenState/ViewState emit browser E2E tests."""
    from symphony_svts.codegen import render_skeleton_test
    from symphony_svts.solver import TopologyPattern, TopologySkeleton

    api_skel = TopologySkeleton(
        TopologyPattern.ONE_P, "ApiBoundary", ["How_ApiCheckout"], set(),
        {"target": "How_ApiCheckout", "invariant": {"expect_status": 400}},
        [{"id": "How_ApiCheckout", "type": "ApiEndpointState", "endpoint": "/api/checkout", "method": "post", "expect_status": 200}],
    )
    api_code = render_skeleton_test(api_skel, case_vars={"case_invariant": {"expect_status": 400}, "inputs": {"subtotal": 99.99}})
    assert "playwright.request.new_context" in api_code and "page.goto" not in api_code and "assert response.status == 400" in api_code

    ui_skel = TopologySkeleton(
        TopologyPattern.ONE_P, "UiFlow", ["How_CartView"], set(),
        {"target": "How_CartView", "invariant": {"expect_text": "Checkout"}},
        [{"id": "How_CartView", "type": "ViewState", "route": "/cart"}],
    )
    ui_code = render_skeleton_test(ui_skel)
    assert "def test_svts_1p_UiFlow(page: Page):" in ui_code and "page.goto" in ui_code


def test_strict_lint_catches_dual_path_rules(tmp_path):
    """strict_completeness=True catches legacy constraint nodes and redundant manual 4xx bindings."""
    from symphony_svts.tooling.lint import lint_spec_directory

    (tmp_path / "how.yaml").write_text(
        "domain: H\nlifecycle: {states: [INIT], transitions: {}}\n"
        "nodes: [{id: How_Ep, type: ApiEndpointState, endpoint: /ep, method: post, expect_status: 200}]\nedges: []\n",
        encoding="utf-8",
    )
    (tmp_path / "what.yaml").write_text(
        "domain: W\nnodes:\n"
        "  - {id: Rule_Legacy, type: Rule, constraint: {field: x, min: 1.0}}\n"
        "  - {id: Rule_Dup, type: Rule, field: y, op: '>=', on_fail: {expect_status: 400}}\n"
        "edges: []\nbindings:\n"
        "  - {what_id: Rule_Legacy, how_targets: [How_Ep], channel: api, policy: any_how, invariant: {expect_status: 400}}\n"
        "  - {what_id: Rule_Dup, how_targets: [How_Ep], channel: api, policy: any_how, invariant: {expect_status: 400}}\n",
        encoding="utf-8",
    )
    errs = lint_spec_directory(str(tmp_path), strict_completeness=True)
    assert any("Dual-path Rule gap: 'Rule_Legacy'" in e for e in errs)
    assert any("Dual-path Rule gap: 'Rule_Dup'" in e for e in errs)
    for spec_dir in ("examples/commercial_lending",):
        spec_errs = lint_spec_directory(spec_dir, strict_completeness=True)
        assert not any("Dual-path Rule gap" in e for e in spec_errs), f"{spec_dir}: {spec_errs}"
    assert lint_spec_directory("examples/commercial_lending", strict_completeness=True) == []


def test_viewstate_form_matches_input_by_field_name():
    """Core gap: UI form.fields[] must resolve case_vars inputs by field['name'] as well as field['label']."""
    from symphony_svts.behavior import default_viewstate_handler

    node = {"id": "How_Form", "type": "ViewState", "route": "/form", "form": {"fields": [{"label": "Credit Rating", "name": "credit_rating", "value": "AAA"}]}}
    code = default_viewstate_handler(node, {"case_vars": {"inputs": {"credit_rating": "CCC"}}})
    assert '"CCC"' in code


def test_expand_skeleton_cases_wires_pairwise_factors():
    """Core gap: expand_skeleton_cases() must expand node/what_meta factors via synthesize_pairwise_cases()."""
    from symphony_svts.codegen import expand_skeleton_cases
    from symphony_svts.solver import TopologyPattern, TopologySkeleton

    skel = TopologySkeleton(
        TopologyPattern.ONE_P, "PairwiseForm", ["How_Form"], set(),
        {"target": "How_Form", "what_meta": [{"id": "Rule_PW", "factors": {"role": ["MAKER", "CHECKER"], "currency": ["USD", "EUR"]}}]},
        [{"id": "How_Form", "type": "ViewState", "route": "/form"}],
    )
    cases = expand_skeleton_cases(skel, coverage="edge")
    combos = {(c["inputs"]["role"], c["inputs"]["currency"]) for c in cases if "inputs" in c and "role" in c["inputs"]}
    assert combos == {("MAKER", "USD"), ("MAKER", "EUR"), ("CHECKER", "USD"), ("CHECKER", "EUR")}


def test_ui_boundary_rule_emits_alert_assertion_with_field_name(tmp_path):
    """UI ViewState form bound to Rule(field, op, on_fail: {expect_alert}) emits alert assertion."""
    from symphony_svts.codegen import compile_spec, expand_skeleton_cases, render_skeleton_test

    spec_file = tmp_path / "ui_bound.yaml"
    spec_file.write_text(
        "domain: UiBound\n"
        "nodes:\n"
        "  - {id: Rule_UiRating, type: Rule, field: credit_rating, op: in, allowed: [AAA], invalid: CCC, on_fail: {expect_alert: Ineligible}}\n"
        "  - {id: How_Home, type: ScreenState, route: /}\n"
        "  - {id: How_Form, type: ViewState, route: /form, form: {fields: [{label: Credit Rating, name: credit_rating, value: AAA}], submit_button: Submit}}\n"
        "edges:\n"
        "  - {source: How_Home, target: How_Form, relation: TRANSITIONS_TO}\n"
        "bindings:\n"
        "  - {what_id: Rule_UiRating, how_targets: [How_Home, How_Form], channel: ui, policy: any_how, invariant: {expect_text: Accepted}}\n",
        encoding="utf-8",
    )
    _, skels, _ = compile_spec(str(spec_file), coverage="edge")
    neg = [c for s in skels for c in expand_skeleton_cases(s, coverage="edge") if c.get("expect_ok") is False]
    assert neg and neg[0]["case_invariant"] == {"expect_alert": "Ineligible"}
    code = render_skeleton_test(skels[0], case_vars=neg[0])
    assert '.fill("CCC")' in code and 'get_by_role("alert")' in code and '"Ineligible"' in code


def test_derived_from_rule_synthesizes_upstream_step_inputs(tmp_path):
    """Rule with derived_from maps server-derived field failure back to upstream step inputs."""
    from symphony_svts.codegen import compile_spec, expand_skeleton_cases

    spec_file = tmp_path / "derived.yaml"
    spec_file.write_text(
        "domain: DerivedTest\n"
        "nodes:\n"
        "  - {id: Rule_Sub, type: Rule, field: subtotal, op: '>=', derived_from: {How_CartAdd: {product_id: hub-02}}, on_fail: {expect_status: 400}}\n"
        "  - {id: How_CartAdd, type: ApiEndpointState, endpoint: /cart/add, method: post, expect_status: 200}\n"
        "  - {id: How_Checkout, type: ApiEndpointState, endpoint: /checkout, method: post, expect_status: 200}\n"
        "edges:\n"
        "  - {source: How_CartAdd, target: How_Checkout, relation: TRANSITIONS_TO}\n"
        "bindings:\n"
        "  - {what_id: Rule_Sub, how_targets: [How_CartAdd, How_Checkout], channel: api, policy: any_how, invariant: {expect_status: 200}}\n",
        encoding="utf-8",
    )
    _, skels, _ = compile_spec(str(spec_file), coverage="edge")
    neg = [c for s in skels for c in expand_skeleton_cases(s, coverage="edge") if c.get("expect_ok") is False]
    assert any(c.get("inputs", {}).get("How_CartAdd") == {"product_id": "hub-02"} and c.get("case_invariant") == {"expect_status": 400} for c in neg)


def test_scaffold_reads_mbui_controls_and_standard_constraints():
    """scaffold_from_openapi + scaffold_what_from_how consume mbui_controls.yaml and extract_standard_constraints."""
    from symphony_svts.tooling.scaffold import scaffold_from_openapi, scaffold_what_from_how

    oa = {
        "paths": {
            "/collateral": {
                "post": {
                    "requestBody": {"content": {"application/json": {"schema": {"properties": {"credit_rating": {"type": "string", "enum": ["AAA", "BBB"]}, "maturity_years": {"type": "number"}, "asset_id": {"type": "string"}}}}}},
                    "responses": {"200": {"description": "OK"}},
                }
            }
        }
    }
    how = scaffold_from_openapi(oa, standards_dir="standards", include_ui=True)
    ui_forms = [n for n in how.nodes if n.get("type") == "ViewState" and "form" in n]
    assert ui_forms and {f["name"]: f["type"] for f in ui_forms[0]["form"]["fields"]} == {"credit_rating": "select", "maturity_years": "number", "asset_id": "text"}
    what = scaffold_what_from_how(how, standards_dir="standards")
    assert any(n.get("type") == "Rule" and n.get("field") == "credit_rating" for n in what.nodes)


def test_design_pattern_check_uses_treesitter_for_non_python(tmp_path):
    """DesignPatternCheck routes .js/.java files through Tree-sitter indexer instead of Python ast.parse()."""
    from symphony_svts.schema import DomainSpec
    from symphony_svts.tooling.lint import validate_code_how

    (tmp_path / "Collateral.js").write_text("class CollateralService { validate() {} }\n", encoding="utf-8")
    ok_spec = DomainSpec(domain="JS", nodes=[{"id": "DP1", "type": "DesignPatternCheck", "file": "Collateral.js", "required_classes": ["CollateralService"]}], edges=[])
    bad_spec = DomainSpec(domain="JS", nodes=[{"id": "DP2", "type": "DesignPatternCheck", "file": "Collateral.js", "required_classes": ["MissingClass"]}], edges=[])
    assert validate_code_how(ok_spec, repo_root=str(tmp_path)) == []
    assert any("MissingClass" in e for e in validate_code_how(bad_spec, repo_root=str(tmp_path)))


def test_type_registry_spec_hooks_enriches_domain_spec(tmp_path):
    """Core TypeRegistry.spec_hooks lets plugins enrich DomainSpec in compile_spec() without Core importing domains."""
    from symphony_svts.dual_graph import TypeRegistry
    from symphony_svts.codegen import compile_spec

    treg = TypeRegistry()
    assert hasattr(treg, "spec_hooks")
    (tmp_path / "spec.yaml").write_text(
        "domain: HookTest\nnodes:\n  - {id: R1, type: Rule, field: credit_rating, on_fail: {expect_status: 422}}\n"
        "  - {id: H1, type: ApiEndpointState, endpoint: /a, method: get, expect_status: 200}\n"
        "  - {id: H2, type: ApiEndpointState, endpoint: /b, method: post, expect_status: 200}\n"
        "edges:\n  - {source: H1, target: H2, relation: TRANSITIONS_TO}\n"
        "bindings:\n  - {what_id: R1, how_targets: [H1, H2], channel: api, policy: any_how, invariant: {expect_status: 200}}\n",
        encoding="utf-8",
    )
    treg.spec_hooks.append(lambda s: [n.update({"op": "in", "allowed": ["AAA"], "invalid": "CCC"}) for n in s.nodes if n.get("id") == "R1"])
    spec, _, _ = compile_spec(str(tmp_path / "spec.yaml"), type_reg=treg)
    assert any(n.get("id") == "R1" and n.get("allowed") == ["AAA"] for n in spec.nodes)


def test_spec_hooks_params_override_normalize_rules(tmp_path):
    """Plugin spec_hooks setting spec.params must resolve Rule constraint thresholds (not freeze fallback 0.0)."""
    from symphony_svts.dual_graph import TypeRegistry
    from symphony_svts.codegen import compile_spec

    treg = TypeRegistry()
    (tmp_path / "spec.yaml").write_text(
        "domain: HookParamTest\nnodes:\n  - {id: R1, type: Rule, field: max_ltv_covenant, op: '<=', on_fail: {expect_status: 422}}\n"
        "  - {id: H1, type: ApiEndpointState, endpoint: /a, method: post, expect_status: 200}\n"
        "edges: []\n"
        "bindings:\n  - {what_id: R1, how_targets: [H1], channel: api, policy: any_how, invariant: {expect_status: 200}}\n",
        encoding="utf-8",
    )
    treg.spec_hooks.append(lambda s: s.params.update({"max_ltv_covenant_max": 1.0}))
    spec, _, _ = compile_spec(str(tmp_path / "spec.yaml"), type_reg=treg)
    r1 = next(n for n in spec.nodes if n.get("id") == "R1")
    assert r1["constraint"]["max"] == 1.0, f"Expected plugin param 1.0, got {r1['constraint']}"


def test_lending_openapi_and_spec_completeness():
    """examples/commercial_lending must pass strict completeness linting and declare requestBody schemas on /Facility/Onboard."""
    import json
    from pathlib import Path
    from symphony_svts.tooling.lint import lint_spec_directory

    assert lint_spec_directory("examples/commercial_lending", strict_completeness=True) == []
    oa = json.loads(Path("examples/commercial_lending/openapi.json").read_text(encoding="utf-8"))
    onboard_props = oa["paths"]["/CommercialLoan/CollateralAdministration/CR-001/Facility/Onboard"]["post"]["requestBody"]["content"]["application/json"]["schema"]["properties"]
    assert {"credit_rating", "currency", "asset_class", "requested_amount", "market_value", "maturity_years", "max_ltv_covenant"} <= set(onboard_props)


def test_rule_what_meta_only_attaches_to_terminal_step(tmp_path):
    """Negative Rule(constraint, oracle) bindings must only attach to skeletons ending at the Rule target, never intermediate steps."""
    from symphony_svts.codegen import compile_spec

    (tmp_path / "spec.yaml").write_text(
        "domain: TerminalRuleTest\nnodes:\n"
        "  - {id: U, type: Role, role: USER}\n"
        "  - {id: R1, type: Rule, field: amt, op: '>=', on_fail: {expect_status: 422}}\n"
        "  - {id: Req2, type: Requirement}\n"
        "  - {id: H1, type: ApiEndpointState, endpoint: /step1, method: post, expect_status: 200}\n"
        "  - {id: H2, type: ApiEndpointState, endpoint: /step2, method: post, expect_status: 200}\n"
        "edges:\n  - {source: U, target: H1, relation: CALLS_API}\n  - {source: H1, target: H2, relation: CALLS_API}\n"
        "bindings:\n"
        "  - {what_id: R1, how_targets: [H1], channel: api, policy: any_how, invariant: {expect_status: 200}}\n"
        "  - {what_id: Req2, how_targets: [H1, H2], channel: api, policy: any_how, invariant: {expect_status: 200}}\n",
        encoding="utf-8",
    )
    _, skels, _ = compile_spec(str(tmp_path / "spec.yaml"))
    h2_skels = [s for s in skels if s.path and s.path[-1] == "H2"]
    assert h2_skels and all("what_meta" not in s.answer_set for s in h2_skels)
    assert any(s.path and s.path[-1] == "H1" and "what_meta" in s.answer_set for s in skels)


def test_string_date_bool_rule_operators(tmp_path):
    """Core L2 normalize_rules + generate_rule_anchored_negatives must synthesize negatives for non_empty, iso_date, and bool."""
    from symphony_svts.codegen import compile_spec, expand_skeleton_cases

    (tmp_path / "spec.yaml").write_text(
        "domain: FieldTypes\nnodes:\n"
        "  - {id: R_str, type: Rule, field: asset_id, op: non_empty, on_fail: {expect_status: 422}}\n"
        "  - {id: R_date, type: Rule, field: maturity_date, op: iso_date, on_fail: {expect_status: 422}}\n"
        "  - {id: R_bool, type: Rule, field: oracle_ok, op: bool, on_fail: {expect_status: 422}}\n"
        "  - {id: U, type: Role, role: USER}\n"
        "  - {id: H1, type: ApiEndpointState, endpoint: /item, method: post, expect_status: 200}\n"
        "edges:\n  - {source: U, target: H1, relation: CALLS_API}\n"
        "bindings:\n"
        "  - {what_id: R_str, how_targets: [U, H1], channel: api, policy: any_how, invariant: {expect_status: 200}}\n"
        "  - {what_id: R_date, how_targets: [U, H1], channel: api, policy: any_how, invariant: {expect_status: 200}}\n"
        "  - {what_id: R_bool, how_targets: [U, H1], channel: api, policy: any_how, invariant: {expect_status: 200}}\n",
        encoding="utf-8",
    )
    _, skels, _ = compile_spec(str(tmp_path / "spec.yaml"))
    cases = [c for s in skels for c in expand_skeleton_cases(s)]
    neg_inputs = [c.get("inputs") for c in cases if not c.get("expect_ok")]
    assert {"asset_id": ""} in neg_inputs
    assert {"maturity_date": "not-a-date"} in neg_inputs
    assert {"oracle_ok": "invalid_bool"} in neg_inputs


def test_commercial_lending_contract_depth_is_complete():
    """examples/commercial_lending must have 1.0 api_contract_depth_coverage, zero todo_items, and live 422 cases for /collateral/create."""
    import json
    from pathlib import Path
    from symphony_svts.codegen import compile_spec, expand_skeleton_cases
    from symphony_svts.tooling.report import compute_dual_coverage

    spec, skeletons, _ = compile_spec("examples/commercial_lending")
    openapi_doc = json.loads(Path("examples/commercial_lending/openapi.json").read_text(encoding="utf-8"))
    cov = compute_dual_coverage(spec, skeletons, openapi=openapi_doc, spec_dir="examples/commercial_lending")
    assert cov["todo_items"] == []
    assert cov["api_contract_depth_coverage"] == 1.0
    create_neg = [c for s in skeletons if s.path and s.path[-1] == "How_ApiCollateralCreateJson" for c in expand_skeleton_cases(s) if c.get("expect_status") == 422]
    assert len(create_neg) >= 3


def test_tooling_has_no_eager_reverse_imports():
    """Hot-path tooling/ modules must not import optional reverse/ at module top level."""
    import ast
    tooling_dir = Path(symphony_svts.__file__).parent / "tooling"
    for py_file in sorted(tooling_dir.glob("*.py")):
        tree = ast.parse(py_file.read_text(encoding="utf-8"))
        for node in tree.body:
            if isinstance(node, ast.Import) and any("reverse" in a.name for a in node.names):
                raise AssertionError(f"{py_file.name} eagerly imports reverse: {ast.dump(node)}")
            if isinstance(node, ast.ImportFrom) and node.module and "reverse" in node.module:
                raise AssertionError(f"{py_file.name} eagerly imports reverse: {node.module}")


def test_type_registry_forwards_observability_types(tmp_path: Path):
    """TypeRegistry.ui_types and api_types must be forwarded to verify_state_observability."""
    from symphony_svts.codegen import compile_spec
    from symphony_svts.dual_graph import TypeRegistry

    spec_file = tmp_path / "custom_obs.yaml"
    spec_file.write_text(
        "domain: CustomObs\nnodes:\n"
        "  - {id: U1, type: CustomScreen}\n"
        "  - {id: A1, type: CustomApi, endpoint: /ping}\n"
        "edges:\n"
        "  - {source: U1, target: A1}\n",
        encoding="utf-8",
    )
    treg = TypeRegistry(
        how_types={"CustomScreen", "CustomApi"},
        ui_types=("CustomScreen",),
        api_types=("CustomApi",),
    )
    compile_spec(str(spec_file), strict=True, type_reg=treg)


def test_temporal_obligation_keys_and_skeleton_coverage():
    """Multi-epoch bindings with same what_id/how_targets must stay distinct and coverage must inspect skeletons."""
    from symphony_svts.dual_graph import _ob_keys, build_dual_kg, minimize_dual_tests
    from symphony_svts.schema import BindingModel, DomainSpec
    from symphony_svts.solver import TopologyPattern, TopologySkeleton
    from symphony_svts.tooling.report import compute_dual_coverage

    b19 = BindingModel(what_id="Req_Check", how_targets=["Ep_Check"], when_id="Epoch_Legacy2019", inputs={"amt": 100})
    b26 = BindingModel(what_id="Req_Check", how_targets=["Ep_Check"], when_id="Cutover_2026", inputs={"amt": 200})
    assert _ob_keys(b19) != _ob_keys(b26)

    spec = DomainSpec(
        domain="Mig",
        temporal_baselines={"Epoch_Legacy2019": {"clock_anchor": "2019-06-01"}, "Cutover_2026": {"clock_anchor": "2026-01-01"}},
        nodes=[
            {"id": "Epoch_Legacy2019", "type": "Epoch"},
            {"id": "Cutover_2026", "type": "Cutover"},
            {"id": "Req_Check", "type": "Requirement"},
            {"id": "Role_U", "type": "Role", "role": "USER"},
            {"id": "Ep_Check", "type": "ApiEndpointState", "endpoint": "/check", "method": "post"},
        ],
        edges=[{"source": "Role_U", "target": "Ep_Check", "relation": "TRANSITIONS_TO"}],
        bindings=[b19, b26],
    )
    g_what, g_how = build_dual_kg(spec)
    skel = TopologySkeleton(TopologyPattern.ONE_P, "u_check", ["Role_U", "Ep_Check"], {("Role_U", "Ep_Check")}, {}, [spec.nodes[3], spec.nodes[4]], [])

    cov_empty = compute_dual_coverage(spec, [skel])
    assert cov_empty["temporal_matrix_coverage"] == 0.0
    assert cov_empty["temporal_gaps"] == ["Cutover_2026", "Epoch_Legacy2019"]

    selected = minimize_dual_tests(g_how, spec.bindings, [skel], g_what=g_what)
    assert len(selected[0].answer_set.get("what_cases", [])) == 2
    cov_ok = compute_dual_coverage(spec, selected)
    assert cov_ok["temporal_matrix_coverage"] == 1.0
    assert cov_ok["temporal_gaps"] == []


def test_parametrize_groups_by_status_and_as_of_and_async_poll_forwards_header(tmp_path):
    """--parametrize must never mix positive/negative or null/dated as_of cases, and AsyncQueueState must forward X-As-Of-Date."""
    from pathlib import Path
    from symphony_svts.behavior import default_async_queue_handler
    from symphony_svts.codegen import generate_tests

    poll_code = default_async_queue_handler(
        {"id": "Async_Poll", "type": "AsyncQueueState", "poll_endpoint": "/status/1", "timeout_ms": 500},
        {"actor": "page", "case_vars": {"as_of": "2019-06-01"}},
    )
    assert "X-As-Of-Date" in poll_code and "2019-06-01" in poll_code

    (tmp_path / "how.yaml").write_text(
        "domain: Mig\n"
        "nodes:\n"
        "  - {id: Role_U, type: Role, role: USER}\n"
        "  - {id: Ep_Check, type: ApiEndpointState, endpoint: /api/check, method: post, expect_status: 202}\n"
        "edges:\n"
        "  - {source: Role_U, target: Ep_Check, relation: TRANSITIONS_TO}\n",
        encoding="utf-8",
    )
    (tmp_path / "when.yaml").write_text(
        "domain: Mig\n"
        "temporal_baselines:\n"
        "  Epoch_Legacy2019: {clock_anchor: '2019-06-01'}\n"
        "  Cutover_2026: {clock_anchor: '2026-01-01'}\n"
        "nodes:\n"
        "  - {id: Epoch_Legacy2019, type: Epoch}\n"
        "  - {id: Cutover_2026, type: Cutover}\n"
        "  - {id: R_Ok, type: Requirement}\n"
        "  - {id: R_19, type: Requirement, when_id: Epoch_Legacy2019}\n"
        "  - {id: R_26, type: Rule, when_id: Cutover_2026, field: tax_id, op: non_empty, on_fail: {expect_status: 422}}\n"
        "edges: []\n"
        "bindings:\n"
        "  - {what_id: R_Ok, how_targets: [Ep_Check], channel: api, inputs: {amt: 100}}\n"
        "  - {what_id: R_19, how_targets: [Ep_Check], channel: api, when_id: Epoch_Legacy2019, inputs: {amt: 100}}\n"
        "  - {what_id: R_26, how_targets: [Ep_Check], channel: api, when_id: Cutover_2026, inputs: {amt: 200, tax_id: 'T1'}}\n",
        encoding="utf-8",
    )
    files = generate_tests(str(tmp_path), output_dir=str(tmp_path / "gen"), parametrize=True)
    # 3 distinct groups: (True, 202, False), (True, 202, True), (False, 422, True)
    assert len(files) == 3
    neg_code = next(Path(f).read_text(encoding="utf-8") for f in files if "422" in Path(f).read_text(encoding="utf-8"))
    assert "assert not response.ok" in neg_code and "X-As-Of-Date" in neg_code
    dated_pos = [Path(f).read_text(encoding="utf-8") for f in files if "2019-06-01" in Path(f).read_text(encoding="utf-8")]
    assert len(dated_pos) == 1 and "'as_of': None" not in dated_pos[0]


def test_what_completeness_archunit_isolation():
    """Layer 1 G_what completeness primitives must remain pure NetworkX with zero upper-layer imports."""
    (
        archrule("what_completeness_layer1_isolation")
        .match("symphony_svts.graph")
        .should_not_import("symphony_svts.tooling*", "symphony_svts.codegen*", "symphony_svts.behavior*", "symphony_svts.finance*", "symphony_svts.ayurveda*")
        .check("symphony_svts")
    )


def test_what_graph_completeness_unification_depth_and_pratipaksa():
    """compute_query_coverage_subgraph and evaluate_pratipaksa enforce unification, witness depth, and veto checks."""
    from symphony_svts.graph import build_kg, compute_query_coverage_subgraph, evaluate_pratipaksa

    g = build_kg(
        [
            {"id": "Req_Loan", "type": "Requirement"},
            {"id": "Rule_Ltv", "type": "Rule"},
            {"id": "Req_Orphan", "type": "Requirement"},
        ],
        [{"source": "Req_Loan", "target": "Rule_Ltv", "witness_count": 1}],
    )
    cov = compute_query_coverage_subgraph(g, ["Req_Loan", "Req_Orphan"], min_witness_depth=2)
    assert cov["is_unified"] is False
    assert cov["meets_depth"] is False
    assert len(cov["shallow_edges"]) == 1
    assert cov["is_complete"] is False

    g_ok = build_kg(
        [{"id": "Req_Loan", "type": "Requirement"}, {"id": "Rule_Ltv", "type": "Rule"}],
        [{"source": "Req_Loan", "target": "Rule_Ltv", "witness_count": 2}],
    )
    assert compute_query_coverage_subgraph(g_ok, ["Req_Loan"], min_witness_depth=2)["is_complete"] is True

    g_bad = build_kg(
        [{"id": "Req_Loan", "type": "Requirement"}, {"id": "Rule_Ltv", "type": "Rule"}],
        [{"source": "Req_Loan", "target": "Rule_Ltv", "polarity": "INHIBITORY"}],
    )
    assert evaluate_pratipaksa(g_bad, "Rule_Ltv")["passes_tarka"] is False
    assert evaluate_pratipaksa(g_ok, "Rule_Ltv")["passes_tarka"] is True


def test_what_anupalabdhi_samanya_inheritance_and_po_todos():
    """detect_anupalabdhi_samsaya, inherit_samanya, and collect_po_todos surface structured What gaps for PO/agent closure."""
    from symphony_svts.dual_graph import build_dual_kg, detect_anupalabdhi_samsaya, inherit_samanya
    from symphony_svts.schema import DomainSpec
    from symphony_svts.tooling.report import collect_po_todos

    base = DomainSpec(
        domain="Base",
        nodes=[{"id": "Rule_Auth", "type": "Rule", "scope": "SAMANYA", "field": "role", "op": "non_empty"}],
        edges=[],
    )
    feature = DomainSpec(
        domain="Feature",
        nodes=[
            {"id": "Req_Transfer", "type": "Requirement", "expected_roles": ["actor", "error_barrier"]},
            {"id": "Rule_Auth", "type": "Rule", "field": "role", "op": "eq", "value": "ADMIN"},
            {"id": "Rule_Limit", "type": "Rule", "field": "amount", "op": "lte", "value": 1000},
        ],
        edges=[
            {"source": "Req_Transfer", "target": "Rule_Auth", "role": "actor", "witness_count": 1},
            {"source": "Req_Transfer", "target": "Rule_Limit", "polarity": "INHIBITORY"},
        ],
    )
    merged = inherit_samanya(base, feature)
    by_id = {n["id"]: n for n in merged.nodes}
    assert by_id["Rule_Auth"]["value"] == "ADMIN"

    g_what, _ = build_dual_kg(merged)
    doubts = detect_anupalabdhi_samsaya(g_what)
    assert len(doubts) == 1 and doubts[0]["missing_roles"] == ["error_barrier"]

    todos = collect_po_todos(merged)
    assert any(t.startswith("[What:Gap]") and "error_barrier" in t for t in todos)
    assert any(t.startswith("[What:Depth]") for t in todos)
    assert any(t.startswith("[What:Conflict]") for t in todos)


def test_code_how_completeness_unification_gaps_and_conflicts():
    """build_code_how_kg + collect_po_todos reuse G_what completeness primitives on CODE_HOW_TYPES."""
    from symphony_svts.dual_graph import build_code_how_kg
    from symphony_svts.schema import DomainSpec
    from symphony_svts.tooling.report import collect_po_todos

    incomplete = DomainSpec(
        domain="CodeHowGaps",
        nodes=[
            {"id": "Arch_Core", "type": "ArchModule", "module": "app.core", "expected_roles": ["should_not_import"]},
            {"id": "Arch_Orphan", "type": "ArchModule", "module": "app.orphan"},
            {"id": "Pat_Repo", "type": "DesignPatternCheck", "file": "repo.py"},
        ],
        edges=[
            {"source": "Arch_Core", "target": "Pat_Repo", "relation": "IMPORTS", "witness_count": 1},
            {"source": "Arch_Orphan", "target": "Pat_Repo", "relation": "IMPORTS", "polarity": "INHIBITORY"},
        ],
    )
    g_code = build_code_how_kg(incomplete)
    assert g_code.number_of_nodes() == 3

    todos = collect_po_todos(incomplete)
    assert any(t.startswith("[CodeHow:Gap]") and "Arch_Core" in t for t in todos)
    assert any(t.startswith("[CodeHow:Unification]") for t in todos)
    assert any(t.startswith("[CodeHow:Depth]") for t in todos)
    assert any(t.startswith("[CodeHow:Conflict]") and "Pat_Repo" in t for t in todos)

    complete = DomainSpec(
        domain="CodeHowClean",
        nodes=[
            {"id": "Arch_Core", "type": "ArchModule", "module": "app.core", "expected_roles": ["should_not_import"], "should_not_import": ["app.ui*"]},
            {"id": "Pat_Repo", "type": "DesignPatternCheck", "file": "repo.py"},
        ],
        edges=[{"source": "Arch_Core", "target": "Pat_Repo", "relation": "IMPORTS", "witness_count": 2}],
    )
    assert not [t for t in collect_po_todos(complete) if t.startswith("[CodeHow:")]


@pytest.mark.parametrize("spec_dir", ["examples/commercial_lending", "examples/property_search"])
def test_generic_archunit_solution_ux_and_repo_conformance(spec_dir):
    """Generic ArchUnit suite enforcing Solution/Repo CodeHow completeness, import boundaries, and UX MBUI/IFML parity."""
    from symphony_svts.dual_graph import build_code_how_kg, build_dual_kg
    from symphony_svts.graph import compute_query_coverage_subgraph, evaluate_pratipaksa
    from symphony_svts.schema import load_spec, read_yaml
    from symphony_svts.tooling.lint import lint_spec_directory, validate_code_how
    from symphony_svts.tooling.report import collect_po_todos

    assert lint_spec_directory(spec_dir) == [] or spec_dir == "examples/property_search"
    spec = load_spec(spec_dir)

    # 1. UX Architecture (W3C MBUI controls & ViewState bindings)
    mbui = read_yaml("standards/ifml/mbui_controls.yaml").get("control_mappings", [])
    allowed_cui = {m.get("cui_element") for m in mbui if m.get("cui_element")} | {"select", "number", "text", "checkbox", "radio", "textarea"}
    for n in spec.nodes:
        if n.get("type") in ("ViewState", "ScreenState"):
            for fld in (n.get("form") or {}).get("fields", []):
                assert fld.get("type", "text") in allowed_cui, f"{spec_dir}: non-MBUI control {fld.get('type')!r} on {n['id']}"

    # 2. Solution, Application & Repository CodeHow Completeness + Boundary Rules
    g_code = build_code_how_kg(spec)
    if g_code.number_of_nodes() > 0:
        cov = compute_query_coverage_subgraph(g_code, list(g_code.nodes()), min_witness_depth=2)
        assert cov["is_unified"] is True and cov["meets_depth"] is True and cov["is_complete"] is True
        assert all(evaluate_pratipaksa(g_code, nid)["passes_tarka"] for nid in g_code.nodes())
        assert not [t for t in collect_po_todos(spec, spec_dir=spec_dir) if t.startswith("[CodeHow:")]
        # Verify every IMPORTS edge in spec respects should_not_import / may_import boundaries
        nmap = {n["id"]: n for n in spec.nodes}
        for e in spec.edges:
            if "IMPORTS" in (e.get("relation"), e.get("edge_type")):
                src_n, dst_mod = nmap.get(e["source"], {}), nmap.get(e["target"], {}).get("module", e["target"])
                for pat in src_n.get("should_not_import", []):
                    assert not dst_mod.startswith(pat.rstrip("*")), f"{e['source']} -> {e['target']} violates should_not_import {pat!r}"
        # Verify every CodeHow node is either bound to a What requirement or connected in g_code
        bound_code = {t for b in spec.bindings if b.channel == "code" for t in b.how_targets}
        assert bound_code <= set(g_code.nodes())
        # Verify repository/persistence modules never import presentation/API layers
        for nid, nd in g_code.nodes(data=True):
            if nd.get("type") == "ArchModule" and ("repo" in nid.lower() or "repositories" in str(nd.get("module", ""))):
                assert any("api" in s or "ui" in s for s in nd.get("should_not_import", [])), f"{nid} missing UI/API isolation boundary"


def test_detect_pattern_signals_from_what_how_when():
    """detect_pattern_signals flags only structurally complex What features and emits [CodeHow:Signal] TODOs when unbound to DesignPatternCheck."""
    from symphony_svts.schema import DomainSpec
    from symphony_svts.tooling.report import collect_po_todos, detect_pattern_signals

    spec = DomainSpec(
        domain="Signals",
        nodes=[
            {"id": "Req_Simple", "type": "Requirement"},
            {"id": "Req_Poly", "type": "Requirement", "factors": {"kind": ["A", "B"]}},
            {"id": "Gate_Conv", "type": "ConvergenceGate"},
            {"id": "Req_Epoch", "type": "Requirement", "when_id": "Cutover_2026"},
            {"id": "Req_Ext", "type": "Requirement"},
            {"id": "How_Crud", "type": "ApiEndpointState", "endpoint": "/crud"},
            {"id": "How_Ext", "type": "ExternalService", "url": "https://x.test", "expect_resilience": True},
            {"id": "Arch_Core", "type": "ArchModule", "module": "app.core"},
            {"id": "Pat_Poly", "type": "DesignPatternCheck", "file": "app/core.py"},
        ],
        edges=[],
        bindings=[
            {"what_id": "Req_Simple", "how_targets": ["How_Crud"], "channel": "api"},
            {"what_id": "Req_Ext", "how_targets": ["How_Ext"], "channel": "api"},
            {"what_id": "Req_Poly", "how_targets": ["Pat_Poly"], "channel": "code"},
        ],
    )
    sigs = detect_pattern_signals(spec)
    assert "Req_Simple" not in sigs
    assert "Factory/Strategy" in sigs["Req_Poly"]
    assert "Specification/Gate" in sigs["Gate_Conv"]
    assert "TemporalStrategy" in sigs["Req_Epoch"]
    assert "CircuitBreaker/Async" in sigs["Req_Ext"]

    todos = collect_po_todos(spec)
    assert not any("[CodeHow:Signal] Req_Simple" in t for t in todos)
    assert not any("[CodeHow:Signal] Req_Poly" in t for t in todos)
    assert any(t.startswith("[CodeHow:Signal] Gate_Conv") for t in todos)
    assert any(t.startswith("[CodeHow:Signal] Req_Ext") for t in todos)













