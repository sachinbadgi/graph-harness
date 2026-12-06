"""Standards adapter & baseline compliance checker for Corporate Credit.

Compares application-level specs (`bian_corporate_loan.yml`, `cdm_eligible_collateral.json`)
against unmodified official baselines in `examples/corporate_credit/standards/`, compiles
BIAN BOM & FINOS CDM rules into runtime structures, and builds canonical ACTUS JSON payloads.
"""
from __future__ import annotations

import json
import os
from decimal import Decimal
from pathlib import Path
from typing import Any, Dict, List, Optional
from urllib import error, request

import yaml
from symphony_svts.finance.cdm import AssetClass, CollateralAsset, HaircutMatrix


def extract_bian_field_rules(bian_yaml_path: Path) -> Dict[str, Dict[str, Any]]:
    """Compile BIAN BOM components.schemas constraints into field-level validation rules."""
    data = yaml.safe_load(bian_yaml_path.read_text(encoding="utf-8")) or {}
    schemas = data.get("components", {}).get("schemas", {})
    facility = schemas.get("CreditFacilityAgreement", {}).get("properties", {})
    loan = schemas.get("LoanAgreement", {}).get("properties", {})
    currency = schemas.get("Currencycode", {}).get("properties", {}).get("Currencycode", {})
    amount = schemas.get("Amount", {}).get("properties", {}).get("AmountValue", {})
    rate = schemas.get("Rate", {}).get("properties", {}).get("RateValue", {})

    return {
        "application_id": {
            "required": "ApplicationIdentification" in schemas.get("CreditFacilityAgreement", {}).get("required", []),
            "pattern": facility.get("ApplicationIdentification", {}).get("pattern", r"^[A-Z0-9-]+$"),
            "minLength": facility.get("ApplicationIdentification", {}).get("minLength", 3),
        },
        "borrower": {
            "required": "BorrowerIdentification" in schemas.get("CreditFacilityAgreement", {}).get("required", []),
            "minLength": facility.get("BorrowerIdentification", {}).get("minLength", 2),
        },
        "requested_amount": {
            "required": "CreditLimitAmount" in schemas.get("CreditFacilityAgreement", {}).get("required", []),
            "minimum": amount.get("minimum", 0.01),
            "exclusiveMinimum": amount.get("exclusiveMinimum", True),
        },
        "max_ltv_covenant": {
            "minimum": loan.get("MaxLtvCovenant", {}).get("minimum", 0.01),
            "maximum": loan.get("MaxLtvCovenant", {}).get("maximum", 1.0),
        },
        "currency": {
            "pattern": currency.get("pattern", r"^[A-Z]{3}$"),
        },
        "interest_rate": {
            "minimum": rate.get("minimum", 0.0),
            "maximum": rate.get("maximum", 1.0),
        },
    }


def extract_cdm_rules(cdm_json_path: Path) -> Dict[str, Any]:
    """Extract FINOS CDM valuationTreatment, concentrationLimit, and rating rules."""
    raw = json.loads(cdm_json_path.read_text(encoding="utf-8"))
    spec = raw.get("eligibleCollateralSpecification", raw)
    criteria = spec.get("criteria", [])
    haircuts_by_class: Dict[str, float] = {}
    concentration_limits: List[Dict[str, Any]] = []
    min_rating = "BBB"

    for c in criteria:
        treatment = c.get("treatment", {})
        margin_pct = treatment.get("valuationTreatment", {}).get("marginPercentage")
        for cl in treatment.get("concentrationLimit", []):
            concentration_limits.append(
                {
                    "type": cl.get("concentrationLimitCriteria", {}).get("concentrationLimitType", "Issuer"),
                    "upper_bound": cl.get("percentageLimit", {}).get("upperBound", {}).get("number", 1.0),
                }
            )
        rating = c.get("creditNotation", {}).get("notation")
        if rating:
            min_rating = rating
        for asset in c.get("asset", []):
            name = asset.get("collateralTaxonomy", {}).get("taxonomyValue", {}).get("name", {}).get("value")
            if name and margin_pct is not None:
                # CDM marginPercentage (e.g. 1.02 or 1.08) -> haircut = 1 - (1 / marginPercentage) or explicit haircut
                haircut = round(max(0.0, 1.0 - (1.0 / float(margin_pct))) if float(margin_pct) >= 1.0 else float(margin_pct), 4)
                haircuts_by_class[name] = haircut

    return {
        "haircuts_by_class": haircuts_by_class,
        "concentration_limits": concentration_limits,
        "min_credit_rating": min_rating,
    }


