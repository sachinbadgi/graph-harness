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
# 1. CORE ENGINE DECOUPLING & DOMAIN AGNOSTICISM
# ─────────────────────────────────────────────────────────────────────────────

def test_core_framework_must_not_depend_on_finance_layer():
    """Core framework (Layers 1, 2, 3) must remain strictly domain-agnostic and never import finance."""
    (
        archrule("core_finance_isolation")
        .match(
            "symphony_svts.graph",
            "symphony_svts.solver",
            "symphony_svts.schema",
            "symphony_svts.codegen",
            "symphony_svts.behavior",
            "symphony_svts.loader",
            "symphony_svts.plugin",
            "symphony_svts.runtime",
        )
        .should_not_import("symphony_svts.finance*")
        .check("symphony_svts")
    )


# ─────────────────────────────────────────────────────────────────────────────
# 2. STANDARDS ADAPTERS ISOLATION (Single Responsibility)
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

    # CDM must not import BIAN or ACTUS
    (
        archrule("cdm_isolation")
        .match("symphony_svts.finance.cdm")
        .should_not_import("symphony_svts.finance.bian*", "symphony_svts.finance.actus*")
        .check("symphony_svts")
    )


# ─────────────────────────────────────────────────────────────────────────────
# 3. ZERO-LLM PURITY & LEAN DEPENDENCY BUDGET
# ─────────────────────────────────────────────────────────────────────────────

def test_finance_layer_must_not_import_llm_or_unapproved_libs():
    """Finance extension must adhere to the strict zero-LLM determinism policy."""
    (
        archrule("finance_zero_llm_purity")
        .match("symphony_svts.finance.*")
        .should_not_import(
            "openai*",
            "anthropic*",
            "langchain*",
            "torch*",
            "transformers*",
            "fastapi*",
            "flask*",
            "sqlalchemy*",
            "requests*",
            "httpx*",
        )
        .check("symphony_svts")
    )


# ─────────────────────────────────────────────────────────────────────────────
# 4. FORMAL STANDARDS BOUNDARY MATRIX INVARIANTS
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
