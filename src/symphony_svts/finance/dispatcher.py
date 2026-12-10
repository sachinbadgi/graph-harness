"""Standard Dispatcher & Financial Invariant Composer.

Coordinates multi-standard verification, routing requirement nodes to BIAN, ACTUS,
and FINOS CDM, and composing 2i convergent intersection gates between debt and collateral.
"""

from dataclasses import dataclass
from decimal import Decimal, ROUND_HALF_UP
from enum import Enum
from typing import Any, Callable, Dict, List, Optional, Union

from symphony_svts.finance._constants import CENT, PERCENT_4DEC
from symphony_svts.finance.actus import ActusContractState, ClmState
from symphony_svts.finance.cdm import (
    CdmCollateralEvaluator,
    CollateralAsset,
    EligibleCollateralSchedule,
)


class StandardType(str, Enum):
    """Supported industry financial standards."""
    BIAN = "BIAN"
    ACTUS = "ACTUS"
    FINOS_CDM = "FINOS_CDM"
    FIBO = "FIBO"


@dataclass(frozen=True)
class ConvergenceGateResult:
    """Result of evaluating a multi-standard 2i convergence gate (e.g. Loan ∩ Collateral)."""
    is_satisfied: bool
    current_ltv: Decimal
    max_ltv_covenant: Decimal
    loan_exposure: Decimal
    net_collateral_value: Decimal
    drawdown_permitted: bool
    breach_alert_required: bool
    collateral_shortfall: Decimal


StandardMatcher = Callable[[Dict[str, Any]], bool]
STANDARD_REGISTRY: Dict[str, StandardMatcher] = {}


def register_standard(name: str, matcher: StandardMatcher) -> None:
    """Register a financial standard matcher under ``name``."""
    STANDARD_REGISTRY[name.upper()] = matcher


register_standard("FIBO", lambda n: bool(n.get("standard_ref")))
register_standard("ACTUS", lambda n: str(n.get("type", "")).lower() in {"debtcontract", "loancontract", "contractevent", "contractstate"} or "contract_type" in n)
register_standard("FINOS_CDM", lambda n: str(n.get("type", "")).lower() in {"collateralportfolio", "collateralasset", "eligibilityrule", "referencedata"} or "assets" in n or "haircut" in n)
register_standard("BIAN", lambda n: str(n.get("type", "")).lower() in {"servicedomain", "controlrecord"})


class FinancialStandardDispatcher:
    """Deterministically identifies the standard governing a node or operation."""

    def route_node(self, node: Dict[str, Any], strict: bool = False) -> Union[StandardType, str]:
        """Route a specification node to its governing standard."""
        explicit = str(node.get("standard", "")).upper()
        explicit = "FINOS_CDM" if explicit == "CDM" else explicit
        if explicit in STANDARD_REGISTRY:
            return StandardType(explicit) if explicit in StandardType.__members__ else explicit
        for name, matcher in STANDARD_REGISTRY.items():
            if matcher(node):
                return StandardType(name) if name in StandardType.__members__ else name
        if strict:
            raise ValueError(f"Unknown node standard for type={str(node.get('type', '')).lower()!r}")
        return StandardType.BIAN


class FinancialInvariantComposer:
    """Composes cross-standard financial invariants (e.g., ACTUS Exposure vs. CDM Collateral)."""

    def __init__(self, cdm_evaluator: Optional[CdmCollateralEvaluator] = None):
        self.cdm_evaluator = cdm_evaluator or CdmCollateralEvaluator()

    def evaluate_2i_collateral_gate(
        self,
        loan_state: Union[ActusContractState, ClmState],
        collateral_portfolio: List[CollateralAsset],
        max_ltv_covenant: Decimal,
        base_currency: str = "USD",
        schedule: Optional[EligibleCollateralSchedule] = None,
        fx_rates: Optional[Dict[str, Decimal]] = None,
    ) -> ConvergenceGateResult:
        """Evaluate a 2i convergence gate: verifies that net collateral covers loan exposure under LTV limit."""
        if isinstance(loan_state, ClmState):
            raw_exposure = loan_state.drawn_balance + loan_state.accrued_drawn_interest + loan_state.accrued_commitment_fee
        else:
            raw_exposure = loan_state.nominal_value + loan_state.accrued_interest
        loan_exposure = raw_exposure.quantize(CENT, rounding=ROUND_HALF_UP)
        summary = self.cdm_evaluator.evaluate_portfolio(
            collateral_portfolio,
            base_currency=base_currency,
            schedule=schedule,
            fx_rates=fx_rates,
        )
        net_collateral = summary.net_collateral_value
        covenant = Decimal(str(max_ltv_covenant))

        if net_collateral > Decimal("0.00"):
            current_ltv = (loan_exposure / net_collateral).quantize(PERCENT_4DEC, rounding=ROUND_HALF_UP)
        else:
            current_ltv = Decimal("1.0000") if loan_exposure > Decimal("0.00") else Decimal("0.0000")

        # Required collateral coverage: Exposure / LTV_covenant
        if covenant > Decimal("0.00"):
            required_collateral = (loan_exposure / covenant).quantize(CENT, rounding=ROUND_HALF_UP)
        else:
            required_collateral = loan_exposure

        is_satisfied = (net_collateral > Decimal("0.00") and current_ltv <= covenant) if loan_exposure > Decimal("0.00") else True
        shortfall = max(Decimal("0.00"), required_collateral - net_collateral)

        return ConvergenceGateResult(
            is_satisfied=is_satisfied,
            current_ltv=current_ltv,
            max_ltv_covenant=covenant,
            loan_exposure=loan_exposure,
            net_collateral_value=net_collateral,
            drawdown_permitted=is_satisfied,
            breach_alert_required=not is_satisfied,
            collateral_shortfall=shortfall,
        )
