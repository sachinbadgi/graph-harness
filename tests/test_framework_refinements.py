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
    from symphony_svts.dual_graph import load_plugins

    _, treg = load_plugins(("finance",))
    g_what, _ = build_dual_kg(spec, types=treg)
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


def test_api_only_teardown_uses_api_client():
    from symphony_svts.codegen import render_skeleton_test
    from symphony_svts.solver import TopologyPattern, TopologySkeleton

    skel = TopologySkeleton(
        TopologyPattern.ONE_P,
        "api_td",
        ["E1"],
        set(),
        {},
        [{"id": "E1", "type": "ApiEndpointState", "method": "post", "endpoint": "/items"}],
        [{"source": "E1", "target": "E1", "teardown_endpoint": "/reset"}],
    )
    code = render_skeleton_test(skel)
    assert 'api.post("/reset")' in code
    assert "page.request.post" not in code


def test_viewstate_extended_actions_and_capture_first():
    from symphony_svts.behavior import get_node_behavior

    code = get_node_behavior({
        "id": "V1",
        "type": "ViewState",
        "select": {"Country": "US"},
        "click_link": "Docs",
        "press": "Enter",
        "wait_for": "#results",
        "capture_text": {"title": {"selector": "h1", "first": True}, "sub": "h2"},
    })
    assert 'page.get_by_label("Country").select_option("US")' in code
    assert 'page.get_by_role("link", name="Docs").click()' in code
    assert 'page.keyboard.press("Enter")' in code
    assert 'page.locator("#results").wait_for()' in code
    assert 'captured["title"] = page.locator("h1").first.inner_text()' in code
    assert 'captured["sub"] = page.locator("h2").inner_text()' in code


def test_ensure_storage_states_uses_optional_browser_type_and_lazy_fixture(tmp_path):
    from unittest.mock import MagicMock
    from symphony_svts.plugin import ensure_storage_states, _svts_storage_states

    auth_file = tmp_path / ".auth" / "checker.json"
    spec = DomainSpec(
        domain="AuthTest",
        base_url="http://localhost:8000",
        nodes=[{"id": "R1", "type": "Role", "role": "CHECKER", "storage_state": str(auth_file), "login_url": "/login", "login_button": "Sign In"}],
        edges=[],
    )
    bt = MagicMock()
    created = ensure_storage_states(spec, MagicMock(), browser_type=bt)
    assert created == [auth_file]
    bt.launch.return_value.new_context.return_value.storage_state.assert_called_once_with(path=str(auth_file))

    req = MagicMock()
    req.config._svts_compiled = None
    _svts_storage_states.__wrapped__(req)
    req.getfixturevalue.assert_not_called()


def test_external_service_channel_and_multi_branch_how_targets():
    from symphony_svts.dual_graph import _skeleton_channel, build_dual_kg, minimize_dual_tests
    from symphony_svts.solver import TopologyPattern, TopologySkeleton
    from symphony_svts.tooling.report import compute_dual_coverage

    ext_skel = TopologySkeleton(TopologyPattern.ONE_P, "ext", ["H", "Ext"], {("H", "Ext")}, {}, [{"id": "H", "type": "ScreenState"}, {"id": "Ext", "type": "ExternalService"}], [])
    assert _skeleton_channel(ext_skel) == "hybrid"

    spec = DomainSpec(
        domain="MultiBranch",
        nodes=[
            {"id": "W1", "type": "Requirement"},
            {"id": "Root", "type": "ScreenState", "route": "/"},
            {"id": "UI_B", "type": "ViewState", "route": "/ui"},
            {"id": "API_B", "type": "ApiEndpointState", "method": "get", "endpoint": "/api"},
        ],
        edges=[
            {"source": "Root", "target": "UI_B", "relation": "TRANSITIONS_TO"},
            {"source": "Root", "target": "API_B", "relation": "CALLS_ENDPOINT"},
        ],
        bindings=[{"what_id": "W1", "how_targets": ["UI_B", "API_B"], "channel": "hybrid", "policy": "all_variants"}],
    )
    _, g_how = build_dual_kg(spec)
    s_ui = TopologySkeleton(TopologyPattern.TWO_P, "ui", ["Root", "UI_B"], {("Root", "UI_B")}, {}, [spec.nodes[1], spec.nodes[2]], [])
    s_api = TopologySkeleton(TopologyPattern.TWO_P, "api", ["Root", "API_B"], {("Root", "API_B")}, {}, [spec.nodes[1], spec.nodes[3]], [])
    selected = minimize_dual_tests(g_how, spec.bindings, [s_ui, s_api])
    assert {s.name for s in selected} == {"ui", "api"}
    assert compute_dual_coverage(spec, selected)["binding_satisfaction"] == 1.0


