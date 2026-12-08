"""Generic TDD tests for Typed Dual-Graph (What/How), Many-to-Many Bindings, and Cost-Weighted Set-Cover."""

import networkx as nx
from pathlib import Path
from symphony_svts.codegen import compile_spec, render_skeleton_test
from symphony_svts.dual_graph import build_dual_kg, minimize_dual_tests
from symphony_svts.schema import BindingModel, DomainSpec, merge_specs
from symphony_svts.solver import compute_prime_paths, sample_topologies


def _make_generic_dual_spec(policy: str = "any_how") -> DomainSpec:
    return DomainSpec(
        domain="GenericApp",
        nodes=[
            {"id": "Req_ActionA", "type": "Requirement"},
            {"id": "Rule_InvariantB", "type": "Rule"},
            {"id": "Gate_Security", "type": "ConvergenceGate"},
            {"id": "How_ScreenStart", "type": "ScreenState", "route": "/start", "aria_snapshot": "- heading \"Start\" [level=1]"},
            {"id": "How_ScreenDone", "type": "ScreenState", "route": "/done", "aria_snapshot": "- heading \"Done\" [level=1]"},
            {"id": "How_ApiExec", "type": "ApiEndpointState", "endpoint": "/api/action", "method": "post"},
            {"id": "How_BlockedRole", "type": "Role", "role": "GUEST"},
            {"id": "How_RestrictedApi", "type": "ApiEndpointState", "endpoint": "/api/admin", "method": "post"},
        ],
        edges=[
            {"source": "Req_ActionA", "target": "Rule_InvariantB", "relation": "REQUIRES"},
            {"source": "How_ScreenStart", "target": "How_ScreenDone", "edge_type": "UiActionEdge", "observable_delta": {"role": "status", "contains": "Done"}},
            {"source": "How_ScreenStart", "target": "How_ApiExec", "edge_type": "ApiCallEdge", "observable_delta": {"role": "status", "contains": "OK"}},
            {"source": "How_BlockedRole", "target": "How_RestrictedApi", "relation": "BLOCKED_BY", "invariant": {"expect_alert": "Forbidden"}},
        ],
        bindings=[
            BindingModel(what_id="Req_ActionA", how_targets=["How_ScreenDone"], channel="ui", policy=policy, invariant={"expect_text": "UI Done"}),
            BindingModel(what_id="Req_ActionA", how_targets=["How_ApiExec"], channel="api", policy=policy, invariant={"expect_text": "API OK"}),
            BindingModel(what_id="Rule_InvariantB", how_targets=["How_ApiExec"], channel="api", policy="any_how", invariant={"expect_alert": "Rule B Held"}),
        ],
    )


def test_any_how_prefers_low_cost_api_over_ui_and_excludes_what_nodes():
    spec = _make_generic_dual_spec(policy="any_how")
    g_what, g_how = build_dual_kg(spec)
    assert "Req_ActionA" in g_what and "Req_ActionA" not in g_how
    assert "How_ApiExec" in g_how and "How_ApiExec" not in g_what

    skeletons = sample_topologies(g_how)
    selected = minimize_dual_tests(g_how, spec.bindings, skeletons)
    selected_targets = {n for s in selected for n in s.path}
    # API path (cost=1) covers both Req_ActionA (any_how) and Rule_InvariantB; UI path (cost=10) is pruned
    assert "How_ApiExec" in selected_targets
    assert "How_ScreenDone" not in selected_targets
    # PI barrier is always retained
    assert "How_RestrictedApi" in selected_targets
    # No abstract What nodes ever appear in selected How skeletons
    assert not (selected_targets & {"Req_ActionA", "Rule_InvariantB", "Gate_Security"})


def test_all_variants_retains_both_ui_and_api_and_merges_multiple_what_invariants():
    spec = _make_generic_dual_spec(policy="all_variants")
    _, g_how = build_dual_kg(spec)
    selected = minimize_dual_tests(g_how, spec.bindings, sample_topologies(g_how))
    selected_targets = {n for s in selected for n in s.path}
    assert "How_ApiExec" in selected_targets
    assert "How_ScreenDone" in selected_targets

    api_skel = next(s for s in selected if "How_ApiExec" in s.path)
    code = render_skeleton_test(api_skel)
    # 1 How -> Many Whats: both Req_ActionA ("API OK") and Rule_InvariantB ("Rule B Held") assertions are emitted
    assert "API OK" in code
    assert "Rule B Held" in code


def test_cross_app_how_reuse_with_merge_specs(tmp_path: Path):
    shared_how = DomainSpec(
        domain="SharedHow",
        nodes=[
            {"id": "How_Sso", "type": "AuthSessionState", "route": "/sso", "aria_snapshot": "- heading \"SSO\" [level=1]"},
            {"id": "How_Submit", "type": "ApiEndpointState", "endpoint": "/submit", "method": "post"},
        ],
        edges=[{"source": "How_Sso", "target": "How_Submit", "edge_type": "ApiCallEdge", "observable_delta": {"role": "status", "contains": "Submitted"}}],
    )
    app_a_what = DomainSpec(
        domain="AppA",
        nodes=[{"id": "Req_A", "type": "Requirement"}],
        edges=[],
        bindings=[BindingModel(what_id="Req_A", how_targets=["How_Submit"], channel="api", invariant={"expect_text": "AppA OK"})],
    )
    merged = merge_specs(shared_how, app_a_what, domain="AppA_Full")
    spec_file = tmp_path / "app_a.yaml"
    import yaml
    spec_file.write_text(yaml.safe_dump(merged.model_dump()), encoding="utf-8")
    _, compiled_skels, _ = compile_spec(str(spec_file))
    assert any("AppA OK" in render_skeleton_test(s) for s in compiled_skels)


def test_build_dual_kg_supports_custom_what_types():
    spec = DomainSpec(
        domain="CustomDomain",
        nodes=[
            {"id": "Req_1", "type": "Requirement"},
            {"id": "Pol_1", "type": "CustomPolicy"},
            {"id": "How_1", "type": "ScreenState", "route": "/home"},
        ],
        edges=[],
    )
    g_what_default, _ = build_dual_kg(spec)
    assert "Req_1" in g_what_default and "Pol_1" not in g_what_default

    g_what_ext, g_how_ext = build_dual_kg(spec, extra_what_types={"CustomPolicy"})
    assert {"Req_1", "Pol_1"}.issubset(set(g_what_ext.nodes()))
    assert "How_1" in g_how_ext and "Pol_1" not in g_how_ext


def test_untyped_node_not_silently_in_how_and_skeletons_bounded():
    spec = DomainSpec(
        domain="UntypedCheck",
        nodes=[
            {"id": "UNTYPED"},
            {"id": "How_1", "type": "ScreenState", "route": "/home"},
        ],
        edges=[],
    )
    g_what, g_how = build_dual_kg(spec)
    assert "UNTYPED" not in g_how
    assert "UNTYPED" not in g_what
    assert "How_1" in g_how

    dense = nx.complete_graph(6, create_using=nx.DiGraph)
    skels = sample_topologies(dense, max_skeletons=10)
    assert len(skels) <= 10
    paths = compute_prime_paths(dense, cutoff=4, max_paths=5)
    assert len(paths) <= 5