def check_standard_compliance(spec_dir: Path) -> Dict[str, Any]:
    """Compare application-specific BIAN/CDM/ACTUS artifacts against standards/ baselines."""
    standards_dir = spec_dir.parent.parent / "standards" / spec_dir.name
    drift_items: List[str] = []

    # 1. BIAN v14.0.0 baseline check
    bian_base_path = standards_dir / "bian_CorporateLoan_v14.yaml"
    bian_app_path = spec_dir / "bian_corporate_loan.yml"
    if bian_base_path.exists() and bian_app_path.exists():
        bian_base = yaml.safe_load(bian_base_path.read_text(encoding="utf-8")) or {}
        bian_app = yaml.safe_load(bian_app_path.read_text(encoding="utf-8")) or {}
        base_ver = str(bian_base.get("info", {}).get("version", ""))
        app_ver = str(bian_app.get("info", {}).get("version", ""))
        if base_ver and app_ver != base_ver:
            drift_items.append(f"BIAN version mismatch: app={app_ver} vs baseline={base_ver}")
        base_schemas = set(bian_base.get("components", {}).get("schemas", {}).keys())
        app_schemas = set(bian_app.get("components", {}).get("schemas", {}).keys())
        for req_schema in ("Amount", "Currencycode", "Rate"):
            if req_schema in base_schemas and req_schema not in app_schemas:
                drift_items.append(f"BIAN BOM schema missing in app spec: {req_schema}")
    else:
        drift_items.append("BIAN baseline or app YAML missing")

    # 2. FINOS CDM baseline check
    cdm_base_path = standards_dir / "cdm_eligible_collateral_sample.json"
    cdm_app_path = spec_dir / "cdm_eligible_collateral.json"
    if cdm_base_path.exists() and cdm_app_path.exists():
        cdm_app = json.loads(cdm_app_path.read_text(encoding="utf-8"))
        spec = cdm_app.get("eligibleCollateralSpecification", cdm_app)
        criteria = spec.get("criteria", [])
        if not criteria or not any("treatment" in c for c in criteria):
            drift_items.append("CDM criteria missing treatment.valuationTreatment rules")
    else:
        drift_items.append("CDM baseline or app JSON missing")

    # 3. ACTUS v1.4 dictionary check
    actus_base_path = standards_dir / "actus_dictionary_v1.4.json"
    if actus_base_path.exists():
        actus_dict = json.loads(actus_base_path.read_text(encoding="utf-8"))
        taxonomy_acronyms = {v.get("acronym") for v in actus_dict.get("taxonomy", {}).values()}
        event_acronyms = {e.get("acronym") for e in actus_dict.get("event", {}).get("eventType", {}).get("allowedValues", [])}
        for ct in ("PAM", "CLM"):
            if ct not in taxonomy_acronyms:
                drift_items.append(f"ACTUS contractType {ct} missing in dictionary")
        for ev in ("IED", "IP", "RR", "MD"):
            if ev not in event_acronyms:
                drift_items.append(f"ACTUS eventType {ev} missing in dictionary")
    else:
        drift_items.append("ACTUS v1.4 dictionary baseline missing")

    return {
        "compliant": len(drift_items) == 0,
        "drift_count": len(drift_items),
        "drift_items": drift_items,
        "baselines_present": standards_dir.exists(),
    }


