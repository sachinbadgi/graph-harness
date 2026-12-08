"""FINOS Common Domain Model (CDM) Collateral Engine.

Implements standardized collateral eligibility schedules, rating-based haircut matrices,
mark-to-market net valuation, and margin deficit calculations.
"""

from dataclasses import dataclass
from decimal import Decimal, ROUND_HALF_UP
from enum import Enum
from typing import Any, Dict, List, Optional, Set

from symphony_svts.finance._constants import CENT, PERCENT_4DEC

RATING_TIERS = {
    "AAA": 22,
    "AA+": 21, "AA1": 21,
    "AA": 20, "AA2": 20,
    "AA-": 19, "AA3": 19,
    "A+": 18, "A1": 18,
    "A": 17, "A2": 17,
    "A-": 16, "A3": 16,
    "BBB+": 15, "BAA1": 15,
    "BBB": 14, "BAA2": 14,
    "BBB-": 13, "BAA3": 13,
    "BB+": 12, "BA1": 12,
    "BB": 11, "BA2": 11,
    "BB-": 10, "BA3": 10,
    "B+": 9, "B1": 9,
    "B": 8, "B2": 8,
    "B-": 7, "B3": 7,
    "CCC+": 6, "CAA1": 6,
    "CCC": 5, "CAA2": 5,
    "CCC-": 4, "CAA3": 4,
    "CC": 3, "CA": 3,
    "C": 2,
    "D": 1,
}


def _rating_rank(rating: Optional[str]) -> int:
    """Return numeric rank (1..22) for S&P/Fitch (+/-) and Moody's credit ratings."""
    if not rating:
        return 0
    return RATING_TIERS.get(rating.strip().upper(), 0)


def _extract_notation_str(cn: Any) -> Optional[str]:
    """Extract rating string from a CDM creditNotation dict."""
    if not isinstance(cn, dict):
        return None
    val = cn.get("notation")
    if isinstance(val, dict):
        val = val.get("@data") or val.get("value")
    return str(val).strip() if val else None


def _walk_cdm_criteria(obj: Any, ratings: List[str], asset_hints: Set[str]) -> None:
    """Recursively collect IssuerAgencyRating/creditNotation and AssetType/IssuerType hints."""
    if isinstance(obj, list):
        for item in obj:
            _walk_cdm_criteria(item, ratings, asset_hints)
        return
    if not isinstance(obj, dict):
        return
    if "issuerAgencyRating" in obj and isinstance(obj["issuerAgencyRating"], dict):
        r = _extract_notation_str(obj["issuerAgencyRating"].get("creditNotation"))
        if r:
            ratings.append(r)
    elif "creditNotation" in obj:
        r = _extract_notation_str(obj.get("creditNotation"))
        if r:
            ratings.append(r)
    if obj.get("issuerType") == "SovereignCentralBank":
        asset_hints.add("SOVEREIGN")
    if obj.get("securityType") == "Equity":
        asset_hints.add("EQUITY")
    elif obj.get("securityType") == "Debt":
        asset_hints.add("DEBT")
    elif obj.get("assetType") == "Cash":
        asset_hints.add("CASH")
    for v in obj.values():
        if isinstance(v, (dict, list)):
            _walk_cdm_criteria(v, ratings, asset_hints)


class AssetClass(str, Enum):
    """FINOS CDM Collateral Asset Classes."""
    CASH = "CASH"
    SOVEREIGN_BOND = "SOVEREIGN_BOND"
    CORPORATE_BOND = "CORPORATE_BOND"
    EQUITY = "EQUITY"


class MarginStatus(str, Enum):
    """Collateral Margin Call Status."""
    SUFFICIENT = "SUFFICIENT"
    DEFICIT = "DEFICIT"


@dataclass(frozen=True)
class CollateralAsset:
    """Standardized pledged collateral asset representation."""
    asset_id: str
    asset_class: AssetClass
    currency: str
    market_value: Decimal
    credit_rating: Optional[str] = None
    maturity_years: Optional[Decimal] = None


