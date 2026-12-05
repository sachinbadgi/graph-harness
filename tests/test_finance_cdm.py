"""FINOS CDM Collateral Valuation & Haircut Engine Tests.

Tests the standardized collateral eligibility, haircut matrix discounts,
mark-to-market valuation, and margin deficit calculations using exact decimal.Decimal.
"""

from decimal import Decimal
import pytest

from symphony_svts.finance.cdm import (
    AssetClass,
    CollateralAsset,
    EligibleCollateralSchedule,
    HaircutMatrix,
    CdmCollateralEvaluator,
    MarginStatus,
)


def test_cdm_collateral_eligibility():
    """Verify assets are correctly filtered against an Eligible Collateral Schedule."""
    schedule = EligibleCollateralSchedule(
        schedule_id="CSA-COMMERCIAL-2026",
        allowed_asset_classes={AssetClass.CASH, AssetClass.SOVEREIGN_BOND, AssetClass.EQUITY},
        allowed_currencies={"USD", "EUR", "GBP"},
        min_credit_rating="BBB",
    )

    # 1. Eligible US Treasury bond (AAA)
    us_treasury = CollateralAsset(
        asset_id="UST-10Y-001",
        asset_class=AssetClass.SOVEREIGN_BOND,
        currency="USD",
        market_value=Decimal("500000.00"),
        credit_rating="AAA",
        maturity_years=Decimal("10.0"),
    )
    assert schedule.is_eligible(us_treasury) is True

    # 2. Ineligible currency (JPY)
    jpy_bond = CollateralAsset(
        asset_id="JGB-10Y-002",
        asset_class=AssetClass.SOVEREIGN_BOND,
        currency="JPY",
        market_value=Decimal("300000.00"),
        credit_rating="A",
    )
    assert schedule.is_eligible(jpy_bond) is False

    # 3. Sub-investment grade bond (CCC)
    junk_bond = CollateralAsset(
        asset_id="CORP-JUNK-003",
        asset_class=AssetClass.CORPORATE_BOND,
        currency="USD",
        market_value=Decimal("200000.00"),
        credit_rating="CCC",
    )
    assert schedule.is_eligible(junk_bond) is False

    # 4. Unrated sovereign bond rejected, while unrated cash remains eligible
    unrated_bond = CollateralAsset(
        asset_id="UST-UNRATED",
        asset_class=AssetClass.SOVEREIGN_BOND,
        currency="USD",
        market_value=Decimal("100000.00"),
        credit_rating=None,
    )
    assert schedule.is_eligible(unrated_bond) is False

    unrated_cash = CollateralAsset(
        asset_id="CASH-USD-0",
        asset_class=AssetClass.CASH,
        currency="USD",
        market_value=Decimal("100000.00"),
        credit_rating=None,
    )
    assert schedule.is_eligible(unrated_cash) is True


def test_cdm_haircut_matrix_and_net_valuation():
    """Verify haircut discounts are applied deterministically to compute net collateral value."""
    haircuts = HaircutMatrix()
    evaluator = CdmCollateralEvaluator(haircut_matrix=haircuts)

    # Portfolio of 3 pledged collateral assets:
    # Asset 1: $100k USD Cash (0% haircut) -> Net $100,000
    cash = CollateralAsset(
        asset_id="CASH-USD-1",
        asset_class=AssetClass.CASH,
        currency="USD",
        market_value=Decimal("100000.00"),
    )
    # Asset 2: $1,000,000 AAA Sovereign Bond (2% haircut) -> Net $980,000
    treasury = CollateralAsset(
        asset_id="UST-5Y-1",
        asset_class=AssetClass.SOVEREIGN_BOND,
        currency="USD",
        market_value=Decimal("1000000.00"),
        credit_rating="AAA",
        maturity_years=Decimal("5.0"),
    )
    # Asset 3: $500,000 S&P 500 Equities (15% haircut) -> Net $425,000
    equities = CollateralAsset(
        asset_id="EQ-SP500-1",
        asset_class=AssetClass.EQUITY,
        currency="USD",
        market_value=Decimal("500000.00"),
    )

    portfolio = [cash, treasury, equities]
    summary = evaluator.evaluate_portfolio(portfolio, base_currency="USD")

    assert summary.gross_market_value == Decimal("1600000.00")
    # Expected net: 100,000 + 980,000 + 425,000 = 1,505,000.00
    assert summary.net_collateral_value == Decimal("1505000.00")
    assert summary.blended_haircut_percentage == Decimal("0.0594")  # ~5.94% overall haircut


def test_cdm_margin_call_and_deficit_detection():
    """Verify margin calls are triggered when net collateral falls below required coverage."""
    evaluator = CdmCollateralEvaluator()
    portfolio = [
        CollateralAsset(
            asset_id="UST-1",
            asset_class=AssetClass.SOVEREIGN_BOND,
            currency="USD",
            market_value=Decimal("1000000.00"),
            credit_rating="AAA",
            maturity_years=Decimal("5.0"),  # 2% haircut -> Net $980,000
        )
    ]

    # Case A: Required coverage is $900,000 -> Sufficient collateral
    check_a = evaluator.check_margin_coverage(portfolio, required_coverage=Decimal("900000.00"))
    assert check_a.status == MarginStatus.SUFFICIENT
    assert check_a.margin_deficit == Decimal("0.00")
    assert check_a.excess_collateral == Decimal("80000.00")

    # Case B: Required coverage is $1,200,000 -> Deficit of $220,000
    check_b = evaluator.check_margin_coverage(portfolio, required_coverage=Decimal("1200000.00"))
    assert check_b.status == MarginStatus.DEFICIT
    assert check_b.margin_deficit == Decimal("220000.00")
    assert check_b.excess_collateral == Decimal("0.00")


def test_load_cdm_schedule_spec_from_standards():
    """Load official FINOS CDM eligible collateral schedule JSON directly into a DomainSpec."""
    from pathlib import Path
    from symphony_svts.finance.cdm import load_cdm_schedule_spec

    sched_path = Path(__file__).parent.parent / "standards" / "cdm" / "eligible-collateral-schedule-1.json"
    spec = load_cdm_schedule_spec(str(sched_path))
    rules = [n for n in spec.nodes if n["type"] == "EligibilityRule"]
    assert len(rules) >= 1
    assert rules[0]["margin_percentage"] == 1.08
    assert len(rules[0]["concentration_limits"]) >= 1


@pytest.mark.parametrize("count", [0, 1, 2])
@pytest.mark.parametrize("asset_class", [AssetClass.CASH, AssetClass.SOVEREIGN_BOND, AssetClass.CORPORATE_BOND, AssetClass.EQUITY])
@pytest.mark.parametrize("currency", ["USD", "EUR", "GBP"])
def test_cdm_cardinality_and_reference_data_matrix(count: int, asset_class: AssetClass, currency: str):
    """Use pytest.mark.parametrize + Pydantic to verify 0/1/N CollateralAsset multiplicity and reference-data sets."""
    from pydantic import BaseModel, Field

    class PortfolioModel(BaseModel):
        assets: list[CollateralAsset] = Field(min_length=1)

    assets = [
        CollateralAsset(f"A-{i}", asset_class, currency, Decimal("100000.00"), credit_rating="AAA")
        for i in range(count)
    ]
    if count == 0:
        with pytest.raises(Exception):
            PortfolioModel(assets=assets)
    else:
        model = PortfolioModel(assets=assets)
        summary = CdmCollateralEvaluator().evaluate_portfolio(model.assets)
        assert summary.net_collateral_value <= summary.gross_market_value