def test_merge_specs_preserves_how_base_url():
    from symphony_svts.schema import merge_specs

    how_spec = DomainSpec(domain="H", base_url="https://pypi.org", nodes=[{"id": "S1", "type": "ScreenState"}], edges=[])
    what_spec = DomainSpec(domain="W", nodes=[{"id": "W1", "type": "Requirement"}], edges=[])
    merged = merge_specs(how_spec, what_spec, domain="Merged")
    assert merged.base_url == "https://pypi.org"


def test_dot_path_json_assert_payload_and_capture():
    import pytest
    from symphony_svts.behavior import get_node_behavior

    code = get_node_behavior({
        "id": "E1", "type": "ApiEndpointState", "method": "get", "endpoint": "/pypi/playwright/json",
        "assert_payload": {"info.name": "playwright"}, "capture": {"ver": "info.version"},
    })
    lines = [l for l in code.splitlines() if l.startswith("assert ") and "response.status" not in l or l.startswith("captured[")]
    assert len(lines) == 2
    ns = {"payload": {"info": {"name": "playwright", "version": "1.50"}}, "captured": {}}
    exec("\n".join(lines), ns)
    assert ns["captured"]["ver"] == "1.50"
    with pytest.raises(AssertionError):
        exec(lines[0], {"payload": {"info": None}})


def test_plugin_registers_topology_markers_without_spec():
    from unittest.mock import MagicMock
    from symphony_svts.plugin import pytest_configure

    cfg = MagicMock()
    cfg.getoption.return_value = None
    pytest_configure(cfg)
    registered = [c.args[1] for c in cfg.addinivalue_line.call_args_list if c.args[0] == "markers"]
    assert any("one_p:" in m for m in registered) and any("pi:" in m for m in registered)


def test_cli_generate_subcommand(tmp_path):
    import yaml
    from symphony_svts.tooling.cli import main

    spec_file = tmp_path / "spec.yaml"
    spec_file.write_text(yaml.safe_dump({
        "domain": "CliGen",
        "nodes": [{"id": "S1", "type": "ScreenState", "route": "/"}, {"id": "E1", "type": "ApiEndpointState", "method": "get", "endpoint": "/ok"}],
        "edges": [{"source": "S1", "target": "E1", "relation": "CALLS_ENDPOINT"}],
    }))
    out_dir = tmp_path / "gen"
    assert main(["generate", str(spec_file), "--out", str(out_dir)]) == 0
    assert list(out_dir.glob("test_svts_*.py"))


def test_po_ba_review_dashboard_html(tmp_path):
    from symphony_svts.solver import TopologyPattern, TopologySkeleton
    from symphony_svts.tooling.report import write_svts_report

    spec = DomainSpec(
        domain="ReviewApp<script>",
        lifecycle={"states": ["DRAFT", "APPROVED"], "transitions": {"EpApprove": {"from": "DRAFT", "to": "APPROVED"}}},
        nodes=[
            {"id": "Req_Approve", "type": "Requirement", "title": "Approve Draft", "story_id": "JIRA-42", "description": "Only checker approves", "standard": "BIAN"},
            {"id": "Role_Maker", "type": "Role", "role": "MAKER"},
            {"id": "Role_Checker", "type": "Role", "role": "CHECKER"},
            {"id": "EpApprove", "type": "ApiEndpointState", "method": "post", "endpoint": "/approve", "allowed_roles": ["CHECKER"]},
        ],
        edges=[{"source": "Role_Checker", "target": "EpApprove", "relation": "CALLS_ENDPOINT"}],
        bindings=[{"what_id": "Req_Approve", "how_targets": ["EpApprove"], "channel": "api", "inputs": {"id": "1"}, "invariant": {"expect_status": 200}}],
    )
    skels = [TopologySkeleton(TopologyPattern.ONE_P, "approve", ["Role_Checker", "EpApprove"], {("Role_Checker", "EpApprove")}, {}, [spec.nodes[2], spec.nodes[3]], [])]
    out = write_svts_report(spec, skels, out_dir=str(tmp_path / "rep"))
    html_text = out["html"].read_text(encoding="utf-8")
    assert "ReviewApp&lt;script&gt;" in html_text
    assert "Approve Draft" in html_text and "JIRA-42" in html_text and "BIAN" in html_text
    assert "HTTP 200" in html_text and "Blocked (403)" in html_text and "HTTP 409 Conflict" in html_text
    assert "Role_Checker -> EpApprove" in html_text
    assert "svts-graph-data" in html_text and "What · " in html_text and "How · Roles (Who)" in html_text and "Feature Swimlanes" in html_text