@dataclass(frozen=True)
class CollateralSummary:
    """Valuation summary for a pledged collateral portfolio."""
    gross_market_value: Decimal
    net_collateral_value: Decimal
    blended_haircut_percentage: Decimal


@dataclass(frozen=True)
class MarginCheckResult:
    """Result of margin coverage evaluation."""
    status: MarginStatus
    net_collateral_value: Decimal
    required_coverage: Decimal
    margin_deficit: Decimal
    excess_collateral: Decimal


class EligibleCollateralSchedule:
    """FINOS CDM Eligible Collateral Schedule specifying acceptance criteria."""

    def __init__(
        self,
        schedule_id: str,
        allowed_asset_classes: Set[AssetClass],
        allowed_currencies: Set[str],
        min_credit_rating: Optional[str] = None,
        margin_percentages: Optional[List[Decimal]] = None,
    ):
        self.schedule_id = schedule_id
        self.allowed_asset_classes = allowed_asset_classes
        self.allowed_currencies = {c.upper() for c in allowed_currencies}
        self.min_credit_rating = min_credit_rating.upper() if min_credit_rating else None
        self.margin_percentages: List[Decimal] = list(margin_percentages or [])
        self.margin_percentage: Optional[Decimal] = max(self.margin_percentages) if self.margin_percentages else None

    def is_eligible(self, asset: CollateralAsset) -> bool:
        """Evaluate if an asset satisfies all eligibility criteria."""
        if asset.asset_class not in self.allowed_asset_classes or asset.currency.upper() not in self.allowed_currencies:
            return False

        if self.min_credit_rating:
            if asset.asset_class in (AssetClass.SOVEREIGN_BOND, AssetClass.CORPORATE_BOND) and not asset.credit_rating:
                return False
            if asset.credit_rating and _rating_rank(asset.credit_rating) < _rating_rank(self.min_credit_rating):
                return False

        return True

    @classmethod
    def from_cdm_json(cls, json_path: str, allowed_currencies: Optional[Set[str]] = None, min_credit_rating: Optional[str] = "BBB") -> "EligibleCollateralSchedule":
        """Build an EligibleCollateralSchedule from a FINOS CDM EligibleCollateralSpecification JSON."""
        import json
        from pathlib import Path

        raw = json.loads(Path(json_path).read_text(encoding="utf-8"))
        spec = _unwrap_cdm_spec(raw)
        name_map = {"CASH": AssetClass.CASH, "SOVEREIGNBOND": AssetClass.SOVEREIGN_BOND, "CORPORATEBOND": AssetClass.CORPORATE_BOND, "EQUITY": AssetClass.EQUITY}
        crits = spec.get("criteria") or []
        currencies = {str(c).upper() for cr in crits for c in (cr.get("eligibleCurrency") or [])}
        classes = {name_map[k] for cr in crits for a in (cr.get("asset") or []) for k in ["".join(ch for ch in str(((a.get("collateralTaxonomy") or {}).get("taxonomyValue") or {}).get("name", {}).get("value", "")).upper() if ch.isalnum())] if k in name_map}
        ratings: List[str] = []
        margin_percentages: List[Decimal] = []
        for cr in crits:
            hints: Set[str] = set()
            _walk_cdm_criteria(cr, ratings, hints)
            if "CASH" in hints:
                classes.add(AssetClass.CASH)
            if "EQUITY" in hints:
                classes.add(AssetClass.EQUITY)
            if "DEBT" in hints:
                classes.add(AssetClass.SOVEREIGN_BOND if "SOVEREIGN" in hints else AssetClass.CORPORATE_BOND)
            mp = cr.get("treatment", {}).get("valuationTreatment", {}).get("marginPercentage")
            if mp is not None:
                margin_percentages.append(Decimal(str(mp)))

        valid_ratings = [r for r in ratings if _rating_rank(r) > 0]
        resolved_rating = min(valid_ratings, key=_rating_rank) if valid_ratings else min_credit_rating
        return cls(
            schedule_id=Path(json_path).stem,
            allowed_asset_classes=classes or {AssetClass.CASH, AssetClass.SOVEREIGN_BOND, AssetClass.CORPORATE_BOND},
            allowed_currencies=allowed_currencies or currencies or {"USD", "EUR", "GBP"},
            min_credit_rating=resolved_rating,
            margin_percentages=margin_percentages,
        )


