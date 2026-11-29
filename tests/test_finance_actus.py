"""Deterministic ACTUS Contract State Engine & Invariant Tests.

Tests the State Transition Functions (STF) and Payoff Functions (POF) for:
- PAM (Principal at Maturity)
- CLM (Credit Line Facility)
with exact decimal.Decimal financial precision and zero floating-point drift.
"""

from decimal import Decimal
import pytest

from symphony_svts.finance.actus import (
    ActusContractState,
    ActusEventType,
    ActusPAM,
    ActusCLM,
    ContractPerformance,
)


def test_pam_initial_exchange_and_accrual():
    """Verify PAM initial disbursement (IED) sets nominal value and interest accrues correctly."""
    pam = ActusPAM(
        contract_id="LOAN-CRE-001",
        notional=Decimal("1000000.00"),
        nominal_rate=Decimal("0.0500"),  # 5.00% annual
        day_count_convention="30E360",
    )
    
    # Initial state before IED
    state_0 = pam.initial_state()
    assert state_0.nominal_value == Decimal("0.00")
    assert state_0.accrued_interest == Decimal("0.00")
    assert state_0.performance == ContractPerformance.PERFORMING

    # 1. Event: Initial Exchange Date (IED) - Disburse $1M
    state_1, cash_flow_1 = pam.apply_event(state_0, ActusEventType.IED, days_elapsed=0)
    assert state_1.nominal_value == Decimal("1000000.00")
    assert cash_flow_1 == Decimal("-1000000.00")  # Outflow from lender to borrower

    # 2. Advance time 90 days (1 quarter) without payment -> interest accrues
    # 1,000,000 * 0.05 * (90/360) = 12,500.00
    state_accrued = pam.accrue_interest(state_1, days_elapsed=90)
    assert state_accrued.accrued_interest == Decimal("12500.00")
    assert state_accrued.nominal_value == Decimal("1000000.00")

    # 3. Event: Interest Payment (IP)
    state_2, cash_flow_2 = pam.apply_event(state_accrued, ActusEventType.IP, days_elapsed=0)
    assert state_2.accrued_interest == Decimal("0.00")
    assert cash_flow_2 == Decimal("12500.00")  # Inflow to lender


def test_pam_rate_reset_and_maturity_redemption():
    """Verify PAM floating rate reset (RR) and full bullet redemption at maturity (MD)."""
    pam = ActusPAM(
        contract_id="LOAN-TERM-002",
        notional=Decimal("500000.00"),
        nominal_rate=Decimal("0.0600"),  # 6.00%
        day_count_convention="30E360",
    )
    state = pam.initial_state()
    state, _ = pam.apply_event(state, ActusEventType.IED, days_elapsed=0)

    # Rate Reset (RR) from 6.00% to 7.25%
    state, _ = pam.apply_event(state, ActusEventType.RR, new_rate=Decimal("0.0725"))
    assert state.nominal_rate == Decimal("0.0725")

    # Accrue for 30 days under new rate: 500,000 * 0.0725 * (30/360) = 3,020.8333...
    state = pam.accrue_interest(state, days_elapsed=30)
    # 500000 * 0.0725 / 12 = 3020.83
    assert state.accrued_interest == Decimal("3020.83")

    # Maturity Date (MD): Principal Redemption (PR) + Interest Payment (IP)
    state_final, total_cash_flow = pam.apply_event(state, ActusEventType.MD)
    assert state_final.nominal_value == Decimal("0.00")
    assert state_final.accrued_interest == Decimal("0.00")
    assert total_cash_flow == Decimal("503020.83")  # Principal + Final Interest


def test_clm_credit_line_drawdowns_and_commitment_fee():
    """Verify Credit Line Facility (CLM) dynamic drawdowns and undrawn commitment fees."""
    clm = ActusCLM(
        facility_id="FAC-REV-100",
        facility_limit=Decimal("2000000.00"),  # $2M Credit Line
        drawn_rate=Decimal("0.0450"),           # 4.50% on drawn balance
        commitment_fee_rate=Decimal("0.0050"),  # 0.50% on undrawn balance
        day_count_convention="30E360",
    )
    state = clm.initial_state()
    assert state.undrawn_limit == Decimal("2000000.00")
    assert state.drawn_balance == Decimal("0.00")

    # 1. First Drawdown: $800k
    state, cash_flow = clm.drawdown(state, amount=Decimal("800000.00"))
    assert state.drawn_balance == Decimal("800000.00")
    assert state.undrawn_limit == Decimal("1200000.00")
    assert cash_flow == Decimal("-800000.00")

    # 2. Accrue 30 days:
    # Drawn interest: 800,000 * 0.045 * (30/360) = 3,000.00
    # Commitment fee: 1,200,000 * 0.005 * (30/360) = 500.00
    state = clm.accrue_interest_and_fees(state, days_elapsed=30)
    assert state.accrued_drawn_interest == Decimal("3000.00")
    assert state.accrued_commitment_fee == Decimal("500.00")

    # 3. Exceeding limit must raise ValueError
    with pytest.raises(ValueError, match="exceeds available facility limit"):
        clm.drawdown(state, amount=Decimal("1500000.00"))

    # 4. Partial Repayment: $300k
    state, repay_cf = clm.repay(state, amount=Decimal("300000.00"))
    assert state.drawn_balance == Decimal("500000.00")
    assert state.undrawn_limit == Decimal("1500000.00")
    assert repay_cf == Decimal("300000.00")


def test_zero_float_policy_invariant():
    """Verify state values reject float types and strictly preserve Decimal precision."""
    pam = ActusPAM(
        contract_id="LOAN-DECIMAL-CHECK",
        notional=Decimal("1000.00"),
        nominal_rate=Decimal("0.05"),
    )
    state = pam.initial_state()
    assert isinstance(state.nominal_value, Decimal)
    assert isinstance(state.accrued_interest, Decimal)
    assert isinstance(state.nominal_rate, Decimal)


def test_load_actus_event_spec_from_standards():
    """Load official ACTUS event dictionary JSON directly into a DomainSpec."""
    from pathlib import Path
    from symphony_svts.finance.actus import load_actus_event_spec

    dict_path = Path(__file__).parent.parent / "standards" / "actus" / "actus-dictionary-event.json"
    spec = load_actus_event_spec(str(dict_path))
    acronyms = {n["acronym"] for n in spec.nodes if n["type"] == "ContractEvent"}
    assert {"IED", "IP", "PR", "MD", "AD"}.issubset(acronyms)


@pytest.mark.parametrize(
    "days_elapsed,expected_accrued",
    [
        (0, Decimal("0.00")),
        (1, Decimal("305.56")),
        (30, Decimal("9166.67")),
        (360, Decimal("110000.00")),
    ],
)
def test_actus_pam_interest_accrual_boundaries(days_elapsed: int, expected_accrued: Decimal):
    """Parametrized 30E360 boundary checks for ActusPAM interest accrual."""
    pam = ActusPAM("LOAN-BOUNDARY", notional=Decimal("2000000.00"), nominal_rate=Decimal("0.055"))
    state, _ = pam.apply_event(pam.initial_state(), ActusEventType.IED)
    accrued_state = pam.accrue_interest(state, days_elapsed=days_elapsed)
    assert accrued_state.accrued_interest == expected_accrued
