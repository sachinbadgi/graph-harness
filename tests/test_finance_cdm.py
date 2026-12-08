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
        summary = CdmCollateralEvaluator().evaluate_portfolio(
            model.assets,
            fx_rates={"EUR": Decimal("1.10"), "GBP": Decimal("1.25")},
        )
        assert summary.net_collateral_value <= summary.gross_market_value


def test_cdm_equity_fx_haircut_addon():
    """Verify HaircutMatrix.get_haircut applies +0.08 FX haircut add-on to non-base-currency equities."""
    haircuts = HaircutMatrix()
    usd_eq = CollateralAsset("EQ-USD", AssetClass.EQUITY, "USD", Decimal("100000.00"))
    eur_eq = CollateralAsset("EQ-EUR", AssetClass.EQUITY, "EUR", Decimal("100000.00"))

    assert haircuts.get_haircut(usd_eq, base_currency="USD") == Decimal("0.15")
    assert haircuts.get_haircut(eur_eq, base_currency="USD") == Decimal("0.23")


def test_cdm_rating_modifiers_and_moodys_equivalents():
    """Verify S&P/Fitch +/- modifiers and Moody's equivalents work in eligibility and haircuts."""
    schedule = EligibleCollateralSchedule(
        schedule_id="RATING-MOD-TEST",
        allowed_asset_classes={AssetClass.CORPORATE_BOND, AssetClass.SOVEREIGN_BOND},
        allowed_currencies={"USD"},
        min_credit_rating="BBB",
    )
    haircuts = HaircutMatrix()

    # S&P/Fitch +/- modifiers
    aa_plus = CollateralAsset("B-AA+", AssetClass.CORPORATE_BOND, "USD", Decimal("100000.00"), credit_rating="AA+")
    bbb_minus = CollateralAsset("B-BBB-", AssetClass.CORPORATE_BOND, "USD", Decimal("100000.00"), credit_rating="BBB-")
    assert schedule.is_eligible(aa_plus) is True
    assert schedule.is_eligible(bbb_minus) is False  # BBB- < BBB

    # Moody's equivalents: Aa1 (== AA+), Baa2 (== BBB), Ba1 (== BB+)
    aa1 = CollateralAsset("B-Aa1", AssetClass.CORPORATE_BOND, "USD", Decimal("100000.00"), credit_rating="Aa1")
    baa2 = CollateralAsset("B-Baa2", AssetClass.CORPORATE_BOND, "USD", Decimal("100000.00"), credit_rating="Baa2")
    ba1 = CollateralAsset("B-Ba1", AssetClass.CORPORATE_BOND, "USD", Decimal("100000.00"), credit_rating="Ba1")
    assert schedule.is_eligible(aa1) is True
    assert schedule.is_eligible(baa2) is True
    assert schedule.is_eligible(ba1) is False

    # HaircutMatrix: BBB- and Baa2 are investment grade (6%), Ba1 is sub-IG (12%)
    assert haircuts.get_haircut(bbb_minus) == Decimal("0.06")
    assert haircuts.get_haircut(baa2) == Decimal("0.06")
    assert haircuts.get_haircut(ba1) == Decimal("0.12")


def test_cdm_from_cdm_json_extracts_issuer_agency_rating_and_margin_percentage():
    """Verify EligibleCollateralSchedule.from_cdm_json extracts IssuerAgencyRating and marginPercentage."""
    from pathlib import Path

    sched_path = Path(__file__).parent.parent / "standards" / "cdm" / "eligible-collateral-schedule-1.json"
    schedule = EligibleCollateralSchedule.from_cdm_json(str(sched_path))

    # standards/cdm/eligible-collateral-schedule-1.json has IssuerAgencyRating AAA and AA-
    assert schedule.min_credit_rating == "AA-"
    assert schedule.margin_percentage == Decimal("1.08")
    assert AssetClass.EQUITY in schedule.allowed_asset_classes
    assert AssetClass.SOVEREIGN_BOND in schedule.allowed_asset_classes

    # Fallback to min_credit_rating arg when no IssuerAgencyRating in JSON
    corp_path = Path(__file__).parent.parent / "examples" / "corporate_credit" / "cdm_eligible_collateral.json"
    corp_schedule = EligibleCollateralSchedule.from_cdm_json(str(corp_path), min_credit_rating="A-")
    assert corp_schedule.margin_percentage == Decimal("1.04")
    # cdm_eligible_collateral.json has creditNotation.notation = "BBB"
    assert corp_schedule.min_credit_rating == "BBB"


