"""Standard Dispatcher & Financial Invariant Composer Tests.

Tests the deterministic routing of nodes to BIAN, ACTUS, and FINOS CDM,
and verifies the 2i convergent intersection gate comparing ACTUS loan exposure
against FINOS CDM net collateral under BIAN covenant rules.
"""

from decimal import Decimal
import pytest

from symphony_svts.finance.actus import ActusPAM, ActusEventType
from symphony_svts.finance.cdm import AssetClass, CollateralAsset
from symphony_svts.finance.dispatcher import (
    FinancialStandardDispatcher,
    FinancialInvariantComposer,
    StandardType,
    ConvergenceGateResult,
)


def test_dispatcher_standard_routing():
    """Verify dispatcher routes nodes/steps to the correct underlying standard."""
    dispatcher = FinancialStandardDispatcher()

    # 1. BIAN Service Domain node
    bian_node = {
        "id": "CollateralAllocationManagement",
        "type": "ServiceDomain",
        "control_record": "CollateralAssetAllocation",
    }
    assert dispatcher.route_node(bian_node) == StandardType.BIAN

    # 2. ACTUS Debt Contract node
    actus_node = {
        "id": "Loan_Tranche_A",
        "type": "DebtContract",
        "contract_type": "PAM",
        "notional": "1000000.00",
    }
    assert dispatcher.route_node(actus_node) == StandardType.ACTUS

    # 3. FINOS CDM Collateral Portfolio node
    cdm_node = {
        "id": "Pledged_Treasury_Basket",
        "type": "CollateralPortfolio",
        "assets": [{"asset_class": "SOVEREIGN_BOND", "market_value": "1200000.00"}],
    }
    assert dispatcher.route_node(cdm_node) == StandardType.FINOS_CDM


def test_2i_convergence_gate_sufficient_collateral():
    """Verify 2i gate passes when FINOS CDM net collateral covers ACTUS loan exposure."""
    composer = FinancialInvariantComposer()

    # 1. ACTUS Loan: $1,000,000 disbursed PAM at 5% rate
    loan = ActusPAM(
        contract_id="LOAN-COMM-001",
        notional=Decimal("1000000.00"),
        nominal_rate=Decimal("0.05"),
    )
    loan_state = loan.initial_state()
    loan_state, _ = loan.apply_event(loan_state, ActusEventType.IED)

    # 2. FINOS CDM Collateral: $1,500,000 AAA Sovereign Bond (2% haircut) -> Net $1,470,000
    collateral = [
        CollateralAsset(
            asset_id="UST-10Y",
            asset_class=AssetClass.SOVEREIGN_BOND,
            currency="USD",
            market_value=Decimal("1500000.00"),
            credit_rating="AAA",
            maturity_years=Decimal("5.0"),
        )
    ]

    # 3. BIAN Covenant: Maximum allowable LTV is 75% (0.75)
    # Required collateral = Exposure / 0.75 = 1,000,000 / 0.75 = $1,333,333.33
    # Actual Net Collateral = $1,470,000.00 -> SUFFICIENT!
    result = composer.evaluate_2i_collateral_gate(
        loan_state=loan_state,
        collateral_portfolio=collateral,
        max_ltv_covenant=Decimal("0.75"),
    )

    assert isinstance(result, ConvergenceGateResult)
    assert result.is_satisfied is True
    assert result.current_ltv == Decimal("0.6803")  # 1,000,000 / 1,470,000 = ~68.03%
    assert result.drawdown_permitted is True
    assert result.breach_alert_required is False


def test_2i_convergence_gate_breach_deficit():
    """Verify 2i gate blocks drawdown and triggers alert when market shock breaches LTV."""
    composer = FinancialInvariantComposer()

    # Loan: $1,000,000 exposure
    loan = ActusPAM(
        contract_id="LOAN-COMM-002",
        notional=Decimal("1000000.00"),
        nominal_rate=Decimal("0.05"),
    )
    loan_state, _ = loan.apply_event(loan.initial_state(), ActusEventType.IED)

    # Collateral drops in market value: $1,100,000 AAA Sovereign -> Net $1,078,000
    depreciated_collateral = [
        CollateralAsset(
            asset_id="UST-10Y-SHOCKED",
            asset_class=AssetClass.SOVEREIGN_BOND,
            currency="USD",
            market_value=Decimal("1100000.00"),
            credit_rating="AAA",
            maturity_years=Decimal("5.0"),
        )
    ]

    # Covenant: Max LTV 75% (0.75)
    # Current LTV: 1,000,000 / 1,078,000 = ~92.76% (BREACH!)
    result = composer.evaluate_2i_collateral_gate(
        loan_state=loan_state,
        collateral_portfolio=depreciated_collateral,
        max_ltv_covenant=Decimal("0.75"),
    )

    assert result.is_satisfied is False
    assert result.current_ltv == Decimal("0.9276")
    assert result.drawdown_permitted is False
    assert result.breach_alert_required is True
    assert result.collateral_shortfall > Decimal("0.00")


