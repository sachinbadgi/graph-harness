"""Generic TDD tests for --coverage=edge|prime|full, data/MCDC expansion, RBAC 403 synthesis, and Role tie-breaking."""

from pathlib import Path
from symphony_svts.codegen import compile_spec, expand_skeleton_cases
from symphony_svts.graph import build_kg
from symphony_svts.solver import TopologyPattern, TopologySkeleton, minimize_tests, sample_topologies


def test_allowed_roles_auto_synthesizes_403_rbac_barriers():
    nodes = [
        {"id": "RoleMaker", "type": "Role", "role": "MAKER"},
        {"id": "RoleChecker", "type": "Role", "role": "CHECKER"},
        {"id": "RoleAuditor", "type": "Role", "role": "AUDITOR"},
        {"id": "EpApprove", "type": "Endpoint", "endpoint": "/approve", "method": "post", "allowed_roles": ["CHECKER"]},
    ]
    edges = [{"source": "RoleChecker", "target": "EpApprove"}]
    g = build_kg(nodes, edges)
    skels = sample_topologies(g)
    pi_pairs = {(s.path[0], s.path[-1]) for s in skels if s.topology == TopologyPattern.PI}
    assert ("RoleMaker", "EpApprove") in pi_pairs
    assert ("RoleAuditor", "EpApprove") in pi_pairs
    assert ("RoleChecker", "EpApprove") not in pi_pairs


def test_expand_skeleton_cases_handles_cardinality_boundary_and_mcdc():
    skel_card = TopologySkeleton(
        TopologyPattern.ONE_P, "card", ["Ep"], set(), {},
        step_nodes=[{"id": "Ep", "type": "Endpoint", "method": "post", "cardinality": "1:1"}],
    )
    assert len(expand_skeleton_cases(skel_card, coverage="edge")) == 2

    skel_full = TopologySkeleton(
        TopologyPattern.TWO_I, "gate", ["G1"], set(), {},
        step_nodes=[{
            "id": "G1",
            "type": "ConvergenceGate",
            "conditions": ["cond_a", "cond_b"],
            "constraint": {"min": 10.0, "max": 100.0, "epsilon": 1.0},
            "oracle": {"expect_status": 422},
        }],
    )
    cases = expand_skeleton_cases(skel_full, coverage="full")
    assert any(c.get("mcdc") for c in cases)
    assert any(c.get("boundary_value") == 9.0 for c in cases)
    assert any(c.get("boundary_value") == 101.0 for c in cases)


def test_coverage_modes_edge_vs_prime_vs_full(tmp_path: Path):
    spec_file = tmp_path / "cov.yaml"
    spec_file.write_text(
        "domain: CovTest\n"
        "nodes:\n"
        "  - {id: R1, type: Role, role: USER}\n"
        "  - {id: R2, type: Role, role: ADMIN}\n"
        "  - {id: S1, type: ViewState, route: /s1}\n"
        "  - {id: S2, type: ViewState, route: /s2, allowed_roles: [ADMIN]}\n"
        "  - {id: Req1, type: Requirement}\n"
        "edges:\n"
        "  - {source: R1, target: S1}\n"
        "  - {source: R2, target: S1}\n"
        "  - {source: S1, target: S2}\n"
        "bindings:\n"
        "  - {what_id: Req1, how_targets: [S1], channel: ui, policy: any_how}\n"
        "  - {what_id: Req1, how_targets: [S2], channel: ui, policy: all_variants}\n",
        encoding="utf-8",
    )
    _, skels_edge, _ = compile_spec(str(spec_file), coverage="edge")
    _, skels_prime, _ = compile_spec(str(spec_file), coverage="prime")
    _, skels_full, _ = compile_spec(str(spec_file), coverage="full")
    assert len(skels_prime) >= len(skels_edge)
    assert len(skels_full) >= len(skels_prime)


def test_minimize_tests_prefers_role_rooted_paths_on_tie():
    nodes = [
        {"id": "R1", "type": "Role", "role": "USER"},
        {"id": "S1", "type": "ViewState", "route": "/s1"},
        {"id": "S2", "type": "ViewState", "route": "/s2"},
    ]
    edges = [{"source": "R1", "target": "S1"}, {"source": "S1", "target": "S2"}]
    g = build_kg(nodes, edges)
    s_1p = TopologySkeleton(TopologyPattern.ONE_P, "s1_s2", ["S1", "S2"], {("S1", "S2")}, {}, step_nodes=[nodes[1], nodes[2]])
    s_2p = TopologySkeleton(TopologyPattern.TWO_P, "r1_s2", ["R1", "S1", "S2"], {("S1", "S2")}, {}, step_nodes=[nodes[0], nodes[1], nodes[2]])
    selected = minimize_tests(g, [s_1p, s_2p])
    assert selected[0].path[0] == "R1"
