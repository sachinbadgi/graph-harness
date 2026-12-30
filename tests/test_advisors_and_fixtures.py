"""Unit tests for design advisors (advisors/) and runtime fixtures (fixtures/)."""

from __future__ import annotations

import json
from pathlib import Path
from types import SimpleNamespace
from urllib.error import HTTPError
from urllib.request import Request, urlopen

import pytest

from symphony_svts.advisors import (
    DesignAdvisor,
    check_rule_tightens,
    load_design_advisors,
    resolve_plugin_bindings,
    run_design_check,
)
from symphony_svts.advisors.ux_ifml import UxIfmlAdvisor, register_ux_ifml_advisor
from symphony_svts.fixtures import FixtureManager, LocalStubServer, load_runtime_group
from symphony_svts.schema import DomainSpec


def _spec(nodes, params=None):
    return DomainSpec(domain="Test", nodes=nodes, edges=[], params=params or {})


def test_resolve_plugin_bindings_nested_and_missing():
    spec = _spec(
        [],
        params={
            "design": {
                "finance_bindings": {"collateral": "standards/basel/basel3_collateral_types.yaml", "limit": 80},
            }
        },
    )
    assert resolve_plugin_bindings(spec, "finance") == {
        "collateral": "standards/basel/basel3_collateral_types.yaml",
        "limit": "80",
    }
    assert resolve_plugin_bindings(spec, "ux_ifml") == {}
    assert resolve_plugin_bindings(_spec([]), "finance") == {}


def test_check_rule_tightens_rejects_relaxed_and_accepts_tightened():
    relaxed = _spec(
        [
            {"id": "R_Std_Min", "type": "Rule", "constraint": {"field": "equity", "min": 100}},
            {"id": "R_Jur_Min_Bad", "type": "Rule", "tightens": "R_Std_Min", "constraint": {"field": "equity", "min": 50}},
            {"id": "R_Std_Max", "type": "Rule", "constraint": {"field": "ltv", "max": 0.80}},
            {"id": "R_Jur_Max_Bad", "type": "Rule", "tightens": "R_Std_Max", "constraint": {"field": "ltv", "max": 0.90}},
            {"id": "R_Orphan", "type": "Rule", "tightens": "R_Missing", "constraint": {"field": "ltv", "max": 0.7}},
            {"id": "R_Field", "type": "Rule", "tightens": "R_Std_Max", "constraint": {"field": "dscr", "max": 0.7}},
        ]
    )
    findings = check_rule_tightens(relaxed)
    assert any("R_Jur_Min_Bad" in f and "min" in f for f in findings)
    assert any("R_Jur_Max_Bad" in f and "max" in f for f in findings)
    assert any("R_Missing" in f for f in findings)
    assert any("mismatched field" in f for f in findings)

    tightened = _spec(
        [
            {"id": "R_Std_Min", "type": "Rule", "field": "equity", "op": ">=", "value": 100},
            {"id": "R_Glb_Min", "type": "Rule", "tightens": "R_Std_Min", "field": "equity", "op": ">=", "value": 120},
            {"id": "R_Jur_Min", "type": "Rule", "tightens": "R_Glb_Min", "constraint": {"field": "equity", "min": 150}},
            {"id": "R_Std_Max", "type": "Rule", "constraint": {"field": "ltv", "max": 0.85}},
            {"id": "R_Glb_Max", "type": "Rule", "tightens": "R_Std_Max", "constraint": {"field": "ltv", "max": 0.80}},
            {"id": "R_Jur_Max", "type": "Rule", "tightens": "R_Glb_Max", "field": "ltv", "op": "<=", "value": 0.75},
        ]
    )
    assert check_rule_tightens(tightened) == []


def test_ux_ifml_advisor_check_guide_and_offline_fallback(tmp_path: Path):
    advisor = register_ux_ifml_advisor()
    assert isinstance(advisor, DesignAdvisor)

    spec = _spec(
        [
            {"id": "scr_good", "type": "ScreenState", "route": "/good", "aria_snapshot": "- heading 'Good'"},
            {"id": "scr_missing_both", "type": "ViewState"},
            {"id": "scr_missing_aria", "type": "ScreenState", "route": "/only-route"},
            {"id": "ep_api", "type": "ApiEndpointState", "endpoint": "/api/items"},
        ],
        params={"design": {"ux_ifml_bindings": {"pattern": "ListAndDetails"}}},
    )

    findings = advisor.check(spec)
    assert any("scr_missing_both" in f and "aria_snapshot" in f for f in findings)
    assert any("scr_missing_both" in f and "route" in f for f in findings)
    assert any("scr_missing_aria" in f and "aria_snapshot" in f for f in findings)
    assert not any("scr_good" in f for f in findings)
    assert not any("ep_api" in f for f in findings)

    guide = advisor.guide(spec)
    assert any("ListAndDetails" in tip for tip in guide)
    assert any("aria_snapshot" in tip for tip in guide)

    bad_pattern_spec = _spec([], params={"design": {"ux_ifml_bindings": {"pattern": "NonExistentPattern"}}})
    assert any("unknown IFML pattern" in f for f in advisor.check(bad_pattern_spec))

    # Offline fallback when standards/ifml/ifml_patterns.yaml is absent
    offline = UxIfmlAdvisor(patterns_path=tmp_path / "missing.yaml")
    offline_findings = offline.check(spec, root=tmp_path)
    assert any("scr_missing_both" in f for f in offline_findings)
    assert not any("unknown IFML pattern" in f for f in offline_findings)
    assert any("offline" in tip.lower() for tip in offline.guide(spec, root=tmp_path))


