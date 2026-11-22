"""End-to-End Multi-Standard Commercial Lending Collateral Management Verification.

Synthesizes graph topologies and executes deterministic financial journeys combining:
- BIAN Service Domain boundaries and REST endpoints
- ACTUS PAM loan state transitions and cash flows
- FINOS CDM collateral valuation, haircut matrices, and margin breach barriers
"""

from decimal import Decimal
from pathlib import Path
import time
import yaml
import pytest

from symphony_svts.graph import build_kg
from symphony_svts.schema import DomainSpec
from symphony_svts.solver import sample_topologies, minimize_tests, TopologyPattern
from symphony_svts.finance.actus import ActusPAM, ActusEventType
from symphony_svts.finance.cdm import AssetClass, CollateralAsset
from symphony_svts.finance.dispatcher import (
    FinancialStandardDispatcher,
    FinancialInvariantComposer,
    StandardType,
)

SPEC_PATH = Path(__file__).parent.parent / "examples" / "commercial_lending_collateral_spec.yaml"


def test_e2e_commercial_lending_topology_synthesis():
    """Verify SVTS topology synthesis and edge minimization on the commercial lending spec."""
    assert SPEC_PATH.exists(), f"Spec missing: {SPEC_PATH}"

    with open(SPEC_PATH, "r", encoding="utf-8") as f:
        data = yaml.safe_load(f)

    spec = DomainSpec(**data)
    g = build_kg(spec.nodes, spec.edges)

    # 1. Synthesize canonical EoG topologies
    skeletons = sample_topologies(g)
    assert len(skeletons) > 0

    # Verify 2i (convergent intersection) was synthesized
    patterns = {s.topology for s in skeletons}
    assert TopologyPattern.TWO_I in patterns

    # 2. Minimize test suite with greedy edge set-cover
    minimized = minimize_tests(g, skeletons)
    assert len(minimized) <= len(skeletons)

    # Guarantee 100% edge coverage
    covered_edges = set().union(*(s.edges for s in minimized))
    assert covered_edges == set(g.edges()), "Minimized test suite must cover 100% of lending graph edges"


def test_e2e_commercial_lending_lifecycle_execution():
    """Execute full commercial lending lifecycle: Happy path drawdown followed by market shock breach."""
    start_time = time.perf_counter()

    dispatcher = FinancialStandardDispatcher()
    composer = FinancialInvariantComposer()

    # Step 1: Initialize BIAN & ACTUS Corporate Loan Facility ($2M PAM @ 5.5%)
    loan = ActusPAM(
        contract_id="CORP-LOAN-CRE-2026",
        notional=Decimal("2000000.00"),
        nominal_rate=Decimal("0.055"),
    )
    loan_state = loan.initial_state()
    assert dispatcher.route_node({"type": "DebtContract", "contract_type": "PAM"}) == StandardType.ACTUS

    # Step 2: Initialize FINOS CDM Pledged Collateral ($3M AAA Treasury, 2% haircut)
    collateral_assets = [
        CollateralAsset(
            asset_id="UST-5Y-001",
            asset_class=AssetClass.SOVEREIGN_BOND,
            currency="USD",
            market_value=Decimal("3000000.00"),
            credit_rating="AAA",
            maturity_years=Decimal("5.0"),
        )
    ]
    assert dispatcher.route_node({"type": "CollateralPortfolio", "assets": []}) == StandardType.FINOS_CDM

    # Step 3: Execute Drawdown Proposal (IED) - Disbursing $2M
    loan_state, cash_flow = loan.apply_event(loan_state, ActusEventType.IED)
    assert cash_flow == Decimal("-2000000.00")
    assert loan_state.nominal_value == Decimal("2000000.00")

    # Step 4: Evaluate 2i Convergence Gate (Loan meets Collateral before Drawdown)
    # Net Collateral = $3M * (1 - 0.02) = $2,940,000.00
    # Current LTV = 2,000,000 / 2,940,000 = ~68.03% <= 75% Covenant
    gate_eval_1 = composer.evaluate_2i_collateral_gate(
        loan_state=loan_state,
        collateral_portfolio=collateral_assets,
        max_ltv_covenant=Decimal("0.75"),
    )
    assert gate_eval_1.is_satisfied is True
    assert gate_eval_1.drawdown_permitted is True
    assert gate_eval_1.current_ltv == Decimal("0.6803")

    # Step 5: Simulate Market Price Shock on Collateral Asset
    # Collateral value falls from $3.0M to $2.5M
    # Net Collateral becomes $2.5M * 0.98 = $2,450,000.00
    shocked_collateral = [
        CollateralAsset(
            asset_id="UST-5Y-001",
            asset_class=AssetClass.SOVEREIGN_BOND,
            currency="USD",
            market_value=Decimal("2500000.00"),
            credit_rating="AAA",
            maturity_years=Decimal("5.0"),
        )
    ]

    # Step 6: Re-evaluate 2i / pi Invariant (LTV Barrier Check)
    # Current LTV = 2,000,000 / 2,450,000 = ~81.63% > 75% -> BREACH!
    gate_eval_2 = composer.evaluate_2i_collateral_gate(
        loan_state=loan_state,
        collateral_portfolio=shocked_collateral,
        max_ltv_covenant=Decimal("0.75"),
    )
    assert gate_eval_2.is_satisfied is False
    assert gate_eval_2.drawdown_permitted is False
    assert gate_eval_2.breach_alert_required is True
    assert gate_eval_2.current_ltv == Decimal("0.8163")
    # Shortfall required to restore 75% LTV: (2,000,000 / 0.75) - 2,450,000 = $216,666.67
    assert gate_eval_2.collateral_shortfall == Decimal("216666.67")

    elapsed_time = time.perf_counter() - start_time
    assert elapsed_time < 1.0, f"Execution must be < 1.0s, took {elapsed_time:.3f}s"
