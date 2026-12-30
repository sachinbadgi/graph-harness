"""Tests for opt-in domain plugin loading and clean CORE_WHAT_TYPES."""

from symphony_svts.advisors.finance import register_finance_advisor
from symphony_svts.dual_graph import CORE_WHAT_TYPES, WHAT_TYPES, TypeRegistry, load_plugins
from symphony_svts.schema import DomainSpec

FINANCE_TYPES = {
    "ServiceDomain",
    "ContractState",
    "ControlRecord",
    "ContractEvent",
    "ReferenceData",
    "EligibilityRule",
}


def test_core_what_types_exclude_finance_types() -> None:
    assert WHAT_TYPES == CORE_WHAT_TYPES
    assert CORE_WHAT_TYPES.isdisjoint(FINANCE_TYPES)
    assert WHAT_TYPES.isdisjoint(FINANCE_TYPES)


def test_load_plugins_empty_loads_zero_hooks() -> None:
    treg = TypeRegistry()
    load_plugins((), type_reg=treg)
    assert treg.spec_hooks == []
    assert treg.lint_hooks == []
    assert treg.scaffold_hooks == []
    assert treg.what_types == CORE_WHAT_TYPES


def test_load_plugins_finance_opt_in_loads_types_and_hooks() -> None:
    treg = TypeRegistry()
    load_plugins(("finance",), type_reg=treg)
    assert FINANCE_TYPES <= treg.what_types
    assert len(treg.spec_hooks) == 1
    assert len(treg.lint_hooks) == 1
    assert len(treg.scaffold_hooks) == 1


def test_finance_advisor_reads_design_bindings() -> None:
    advisor = register_finance_advisor()
    spec = DomainSpec(
        domain="Lending",
        params={"design": {"finance_bindings": {"cdm": "eligibleCollateral", "empty": "  "}}},
        nodes=[],
        edges=[],
    )
    guide = advisor.guide(spec)
    assert any("cdm=eligibleCollateral" in g for g in guide)
    findings = advisor.check(spec)
    assert any("empty" in f for f in findings)
