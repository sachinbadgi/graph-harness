"""Generic TDD tests for the 6 minimal framework refinements."""

import ast
import pytest

from symphony_svts.behavior import get_node_behavior
from symphony_svts.codegen import compile_spec, render_skeleton_test
from symphony_svts.dual_graph import build_dual_kg, find_unbound_whats, minimize_dual_tests
from symphony_svts.schema import BindingModel, DomainSpec
from symphony_svts.solver import TopologyPattern, TopologySkeleton, minimize_tests, sample_topologies, verify_state_observability
from symphony_svts.graph import build_kg


def test_deduplicates_1p_and_pi_barrier_tests():
    nodes = [{"id": "R", "type": "Role"}, {"id": "E", "type": "Endpoint", "endpoint": "/admin", "expect_status": 403}]
    edges = [{"source": "R", "target": "E", "relation": "BLOCKED_BY", "invariant": {"expect_status": 403}}]
    g = build_kg(nodes, edges)
    selected = minimize_tests(g, sample_topologies(g))
    assert len(selected) == 1
    assert selected[0].topology == TopologyPattern.PI


def test_api_only_emits_headless_request_context_without_page_fixture():
    skel = TopologySkeleton(
        TopologyPattern.ONE_P, "api_call", ["E1"], set(), {},
        step_nodes=[{"id": "E1", "type": "ApiEndpointState", "endpoint": "/items", "method": "post", "capture": {"item_id": "id"}}],
        step_edges=[],
    )
    code = render_skeleton_test(skel)
    ast.parse(code)
    assert "page: Page" not in code
    assert "playwright.request.new_context(" in code
    assert "api.post(" in code
    assert 'captured["item_id"] = payload.get("id")' in code


def test_capture_and_interpolation_across_steps():
    skel = TopologySkeleton(
        TopologyPattern.TWO_P, "create_then_get", ["E1", "E2"], {("E1", "E2")}, {},
        step_nodes=[
            {"id": "E1", "type": "Endpoint", "endpoint": "/items", "method": "post", "capture": {"item_id": "id"}},
            {"id": "E2", "type": "Endpoint", "endpoint": "/items/{item_id}", "method": "get"},
        ],
        step_edges=[{"source": "E1", "target": "E2"}],
    )
    code = render_skeleton_test(skel)
    ast.parse(code)
    assert 'captured["item_id"] = payload.get("id")' in code
    assert 'f"/items/{captured[\'item_id\']}"' in code


def test_unbound_what_detection_and_contract_state(tmp_path):
    spec = DomainSpec(
        domain="Generic",
        nodes=[
            {"id": "Contract_A", "type": "ContractState"},
            {"id": "Req_Unbound", "type": "Requirement"},
            {"id": "How_Api", "type": "ApiEndpointState", "endpoint": "/ok"},
        ],
        edges=[],
        bindings=[BindingModel(what_id="Contract_A", how_targets=["How_Api"], channel="api")],
    )
    g_what, _ = build_dual_kg(spec)
    assert "Contract_A" in g_what
    assert find_unbound_whats(g_what, spec.bindings) == ["Req_Unbound"]


def test_within_role_and_storage_state_reuse():
    ui_code = get_node_behavior({"id": "Table", "type": "ViewState", "within": "Row 42", "within_role": "row", "click": "Approve"})
    assert 'get_by_role("row")' in ui_code

    role_code = get_node_behavior(
        {"id": "R1", "type": "Role", "role": "MAKER", "storage_state": ".auth/maker.json"},
        {"multi_role": True},
    )
    assert 'new_context(storage_state=".auth/maker.json").new_page()' in role_code
    assert "/login" not in role_code


def test_role_to_endpoint_with_expect_status_is_observable():
    nodes = [
        {"id": "RoleMaker", "type": "Role"},
        {"id": "Ep", "type": "Endpoint", "endpoint": "/propose", "expect_status": 200},
    ]
    edges = [{"source": "RoleMaker", "target": "Ep", "relation": "CALLS"}]
    obs = verify_state_observability(nodes, edges)
    assert obs["silent_transitions"] == []
    assert obs["observability_score"] == 1.0


def test_capture_interpolation_in_data_fill_within_and_base_url():
    skel = TopologySkeleton(
        TopologyPattern.TWO_P, "capture_ui_and_api", ["E1", "V1"], {("E1", "V1")}, {},
        step_nodes=[
            {"id": "E1", "type": "ApiEndpointState", "endpoint": "/items", "method": "post", "data": {"ref": "{seed}"}, "capture": {"item_id": "id"}},
            {"id": "V1", "type": "ViewState", "within": "Row {item_id}", "click": "Open", "fill": {"Label": "{item_id}"}},
        ],
        step_edges=[{"source": "E1", "target": "V1"}],
    )
    code = render_skeleton_test(skel, base_url="http://localhost:8000")
    ast.parse(code)
    assert "'ref': f\"{captured['seed']}\"" in code
    assert 'f"Row {captured[\'item_id\']}"' in code
    assert 'f"{captured[\'item_id\']}"' in code

    api_skel = TopologySkeleton(
        TopologyPattern.ONE_P, "api_base", ["E2"], set(), {},
        step_nodes=[{"id": "E2", "type": "ApiEndpointState", "endpoint": "/ping", "method": "get"}],
        step_edges=[],
    )
    api_code = render_skeleton_test(api_skel, base_url="http://localhost:8000")
    ast.parse(api_code)
    assert 'base_url="http://localhost:8000"' in api_code


def test_implicit_200_endpoint_observability_no_warning():
    nodes = [{"id": "RoleAdmin", "type": "Role"}, {"id": "ApiHealth", "type": "Endpoint", "endpoint": "/health"}]
    edges = [{"source": "RoleAdmin", "target": "ApiHealth", "relation": "CALLS"}]
    obs = verify_state_observability(nodes, edges)
    assert obs["silent_transitions"] == []


def test_ensure_storage_states_creates_auth_file(tmp_path):
    from unittest.mock import MagicMock
    from symphony_svts.plugin import ensure_storage_states

    auth_file = tmp_path / ".auth" / "maker.json"
    spec = DomainSpec(
        domain="AuthTest",
        base_url="http://localhost:8000",
        nodes=[{"id": "R1", "type": "Role", "role": "MAKER", "storage_state": str(auth_file), "login_url": "/login", "login_button": "Sign In"}],
        edges=[],
    )
    pw = MagicMock()
    created = ensure_storage_states(spec, pw)
    assert created == [auth_file]
    pw.chromium.launch.return_value.new_context.return_value.storage_state.assert_called_once_with(path=str(auth_file))


def test_scaffold_from_openapi_generates_api_how_spec(tmp_path):
    from symphony_svts.tooling.scaffold import scaffold_from_openapi

    openapi = {
        "paths": {
            "/loans": {"get": {"responses": {"200": {}}}, "post": {"responses": {"201": {}}}},
        }
    }
    out_yaml = tmp_path / "how_api.yaml"
    spec = scaffold_from_openapi(openapi, out_path=str(out_yaml), domain="LendingApi")
    assert out_yaml.exists()
    assert len(spec.nodes) == 3  # AuthSessionState + 2 ApiEndpointState
    assert len(spec.edges) == 2