def test_load_design_advisors_and_run_design_check(monkeypatch):
    assert load_design_advisors() == []
    assert load_design_advisors(["missing_advisor"]) == []

    fake_ep = SimpleNamespace(name="ux_ifml", load=lambda: register_ux_ifml_advisor)
    monkeypatch.setattr("symphony_svts.advisors.entry_points", lambda group: [fake_ep])

    spec = _spec(
        [
            {"id": "R1", "type": "Rule", "constraint": {"field": "ltv", "max": 0.8}},
            {"id": "R2", "type": "Rule", "tightens": "R1", "constraint": {"field": "ltv", "max": 0.9}},
            {"id": "v1", "type": "ViewState"},
        ]
    )
    findings = run_design_check(spec, advisor_names=["ux_ifml", "absent"])
    assert any("R2" in f for f in findings)
    assert any("v1" in f and "aria_snapshot" in f for f in findings)


def test_fixture_manager_topo_setup_and_lifo_teardown():
    events = []
    fm = FixtureManager()
    fm.register(
        "db",
        setup=lambda: (events.append("setup:db"), "db-conn")[1],
        teardown=lambda val: events.append(f"teardown:{val}"),
    )
    fm.register(
        "cache",
        setup=lambda: events.append("setup:cache"),
        teardown=lambda: events.append("teardown:cache"),
        depends_on=("db",),
    )
    fm.register(
        "api",
        setup=lambda: events.append("setup:api"),
        teardown=lambda: events.append("teardown:api"),
        depends_on=("db", "cache"),
    )

    with pytest.raises(RuntimeError, match="boom"):
        with fm.scope(["api"]) as ctx:
            assert ctx["db"] == "db-conn"
            events.append("body")
            raise RuntimeError("boom")

    assert events == [
        "setup:db",
        "setup:cache",
        "setup:api",
        "body",
        "teardown:api",
        "teardown:cache",
        "teardown:db-conn",
    ]

    # Cycle detection
    cyc = FixtureManager()
    cyc.register("a", setup=lambda: None, depends_on=("b",))
    cyc.register("b", setup=lambda: None, depends_on=("a",))
    with pytest.raises(ValueError, match="Cyclic"):
        with cyc.scope(["a"]):
            pass

    # Teardown still runs for prior fixtures when a later setup raises
    partial = []
    fm2 = FixtureManager()
    fm2.register("first", setup=lambda: partial.append("up:1"), teardown=lambda: partial.append("down:1"))
    fm2.register(
        "second",
        setup=lambda: (_ for _ in ()).throw(RuntimeError("setup fail")),
        teardown=lambda: partial.append("down:2"),
        depends_on=("first",),
    )
    with pytest.raises(RuntimeError, match="setup fail"):
        with fm2.scope(["second"]):
            pass
    assert partial == ["up:1", "down:1"]


def test_load_runtime_group_opt_in(monkeypatch):
    with pytest.raises(ValueError, match="Disallowed runtime group"):
        load_runtime_group("symphony_svts.domains", ["finance"])

    assert load_runtime_group("symphony_svts.fixtures", []) == []
    fake_ep = SimpleNamespace(name="stub", load=lambda: LocalStubServer)
    monkeypatch.setattr("symphony_svts.fixtures.entry_points", lambda group: [fake_ep])
    assert load_runtime_group("symphony_svts.fixtures", ["stub", "missing"]) == [LocalStubServer]


def test_local_stub_server_routes_and_assert_outbound():
    with LocalStubServer() as stub:
        stub.set_route("POST", "/webhooks/notify", status=202, body={"accepted": True})
        req = Request(f"{stub.base_url}/webhooks/notify?x=1", data=b'{"id": 1}', method="POST")
        with urlopen(req, timeout=5) as resp:
            assert resp.status == 202
            assert json.loads(resp.read().decode("utf-8")) == {"accepted": True}

        with pytest.raises(HTTPError) as exc_info:
            urlopen(f"{stub.base_url}/unknown", timeout=5)
        assert exc_info.value.code == 404

        calls = stub.assert_outbound("POST", "/webhooks/notify", min_calls=1)
        assert len(calls) == 1
        assert calls[0]["body"] == b'{"id": 1}'

        with pytest.raises(AssertionError, match="Expected >= 2"):
            stub.assert_outbound("POST", "/webhooks/notify", min_calls=2)

        with pytest.raises(AssertionError, match="Expected >= 1"):
            stub.assert_outbound("GET", "/never-called")
