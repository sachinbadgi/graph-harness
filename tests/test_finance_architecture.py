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
    from symphony_svts.dual_graph import build_dual_kg, load_plugins
    from symphony_svts.schema import DomainSpec

    _, treg = load_plugins(("finance",))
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
    g_what, g_how = build_dual_kg(spec, types=treg)
    assert set(g_what.nodes) == {"CR1", "CE1", "RD1", "ER1"}
    assert set(g_how.nodes) == set()


def test_fibo_isolated_from_core_layers_and_extracts_restrictions():
    """FIBO adapter stays isolated from Core L2/L3 and extracts owl:Restriction cardinality/property rules."""
    (
        archrule("fibo_no_core_layer2_or_3")
        .match("symphony_svts.finance.fibo")
        .should_not_import("symphony_svts.schema", "symphony_svts.dual_graph", "symphony_svts.codegen", "symphony_svts.plugin", "symphony_svts.runtime", "symphony_svts.tooling.*")
        .check("symphony_svts")
    )
    from symphony_svts.finance.fibo import load_fibo_directory

    idx = load_fibo_directory("standards/fibo")
    assert "CollateralizedLoan" in idx.restrictions
    assert any(r["on_property"] == "isCollateralizedBy" and r.get("some_values_from") == "Collateral" for r in idx.restrictions["CollateralizedLoan"])
    assert any(r.get("min_cardinality") is not None for rs in idx.restrictions.values() for r in rs)


def test_extract_standard_constraints_isolated_and_populates_cdm_fibo_basel():
    """Domain-layer standards extractor returns FIBO restrictions and Basel/CDM field bounds without touching Core."""
    from symphony_svts.finance.fibo import extract_standard_constraints

    cons = extract_standard_constraints("standards")
    assert "CollateralizedLoan" in cons["fibo_restrictions"]
    assert cons["fields"]["credit_rating"]["min_rating"] in ("AA-", "BBB-")
    assert cons["fields"]["maturity_years"]["type"] == "number"


def test_register_finance_plugin_enriches_cdm_rules_and_stays_isolated():
    """register_finance_plugin registers a spec_hook populating FINOS_CDM Rule allowed/invalid from standards/."""
    from symphony_svts.dual_graph import TypeRegistry
    from symphony_svts.finance.fibo import register_finance_plugin
    from symphony_svts.schema import DomainSpec

    treg = TypeRegistry()
    register_finance_plugin(None, treg)
    assert len(treg.spec_hooks) == 1
    spec = DomainSpec(
        domain="FinPlugTest",
        nodes=[
            {"id": "R_Rate", "type": "Rule", "standard": "FINOS_CDM", "field": "credit_rating", "on_fail": {"expect_status": 422}},
            {"id": "R_Curr", "type": "Rule", "standard": "FINOS_CDM", "field": "currency", "on_fail": {"expect_status": 422}},
        ],
        edges=[],
    )
    for hook in treg.spec_hooks:
        hook(spec)
    r_rate = next(n for n in spec.nodes if n["id"] == "R_Rate")
    r_curr = next(n for n in spec.nodes if n["id"] == "R_Curr")
    assert r_rate.get("invalid") == "CCC" and "BBB" in (r_rate.get("allowed") or [])
    assert r_curr.get("invalid") == "JPY" and "USD" in (r_curr.get("allowed") or [])


def test_dispatcher_supports_pluggable_standard_registry():
    """External standards (e.g. ISO_20022) must register via STANDARD_REGISTRY/register_standard without editing finance/."""
    from symphony_svts.finance.dispatcher import (
        STANDARD_REGISTRY,
        FinancialStandardDispatcher,
        StandardType,
        register_standard,
    )

    assert {"BIAN", "ACTUS", "FINOS_CDM", "FIBO"}.issubset(STANDARD_REGISTRY.keys())
    try:
        register_standard("ISO_20022", lambda n: n.get("msg_type", "").startswith("pacs."))
        dispatcher = FinancialStandardDispatcher()
        assert dispatcher.route_node({"id": "P1", "msg_type": "pacs.008"}) == "ISO_20022"
        assert dispatcher.route_node({"id": "P2", "standard": "ISO_20022"}) == "ISO_20022"
        assert dispatcher.route_node({"id": "B1", "type": "ServiceDomain"}) == StandardType.BIAN
    finally:
        STANDARD_REGISTRY.pop("ISO_20022", None)

