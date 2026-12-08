"""Standard Dispatcher & Financial Invariant Composer.

Coordinates multi-standard verification, routing requirement nodes to BIAN, ACTUS,
and FINOS CDM, and composing 2i convergent intersection gates between debt and collateral.
"""

from dataclasses import dataclass
from decimal import Decimal, ROUND_HALF_UP
from enum import Enum
from typing import Any, Dict, List, Optional, Union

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


class FinancialStandardDispatcher:
    """Deterministically identifies the standard governing a node or operation."""

    _EXPLICIT_STANDARDS: Dict[str, StandardType] = {
        "FIBO": StandardType.FIBO,
        "ACTUS": StandardType.ACTUS,
        "FINOS_CDM": StandardType.FINOS_CDM,
        "CDM": StandardType.FINOS_CDM,
        "BIAN": StandardType.BIAN,
    }
    _NODE_TYPE_STANDARDS: Dict[str, StandardType] = {
        "debtcontract": StandardType.ACTUS,
        "loancontract": StandardType.ACTUS,
        "contractevent": StandardType.ACTUS,
        "contractstate": StandardType.ACTUS,
        "collateralportfolio": StandardType.FINOS_CDM,
        "collateralasset": StandardType.FINOS_CDM,
        "eligibilityrule": StandardType.FINOS_CDM,
        "referencedata": StandardType.FINOS_CDM,
        "servicedomain": StandardType.BIAN,
        "controlrecord": StandardType.BIAN,
    }

    def route_node(self, node: Dict[str, Any], strict: bool = False) -> StandardType:
        """Route a specification node to its governing standard."""
        explicit = str(node.get("standard", "")).upper()
        if explicit in self._EXPLICIT_STANDARDS:
            return self._EXPLICIT_STANDARDS[explicit]
        if node.get("standard_ref"):
            return StandardType.FIBO

        node_type = str(node.get("type", "")).lower()
        if node_type in self._NODE_TYPE_STANDARDS:
            return self._NODE_TYPE_STANDARDS[node_type]
        if "contract_type" in node:
            return StandardType.ACTUS
        if "assets" in node or "haircut" in node:
            return StandardType.FINOS_CDM
        if strict:
            raise ValueError(f"Unknown node standard for type={node_type!r}")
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
