"""Tests demonstrating how SYMPHONY-SVTS (Python) models & verifies XState-style requirements
(orthogonal regions, guarded retries, retry exhaustion -> escalation, and async convergence)
on the commercial lending collateral app without XState or Node.js.
"""

from decimal import Decimal
import pytest

from lending_app.app import LendingAppModel
from symphony_svts.behavior import get_node_behavior
from symphony_svts.codegen import compile_rule_assertion, validate_safe_expr
from symphony_svts.graph import build_kg, validate_entity_fsm
from symphony_svts.schema import DomainSpec
from symphony_svts.solver import minimize_tests, sample_topologies, synthesize_mcdc_2i


def test_lending_model_orthogonal_margin_retry_and_escalation():
    model = LendingAppModel()
    model.drawdown()
    assert model.loan_status == "ACTIVE PERFORMING"
    assert model.margin_region_state == "HEALTHY"

    # Market shock triggers orthogonal margin region without losing loan_status
    gate = model.shock_market()
    assert gate.breach_alert_required is True
    assert model.loan_status == "ACTIVE PERFORMING"
    assert model.margin_region_state == "MARGIN_CALL_PENDING"

    # Retry 1: transient oracle failure -> stays in MARGIN_CALL_PENDING
    ok1, _ = model.retry_margin_valuation(oracle_ok=False, role="MAKER")
    assert ok1 is False
    assert model.valuation_retries == 1
    assert model.margin_region_state == "MARGIN_CALL_PENDING"

    # Retry 2: max_retries (2) exhausted -> escalates to ESCALATED_RISK_REVIEW
    ok2, _ = model.retry_margin_valuation(oracle_ok=False, role="MAKER")
    assert ok2 is False
    assert model.valuation_retries == 2
    assert model.margin_region_state == "ESCALATED_RISK_REVIEW"

    # Maker cannot override escalation (Four-Eyes / Guardrail)
    with pytest.raises(PermissionError):
        model.resolve_escalated_margin(role="MAKER")

    # Checker resolves escalation -> converges back to HEALTHY
    ok3, _ = model.resolve_escalated_margin(role="CHECKER")
    assert ok3 is True
    assert model.margin_region_state == "HEALTHY"
    assert model.valuation_retries == 0


def test_lending_model_async_convergence_on_retry_before_exhaustion():
    model = LendingAppModel()
    model.drawdown()
    gate = model.shock_market()

    # Transient failure #1, then oracle recovers with sufficient cure cash
    model.retry_margin_valuation(oracle_ok=False, role="MAKER")
    ok, _ = model.retry_margin_valuation(oracle_ok=True, cure_amount=gate.collateral_shortfall, role="MAKER")
    assert ok is True
    assert model.margin_region_state == "HEALTHY"
    assert model.was_shocked_and_cured is True


def test_symphony_svts_solves_xstate_requirements_in_pure_python():
    # 1. Model orthogonal Margin Region + Retry Cycle + Escalation in DomainSpec
    spec = DomainSpec(
        domain="MarginCallStatechart",
        nodes=[
            {"id": "HEALTHY", "type": "ViewState", "region": "collateral_margin", "is_terminal": True},
            {"id": "MARGIN_CALL_PENDING", "type": "Endpoint", "region": "collateral_margin", "endpoint": "/collateral/valuation/retry", "method": "post"},
            {"id": "ESCALATED_RISK_REVIEW", "type": "Endpoint", "region": "collateral_margin", "endpoint": "/collateral/valuation/escalate/resolve", "method": "post"},
            {"id": "ValuationOracle503", "type": "ExternalService", "intercept_url": "**/api/valuation", "mode": "offline", "status": 503},
        ],
        edges=[
            {"source": "HEALTHY", "target": "MARGIN_CALL_PENDING", "relation": "SHOCK_BREACH"},
            {"source": "MARGIN_CALL_PENDING", "target": "MARGIN_CALL_PENDING", "relation": "TRANSIENT_RETRY", "condition": "valuation_retries < 2"},
            {"source": "MARGIN_CALL_PENDING", "target": "HEALTHY", "relation": "CONVERGED", "condition": "oracle_ok == True and cure_amount >= shortfall"},
            {"source": "MARGIN_CALL_PENDING", "target": "ESCALATED_RISK_REVIEW", "relation": "RETRIES_EXHAUSTED", "condition": "valuation_retries >= 2"},
            {"source": "ESCALATED_RISK_REVIEW", "target": "HEALTHY", "relation": "CHECKER_OVERRIDE", "actor": "CHECKER"},
        ],
    )

    # 2. Prove FSM liveness across the cyclic retry + escalation graph
    fsm = validate_entity_fsm(
        states=["HEALTHY", "MARGIN_CALL_PENDING", "ESCALATED_RISK_REVIEW"],
        transitions=[(e["source"], e["target"]) for e in spec.edges],
        terminal_state="HEALTHY",
    )
    assert fsm["is_live"] is True

    # 3. Validate & compile XState-style guards via AST whitelist (no XState runtime needed)
    for e in spec.edges:
        if "condition" in e:
            validate_safe_expr(e["condition"])
            assert "assert (" in compile_rule_assertion(e["condition"])

    # 4. Synthesize MCDC guard matrix for convergence gate & minimized cyclic-safe paths
    mcdc = synthesize_mcdc_2i(["oracle_ok", "cure_covers_shortfall", "within_retry_budget"])
    assert len(mcdc) == 5
    g = build_kg(spec.nodes, spec.edges, allow_cycles=True)
    skeletons = minimize_tests(g, sample_topologies(g))
    assert len(skeletons) >= 2

    # 5. Simulate external valuation oracle 503 via Playwright route mock
    mock_code = get_node_behavior(spec.nodes[3])
    assert "page.route(" in mock_code and "503" in mock_code
