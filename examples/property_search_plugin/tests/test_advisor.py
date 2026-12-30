"""Tests for the decoupled Maharashtra MLRC/MTAL/7-12 design-time advisor plugin."""

from pathlib import Path

from property_search_plugin import (
    check_property_spec,
    guide_property_spec,
    register_property_advisor,
)
from symphony_svts.schema import DomainSpec, load_spec

PROPERTY_SEARCH_DIR = Path(__file__).resolve().parents[2] / "property_search"


def test_mlrc_monotonicity_rejects_relaxed_jurisdiction_rule():
    spec = DomainSpec(
        domain="PropertySearch",
        nodes=[
            {
                "id": "Rule_StdMinGuntha",
                "type": "Rule",
                "field": "rural_area_gunthas",
                "op": ">=",
                "min": 10.0,
            },
            {
                "id": "Rule_LocalOverride",
                "type": "Rule",
                "tightens": "Rule_StdMinGuntha",
                "field": "rural_area_gunthas",
                "op": ">=",
                "min": 5.0,
            },
        ],
        edges=[],
    )
    errs = check_property_spec(spec)
    assert any("monotonic" in e.lower() or "tightens" in e.lower() for e in errs)


def test_mlrc_monotonicity_accepts_tightened_jurisdiction_rule():
    spec = DomainSpec(
        domain="PropertySearch",
        nodes=[
            {
                "id": "Rule_StdMinGuntha",
                "type": "Rule",
                "field": "rural_area_gunthas",
                "op": ">=",
                "min": 10.0,
            },
            {
                "id": "Rule_LocalOverride",
                "type": "Rule",
                "tightens": "Rule_StdMinGuntha",
                "field": "rural_area_gunthas",
                "op": ">=",
                "min": 12.0,
            },
        ],
        edges=[],
    )
    assert check_property_spec(spec) == []


def test_offline_property_search_spec_runs_cleanly():
    spec = load_spec(str(PROPERTY_SEARCH_DIR), domain="PropertySearch")
    missing_corpus = PROPERTY_SEARCH_DIR / "does_not_exist_snapshot.json"
    errs = check_property_spec(spec, corpus_path=missing_corpus)
    assert errs == []
    hints = guide_property_spec(spec)
    assert isinstance(hints, list)


def test_registration_sla_max_monotonicity():
    spec = DomainSpec(
        domain="PropertySearch",
        nodes=[
            {
                "id": "Rule_StdRegSLA",
                "type": "Rule",
                "field": "months_since_deed_execution",
                "op": "<=",
                "max": 4,
            },
            {
                "id": "Rule_RelaxedRegSLA",
                "type": "Rule",
                "tightens": "Rule_StdRegSLA",
                "field": "months_since_deed_execution",
                "op": "<=",
                "max": 6,
            },
            {
                "id": "Rule_TighterRegSLA",
                "type": "Rule",
                "tightens": "Rule_StdRegSLA",
                "field": "months_since_deed_execution",
                "op": "<=",
                "max": 3,
            },
        ],
        edges=[],
    )
    errs = check_property_spec(spec)
    assert len(errs) == 1
    assert "Rule_RelaxedRegSLA" in errs[0]
    assert "monotonic" in errs[0].lower()


def test_register_property_advisor_interface():
    advisor = register_property_advisor()
    spec = DomainSpec(
        domain="PropertySearch",
        nodes=[
            {
                "id": "Rule_Urban",
                "type": "Rule",
                "field": "urban_area_gunthas",
                "op": ">=",
                "min": "1.0",
            },
            {
                "id": "Rule_Notice",
                "type": "Rule",
                "field": "public_notice_days_elapsed",
                "op": ">=",
                "min": 15,
            },
        ],
        edges=[],
    )
    assert advisor.name == "property_search"
    assert advisor.check(spec) == []
    assert isinstance(advisor.guide(spec), list)
