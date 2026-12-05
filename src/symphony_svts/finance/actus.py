"""ACTUS Algorithmic Contract Types Unified Standards Engine.

Provides deterministic State Transition Functions (STF) and Payoff Functions (POF)
for debt instruments (PAM, CLM) using exact decimal.Decimal financial math.
"""

from dataclasses import dataclass
from decimal import Decimal, ROUND_HALF_UP
from enum import Enum
from typing import Optional, Tuple

from symphony_svts.finance._constants import CENT


class ContractPerformance(str, Enum):
    """ACTUS Contract Performance state (PRF)."""
    PERFORMING = "PF"
    DELINQUENT = "DL"
    DEFAULT = "DF"


class ActusEventType(str, Enum):
    """ACTUS Event Types."""
    IED = "IED"  # Initial Exchange Date
    IP = "IP"    # Interest Payment
    PR = "PR"    # Principal Redemption
    RR = "RR"    # Rate Reset
    FP = "FP"    # Fee Payment
    MD = "MD"    # Maturity Date


@dataclass(frozen=True)
class ActusContractState:
    """Immutable state variables for a PAM contract."""
    nominal_value: Decimal
    accrued_interest: Decimal
    nominal_rate: Decimal
    performance: ContractPerformance = ContractPerformance.PERFORMING


@dataclass(frozen=True)
class ClmState:
    """Immutable state variables for a Credit Line (CLM) facility."""
    facility_limit: Decimal
    drawn_balance: Decimal
    undrawn_limit: Decimal
    drawn_rate: Decimal
    commitment_fee_rate: Decimal
    accrued_drawn_interest: Decimal = Decimal("0.00")
    accrued_commitment_fee: Decimal = Decimal("0.00")
    performance: ContractPerformance = ContractPerformance.PERFORMING


class ActusPAM:
    """Principal at Maturity (PAM) contract implementation."""

    def __init__(
        self,
        contract_id: str,
        notional: Decimal,
        nominal_rate: Decimal,
        day_count_convention: str = "30E360",
    ):
        self.contract_id = contract_id
        self.notional = Decimal(str(notional))
        self.nominal_rate = Decimal(str(nominal_rate))
        self.day_count_convention = day_count_convention

    def initial_state(self) -> ActusContractState:
        """Create baseline uninitialized state prior to IED."""
        return ActusContractState(
            nominal_value=Decimal("0.00"),
            accrued_interest=Decimal("0.00"),
            nominal_rate=self.nominal_rate,
            performance=ContractPerformance.PERFORMING,
        )

    def accrue_interest(self, state: ActusContractState, days_elapsed: int) -> ActusContractState:
        """Calculate interest accrued over days_elapsed using the day-count convention."""
        if days_elapsed <= 0 or state.nominal_value <= 0:
            return state

        # 30E360 convention: factor = days / 360
        factor = Decimal(days_elapsed) / Decimal(360)
        increment = (state.nominal_value * state.nominal_rate * factor).quantize(CENT, rounding=ROUND_HALF_UP)
        new_accrued = state.accrued_interest + increment

        return ActusContractState(
            nominal_value=state.nominal_value,
            accrued_interest=new_accrued,
            nominal_rate=state.nominal_rate,
            performance=state.performance,
        )

    def apply_event(
        self,
        state: ActusContractState,
        event: ActusEventType,
        days_elapsed: int = 0,
        new_rate: Optional[Decimal] = None,
    ) -> Tuple[ActusContractState, Decimal]:
        """Apply an ACTUS event, evaluating both STF (new state) and POF (cash flow)."""
        current_state = self.accrue_interest(state, days_elapsed) if days_elapsed > 0 else state

        if event == ActusEventType.IED:
            # Initial disbursement: cash flow is negative (outflow), nominal balance initialized
            new_state = ActusContractState(
                nominal_value=self.notional,
                accrued_interest=Decimal("0.00"),
                nominal_rate=current_state.nominal_rate,
                performance=current_state.performance,
            )
            return new_state, -self.notional

        elif event == ActusEventType.IP:
            # Interest payment: payoff is accrued interest, accrued reset to 0
            cash_flow = current_state.accrued_interest
            new_state = ActusContractState(
                nominal_value=current_state.nominal_value,
                accrued_interest=Decimal("0.00"),
                nominal_rate=current_state.nominal_rate,
                performance=current_state.performance,
            )
            return new_state, cash_flow

        elif event == ActusEventType.RR:
            # Rate reset: update nominal_rate
            updated_rate = Decimal(str(new_rate)) if new_rate is not None else current_state.nominal_rate
            new_state = ActusContractState(
                nominal_value=current_state.nominal_value,
                accrued_interest=current_state.accrued_interest,
                nominal_rate=updated_rate,
                performance=current_state.performance,
            )
            return new_state, Decimal("0.00")

        elif event == ActusEventType.MD:
            # Maturity redemption: full principal + any remaining accrued interest paid off
            cash_flow = current_state.nominal_value + current_state.accrued_interest
            new_state = ActusContractState(
                nominal_value=Decimal("0.00"),
                accrued_interest=Decimal("0.00"),
                nominal_rate=current_state.nominal_rate,
                performance=current_state.performance,
            )
            return new_state, cash_flow

        raise ValueError(f"Unsupported ACTUS event {event} for PAM")


