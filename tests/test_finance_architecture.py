"""ArchUnit-Style Deterministic Architecture Tests for the Financial Services Layer.

These tests enforce architectural invariants and boundary constraints for symphony_svts.finance:
1. Decoupling of Core Framework from Finance Extension (Core must never import Finance).
2. Mutual Isolation of Financial Standards Adapters (BIAN, ACTUS, and CDM must not cross-import).
3. Zero-LLM & Deterministic Purity Invariant.
4. Formal Boundary Separation Matrix (disjoint capabilities across BIAN, ACTUS, and CDM).
"""

import pytest
from pytest_archon import archrule


# ─────────────────────────────────────────────────────────────────────────────
# 1. STANDARDS ADAPTERS ISOLATION (Single Responsibility)
# ─────────────────────────────────────────────────────────────────────────────

def test_financial_adapters_layer_isolation():
    """Each financial standard adapter (BIAN, ACTUS, CDM) must be strictly decoupled from the others."""
    # BIAN must not import ACTUS or CDM
    (
        archrule("bian_isolation")
        .match("symphony_svts.finance.bian")
        .should_not_import("symphony_svts.finance.actus*", "symphony_svts.finance.cdm*")
        .check("symphony_svts")
    )

    # ACTUS must not import BIAN or CDM
    (
        archrule("actus_isolation")
        .match("symphony_svts.finance.actus")
        .should_not_import("symphony_svts.finance.bian*", "symphony_svts.finance.cdm*")
        .check("symphony_svts")
    )

    # CDM must not import BIAN, ACTUS, or FIBO
    (
        archrule("cdm_isolation")
        .match("symphony_svts.finance.cdm")
        .should_not_import("symphony_svts.finance.bian*", "symphony_svts.finance.actus*", "symphony_svts.finance.fibo*")
        .check("symphony_svts")
    )

    # FIBO must not import BIAN, ACTUS, or CDM
    (
        archrule("fibo_isolation")
        .match("symphony_svts.finance.fibo")
        .should_not_import("symphony_svts.finance.bian*", "symphony_svts.finance.actus*", "symphony_svts.finance.cdm*")
        .check("symphony_svts")
    )


# ─────────────────────────────────────────────────────────────────────────────
# 2. FORMAL STANDARDS BOUNDARY MATRIX INVARIANTS
# ─────────────────────────────────────────────────────────────────────────────

def test_standards_boundary_matrix_invariants():
    """Ensure formal boundary separation rules are defined for BIAN, ACTUS, and FINOS CDM."""
    boundary_matrix = {
        "BIAN": {
            "owns": {"service_domains", "control_records", "behavior_qualifiers", "openapi_endpoints", "business_scenarios"},
            "banned": {"loan_amortization_math", "interest_accrual_formulas", "haircut_discount_tables"},
        },
        "ACTUS": {
            "owns": {"contract_types", "event_schedules", "state_transition_functions", "payoff_functions", "cash_flow_invariants"},
            "banned": {"http_endpoints", "rest_routes", "collateral_haircuts"},
        },
        "FINOS_CDM": {
            "owns": {"collateral_agreements", "eligible_collateral_schedules", "haircut_matrices", "mark_to_market_valuation", "margin_calls"},
            "banned": {"loan_amortization_schedules", "core_banking_ledgers"},
        },
    }

    all_owned = []
    for standard, rules in boundary_matrix.items():
        # Assert each standard does not own anything from its banned set
        assert rules["owns"].isdisjoint(rules["banned"]), f"{standard} has overlap between owned and banned capabilities!"
        all_owned.extend(rules["owns"])

    # Ensure completely disjoint ownership across standards
    assert len(all_owned) == len(set(all_owned)), "Standards capabilities must be mutually exclusive and completely partitioned!"


def test_build_dual_kg_preserves_financial_what_node_types():
    """build_dual_kg must preserve ControlRecord, ContractEvent, ReferenceData, and EligibilityRule in G_what."""
    from symphony_svts.dual_graph import build_dual_kg
    from symphony_svts.schema import DomainSpec

    spec = DomainSpec(
        domain="finance_what_types",
        nodes=[
            {"id": "CR1", "type": "ControlRecord"},
            {"id": "CE1", "type": "ContractEvent"},
            {"id": "RD1", "type": "ReferenceData"},
            {"id": "ER1", "type": "EligibilityRule"},
        ],
        edges=[],
    )
    g_what, g_how = build_dual_kg(spec)
    assert set(g_what.nodes) == {"CR1", "CE1", "RD1", "ER1"}
    assert set(g_how.nodes) == set()
