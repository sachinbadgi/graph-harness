"""Domain-layer validation of version-controlled BIAN, FINOS-CDM, and ACTUS artifacts."""

import importlib.util
import json
from pathlib import Path
import pytest
import yaml

from symphony_svts.finance.actus import ActusEventType, ContractPerformance
from symphony_svts.finance.bian import parse_bian_openapi
from symphony_svts.finance.cdm import load_cdm_schedule_spec
from symphony_svts.finance.dispatcher import FinancialStandardDispatcher, StandardType
from symphony_svts.finance.fibo import load_fibo_directory, parse_fibo_rdf, validate_fibo_ref

ROOT = Path(__file__).resolve().parent.parent
BIAN_FILES = sorted([*ROOT.glob("standards/bian/*.yaml"), *ROOT.glob("standards/corporate_credit/bian_*.yaml"), *ROOT.glob("examples/*/bian_*.yml")])
CDM_SCHEDULES = sorted([*ROOT.glob("standards/cdm/eligible-collateral-schedule-*.json"), *ROOT.glob("standards/corporate_credit/cdm_*.json"), *ROOT.glob("examples/*/cdm_eligible_collateral.json")])
ACTUS_JSONS = sorted([*ROOT.glob("standards/actus/*.json"), *ROOT.glob("standards/corporate_credit/actus_*.json")])
FIBO_RDFS = sorted(ROOT.glob("standards/fibo/*.rdf"))


@pytest.mark.parametrize("bian_path", BIAN_FILES, ids=lambda p: str(p.relative_to(ROOT)))
def test_bian_artifacts_are_valid_openapi(bian_path: Path):
    """Every version-controlled BIAN YAML must be valid OpenAPI 3.x and parse via finance.bian."""
    data = yaml.safe_load(bian_path.read_text(encoding="utf-8"))
    assert str(data.get("openapi", "")).startswith("3."), f"{bian_path}: missing OpenAPI 3.x header"
    assert data.get("info", {}).get("version"), f"{bian_path}: missing info.version"
    assert data.get("paths"), f"{bian_path}: missing paths"

    domain = parse_bian_openapi(bian_path)
    assert domain.operations, f"{bian_path}: parse_bian_openapi returned 0 operations"

    if importlib.util.find_spec("openapi_spec_validator"):
        from openapi_spec_validator import validate

        validate(data)


@pytest.mark.parametrize("cdm_path", CDM_SCHEDULES, ids=lambda p: str(p.relative_to(ROOT)))
def test_cdm_collateral_schedules_are_valid(cdm_path: Path):
    """Every version-controlled CDM collateral schedule must match CDM v7 structure and load in finance.cdm."""
    raw = json.loads(cdm_path.read_text(encoding="utf-8"))
    spec = raw.get("eligibleCollateralSpecification", raw)
    assert spec.get("@model") == "cdm" or "eligibleCollateralSpecification" in raw, f"{cdm_path}: missing CDM envelope"
    assert spec.get("criteria"), f"{cdm_path}: missing criteria"

    loaded_spec = load_cdm_schedule_spec(str(cdm_path))
    assert loaded_spec.nodes, f"{cdm_path}: load_cdm_schedule_spec returned 0 nodes"

    if importlib.util.find_spec("cdm"):
        from cdm.product.collateral.EligibleCollateralSpecification import EligibleCollateralSpecification

        EligibleCollateralSpecification.model_validate(spec)


@pytest.mark.parametrize("actus_path", ACTUS_JSONS, ids=lambda p: str(p.relative_to(ROOT)))
def test_actus_dictionaries_are_valid_json(actus_path: Path):
    """Every version-controlled ACTUS dictionary JSON must parse cleanly."""
    data = json.loads(actus_path.read_text(encoding="utf-8"))
    assert isinstance(data, dict) and data, f"{actus_path}: empty or non-object JSON"