def test_cdm_evaluator_fx_rates_conversion():
    """Verify CdmCollateralEvaluator.evaluate_portfolio converts non-base-currency market_value via fx_rates."""
    evaluator = CdmCollateralEvaluator()
    eur_cash = CollateralAsset("CASH-EUR", AssetClass.CASH, "EUR", Decimal("100000.00"))
    usd_cash = CollateralAsset("CASH-USD", AssetClass.CASH, "USD", Decimal("50000.00"))

    # Explicit 1:1 FX rate for EUR -> USD
    summary_unit_fx = evaluator.evaluate_portfolio(
        [eur_cash, usd_cash],
        base_currency="USD",
        fx_rates={"EUR": Decimal("1.0")},
    )
    assert summary_unit_fx.gross_market_value == Decimal("150000.00")
    # EUR cash gets 8% FX haircut -> 92,000 + 50,000 = 142,000
    assert summary_unit_fx.net_collateral_value == Decimal("142000.00")

    # With fx_rates={"EUR": Decimal("1.10")}: 100,000 EUR = 110,000 USD -> gross 160,000
    # Net: 110,000 * 0.92 + 50,000 = 101,200 + 50,000 = 151,200.00
    summary_fx = evaluator.evaluate_portfolio(
        [eur_cash, usd_cash],
        base_currency="USD",
        fx_rates={"EUR": Decimal("1.10")},
    )
    assert summary_fx.gross_market_value == Decimal("160000.00")
    assert summary_fx.net_collateral_value == Decimal("151200.00")


def test_haircut_matrix_from_basel_yaml():
    """Verify HaircutMatrix.from_basel_yaml loads regulatory haircuts from basel3_collateral_types.yaml."""
    from pathlib import Path

    basel_path = Path(__file__).parent.parent / "standards" / "basel" / "basel3_collateral_types.yaml"
    matrix = HaircutMatrix.from_basel_yaml(str(basel_path))

    assert matrix.basel_categories["GOLD"] == Decimal("0.20")
    assert matrix.basel_categories["CORPORATE_BOND_IG"] == Decimal("0.08")
    assert matrix.basel_categories["EQUITY_MAIN_INDEX"] == Decimal("0.20")

    cash = CollateralAsset("C1", AssetClass.CASH, "USD", Decimal("1000.00"))
    sov_high = CollateralAsset("S1", AssetClass.SOVEREIGN_BOND, "USD", Decimal("1000.00"), credit_rating="AA-")
    sov_med = CollateralAsset("S2", AssetClass.SOVEREIGN_BOND, "USD", Decimal("1000.00"), credit_rating="BBB")
    corp_ig = CollateralAsset("CB1", AssetClass.CORPORATE_BOND, "USD", Decimal("1000.00"), credit_rating="BBB")
    eq_usd = CollateralAsset("E1", AssetClass.EQUITY, "USD", Decimal("1000.00"))
    eq_eur = CollateralAsset("E2", AssetClass.EQUITY, "EUR", Decimal("1000.00"))

    assert matrix.get_haircut(cash) == Decimal("0.00")
    assert matrix.get_haircut(sov_high) == Decimal("0.04")
    assert matrix.get_haircut(sov_med) == Decimal("0.06")
    assert matrix.get_haircut(corp_ig) == Decimal("0.08")
    assert matrix.get_haircut(eq_usd) == Decimal("0.20")
    assert matrix.get_haircut(eq_eur) == Decimal("0.28")


def test_cross_currency_without_fx_rates_raises():
    """Verify cross-currency assets raise ValueError when fx_rates is None."""
    evaluator = CdmCollateralEvaluator()
    eur_cash = CollateralAsset("CASH-EUR", AssetClass.CASH, "EUR", Decimal("100000.00"))

    with pytest.raises(ValueError, match="Missing FX rate for EUR -> USD"):
        evaluator.evaluate_portfolio([eur_cash], base_currency="USD", fx_rates=None)


def test_load_cdm_schedule_spec_unwraps_envelope(tmp_path):
    """Verify load_cdm_schedule_spec unwraps eligibleCollateralSpecification envelope."""
    import json
    from symphony_svts.finance.cdm import load_cdm_schedule_spec

    payload = {
        "eligibleCollateralSpecification": {
            "@version": "5.0",
            "criteria": [
                {
                    "treatment": {
                        "valuationTreatment": {"marginPercentage": "1.05"},
                        "concentrationLimit": [],
                    }
                }
            ],
        }
    }
    sched_file = tmp_path / "enveloped_schedule.json"
    sched_file.write_text(json.dumps(payload), encoding="utf-8")

    spec = load_cdm_schedule_spec(str(sched_file))
    assert len(spec.nodes) == 2
    assert spec.nodes[0]["version"] == "5.0"
    assert spec.nodes[1]["type"] == "EligibilityRule"
    assert spec.nodes[1]["margin_percentage"] == "1.05"
    assert len(spec.edges) == 1
    assert len(spec.bindings) == 1
