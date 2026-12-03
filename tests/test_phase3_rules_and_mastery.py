"""Tests for Phase 3: Safe AST expression validation, MCDC 2i combinatorics, FSM liveness, and mastery."""

import pytest

from symphony_svts.codegen import compile_rule_assertion, generate_rule_anchored_negatives, validate_safe_expr
from symphony_svts.graph import validate_entity_fsm
from symphony_svts.schema import DomainSpec
from symphony_svts.solver import synthesize_mcdc_2i


def test_validate_safe_expr_allows_boolean_and_arithmetic():
    assert validate_safe_expr("cart_total >= 100.0 and tier == 'gold'") == "cart_total >= 100.0 and tier == 'gold'"
    assert validate_safe_expr("withdrawal + fee <= current_balance") == "withdrawal + fee <= current_balance"
    code = compile_rule_assertion("withdrawal + fee <= current_balance")
    assert "assert (withdrawal + fee <= current_balance)" in code


@pytest.mark.parametrize(
    "unsafe_expr",
    [
        "__import__('os').system('echo pwned')",
        "open('/etc/passwd').read()",
        "obj.secret_attr == 1",
        "items[0] == 'x'",
        "(lambda x: x)(1)",
        "1 +",
    ],
)
def test_validate_safe_expr_rejects_unsafe_or_malformed(unsafe_expr: str):
    with pytest.raises(ValueError):
        validate_safe_expr(unsafe_expr)


def test_synthesize_mcdc_2i_produces_n_plus_2_cases():
    cases = synthesize_mcdc_2i(["credit_ok", "collateral_ok", "kyc_ok"])
    assert len(cases) == 5  # N + 2 = 3 + 2
    assert cases[0] == {"credit_ok": True, "collateral_ok": True, "kyc_ok": True, "_expected_pass": True}
    assert cases[1] == {"credit_ok": False, "collateral_ok": False, "kyc_ok": False, "_expected_pass": False}
    neg_flips = cases[2:]
    assert all(not c["_expected_pass"] for c in neg_flips)
    assert sum(not c["credit_ok"] for c in neg_flips) == 1
    assert sum(not c["collateral_ok"] for c in neg_flips) == 1
    assert sum(not c["kyc_ok"] for c in neg_flips) == 1


def test_validate_entity_fsm_detects_orphans_and_unknown_states():
    valid = validate_entity_fsm(
        states=["DRAFT", "PENDING", "APPROVED"],
        transitions=[("DRAFT", "PENDING"), ("PENDING", "APPROVED")],
        terminal_state="APPROVED",
    )
    assert valid["is_live"] is True
    assert valid["unknown_states"] == []

    invalid = validate_entity_fsm(
        states=["DRAFT", "PENDING", "APPROVED", "ORPHAN"],
        transitions=[("DRAFT", "PENDING"), ("PENDING", "APPROVED"), ("DRAFT", "GHOST")],
        terminal_state="APPROVED",
    )
    assert invalid["is_live"] is False
    assert "ORPHAN" in invalid["unrecoverable_states"]
    assert "GHOST" in invalid["unknown_states"]


def test_external_mastery_requires_seed_or_service_binding():
    with pytest.raises(ValueError, match="seed_endpoint|external_service"):
        DomainSpec(
            domain="Test",
            nodes=[{"id": "ExtAccount", "type": "BusinessEntity", "mastery": "external"}],
            edges=[],
        )

    valid = DomainSpec(
        domain="Test",
        nodes=[{"id": "ExtAccount", "type": "BusinessEntity", "mastery": "external", "seed_endpoint": "/seed/account"}],
        edges=[],
    )
    assert valid.nodes[0]["mastery"] == "external"


def test_rule_anchored_negatives_require_oracle_and_emit_violations():
    with pytest.raises(ValueError, match="oracle"):
        generate_rule_anchored_negatives({"min": 10.0, "max": 100.0, "epsilon": 0.01}, {})

    cases = generate_rule_anchored_negatives(
        {"min": 10.0, "max": 100.0, "epsilon": 0.5},
        {"expect_status": 422, "expect_alert": "Out of range"},
    )
    values = [c["value"] for c in cases]
    assert 9.5 in values
    assert 100.5 in values
    assert all(c["expect_status"] == 422 and c["expect_alert"] == "Out of range" for c in cases)
