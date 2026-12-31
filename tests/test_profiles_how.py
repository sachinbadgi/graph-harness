"""Tests for default How starter profiles, parameterized inputs, and readback assertions."""

import ast
import copy
import pytest

from symphony_svts.behavior import RenderContext, default_endpoint_handler, get_node_behavior
from symphony_svts.profiles.how_profiles import (
    DEFAULT_HOW_PROFILES_PATH,
    expand_how_profiles,
    expand_parameterized_inputs,
    load_how_profiles,
    render_readback_lines,
)
from symphony_svts.schema import DomainSpec


def test_load_default_how_profiles_catalog():
    assert DEFAULT_HOW_PROFILES_PATH.exists()
    catalog = load_how_profiles()
    for name in (
        "readonly_query_api",
        "mutating_ledger_api",
        "idempotent_command_api",
        "paginated_audit_api",
        "ifml_worklist_screen",
        "ifml_detail_tabs_screen",
    ):
        assert name in catalog


def test_how_profile_applies_nfr_traits_without_clobbering_explicit_fields():
    spec = DomainSpec(
        domain="TestHow",
        nodes=[
            {
                "id": "Api_LedgerPost",
                "type": "ApiEndpointState",
                "profile": "mutating_ledger_api",
                "endpoint": "/api/drawdown",
                "method": "post",
                "expect_status": 201,
                "nfr": {"latency_sla_ms": 1200},
                "readback": {"endpoint": "/api/state"},
            },
            {
                "id": "Api_Audit",
                "type": "ApiEndpointState",
                "profile": "paginated_audit_api",
                "endpoint": "/api/audit",
                "method": "get",
            },
            {
                "id": "Ui_Worklist",
                "type": "ScreenState",
                "profile": "ifml_worklist_screen",
                "route": "/worklist",
            },
            {
                "id": "Api_Plain",
                "type": "ApiEndpointState",
                "endpoint": "/api/ping",
                "method": "get",
            },
        ],
        edges=[],
    )
    out = expand_how_profiles(spec)
    by_id = {n["id"]: n for n in out.nodes}

    ledger = by_id["Api_LedgerPost"]
    assert ledger["expect_status"] == 201  # explicit wins
    assert ledger["nfr"]["atomicity"] is True  # inherited
    assert ledger["nfr"]["audit_immutable"] is True  # inherited
    assert ledger["nfr"]["latency_sla_ms"] == 1200  # deep-merged explicit wins
    assert ledger["readback"]["rollback_on_4xx"] is True  # inherited
    assert ledger["readback"]["endpoint"] == "/api/state"  # deep-merged explicit wins

    assert by_id["Api_Audit"]["nfr"]["pagination_max_limit"] == 100
    assert by_id["Api_Audit"]["nfr"]["audit_immutable"] is True
    assert by_id["Ui_Worklist"]["nfr"]["aria_landmark"] == "main"
    assert by_id["Ui_Worklist"]["nfr"]["wcag_level"] == "AA"
    assert by_id["Api_Plain"]["endpoint"] == "/api/ping"


def test_how_profile_unknown_raises_value_error():
    spec = DomainSpec(
        domain="TestUnknown",
        nodes=[{"id": "Api_Bad", "type": "ApiEndpointState", "profile": "no_such_profile", "endpoint": "/x"}],
        edges=[],
    )
    with pytest.raises(ValueError, match="no_such_profile"):
        expand_how_profiles(spec)


def test_parameterized_binding_inputs_support_json_query_and_path():
    node = {
        "id": "Api_Item",
        "type": "ApiEndpointState",
        "endpoint": "/api/items/{item_id}",
        "method": "post",
        "data": {"meta": {"currency": "USD"}, "amount": 100},
    }
    orig = copy.deepcopy(node)
    resolved = expand_parameterized_inputs(
        node,
        {
            "{item_id}": "ITM-42",
            "?dry_run": "true",
            "$.meta.currency": "EUR",
            "$.amount": 500,
            "note": "manual",
        },
    )
    assert resolved["endpoint"] == "/api/items/ITM-42?dry_run=true"
    assert resolved["data"] == {"meta": {"currency": "EUR"}, "amount": 500, "note": "manual"}
    assert node == orig  # non-mutating


def test_parameterized_inputs_appends_query_with_existing_question_mark():
    node = {"id": "Api_Search", "type": "ApiEndpointState", "endpoint": "/api/items?limit=10", "method": "get"}
    resolved = expand_parameterized_inputs(node, {"?dry_run": "true"})
    assert resolved["endpoint"] == "/api/items?limit=10&dry_run=true"
    assert "data" not in resolved