class HaircutMatrix:
    """Standard regulatory and ISDA/CDM haircut discount schedule."""

    def __init__(self, basel_categories: Optional[Dict[str, Decimal]] = None):
        self.basel_categories: Dict[str, Decimal] = dict(basel_categories or {})

    @classmethod
    def from_basel_yaml(cls, yaml_path: str) -> "HaircutMatrix":
        """Load regulatory base haircuts from a Basel III collateral types YAML file."""
        from pathlib import Path
        import yaml

        data = yaml.safe_load(Path(yaml_path).read_text(encoding="utf-8")) or {}
        categories = {
            str(cat["id"]): Decimal(str(cat["base_haircut"]))
            for cat in data.get("categories", [])
            if "id" in cat and "base_haircut" in cat
        }
        return cls(basel_categories=categories)

    def get_haircut(self, asset: CollateralAsset, base_currency: str = "USD") -> Decimal:
        """Return the haircut discount percentage for a given asset (0.00 to 1.00)."""
        is_fx = asset.currency.upper() != base_currency.upper()
        fx_addon = Decimal("0.08") if is_fx else Decimal("0.00")

        if asset.asset_class == AssetClass.CASH:
            base_haircut = self.basel_categories.get("CASH_ON_DEPOSIT", Decimal("0.00"))
            return base_haircut + fx_addon

        if asset.asset_class == AssetClass.SOVEREIGN_BOND:
            if self.basel_categories:
                is_high = _rating_rank(asset.credit_rating) >= _rating_rank("AA-")
                key = "SOVEREIGN_DEBT_HIGH" if is_high else "SOVEREIGN_DEBT_MED"
                base_haircut = self.basel_categories.get(key, Decimal("0.04"))
            else:
                maturity = asset.maturity_years if asset.maturity_years is not None else Decimal("5.0")
                if maturity <= Decimal("1.0"):
                    base_haircut = Decimal("0.005")  # 0.5%
                elif maturity <= Decimal("5.0"):
                    base_haircut = Decimal("0.02")   # 2.0%
                else:
                    base_haircut = Decimal("0.04")   # 4.0%
            return base_haircut + fx_addon

        if asset.asset_class == AssetClass.CORPORATE_BOND:
            is_ig = _rating_rank(asset.credit_rating) >= _rating_rank("BBB-")
            ig_default = self.basel_categories.get("CORPORATE_BOND_IG", Decimal("0.06"))
            base_haircut = ig_default if is_ig else Decimal("0.12")
            return base_haircut + fx_addon

        if asset.asset_class == AssetClass.EQUITY:
            base_haircut = self.basel_categories.get("EQUITY_MAIN_INDEX", Decimal("0.15"))
            return base_haircut + fx_addon

        return Decimal("0.20")  # Default conservative fallback