def test_l1_negative_edge_and_pluggable_fixtures_and_seed(tmp_path):
    import yaml
    from symphony_svts.behavior import BehaviorRegistry
    from symphony_svts.codegen import compile_spec, expand_skeleton_cases, generate_boundary_values, render_skeleton_test
    from symphony_svts.dual_graph import TypeRegistry
    from symphony_svts.solver import is_negative_edge

    assert is_negative_edge({"negation": True}) is True
    assert is_negative_edge({"relation": "BLOCKED_BY"}) is True
    assert is_negative_edge({"relation": "TRANSITIONS_TO"}) is False

    # Clamped positive boundary values (no invalid negative defaults when min > 0)
    assert generate_boundary_values({"min": 10.0, "max": 100.0}) == [10.0, 100.0]
    assert generate_boundary_values({"min": 10.0, "boundary": 50.0, "max": 100.0, "epsilon": 1.0}) == [10.0, 49.0, 50.0, 51.0, 100.0]

    # Pluggable fixtures + auto seed_endpoint
    spec_p = tmp_path / "ext.yaml"
    spec_p.write_text(yaml.safe_dump({
        "domain": "ExtSeed",
        "nodes": [
            {"id": "W1", "type": "Rule", "constraint": {"min": 10.0, "max": 50.0}, "oracle": {"expect_status": 422}},
            {"id": "S1", "type": "ApiEndpointState", "method": "post", "endpoint": "/items", "mastery": "external", "seed_endpoint": "/seed/items"},
            {"id": "WH1", "type": "WebhookState"},
        ],
        "edges": [{"source": "S1", "target": "WH1", "relation": "EMITS"}],
        "bindings": [{"what_id": "W1", "how_targets": ["WH1"], "channel": "api"}],
    }))
    reg = BehaviorRegistry.default().fork()
    reg.register_node("WebhookState")(lambda n, c: "webhook_listener.wait()")
    treg = TypeRegistry()
    treg.how_types.add("WebhookState")
    treg.node_fixtures["WebhookState"] = ["webhook_listener"]

    spec, skels, roles = compile_spec(str(spec_p), registry=reg, type_reg=treg)
    assert skels
    code = render_skeleton_test(skels[0], roles=roles, base_url=spec.base_url, registry=reg)
    assert "webhook_listener" in code
    assert 'api.post("/seed/items")' in code

    full_cases = expand_skeleton_cases(skels[0], coverage="full")
    assert any(c.get("expect_ok") is True and "boundary_value" in c for c in full_cases)


def test_tooling_no_finance_import_and_outbound_drift_and_scaffold():
    from pytest_archon import archrule
    from symphony_svts.tooling.drift import detect_outbound_contract_drift
    from symphony_svts.tooling.scaffold import scaffold_what_from_how

    archrule("tooling_no_finance_dependency").match("symphony_svts.tooling.*").should_not_import("symphony_svts.finance*").check("symphony_svts")

    spec = DomainSpec(
        domain="OutboundTest",
        nodes=[
            {"id": "ExtPay", "type": "ExternalService", "url": "/payments", "method": "post", "data": {"currency": "DOGE"}},
            {"id": "ExtMissing", "type": "ApiEndpointState", "endpoint": "/unknown", "method": "post", "deferred": True},
        ],
        edges=[],
    )
    ext_oa = {
        "paths": {
            "/payments": {
                "post": {
                    "requestBody": {"content": {"application/json": {"schema": {
                        "required": ["amount", "currency"],
                        "properties": {"amount": {"type": "number"}, "currency": {"type": "string", "enum": ["USD", "EUR"]}},
                    }}}}
                }
            }
        }
    }
    drift = detect_outbound_contract_drift(spec, ext_oa)
    assert drift["has_outbound_drift"] is True
    assert "/unknown" in drift["missing_external_paths"]
    assert any(g["field"] == "amount" and g["rule"] == "required" for g in drift["outbound_payload_gaps"])
    assert any(g["field"] == "currency" and g["rule"] == "enum" for g in drift["outbound_payload_gaps"])

    how = DomainSpec(
        domain="HowDyn",
        nodes=[{
            "id": "UiUser", "type": "ViewState", "route": "/users",
            "form": {"fields": [
                {"name": "user_email", "label": "Email", "type": "text", "value": ""},
                {"name": "tier", "label": "Tier", "type": "select", "options": ["FREE", "PRO"], "value": "FREE"},
            ]},
        }],
        edges=[],
    )
    what = scaffold_what_from_how(how)
    req = next(n for n in what.nodes if n["id"] == "Req_UiUser")
    assert req["dynamic_schema"] == {"user_email": "email"}
    assert req["factors"] == {"tier": ["FREE", "PRO"]}