def test_render_readback_lines_2xx_and_4xx_and_templated_endpoint():
    node_ok = {
        "id": "Api_Draw",
        "type": "ApiEndpointState",
        "endpoint": "/api/drawdowns",
        "method": "post",
        "data": {"amount": 500, "meta": {"currency": "EUR"}},
        "expect_status": 201,
        "readback": {
            "endpoint": "/api/items/{item_id}",
            "assert": {"last_amount": "${sent.amount}", "currency": "${sent.meta.currency}", "status": "posted"},
            "rollback_on_4xx": True,
        },
    }
    pre_ok, post_ok = render_readback_lines(node_ok, "page.request", node_ok["data"], 201)
    assert pre_ok == []
    joined_ok = "\n".join(post_ok)
    assert 'f"/api/items/{captured[\'item_id\']}"' in joined_ok
    assert "assert _svts_rb.get('last_amount') == 500" in joined_ok
    assert "assert _svts_rb.get('currency') == 'EUR'" in joined_ok
    assert "assert _svts_rb.get('status') == 'posted'" in joined_ok
    ast.parse(joined_ok)

    pre_err, post_err = render_readback_lines({**node_ok, "readback": {"endpoint": "/api/state", "rollback_on_4xx": True}}, "page.request", node_ok["data"], 422)
    assert pre_err == ["_svts_before = page.request.get('/api/state').json()"]
    assert post_err == [
        "_svts_after = page.request.get('/api/state').json()",
        "assert _svts_after == _svts_before, 'State mutated on 4xx response'",
    ]
    ast.parse("\n".join(pre_err + post_err))

    assert render_readback_lines({"readback": {"rollback_on_4xx": True}}, "page.request", {}, 400) == ([], [])


def test_readback_emits_2xx_roundtrip_and_4xx_rollback_assertions():
    node_ok = {
        "id": "Api_Draw",
        "type": "ApiEndpointState",
        "endpoint": "/api/drawdowns",
        "method": "post",
        "data": {"amount": 500},
        "expect_status": 201,
        "readback": {"endpoint": "/api/state", "assert": {"last_amount": "${sent.amount}"}, "rollback_on_4xx": True},
    }
    code_ok = get_node_behavior(node_ok)
    assert "page.request.get('/api/state')" in code_ok or 'page.request.get("/api/state")' in code_ok
    assert "500" in code_ok and "last_amount" in code_ok
    ast.parse(code_ok)

    node_err = {**node_ok, "expect_status": 422}
    code_err = get_node_behavior(node_err)
    assert "_svts_before" in code_err and "_svts_after" in code_err
    assert "assert _svts_after == _svts_before" in code_err
    assert code_err.index("_svts_before") < code_err.index("response =") < code_err.index("_svts_after")
    ast.parse(code_err)


def test_readback_supports_post_delete_expect_status_and_assert_unchanged():
    from symphony_svts.behavior import get_node_behavior
    del_node = {
        "id": "Api_Del",
        "type": "ApiEndpointState",
        "endpoint": "/items/{item_id}",
        "method": "delete",
        "expect_status": 200,
        "readback": {"endpoint": "/items/{item_id}", "expect_status": 404},
    }
    del_code = get_node_behavior(del_node)
    assert "page.request.get(f\"/items/{captured['item_id']}\").status == 404" in del_code
    ast.parse(del_code)

    pure_node = {
        "id": "Api_Calc",
        "type": "ApiEndpointState",
        "endpoint": "/calc",
        "method": "post",
        "expect_status": 200,
        "readback": {"endpoint": "/items", "assert_unchanged": True},
    }
    pure_code = get_node_behavior(pure_node)
    assert "_svts_before" in pure_code and "assert _svts_after == _svts_before" in pure_code
    ast.parse(pure_code)

    rb_4xx_templated = {
        "id": "Api_Create",
        "type": "ApiEndpointState",
        "endpoint": "/items",
        "method": "post",
        "expect_status": 422,
        "readback": {"endpoint": "/items/{item_id}", "rollback_on_4xx": True},
    }
    err_code = get_node_behavior(rb_4xx_templated)
    assert "captured[" not in err_code
    assert "page.request.get('/items').json()" in err_code
    ast.parse(err_code)


def test_default_endpoint_handler_expands_parameterized_inputs():
    node = {
        "id": "Api_Item",
        "type": "ApiEndpointState",
        "endpoint": "/api/items/{item_id}",
        "method": "post",
        "data": {"meta": {"currency": "USD"}, "amount": 100},
        "expect_status": 200,
    }
    ctx = RenderContext(
        case_vars={"inputs": {"{item_id}": "ITM-42", "?dry_run": "true", "$.meta.currency": "EUR", "note": "ok"}}
    )
    code = default_endpoint_handler(node, ctx)
    assert "/api/items/ITM-42?dry_run=true" in code
    assert "'currency': 'EUR'" in code
    assert "'amount': 100" in code
    assert "'note': 'ok'" in code
    assert "'{item_id}'" not in code
    assert "'?dry_run'" not in code
    assert "'$.meta.currency'" not in code
    ast.parse(code)

    get_node = {"id": "Api_Get", "type": "ApiEndpointState", "endpoint": "/api/items/{item_id}", "method": "get"}
    get_ctx = RenderContext(case_vars={"inputs": {"{item_id}": "ITM-9", "?verbose": "1"}})
    get_code = default_endpoint_handler(get_node, get_ctx)
    assert "/api/items/ITM-9?verbose=1" in get_code
    assert "data=" not in get_code
    ast.parse(get_code)