class CdmCollateralEvaluator:
    """Evaluates collateral portfolios, applying mark-to-market haircuts and margin checks."""

    def __init__(self, haircut_matrix: Optional[HaircutMatrix] = None):
        self.haircut_matrix = haircut_matrix or HaircutMatrix()

    def evaluate_portfolio(
        self,
        portfolio: List[CollateralAsset],
        base_currency: str = "USD",
        schedule: Optional[EligibleCollateralSchedule] = None,
        fx_rates: Optional[Dict[str, Decimal]] = None,
    ) -> CollateralSummary:
        """Calculate gross and net discounted collateral value across eligible assets."""
        gross = Decimal("0.00")
        net = Decimal("0.00")
        normalized_rates = {k.upper(): Decimal(str(v)) for k, v in (fx_rates or {}).items()}
        base_ccy = base_currency.upper()

        for asset in portfolio:
            if schedule and not schedule.is_eligible(asset):
                continue

            asset_ccy = asset.currency.upper()
            if asset_ccy == base_ccy:
                fx_rate = Decimal("1.0")
            elif asset_ccy not in normalized_rates:
                raise ValueError(f"Missing FX rate for {asset_ccy} -> {base_ccy}")
            else:
                fx_rate = normalized_rates[asset_ccy]
            h = self.haircut_matrix.get_haircut(asset, base_currency=base_currency)
            asset_market_val = (Decimal(str(asset.market_value)) * fx_rate).quantize(CENT, rounding=ROUND_HALF_UP)
            asset_net_val = (asset_market_val * (Decimal("1.00") - h)).quantize(CENT, rounding=ROUND_HALF_UP)

            gross += asset_market_val
            net += asset_net_val

        if gross > Decimal("0.00"):
            blended = ((gross - net) / gross).quantize(PERCENT_4DEC, rounding=ROUND_HALF_UP)
        else:
            blended = Decimal("0.0000")

        return CollateralSummary(
            gross_market_value=gross,
            net_collateral_value=net,
            blended_haircut_percentage=blended,
        )

    def check_margin_coverage(
        self,
        portfolio: List[CollateralAsset],
        required_coverage: Decimal,
        base_currency: str = "USD",
        schedule: Optional[EligibleCollateralSchedule] = None,
        fx_rates: Optional[Dict[str, Decimal]] = None,
    ) -> MarginCheckResult:
        """Compare net collateral against required threshold, evaluating margin status."""
        summary = self.evaluate_portfolio(portfolio, base_currency=base_currency, schedule=schedule, fx_rates=fx_rates)
        required = Decimal(str(required_coverage))

        if summary.net_collateral_value >= required:
            return MarginCheckResult(
                status=MarginStatus.SUFFICIENT,
                net_collateral_value=summary.net_collateral_value,
                required_coverage=required,
                margin_deficit=Decimal("0.00"),
                excess_collateral=summary.net_collateral_value - required,
            )
        else:
            return MarginCheckResult(
                status=MarginStatus.DEFICIT,
                net_collateral_value=summary.net_collateral_value,
                required_coverage=required,
                margin_deficit=required - summary.net_collateral_value,
                excess_collateral=Decimal("0.00"),
            )


def _unwrap_cdm_spec(raw: Dict[str, Any]) -> Dict[str, Any]:
    return raw.get("eligibleCollateralSpecification", raw)

def load_cdm_schedule_spec(json_path: str) -> "DomainSpec":
    """Ingest a FINOS CDM EligibleCollateralSpecification JSON into a DomainSpec."""
    import json
    from pathlib import Path
    from symphony_svts.schema import DomainSpec

    data, sid = _unwrap_cdm_spec(json.loads(Path(json_path).read_text(encoding="utf-8"))), Path(json_path).stem
    rules = data.get("criteria", [])
    nodes = [{"id": sid, "type": "ReferenceData", "standard": "FINOS_CDM", "version": data.get("@version", "")}] + [
        {"id": f"{sid}_rule_{i}", "type": "EligibilityRule", "margin_percentage": c.get("treatment", {}).get("valuationTreatment", {}).get("marginPercentage"), "concentration_limits": c.get("treatment", {}).get("concentrationLimit", [])}
        for i, c in enumerate(rules, 1)
    ]
    edges = [{"source": sid, "target": f"{sid}_rule_{i}", "relation": "DEFINES_RULE"} for i in range(1, len(rules) + 1)]
    bindings = [{"what_id": sid, "how_targets": [f"{sid}_rule_{i}" for i in range(1, len(rules) + 1)], "channel": "api", "policy": "any_how"}] if rules else []
    return DomainSpec(domain=f"CDM_{sid}", nodes=nodes, edges=edges, bindings=bindings)