def build_actus_contract_payload(
    contract_type: str,
    contract_id: str,
    notional_principal: float,
    nominal_interest_rate: float,
    currency: str = "USD",
    initial_exchange_date: str = "2026-01-01T00:00:00",
    maturity_date: str = "2027-01-01T00:00:00",
) -> Dict[str, Any]:
    """Build a canonical ACTUS v1.4 JSON contract term sheet for PAM or CLM."""
    return {
        "contractType": contract_type,
        "contractID": contract_id,
        "contractRole": "RPA",
        "statusDate": initial_exchange_date,
        "contractDealDate": initial_exchange_date,
        "initialExchangeDate": initial_exchange_date,
        "maturityDate": maturity_date,
        "currency": currency,
        "notionalPrincipal": notional_principal,
        "nominalInterestRate": nominal_interest_rate,
        "dayCountConvention": "30E360",
    }


def generate_actus_schedule_with_adapter(payload: Dict[str, Any]) -> Optional[List[Dict[str, Any]]]:
    """Optionally delegate ACTUS schedule generation to ACTUS Reference Server if ACTUS_SERVER_URL is set."""
    server_url = os.environ.get("ACTUS_SERVER_URL", "").strip()
    if not server_url:
        return None
    req = request.Request(
        f"{server_url.rstrip('/')}/actus/generateEventSchedule",
        data=json.dumps([payload]).encode("utf-8"),
        headers={"Content-Type": "application/json"},
        method="POST",
    )
    try:
        with request.urlopen(req, timeout=2.0) as resp:
            if resp.status == 200:
                return json.loads(resp.read().decode("utf-8"))
    except (error.URLError, TimeoutError, ValueError):
        return None
    return None


_CDM_CLASS_MAP = {
    "Cash": AssetClass.CASH,
    "SovereignBond": AssetClass.SOVEREIGN_BOND,
    "CorporateBond": AssetClass.CORPORATE_BOND,
    "Equity": AssetClass.EQUITY,
}


class CdmJsonHaircutMatrix(HaircutMatrix):
    """HaircutMatrix backed by valuationTreatment.marginPercentage from FINOS CDM JSON."""

    def __init__(self, cdm_json_path: Path) -> None:
        rules = extract_cdm_rules(cdm_json_path)
        self.cdm_haircuts: Dict[AssetClass, Decimal] = {
            _CDM_CLASS_MAP[name]: Decimal(str(val))
            for name, val in rules.get("haircuts_by_class", {}).items()
            if name in _CDM_CLASS_MAP
        }
        self.concentration_limits = rules.get("concentration_limits", [])

    def get_haircut(self, asset: CollateralAsset, base_currency: str = "USD") -> Decimal:
        """Apply CDM JSON haircut when defined, preserving FX add-on for non-base currencies."""
        if asset.asset_class in self.cdm_haircuts:
            base = self.cdm_haircuts[asset.asset_class]
            is_fx = asset.currency.upper() != base_currency.upper()
            return (base + Decimal("0.08")) if is_fx else base
        return super().get_haircut(asset, base_currency=base_currency)


def check_concentration_limits(
    portfolio: List[CollateralAsset], cdm_rules: Dict[str, Any]
) -> List[Dict[str, Any]]:
    """Check multi-asset portfolio against CDM concentrationLimit upperBound rules."""
    if len(portfolio) <= 1:
        return []
    total = sum(Decimal(str(a.market_value)) for a in portfolio)
    if total <= 0:
        return []
    breaches: List[Dict[str, Any]] = []
    for limit in cdm_rules.get("concentration_limits", []):
        bound = Decimal(str(limit.get("upper_bound", 1.0)))
        for asset in portfolio:
            share = Decimal(str(asset.market_value)) / total
            if share > bound:
                breaches.append(
                    {
                        "asset_id": asset.asset_id,
                        "limit_type": limit.get("type", "Issuer"),
                        "share": round(float(share), 4),
                        "upper_bound": float(bound),
                    }
                )
    return breaches
