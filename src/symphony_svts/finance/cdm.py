"""FINOS Common Domain Model (CDM) Collateral Engine.

Implements standardized collateral eligibility schedules, rating-based haircut matrices,
mark-to-market net valuation, and margin deficit calculations.
"""

from dataclasses import dataclass
from decimal import Decimal, ROUND_HALF_UP
from enum import Enum
from typing import List, Optional, Set

from symphony_svts.finance._constants import CENT, PERCENT_4DEC

RATING_TIERS = {
    "AAA": 10,
    "AA": 9,
    "A": 8,
    "BBB": 7,
    "BB": 6,
    "B": 5,
    "CCC": 4,
    "CC": 3,
    "C": 2,
    "D": 1,
}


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
    ):
        self.schedule_id = schedule_id
        self.allowed_asset_classes = allowed_asset_classes
        self.allowed_currencies = {c.upper() for c in allowed_currencies}
        self.min_credit_rating = min_credit_rating.upper() if min_credit_rating else None

    def is_eligible(self, asset: CollateralAsset) -> bool:
        """Evaluate if an asset satisfies all eligibility criteria."""
        if asset.asset_class not in self.allowed_asset_classes or asset.currency.upper() not in self.allowed_currencies:
            return False

        if self.min_credit_rating:
            if asset.asset_class in (AssetClass.SOVEREIGN_BOND, AssetClass.CORPORATE_BOND) and not asset.credit_rating:
                return False
            if asset.credit_rating and RATING_TIERS.get(asset.credit_rating.upper(), 0) < RATING_TIERS.get(self.min_credit_rating, 0):
                return False

        return True

    @classmethod
    def from_cdm_json(cls, json_path: str, allowed_currencies: Optional[Set[str]] = None, min_credit_rating: Optional[str] = "BBB") -> "EligibleCollateralSchedule":
        """Build an EligibleCollateralSchedule from a FINOS CDM EligibleCollateralSpecification JSON."""
        import json
        from pathlib import Path
        spec = (json.loads(Path(json_path).read_text(encoding="utf-8"))).get("eligibleCollateralSpecification", {})
        name_map = {"CASH": AssetClass.CASH, "SOVEREIGNBOND": AssetClass.SOVEREIGN_BOND, "CORPORATEBOND": AssetClass.CORPORATE_BOND, "EQUITY": AssetClass.EQUITY}
        crits = spec.get("criteria") or []
        currencies = {str(c).upper() for cr in crits for c in (cr.get("eligibleCurrency") or [])}
        classes = {name_map[k] for cr in crits for a in (cr.get("asset") or []) for k in ["".join(ch for ch in str(((a.get("collateralTaxonomy") or {}).get("taxonomyValue") or {}).get("name", {}).get("value", "")).upper() if ch.isalnum())] if k in name_map}
        return cls(schedule_id=Path(json_path).stem, allowed_asset_classes=classes or {AssetClass.CASH, AssetClass.SOVEREIGN_BOND, AssetClass.CORPORATE_BOND}, allowed_currencies=allowed_currencies or currencies or {"USD", "EUR", "GBP"}, min_credit_rating=min_credit_rating)


class HaircutMatrix:
    """Standard regulatory and ISDA/CDM haircut discount schedule."""

    def get_haircut(self, asset: CollateralAsset, base_currency: str = "USD") -> Decimal:
        """Return the haircut discount percentage for a given asset (0.00 to 1.00)."""
        is_fx = asset.currency.upper() != base_currency.upper()

        if asset.asset_class == AssetClass.CASH:
            return Decimal("0.08") if is_fx else Decimal("0.00")

        if asset.asset_class == AssetClass.SOVEREIGN_BOND:
            maturity = asset.maturity_years if asset.maturity_years is not None else Decimal("5.0")
            if maturity <= Decimal("1.0"):
                base_haircut = Decimal("0.005")  # 0.5%
            elif maturity <= Decimal("5.0"):
                base_haircut = Decimal("0.02")   # 2.0%
            else:
                base_haircut = Decimal("0.04")   # 4.0%
            return (base_haircut + Decimal("0.08")) if is_fx else base_haircut

        if asset.asset_class == AssetClass.CORPORATE_BOND:
            rating_tier = RATING_TIERS.get(asset.credit_rating.upper(), 5) if asset.credit_rating else 5
            base_haircut = Decimal("0.06") if rating_tier >= 7 else Decimal("0.12")
            return (base_haircut + Decimal("0.08")) if is_fx else base_haircut

        if asset.asset_class == AssetClass.EQUITY:
            return Decimal("0.15")  # 15.0% standard main index haircut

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
    ) -> CollateralSummary:
        """Calculate gross and net discounted collateral value across eligible assets."""
        gross = Decimal("0.00")
        net = Decimal("0.00")

        for asset in portfolio:
            if schedule and not schedule.is_eligible(asset):
                continue

            h = self.haircut_matrix.get_haircut(asset, base_currency=base_currency)
            asset_market_val = Decimal(str(asset.market_value))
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
    ) -> MarginCheckResult:
        """Compare net collateral against required threshold, evaluating margin status."""
        summary = self.evaluate_portfolio(portfolio, base_currency=base_currency, schedule=schedule)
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


def load_cdm_schedule_spec(json_path: str) -> "DomainSpec":
    """Ingest a FINOS CDM EligibleCollateralSpecification JSON into a DomainSpec."""
    import json
    from pathlib import Path
    from symphony_svts.schema import DomainSpec

    data, sid = json.loads(Path(json_path).read_text(encoding="utf-8")), Path(json_path).stem
    rules = data.get("criteria", [])
    nodes = [{"id": sid, "type": "ReferenceData", "standard": "FINOS_CDM", "version": data.get("@version", "")}] + [
        {"id": f"{sid}_rule_{i}", "type": "EligibilityRule", "margin_percentage": c.get("treatment", {}).get("valuationTreatment", {}).get("marginPercentage"), "concentration_limits": c.get("treatment", {}).get("concentrationLimit", [])}
        for i, c in enumerate(rules, 1)
    ]
    edges = [{"source": sid, "target": f"{sid}_rule_{i}", "relation": "DEFINES_RULE"} for i in range(1, len(rules) + 1)]
    bindings = [{"what_id": sid, "how_targets": [f"{sid}_rule_{i}" for i in range(1, len(rules) + 1)], "channel": "api", "policy": "any_how"}] if rules else []
    return DomainSpec(domain=f"CDM_{sid}", nodes=nodes, edges=edges, bindings=bindings)
