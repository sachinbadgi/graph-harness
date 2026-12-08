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
    ContractEngine,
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


@pytest.mark.parametrize(
    "convention,days_elapsed,expected_accrued",
    [
        ("30E360", 73, Decimal("10138.89")),
        ("ACT/360", 73, Decimal("10138.89")),
        ("ACT/365", 73, Decimal("10000.00")),
    ],
)
def test_pam_day_count_conventions(convention: str, days_elapsed: int, expected_accrued: Decimal):
    """Verify ActusPAM supports 30E360, ACT/360, and ACT/365 day-count conventions."""
    pam = ActusPAM(
        contract_id="LOAN-DCC",
        notional=Decimal("1000000.00"),
        nominal_rate=Decimal("0.0500"),
        day_count_convention=convention,
    )
    state, _ = pam.apply_event(pam.initial_state(), ActusEventType.IED)
    accrued = pam.accrue_interest(state, days_elapsed=days_elapsed)
    assert accrued.accrued_interest == expected_accrued


def test_pam_unknown_day_count_convention_raises():
    """Verify ActusPAM raises ValueError on unknown day-count conventions."""
    with pytest.raises(ValueError, match="Unsupported day count convention"):
        ActusPAM(
            contract_id="LOAN-BAD-DCC",
            notional=Decimal("100000.00"),
            nominal_rate=Decimal("0.05"),
            day_count_convention="ACT/ACT",
        )


def test_pam_partial_redemption_and_fee_payment():
    """Verify ActusPAM.apply_event supports PR (partial redemption) and FP (fee payment)."""
    pam = ActusPAM(
        contract_id="LOAN-PR-FP",
        notional=Decimal("1000000.00"),
        nominal_rate=Decimal("0.0600"),
    )
    state, _ = pam.apply_event(pam.initial_state(), ActusEventType.IED)

    # Partial Principal Redemption (PR) of $250,000 after 30 days
    state, pr_cf = pam.apply_event(
        state,
        ActusEventType.PR,
        days_elapsed=30,
        principal_amount=Decimal("250000.00"),
    )
    assert pr_cf == Decimal("250000.00")
    assert state.nominal_value == Decimal("750000.00")
    assert state.accrued_interest == Decimal("5000.00")

    # Fee Payment (FP) of $1,500
    state, fp_cf = pam.apply_event(
        state,
        ActusEventType.FP,
        fee_amount=Decimal("1500.00"),
    )
    assert fp_cf == Decimal("1500.00")
    assert state.nominal_value == Decimal("750000.00")


def test_pam_rejects_events_in_default_state():
    """Verify ActusPAM.apply_event raises ValueError when contract is in DEFAULT."""
    pam = ActusPAM(
        contract_id="LOAN-DEFAULT",
        notional=Decimal("500000.00"),
        nominal_rate=Decimal("0.05"),
    )
    default_state = ActusContractState(
        nominal_value=Decimal("500000.00"),
        accrued_interest=Decimal("2500.00"),
        nominal_rate=Decimal("0.05"),
        performance=ContractPerformance.DEFAULT,
    )
    with pytest.raises(ValueError, match="DEFAULT"):
        pam.apply_event(default_state, ActusEventType.IP)


def test_clm_repay_exceeding_drawn_balance_raises():
    """Verify ActusCLM.repay raises ValueError when amount exceeds drawn_balance."""
    clm = ActusCLM(
        facility_id="FAC-OVERPAY",
        facility_limit=Decimal("1000000.00"),
        drawn_rate=Decimal("0.05"),
        commitment_fee_rate=Decimal("0.005"),
    )
    state, _ = clm.drawdown(clm.initial_state(), amount=Decimal("200000.00"))
    with pytest.raises(ValueError, match="exceeds drawn balance"):
        clm.repay(state, amount=Decimal("250000.00"))


def test_contract_engine_protocol_and_clm_apply_event():
    """Verify both ActusPAM and ActusCLM satisfy ContractEngine and CLM handles IED, IP, FP, PR, MD."""
    pam = ActusPAM("LOAN-PROTO", notional=Decimal("100000.00"), nominal_rate=Decimal("0.05"))
    clm = ActusCLM(
        facility_id="FAC-PROTO",
        facility_limit=Decimal("1000000.00"),
        drawn_rate=Decimal("0.0600"),
        commitment_fee_rate=Decimal("0.0100"),
    )
    assert isinstance(pam, ContractEngine)
    assert isinstance(clm, ContractEngine)

    # IED with initial draw of $400,000
    state = clm.initial_state()
    state, ied_cf = clm.apply_event(state, ActusEventType.IED, amount=Decimal("400000.00"))
    assert ied_cf == Decimal("-400000.00")
    assert state.drawn_balance == Decimal("400000.00")
    assert state.undrawn_limit == Decimal("600000.00")

    # IP after 30 days: settles drawn interest (400k * 0.06 * 30/360 = 2000.00), leaves fee accrued (600k * 0.01 * 30/360 = 500.00)
    state, ip_cf = clm.apply_event(state, ActusEventType.IP, days_elapsed=30)
    assert ip_cf == Decimal("2000.00")
    assert state.accrued_drawn_interest == Decimal("0.00")
    assert state.accrued_commitment_fee == Decimal("500.00")

    # FP: settles accrued commitment fee
    state, fp_cf = clm.apply_event(state, ActusEventType.FP)
    assert fp_cf == Decimal("500.00")
    assert state.accrued_commitment_fee == Decimal("0.00")

    # PR: partial principal repayment of $100,000
    state, pr_cf = clm.apply_event(state, ActusEventType.PR, amount=Decimal("100000.00"))
    assert pr_cf == Decimal("100000.00")
    assert state.drawn_balance == Decimal("300000.00")
    assert state.undrawn_limit == Decimal("700000.00")

    # MD after 30 more days: 300k * 0.06 * 30/360 = 1500.00 interest, 700k * 0.01 * 30/360 = 583.33 fee
    state, md_cf = clm.apply_event(state, ActusEventType.MD, days_elapsed=30)
    assert md_cf == Decimal("302083.33")
    assert state.drawn_balance == Decimal("0.00")
    assert state.undrawn_limit == Decimal("1000000.00")
    assert state.accrued_drawn_interest == Decimal("0.00")
    assert state.accrued_commitment_fee == Decimal("0.00")


def test_contract_engine_polymorphic_apply_event():
    """Verify polymorphic ContractEngine callers can pass event kwargs cleanly to both PAM and CLM."""
    engines: list[ContractEngine] = [
        ActusPAM("LOAN-POLY", notional=Decimal("100000.00"), nominal_rate=Decimal("0.06")),
        ActusCLM(
            facility_id="FAC-POLY",
            facility_limit=Decimal("500000.00"),
            drawn_rate=Decimal("0.06"),
            commitment_fee_rate=Decimal("0.00"),
        ),
    ]
    for engine in engines:
        state = engine.initial_state()
        state, ied_cf = engine.apply_event(state, ActusEventType.IED, amount=Decimal("100000.00"))
        assert ied_cf == Decimal("-100000.00")
        state, ip_cf = engine.apply_event(state, ActusEventType.IP, days_elapsed=30, fee_amount=Decimal("0.00"))
        assert ip_cf == Decimal("500.00")
        state, pr_cf = engine.apply_event(state, ActusEventType.PR, amount=Decimal("25000.00"))
        assert pr_cf == Decimal("25000.00")
        state, md_cf = engine.apply_event(state, ActusEventType.MD)
        assert md_cf == Decimal("75000.00")