class ActusCLM:
    """Credit Line Facility (CLM) contract implementation."""

    def __init__(
        self,
        facility_id: str,
        facility_limit: Decimal,
        drawn_rate: Decimal,
        commitment_fee_rate: Decimal,
        day_count_convention: str = "30E360",
    ):
        self.facility_id = facility_id
        self.facility_limit = Decimal(str(facility_limit))
        self.drawn_rate = Decimal(str(drawn_rate))
        self.commitment_fee_rate = Decimal(str(commitment_fee_rate))
        self.day_count_convention = day_count_convention

    def initial_state(self) -> ClmState:
        """Initialize facility state."""
        return ClmState(
            facility_limit=self.facility_limit,
            drawn_balance=Decimal("0.00"),
            undrawn_limit=self.facility_limit,
            drawn_rate=self.drawn_rate,
            commitment_fee_rate=self.commitment_fee_rate,
        )

    def drawdown(self, state: ClmState, amount: Decimal) -> Tuple[ClmState, Decimal]:
        """Draw funds against the facility."""
        amt = Decimal(str(amount))
        if amt > state.undrawn_limit:
            raise ValueError(f"Drawdown amount {amt} exceeds available facility limit {state.undrawn_limit}")

        new_drawn = state.drawn_balance + amt
        new_undrawn = state.undrawn_limit - amt
        new_state = ClmState(
            facility_limit=state.facility_limit,
            drawn_balance=new_drawn,
            undrawn_limit=new_undrawn,
            drawn_rate=state.drawn_rate,
            commitment_fee_rate=state.commitment_fee_rate,
            accrued_drawn_interest=state.accrued_drawn_interest,
            accrued_commitment_fee=state.accrued_commitment_fee,
            performance=state.performance,
        )
        return new_state, -amt

    def repay(self, state: ClmState, amount: Decimal) -> Tuple[ClmState, Decimal]:
        """Repay drawn principal."""
        amt = Decimal(str(amount))
        new_drawn = max(Decimal("0.00"), state.drawn_balance - amt)
        new_undrawn = min(state.facility_limit, state.undrawn_limit + amt)
        new_state = ClmState(
            facility_limit=state.facility_limit,
            drawn_balance=new_drawn,
            undrawn_limit=new_undrawn,
            drawn_rate=state.drawn_rate,
            commitment_fee_rate=state.commitment_fee_rate,
            accrued_drawn_interest=state.accrued_drawn_interest,
            accrued_commitment_fee=state.accrued_commitment_fee,
            performance=state.performance,
        )
        return new_state, amt

    def accrue_interest_and_fees(self, state: ClmState, days_elapsed: int) -> ClmState:
        """Accrue interest on drawn balance and commitment fees on undrawn limit."""
        if days_elapsed <= 0:
            return state

        factor = Decimal(days_elapsed) / Decimal(360)
        drawn_interest = (state.drawn_balance * state.drawn_rate * factor).quantize(CENT, rounding=ROUND_HALF_UP)
        commitment_fee = (state.undrawn_limit * state.commitment_fee_rate * factor).quantize(CENT, rounding=ROUND_HALF_UP)

        return ClmState(
            facility_limit=state.facility_limit,
            drawn_balance=state.drawn_balance,
            undrawn_limit=state.undrawn_limit,
            drawn_rate=state.drawn_rate,
            commitment_fee_rate=state.commitment_fee_rate,
            accrued_drawn_interest=state.accrued_drawn_interest + drawn_interest,
            accrued_commitment_fee=state.accrued_commitment_fee + commitment_fee,
            performance=state.performance,
        )


def load_actus_event_spec(json_path: str) -> "DomainSpec":
    """Ingest ACTUS event dictionary JSON into a DomainSpec of allowed contract events."""
    import json
    from pathlib import Path
    from symphony_svts.schema import DomainSpec

    events = json.loads(Path(json_path).read_text(encoding="utf-8")).get("event", {}).get("eventType", {}).get("allowedValues", [])
    nodes = [{"id": "ACTUS_Contract_Lifecycle", "type": "ContractState", "standard": "ACTUS"}] + [
        {"id": f"ACTUS_{ev['acronym']}", "type": "ContractEvent", "acronym": ev["acronym"], "name": ev.get("name", "")}
        for ev in events
    ]
    edges = [{"source": "ACTUS_Contract_Lifecycle", "target": f"ACTUS_{ev['acronym']}", "relation": "PERMITS_EVENT"} for ev in events]
    bindings = [{"what_id": "ACTUS_Contract_Lifecycle", "how_targets": [f"ACTUS_{ev['acronym']}" for ev in events], "channel": "api", "policy": "any_how"}] if events else []
    return DomainSpec(domain="ACTUS_Events", nodes=nodes, edges=edges, bindings=bindings)