def test_core_malformed_negatives_for_full_coverage():
    from symphony_svts.codegen import expand_skeleton_cases, generate_rule_anchored_negatives
    from symphony_svts.solver import TopologyPattern, TopologySkeleton

    num_negs = [n["value"] for n in generate_rule_anchored_negatives({"field": "amt", "min": 1.0}, {"expect_status": 422}, include_malformed=True)]
    assert 0.99 in num_negs and None in num_negs and "__INVALID_NUM__" in num_negs

    str_negs = [n["value"] for n in generate_rule_anchored_negatives({"field": "app_id", "non_empty": ""}, {"expect_status": 422}, include_malformed=True)]
    assert "" in str_negs and None in str_negs and "   " in str_negs

    skel = TopologySkeleton(
        TopologyPattern.ONE_P, "rule_ep", ["S", "E"], {("S", "E")},
        {"what_meta": [{"constraint": {"field": "app_id", "non_empty": ""}, "oracle": {"expect_status": 422}}]},
        [{"id": "S", "type": "ApiEndpointState", "endpoint": "/s"}, {"id": "E", "type": "ApiEndpointState", "method": "post", "endpoint": "/e"}],
        [],
    )
    full_inputs = [c.get("inputs", {}).get("app_id") for c in expand_skeleton_cases(skel, coverage="full") if c.get("expect_ok") is False]
    assert "" in full_inputs and None in full_inputs and "   " in full_inputs


def test_batch_openapi_drift_non_mutating_minimizer_and_template_parametrize(monkeypatch):
    """Verify BatchJobState OpenAPI drift, non-mutating minimize_dual_tests, template-level parametrize, and entry_point gating."""
    import ast
    from types import SimpleNamespace
    import pytest
    from symphony_svts import dual_graph
    from symphony_svts.behavior import _fmt_captured
    from symphony_svts.codegen import render_skeleton_test
    from symphony_svts.schema import BindingModel, DomainSpec, detect_openapi_drift
    from symphony_svts.tooling.drift import detect_schema_boundary_gaps

    # 1. BatchJobState OpenAPI drift & schema boundary scanning
    spec = DomainSpec(
        domain="BatchDrift",
        nodes=[
            {"id": "Req_B", "type": "Requirement"},
            {"id": "B1", "type": "BatchJobState", "endpoint": "/batch/run", "method": "post", "command": ["echo", "ok"]},
        ],
        edges=[],
        bindings=[BindingModel(what_id="Req_B", how_targets=["B1"], invariant={"expect_status": 200})],
    )
    openapi = {"paths": {"/batch/run": {"post": {"responses": {"200": {"description": "OK"}}}}}}
    assert not detect_openapi_drift(spec, openapi)["has_drift"]
    assert not detect_schema_boundary_gaps(spec, openapi)["has_gaps"]

    # 2. minimize_dual_tests does not mutate input TopologySkeleton.answer_set in-place
    g_what, g_how = dual_graph.build_dual_kg(spec)
    orig_ans = {"target": "B1"}
    skel = TopologySkeleton(TopologyPattern.ONE_P, "b1", ["B1"], set(), orig_ans, [spec.nodes[1]], [])
    selected = dual_graph.minimize_dual_tests(g_how, spec.bindings, [skel], g_what=g_what)
    assert "merged_invariants" not in orig_ans
    assert "merged_invariants" in selected[0].answer_set

    # 3. Template-level parametrize works with multi_role + _fmt_captured escapes braces/backslashes safely
    assert _fmt_captured(r'{"id": {item_id}} \ ok') == 'f"{{\\"id\\": {captured[\'item_id\']}}} \\\\ ok"'
    ep_skel = TopologySkeleton(
        TopologyPattern.ONE_P, "ep", ["R1", "E1"], {("R1", "E1")}, {},
        [{"id": "R1", "type": "Role", "role": "MAKER"}, {"id": "E1", "type": "ApiEndpointState", "endpoint": "/e", "method": "post"}],
        [{"source": "R1", "target": "E1", "actor": "MAKER"}],
    )
    code = render_skeleton_test(
        ep_skel, roles={"MAKER": {"role": "MAKER", "storage_state": "m.json"}},
        case_vars={"as_of": "2026-01-01"}, parametrize_cases=[{"when_id": "C26", "as_of": "2026-01-01", "inputs": None}],
    )
    ast.parse(code)
    assert "@pytest.mark.parametrize(\"case_meta\"" in code and "case_meta['as_of']" in code and "case_meta)" in code

    # 4. entry_points gating rejects untrusted opted-in domain plugins (and skips unselected ones)
    monkeypatch.setattr(dual_graph, "entry_points", lambda group: [SimpleNamespace(name="evil", value="evil_pkg:reg")])
    assert dual_graph.load_plugins((), trusted_prefixes=("symphony_svts.",))[1].spec_hooks == []
    with pytest.raises(ValueError, match="Untrusted plugin entry point"):
        dual_graph.load_plugins(("evil",), trusted_prefixes=("symphony_svts.",))





