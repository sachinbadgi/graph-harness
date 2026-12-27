"""Red-Green TDD suite covering What, How, When, and Code-How for property_search_app."""

from __future__ import annotations

import json
import sys
from pathlib import Path

import pytest
import yaml

from symphony_svts.codegen import compile_spec
from symphony_svts.schema import DomainSpec
from symphony_svts.tooling.lint import validate_code_how

REPO_ROOT = Path(__file__).resolve().parent.parent
APP_ROOT = REPO_ROOT / "property_search_app"
SPEC_DIR = REPO_ROOT / "examples" / "property_search"
CODE_HOW_YAML = REPO_ROOT / "build" / "eog_design" / "property_search" / "code_how_design.yaml"


def test_what_how_when_specs_compile_and_link_karaka_kg() -> None:
    spec, skeletons, roles = compile_spec(str(SPEC_DIR))
    assert "PRIMARY_BUYER" in roles
    assert "LEGAL_ADVOCATE" in roles
    what_raw = yaml.safe_load((SPEC_DIR / "what.yaml").read_text(encoding="utf-8"))
    kg = json.loads(Path(what_raw["domain_kg_ref"]).read_text(encoding="utf-8"))
    assert len(kg["nodes"]) == 286
    assert len(kg["edges"]) == 285


def test_code_how_all_arch_modules_exist_and_pass_lint() -> None:
    raw = yaml.safe_load(CODE_HOW_YAML.read_text(encoding="utf-8"))
    for node in raw["nodes"]:
        if node.get("type") == "ArchModule" and "file" in node:
            assert (APP_ROOT / node["file"]).exists(), f"Missing ArchModule file: {node['file']}"

    # Validate Code-How TechStackGuard, DesignPatternCheck, StructuralBudget, and IMPORTS DAG
    spec = DomainSpec(domain=raw["domain"], nodes=raw["nodes"], edges=raw.get("edges", []))
    errors = validate_code_how(spec, APP_ROOT)
    assert errors == [], f"Code-How validation errors: {errors}"


def test_backend_search_and_diligence_service_and_when_rules() -> None:
    sys.path.insert(0, str(APP_ROOT))
    from backend.schemas.parcel_schema import ParcelSearchQuery, ParcelCandidate
    from backend.schemas.config_schema import EngineConfig
    from backend.services.title_rule_engine import TitleRuleEngine
    from backend.controllers.search_controller import SearchController
    from backend.controllers.diligence_controller import DiligenceController

    cfg = EngineConfig(buyer_citizenship="NRI", buyer_status="NON_AGRICULTURIST", budget_lakhs=50.0, max_detour_km=15.0)
    engine = TitleRuleEngine()
    nri_res = engine.evaluate_parcel(
        ParcelCandidate(parcel_id="P1", taluka="Walwa", area_gunthas=60.0, quoted_lakhs=40.0, zone="RURAL_AGRI"),
        cfg,
    )
    assert nri_res.eligible is False
    assert "ERR_FEMA_NRI_R" in nri_res.vetoes

    # When cutover: rural < 10 gunthas rejected; urban >= 1 guntha allowed
    res_cfg = EngineConfig(buyer_citizenship="RESIDENT_INDIAN", buyer_status="JOINT_WITH_MOTHER_FARMER_CERT")
    rural_frag = engine.evaluate_parcel(
        ParcelCandidate(parcel_id="P2", taluka="Karad", area_gunthas=8.0, quoted_lakhs=18.0, zone="RURAL_AGRI", as_of="2026-06-01"),
        res_cfg,
    )
    assert rural_frag.eligible is False
    assert "BADHA_FRAGMENTATION" in rural_frag.vetoes

    urban_ok = engine.evaluate_parcel(
        ParcelCandidate(parcel_id="P3", taluka="Miraj", area_gunthas=2.0, quoted_lakhs=25.0, zone="URBAN_PLANNING", as_of="2026-06-01"),
        res_cfg,
    )
    assert urban_ok.eligible is True

    # Controller flow
    sc = SearchController()
    out = sc.search(ParcelSearchQuery(corridor="Pune-Sangli", min_acres=1.0, max_acres=2.0, max_budget_lakhs=50.0))
    assert out["status"] == 200
    assert len(out["candidates"]) >= 1

    dc = DiligenceController()
    dil = dc.get_diligence(out["candidates"][0]["parcel_id"], role="LEGAL_ADVOCATE")
    assert dil["status"] == 200
    blocked = dc.get_diligence(out["candidates"][0]["parcel_id"], role="BROKER_PARTNER")
    assert blocked["status"] == 403
