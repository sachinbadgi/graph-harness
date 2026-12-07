"""Standards adapter for Corporate Facility Management (BIAN + FINOS/ISDA CDM)."""
from __future__ import annotations

import json
import re
from decimal import Decimal
from pathlib import Path
from typing import Any, Dict, List, Tuple

import yaml
from symphony_svts.finance.cdm import AssetClass, CollateralAsset, HaircutMatrix

_RATING_ORDER = {
    "AAA": 10, "AA+": 9, "AA": 8, "AA-": 7,
    "A+": 6, "A": 5, "A-": 4,
    "BBB+": 3, "BBB": 2, "BBB-": 1,
    "BB": 0, "B": -1, "CCC": -2, "D": -3,
}

_ASSET_CLASS_MAP = {
    "CASH": AssetClass.CASH,
    "SOVEREIGNBOND": AssetClass.SOVEREIGN_BOND,
    "SOVEREIGN_BOND": AssetClass.SOVEREIGN_BOND,
    "CORPORATEBOND": AssetClass.CORPORATE_BOND,
    "CORPORATE_BOND": AssetClass.CORPORATE_BOND,
    "COMMERCIALREALESTATE": AssetClass.EQUITY,
    "EQUITY": AssetClass.EQUITY,
}


def extract_cdm_rules(cdm_json_path: Path) -> Dict[str, Any]:
    """Extract eligible asset classes, minimum rating, and haircuts from FINOS CDM JSON."""
    raw = json.loads(cdm_json_path.read_text(encoding="utf-8"))
    spec = raw.get("eligibleCollateralSpecification", raw)
    eligible_classes: List[str] = []
    min_rating = "BBB"
    haircut = 0.04

    for c in spec.get("criteria", []):
        margin_pct = c.get("treatment", {}).get("valuationTreatment", {}).get("marginPercentage")
        if margin_pct is not None and float(margin_pct) >= 1.0:
            haircut = round(max(0.0, 1.0 - (1.0 / float(margin_pct))), 4)
        rating = c.get("creditNotation", {}).get("notation")
        if rating:
            min_rating = rating
        for asset in c.get("asset", []):
            name = asset.get("collateralTaxonomy", {}).get("taxonomyValue", {}).get("name", {}).get("value")
            if name:
                eligible_classes.append(name)

    return {
        "eligible_classes": eligible_classes,
        "min_rating": min_rating,
        "default_haircut": haircut,
    }


def evaluate_collateral_eligibility(
    asset_id: str,
    asset_class: str,
    market_value: float,
    rating: str,
    cdm_json_path: Path,
) -> Tuple[bool, str, float, float]:
    """Validate collateral against CDM rules and compute haircut-adjusted value."""
    rules = extract_cdm_rules(cdm_json_path)
    normalized = asset_class.replace("_", "").upper()
    eligible_norm = {c.replace("_", "").upper() for c in rules["eligible_classes"]}
    if normalized not in eligible_norm or normalized not in _ASSET_CLASS_MAP:
        return False, f"Ineligible asset class: {asset_class}", 0.0, 0.0

    min_rank = _RATING_ORDER.get(rules["min_rating"].upper(), 2)
    actual_rank = _RATING_ORDER.get(rating.upper(), -99)
    if actual_rank < min_rank:
        return False, f"Rating {rating} below CDM minimum {rules['min_rating']}", 0.0, 0.0

    cdm_class = _ASSET_CLASS_MAP[normalized]
    haircut_matrix = HaircutMatrix()
    asset = CollateralAsset(
        asset_id=asset_id,
        asset_class=cdm_class,
        currency="USD",
        market_value=Decimal(str(market_value)),
        credit_rating=rating.upper(),
    )
    haircut_pct = float(haircut_matrix.get_haircut(asset))
    haircut_value = round(float(asset.market_value) * (1.0 - haircut_pct), 2)
    return True, "ELIGIBLE", haircut_pct, haircut_value


def validate_bian_facility(payload: Dict[str, Any], bian_yaml_path: Path) -> Tuple[bool, str]:
    """Validate facility payload against BIAN CreditFacilityRecord schema constraints."""
    data = yaml.safe_load(bian_yaml_path.read_text(encoding="utf-8")) or {}
    props = data.get("components", {}).get("schemas", {}).get("CreditFacilityRecord", {}).get("properties", {})
    fac_id = str(payload.get("facility_id", "")).strip()
    cust_id = str(payload.get("customer_id", "")).strip()
    pat = props.get("FacilityIdentification", {}).get("pattern", r"^[A-Z0-9-]+$")
    if not fac_id or not re.match(pat, fac_id):
        return False, f"facility_id must match BIAN pattern {pat}"
    if len(cust_id) < 2:
        return False, "customer_id is required"
    return True, "OK"
