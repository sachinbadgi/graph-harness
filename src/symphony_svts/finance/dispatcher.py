"""Standard Dispatcher & Financial Invariant Composer.

Coordinates multi-standard verification, routing requirement nodes to BIAN, ACTUS,
and FINOS CDM, and composing 2i convergent intersection gates between debt and collateral.
"""

from dataclasses import dataclass
from decimal import Decimal, ROUND_HALF_UP
from enum import Enum
from typing import Any, Dict, List, Optional

from symphony_svts.finance._constants import CENT, PERCENT_4DEC
from symphony_svts.finance.actus import ActusContractState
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


class FinancialStandardDispatcher:
    """Deterministically identifies the standard governing a node or operation."""

    def route_node(self, node: Dict[str, Any]) -> StandardType:
        """Route a specification node to its governing standard."""
        if str(node.get("standard", "")).upper() == "FIBO":
            return StandardType.FIBO
        node_type = str(node.get("type", "")).lower()

        # ACTUS: Debt contract, amortization, cash flows
        if node_type in ("debtcontract", "loancontract") or "contract_type" in node:
            return StandardType.ACTUS

        # FINOS CDM: Pledged collateral, haircut matrix, margin calls
        if node_type in ("collateralportfolio", "collateralasset") or "assets" in node or "haircut" in node:
            return StandardType.FINOS_CDM

        # BIAN: Service domains, control records, REST endpoints
        return StandardType.BIAN


class FinancialInvariantComposer:
    """Composes cross-standard financial invariants (e.g., ACTUS Exposure vs. CDM Collateral)."""

    def __init__(self, cdm_evaluator: Optional[CdmCollateralEvaluator] = None):
        self.cdm_evaluator = cdm_evaluator or CdmCollateralEvaluator()

    def evaluate_2i_collateral_gate(
        self,
        loan_state: ActusContractState,
        collateral_portfolio: List[CollateralAsset],
        max_ltv_covenant: Decimal,
        base_currency: str = "USD",
        schedule: Optional[EligibleCollateralSchedule] = None,
    ) -> ConvergenceGateResult:
        """Evaluate a 2i convergence gate: verifies that net collateral covers loan exposure under LTV limit."""
        loan_exposure = (loan_state.nominal_value + loan_state.accrued_interest).quantize(CENT)
        summary = self.cdm_evaluator.evaluate_portfolio(
            collateral_portfolio,
            base_currency=base_currency,
            schedule=schedule,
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

        is_satisfied = current_ltv <= covenant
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