def test_actus_adapter_enums_align_with_versioned_dictionary():
    """Verify finance.actus state and event enums align with standards/actus/ dictionaries."""
    states_data = json.loads((ROOT / "standards/actus/actus-dictionary-states.json").read_text(encoding="utf-8"))
    events_data = json.loads((ROOT / "standards/actus/actus-dictionary-event.json").read_text(encoding="utf-8"))
    taxonomy_data = json.loads((ROOT / "standards/actus/actus-dictionary-taxonomy.json").read_text(encoding="utf-8"))

    dict_perf = {
        v.get("acronym")
        for v in states_data.get("states", {}).get("contractPerformance", {}).get("allowedValues", [])
    }
    dict_events = {e.get("acronym") for e in events_data.get("event", {}).get("eventType", {}).get("allowedValues", [])}
    dict_taxonomy = {v.get("acronym") for v in taxonomy_data.get("taxonomy", {}).values()}

    for contract_type in ("PAM", "CLM"):
        assert contract_type in dict_taxonomy
    for perf in ContractPerformance:
        assert perf.value in dict_perf, f"ContractPerformance.{perf.name} ({perf.value}) missing from dictionary"
    for ev in ActusEventType:
        assert ev.value in dict_events, f"ActusEventType.{ev.name} ({ev.value}) missing from dictionary"


@pytest.mark.parametrize("fibo_path", FIBO_RDFS, ids=lambda p: str(p.relative_to(ROOT)))
def test_fibo_rdf_artifacts_parse_cleanly(fibo_path: Path):
    """Every version-controlled FIBO RDF file must parse into classes/relations."""
    idx = parse_fibo_rdf(fibo_path)
    assert idx.classes, f"{fibo_path}: expected at least 1 OWL class"


def test_fibo_corporate_lending_terms_and_dispatcher():
    """Verify standards/fibo/ exposes key lending terms and dispatcher routes standard=FIBO."""
    idx = load_fibo_directory(ROOT / "standards/fibo")
    for ref in ("LoanApplications.rdf#hasRequestedAmount", "Loans.rdf#CollateralizedLoan", "Guaranty.rdf#hasGuarantor"):
        assert validate_fibo_ref(ref, idx), f"Missing FIBO term: {ref}"
    assert validate_fibo_ref("hasGuarantor", idx)
    assert not validate_fibo_ref("Loans.rdf#hasGuarantor", idx)
    assert not validate_fibo_ref("Guaranty.rdf#NonExistentTerm", idx)
    assert idx.is_subclass_of("CollateralizedLoan", "SecuredLoan")
    assert idx.is_subclass_of("CollateralizedLoan", "Loan")
    assert not idx.is_subclass_of("Loan", "CollateralizedLoan")
    assert FinancialStandardDispatcher().route_node({"id": "R1", "standard": "FIBO"}) == StandardType.FIBO


def test_lint_spec_directory_validates_fibo_standard_ref(tmp_path: Path):
    """lint_spec_directory must flag invalid standard_ref values against standards/fibo/."""
    from symphony_svts.tooling.lint import lint_spec_directory

    what_file = tmp_path / "what_fibo.yaml"
    what_file.write_text(
        yaml.safe_dump(
            {
                "domain": "fibo_lint_test",
                "nodes": [
                    {
                        "id": "ValidRef",
                        "type": "Requirement",
                        "standard": "FIBO",
                        "standard_ref": "Loans.rdf#CollateralizedLoan",
                    },
                    {
                        "id": "BadRef",
                        "type": "Requirement",
                        "standard": "FIBO",
                        "standard_ref": "Guaranty.rdf#NonExistentTerm",
                    },
                ],
                "edges": [],
                "bindings": [],
            }
        ),
        encoding="utf-8",
    )

    errors = lint_spec_directory(str(tmp_path))
    assert any("Guaranty.rdf#NonExistentTerm" in err for err in errors)
    assert not any("Loans.rdf#CollateralizedLoan" in err for err in errors)