def test_dispatcher_prioritizes_explicit_standard_and_standard_ref():
    """route_node must prioritize explicit standard / standard_ref before falling back to typed node sets."""
    dispatcher = FinancialStandardDispatcher()

    assert dispatcher.route_node({"id": "N1", "type": "DebtContract", "standard": "FIBO"}) == StandardType.FIBO
    assert dispatcher.route_node({"id": "N2", "type": "ServiceDomain", "standard": "ACTUS"}) == StandardType.ACTUS
    assert dispatcher.route_node({"id": "N3", "type": "Requirement", "standard": "FINOS_CDM"}) == StandardType.FINOS_CDM
    assert dispatcher.route_node({"id": "N4", "type": "DebtContract", "standard": "BIAN"}) == StandardType.BIAN
    assert dispatcher.route_node({"id": "N5", "type": "Requirement", "standard_ref": "Loans.rdf#CollateralizedLoan"}) == StandardType.FIBO
    assert dispatcher.route_node({"id": "N6", "type": "EligibilityRule"}) == StandardType.FINOS_CDM
    assert dispatcher.route_node({"id": "N7", "type": "ContractEvent"}) == StandardType.ACTUS
    assert dispatcher.route_node({"id": "N8", "type": "ControlRecord"}) == StandardType.BIAN


def test_2i_convergence_gate_supports_clm_state_and_fx_rates():
    """evaluate_2i_collateral_gate must support ClmState exposure and optional fx_rates."""
    from symphony_svts.finance.actus import ClmState

    composer = FinancialInvariantComposer()
    clm_state = ClmState(
        facility_limit=Decimal("1000000.00"),
        drawn_balance=Decimal("500000.00"),
        undrawn_limit=Decimal("500000.00"),
        drawn_rate=Decimal("0.06"),
        commitment_fee_rate=Decimal("0.01"),
        accrued_drawn_interest=Decimal("5000.00"),
        accrued_commitment_fee=Decimal("1000.00"),
    )
    # 1,000,000 EUR * 1.10 FX * (1 - 0.02 sovereign haircut - 0.08 FX mismatch haircut) = 990,000 USD
    collateral = [
        CollateralAsset(
            asset_id="BUND-10Y",
            asset_class=AssetClass.SOVEREIGN_BOND,
            currency="EUR",
            market_value=Decimal("1000000.00"),
            credit_rating="AAA",
            maturity_years=Decimal("5.0"),
        )
    ]

    result = composer.evaluate_2i_collateral_gate(
        loan_state=clm_state,
        collateral_portfolio=collateral,
        max_ltv_covenant=Decimal("0.60"),
        base_currency="USD",
        fx_rates={"EUR": Decimal("1.10")},
    )

    assert result.loan_exposure == Decimal("506000.00")
    assert result.net_collateral_value == Decimal("990000.00")
    assert result.is_satisfied is True
    assert result.drawdown_permitted is True


def test_dispatcher_contract_state_strict_and_nested_fibo(tmp_path):
    """Verify ContractState routing, strict unknown-node error, and nested FIBO RDF indexing."""
    from symphony_svts.finance.fibo import parse_fibo_rdf

    dispatcher = FinancialStandardDispatcher()
    assert dispatcher.route_node({"type": "ContractState"}) == StandardType.ACTUS
    assert dispatcher.route_node({"type": "UnknownCustomType"}) == StandardType.BIAN
    with pytest.raises(ValueError):
        dispatcher.route_node({"type": "UnknownCustomType"}, strict=True)

    rdf_file = tmp_path / "nested.rdf"
    rdf_file.write_text(
        """<?xml version="1.0" encoding="UTF-8"?>
<rdf:RDF xmlns:rdf="http://www.w3.org/1999/02/22-rdf-syntax-ns#"
         xmlns:owl="http://www.w3.org/2002/07/owl#"
         xmlns:rdfs="http://www.w3.org/2000/01/rdf-schema#">
  <owl:Ontology rdf:about="http://example.org/fibo">
    <owl:Class rdf:about="http://example.org/fibo#NestedLoan">
      <rdfs:subClassOf rdf:resource="http://example.org/fibo#Loan"/>
    </owl:Class>
    <owl:ObjectProperty rdf:about="http://example.org/fibo#hasNestedBorrower"/>
    <owl:DatatypeProperty rdf:about="http://example.org/fibo#hasNestedRate"/>
  </owl:Ontology>
</rdf:RDF>
""",
        encoding="utf-8",
    )
    index = parse_fibo_rdf(rdf_file)
    assert "NestedLoan" in index.classes
    assert "hasNestedBorrower" in index.relations
    assert "hasNestedRate" in index.attributes
    assert index.is_subclass_of("NestedLoan", "Loan")

