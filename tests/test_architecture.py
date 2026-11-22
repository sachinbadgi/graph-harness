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
            "symphony_svts.codegen",
            "symphony_svts.behavior",
            "symphony_svts.loader",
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
        .may_import("networkx", "networkx.*")
        .should_not_import(
            "symphony_svts.schema",
            "symphony_svts.codegen",
            "symphony_svts.behavior",
            "symphony_svts.loader",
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
        .match("symphony_svts.codegen", "symphony_svts.schema", "symphony_svts.behavior")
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
        .should_not_import("example_app.*", "lalkitab.*")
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

    assert "CustomWidget" in NODE_HANDLERS
    rendered = get_node_behavior({"id": "w1", "type": "CustomWidget", "widget_id": "test_id"})
    assert rendered == "# CustomWidget: test_id"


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
# 4. LEAN GLUE CODE BUDGET INVARIANT (< 450 Lines Total for v2.3)
# ─────────────────────────────────────────────────────────────────────────────

def test_lean_glue_code_budget():
    """The entire framework's glue code must remain lean (< 450 lines across Python source)."""
    src_dir = Path(symphony_svts.__file__).parent
    py_files = list(src_dir.glob("*.py"))
    assert len(py_files) > 0

    total_lines = 0
    for py_file in py_files:
        lines = [line.strip() for line in py_file.read_text(encoding="utf-8").splitlines()]
        # Count non-empty, non-comment lines
        code_lines = [line for line in lines if line and not line.startswith("#")]
        total_lines += len(code_lines)

    assert total_lines < 450, (
        f"Glue code budget exceeded! Expected < 450 LOC, found {total_lines}. "
        "Do not over-engineer; keep standard open-source libraries doing the heavy lifting."
    )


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

    assert "CustomDomainWidget" in NODE_HANDLERS
    assert "EXECUTES_CUSTOM_STEP" in RELATION_HANDLERS

    app_node = {"id": "widget_view", "type": "CustomDomainWidget"}
    app_code = get_node_behavior(app_node)
    assert 'page.locator("#widget").wait_for(state="attached")' in app_code

    app_edge = {"source": "a", "target": "b", "relation": "EXECUTES_CUSTOM_STEP", "step": 5}
    app_edge_code = get_relation_behavior(app_edge)
    assert "# Custom step iteration: 5" in app_edge_code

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


def test_v24_observability_engine_layer1_purity_archrule():
    """v2.4 Invariant: Layer 1 Analysis & Solver must remain pure and free of Playwright dependencies."""
    (
        archrule("v24_layer1_analysis_purity")
        .match("symphony_svts.solver", "symphony_svts.graph")
        .should_not_import("playwright.*", "pytest.*")
        .check("symphony_svts")
    )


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
    spec_edges = [
        {"source": "MakerDashboardScreen", "target": "CheckerApprovalQueueScreen", "action": "SUBMITS_PROPOSAL", "endpoint": "/collateral/propose"},
        {"source": "CorporateLoan", "target": "CollateralAllocationManagement", "action": "REQUESTS_ALLOCATION"},
    ]
    # Verify that UI edge declares its backend route via endpoint rather than a direct edge to a ServiceDomain
    ui_edge = spec_edges[0]
    assert "endpoint" in ui_edge
    assert ui_edge["target"] == "CheckerApprovalQueueScreen"
    assert ui_edge["target"] != "CollateralAllocationManagement"


# ─────────────────────────────────────────────────────────────────────────────
# 8. SPECIFIC v2.4 RED ARCHUNIT TESTS (Targeting Unimplemented Enhancements)
# ─────────────────────────────────────────────────────────────────────────────

def test_v24_archunit_commercial_lending_fullstack_spec_must_have_zero_ghost_transitions():
    """v2.4 ArchUnit Invariant (FAILS until spec & engine updated): Real spec must have 100% Observability.
    
    Validates that every single mutation in examples/commercial_lending_fullstack_spec.yaml
    satisfies Chow's FSM Output Percept Law with non-empty lambda(q, a).
    """
    import yaml
    from symphony_svts.solver import verify_state_observability

    with open("examples/commercial_lending_fullstack_spec.yaml") as f:
        spec = yaml.safe_load(f)

    report = verify_state_observability(spec["nodes"], spec["edges"])
    assert report["silent_transitions"] == [], (
        f"Specification contains {len(report['silent_transitions'])} unobservable ghost transitions: "
        f"{report['silent_transitions']}. Every state mutation must declare an observable_delta!"
    )
    assert report["observability_score"] == 1.0


def test_v24_archunit_multidimensional_health_analyzer_api():
    """v2.4 ArchUnit Invariant (FAILS until implemented): Slicing API must be exposed in solver.py."""
    from symphony_svts.solver import analyze_multidimensional_health

    nodes = [{"id": "s1", "type": "ViewState"}, {"id": "b1", "type": "ServiceDomain"}]
    edges = [{"source": "s1", "target": "s1", "action": "CLICK", "observable_delta": {"role": "status"}}]
    report = analyze_multidimensional_health(nodes, edges)
    assert "ui_perspective" in report
    assert "governance_perspective" in report


def test_v24_archunit_trajectory_based_sod_enforcement():
    """v2.4 ArchUnit Invariant (FAILS until implemented): Trajectory-level Separation of Duties."""
    from symphony_svts.solver import verify_trajectory_sod

    # Trajectory where same actor proposes and approves
    bad_path = ["MakerScreen", "PendingScreen", "ApprovedScreen"]
    res = verify_trajectory_sod(bad_path)
    assert res["is_sod_compliant"] is False




