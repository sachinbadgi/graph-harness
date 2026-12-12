"""Zero-dependency commercial lending web application using standard library http.server.

Coordinates:
- ACTUS PAM loan contract state transitions.
- FINOS CDM collateral haircuts and net valuations.
- BIAN service domain boundaries and 2i LTV covenant gate evaluations.
"""

from decimal import Decimal, ROUND_HALF_UP
import html
from http.server import HTTPServer, BaseHTTPRequestHandler
import json
import threading
import urllib.parse
from urllib.parse import urlparse, quote
from typing import Any, Dict, List, Optional, Tuple

from symphony_svts.finance.actus import ActusPAM, ActusCLM, ClmState, ActusEventType, ActusContractState
from symphony_svts.finance.cdm import (
    AssetClass,
    CollateralAsset,
    EligibleCollateralSchedule,
    RATING_TIERS,
)
from symphony_svts.finance.dispatcher import FinancialInvariantComposer, ConvergenceGateResult


class LendingAppModel:
    """In-memory domain model coordinating ACTUS loan, CDM collateral, and 2i covenant gates."""

    def __init__(self) -> None:
        self._lock = threading.RLock()
        self.composer = FinancialInvariantComposer()
        self.max_ltv_covenant = Decimal("0.75")
        from pathlib import Path
        cdm_path = Path(__file__).resolve().parent.parent / "standards" / "cdm" / "eligible-collateral-schedule-1.json"
        self.schedule = EligibleCollateralSchedule.from_cdm_json(str(cdm_path))
        self.reset()

    def reset(self) -> None:
        """Reset state back to initial pre-drawdown baseline."""
        with self._lock:
            self.loan = ActusPAM(
                contract_id="CORP-LOAN-CRE-2026",
                notional=Decimal("2000000.00"),
                nominal_rate=Decimal("0.055"),
            )
            self.loan_state = self.loan.initial_state()
            self.rcf = ActusCLM(
                facility_id="FAC-RCF-01",
                facility_limit=Decimal("3000000.00"),
                drawn_rate=Decimal("0.060"),
                commitment_fee_rate=Decimal("0.005"),
            )
            self.rcf_state: ClmState = self.rcf.initial_state()
            self.term_cumulative_drawn: Decimal = Decimal("0.00")
            self.facility_frozen: Dict[str, bool] = {"FAC-TERM-01": False, "FAC-RCF-01": False}
            self.pending_rcf_drawdown: Optional[Decimal] = None
            self.pending_limit_amendments: Dict[str, Decimal] = {}
            self.pending_substitutions: Dict[str, CollateralAsset] = {}
            self.collateral_assets = [
                CollateralAsset(
                    asset_id="UST-5Y-001",
                    asset_class=AssetClass.SOVEREIGN_BOND,
                    currency="USD",
                    market_value=Decimal("3000000.00"),
                    credit_rating="AAA",
                    maturity_years=Decimal("5.0"),
                )
            ]
            self.is_drawn = False
            self.is_shocked = False
            self.loan_status = "INITIAL"
            self.last_error: Optional[str] = None
            self.was_shocked_and_cured: bool = False
            self.pending_drawdown: bool = False
            self.pending_collateral: List[CollateralAsset] = []
            self.pending_releases: List[str] = []
            self.margin_region_state: str = "HEALTHY"
            self.valuation_retries: int = 0
            self.max_valuation_retries: int = 2
            self.outages: Dict[str, bool] = {}
            self.current_as_of: str = "CURRENT"
            self.audit_log: List[Dict[str, str]] = []

    def effective_frozen(self, facility_id: str) -> bool:
        """Return True if facility is manually frozen or in margin call."""
        return self.facility_frozen.get(facility_id, False) or (self.margin_region_state != "HEALTHY")

    def _facility_utilized(self, facility_id: str) -> Decimal:
        if facility_id == "FAC-RCF-01":
            return self.rcf_state.drawn_balance
        return self.loan_state.nominal_value if self.is_drawn else Decimal("0.00")

    def _facility_limit(self, facility_id: str) -> Decimal:
        if facility_id == "FAC-RCF-01":
            return self.rcf_state.facility_limit
        return self.loan.notional

    def _record_audit(self, role: str, action: str, detail: str) -> None:
        gate = self.evaluate_gate()
        as_of = self.current_as_of or "CURRENT"
        if as_of == "CURRENT":
            epoch = "CURRENT"
        elif as_of < "2026-01-01":
            epoch = "Epoch_Legacy2019" if as_of.startswith("2019") else "Historic_PreCutover"
        else:
            epoch = "Cutover_2026"
        self.audit_log.append({
            "seq": str(len(self.audit_log) + 1),
            "as_of": as_of,
            "epoch": epoch,
            "role": role,
            "action": action,
            "detail": detail,
            "ltv": f"{(gate.current_ltv * Decimal('100')):.2f}%",
        })

    def propose_drawdown(self, facility_id: str = "FAC-TERM-01", amount: Optional[Decimal] = None) -> Tuple[bool, str]:
        """Propose loan drawdown under Maker-Checker dual control."""
        with self._lock:
            if self.effective_frozen(facility_id):
                return False, f"Facility {facility_id} is frozen"
            if facility_id == "FAC-RCF-01":
                if amount is None or amount < Decimal("1.00"):
                    return False, "RCF drawdown amount must be >= 1"
                if amount > self.rcf_state.undrawn_limit:
                    return False, f"Drawdown ${amount:,.2f} exceeds RCF headroom ${self.rcf_state.undrawn_limit:,.2f}"
                self.pending_rcf_drawdown = Decimal(str(amount)).quantize(Decimal("0.01"), rounding=ROUND_HALF_UP)
                self._record_audit("MAKER", "PROPOSE_DRAWDOWN", f"Proposed ${self.pending_rcf_drawdown:,.2f} RCF drawdown on {facility_id}")
                return True, "RCF drawdown proposed successfully"
            if self.is_drawn:
                return False, "Loan is already drawn"
            self.pending_drawdown = True
            self.loan_status = "DRAWDOWN_PROPOSED"
            self._record_audit("MAKER", "PROPOSE_DRAWDOWN", f"Proposed ${self.loan.notional:,.2f} PAM drawdown")
            return True, "Drawdown proposed successfully"

    def cancel_drawdown(self) -> Tuple[bool, str]:
        """Recall a pending drawdown proposal before Checker authorization."""
        with self._lock:
            if not self.pending_drawdown:
                return False, "No pending drawdown proposal"
            self.pending_drawdown = False
            self.loan_status = "INITIAL"
            self._record_audit("MAKER", "CANCEL_DRAWDOWN", "Recalled pending drawdown proposal")
            return True, "Drawdown proposal recalled"

    def authorize_drawdown(
        self, approved: bool = True, role: str = "CHECKER", reason: str = "", facility_id: str = "FAC-TERM-01"
    ) -> ConvergenceGateResult:
        """Authorize or reject loan drawdown under Four-Eyes Principle (CHECKER role required)."""
        with self._lock:
            if role != "CHECKER":
                raise PermissionError("Only CHECKER role can authorize drawdown proposals")

            if facility_id == "FAC-RCF-01":
                if self.pending_rcf_drawdown is None:
                    raise ValueError("No pending RCF drawdown proposal")
                if not approved:
                    self.pending_rcf_drawdown = None
                    self._record_audit("CHECKER", "REJECT_DRAWDOWN", reason or "RCF drawdown proposal rejected")
                    return self.evaluate_gate()
                if self.effective_frozen("FAC-RCF-01"):
                    raise ValueError("Facility FAC-RCF-01 is frozen")
                amt = self.pending_rcf_drawdown
                if amt > self.rcf_state.undrawn_limit:
                    raise ValueError("RCF drawdown exceeds available headroom")
                term_val = self.loan_state.nominal_value if self.is_drawn else Decimal("0.00")
                sim_state = ActusContractState(
                    nominal_value=term_val + self.rcf_state.drawn_balance + amt,
                    accrued_interest=Decimal("0.00"),
                    nominal_rate=self.rcf.drawn_rate,
                )
                gate = self.composer.evaluate_2i_collateral_gate(
                    loan_state=sim_state,
                    collateral_portfolio=self.collateral_assets,
                    max_ltv_covenant=self.max_ltv_covenant,
                    schedule=self.schedule,
                )
                if not gate.is_satisfied:
                    return gate
                self.rcf_state, _ = self.rcf.drawdown(self.rcf_state, amt)
                self.pending_rcf_drawdown = None
                self._record_audit("CHECKER", "AUTHORIZE_DRAWDOWN", f"Disbursed ${amt:,.2f} on {facility_id} (ACTUS CLM)")
                return gate

            if not approved:
                self.pending_drawdown = False
                self.loan_status = "INITIAL"
                self._record_audit("CHECKER", "REJECT_DRAWDOWN", reason or "Drawdown proposal rejected")
                return self.evaluate_gate()

            if self.effective_frozen("FAC-TERM-01"):
                raise ValueError("Facility FAC-TERM-01 is frozen")

            # Check projected gate before drawdown
            sim_state = ActusContractState(
                nominal_value=self.loan.notional + self.rcf_state.drawn_balance,
                accrued_interest=Decimal("0.00"),
                nominal_rate=self.loan.nominal_rate,
            )
            gate = self.composer.evaluate_2i_collateral_gate(
                loan_state=sim_state,
                collateral_portfolio=self.collateral_assets,
                max_ltv_covenant=self.max_ltv_covenant,
                schedule=self.schedule,
            )
            if not gate.is_satisfied:
                return gate

            self.loan_state, _ = self.loan.apply_event(self.loan_state, ActusEventType.IED)
            self.is_drawn = True
            self.term_cumulative_drawn += self.loan.notional
            self.pending_drawdown = False
            self.loan_status = "ACTIVE PERFORMING"
            self._record_audit("CHECKER", "AUTHORIZE_DRAWDOWN", f"Disbursed ${self.loan.notional:,.2f} (ACTUS IED)")
            return gate

    def propose_collateral(self, asset: CollateralAsset) -> Tuple[bool, str]:
        """Propose new collateral asset under Maker-Checker dual control without affecting active net collateral."""
        if asset.asset_class not in self.schedule.allowed_asset_classes:
            msg = f"Asset class {asset.asset_class} not allowed by eligibility schedule"
            self.last_error = msg
            return False, msg

        if asset.currency.upper() not in self.schedule.allowed_currencies:
            msg = f"Currency {asset.currency} not allowed by eligibility schedule"
            self.last_error = msg
            return False, msg

        if self.schedule.min_credit_rating and asset.credit_rating:
            asset_tier = RATING_TIERS.get(asset.credit_rating.upper(), 0)
            min_tier = RATING_TIERS.get(self.schedule.min_credit_rating, 0)
            if asset_tier < min_tier:
                msg = f"Credit rating {asset.credit_rating} is below required investment grade {self.schedule.min_credit_rating}"
                self.last_error = msg
                return False, msg

        if not self.schedule.is_eligible(asset):
            msg = "Asset failed eligibility criteria"
            self.last_error = msg
            return False, msg

        self.pending_collateral.append(asset)
        self.last_error = None
        self._record_audit("MAKER", "PROPOSE_COLLATERAL", f"Proposed {asset.asset_id} (${asset.market_value:,.2f})")
        return True, "OK"

    def cancel_collateral(self, asset_id: str) -> Tuple[bool, str]:
        """Recall a pending collateral proposal before Checker review."""
        for a in self.pending_collateral:
            if a.asset_id == asset_id:
                self.pending_collateral.remove(a)
                self._record_audit("MAKER", "CANCEL_COLLATERAL", f"Recalled {asset_id}")
                return True, "Proposal recalled"
        return False, f"Asset {asset_id} not found in pending collateral"

    def propose_release_collateral(self, asset_id: str) -> Tuple[bool, str]:
        """Propose releasing an active collateral asset, gated by projected 2i LTV check."""
        remaining = [a for a in self.collateral_assets if a.asset_id != asset_id]
        if len(remaining) == len(self.collateral_assets):
            return False, f"Asset {asset_id} not found in active collateral"
        if asset_id in self.pending_releases:
            return False, f"Release already pending for {asset_id}"

        exposure = (
            self.loan_state
            if self.is_drawn
            else ActusContractState(nominal_value=self.loan.notional, accrued_interest=Decimal("0.00"), nominal_rate=self.loan.nominal_rate)
        )
        projected = self.composer.evaluate_2i_collateral_gate(
            loan_state=exposure,
            collateral_portfolio=remaining,
            max_ltv_covenant=self.max_ltv_covenant,
            schedule=self.schedule,
        )
        if not projected.is_satisfied:
            msg = f"Release blocked: releasing {asset_id} would breach {self.max_ltv_covenant * 100:.2f}% LTV (projected {(projected.current_ltv * 100):.2f}%, shortfall ${projected.collateral_shortfall:,.2f})"
            self.last_error = msg
            return False, msg

        self.pending_releases.append(asset_id)
        self.last_error = None
        self._record_audit("MAKER", "PROPOSE_RELEASE", f"Proposed release of {asset_id}")
        return True, "Release proposed"

    def authorize_release_collateral(self, asset_id: str, approved: bool = True, role: str = "CHECKER") -> Tuple[bool, str]:
        """Authorize or reject a pending collateral release under Four-Eyes Principle."""
        if role != "CHECKER":
            raise PermissionError("Only CHECKER role can authorize collateral release")
        if asset_id not in self.pending_releases:
            return False, f"No pending release for {asset_id}"

        self.pending_releases.remove(asset_id)
        if not approved:
            self._record_audit("CHECKER", "REJECT_RELEASE", f"Rejected release of {asset_id}")
            return True, "Release rejected"

        self.collateral_assets = [a for a in self.collateral_assets if a.asset_id != asset_id]
        self._record_audit("CHECKER", "AUTHORIZE_RELEASE", f"Released {asset_id} from collateral pool")
        return True, "Collateral released"

    def authorize_collateral(self, asset_id: str, approved: bool = True, role: str = "CHECKER") -> Tuple[bool, str]:
        """Authorize proposed collateral under Four-Eyes Principle (CHECKER role required)."""
        if role != "CHECKER":
            raise PermissionError("Only CHECKER role can authorize collateral proposals")

        target: Optional[CollateralAsset] = None
        for a in self.pending_collateral:
            if a.asset_id == asset_id:
                target = a
                break

        if not target:
            return False, f"Asset {asset_id} not found in pending collateral"

        self.pending_collateral.remove(target)
        if not approved:
            self._record_audit("CHECKER", "REJECT_COLLATERAL", f"Rejected {asset_id}")
            return True, "Collateral rejected"

        self.collateral_assets.append(target)
        gate = self.evaluate_gate()
        self.last_error = None
        if gate.is_satisfied:
            self.margin_region_state = "HEALTHY"
            if self.is_shocked:
                self.was_shocked_and_cured = True
                self.is_shocked = False
        self._record_audit("CHECKER", "AUTHORIZE_COLLATERAL", f"Approved {asset_id} (${target.market_value:,.2f})")
        return True, "OK"

    def pledge_collateral(self, asset: CollateralAsset) -> Tuple[bool, str]:
        """Pledge a new collateral asset if it satisfies FINOS CDM eligibility criteria."""
        if asset.asset_class not in self.schedule.allowed_asset_classes:
            msg = f"Asset class {asset.asset_class} not allowed by eligibility schedule"
            self.last_error = msg
            return False, msg

        if asset.currency.upper() not in self.schedule.allowed_currencies:
            msg = f"Currency {asset.currency} not allowed by eligibility schedule"
            self.last_error = msg
            return False, msg

        if self.schedule.min_credit_rating and asset.credit_rating:
            asset_tier = RATING_TIERS.get(asset.credit_rating.upper(), 0)
            min_tier = RATING_TIERS.get(self.schedule.min_credit_rating, 0)
            if asset_tier < min_tier:
                msg = f"Credit rating {asset.credit_rating} is below required investment grade {self.schedule.min_credit_rating}"
                self.last_error = msg
                return False, msg

        if not self.schedule.is_eligible(asset):
            msg = "Asset failed eligibility criteria"
            self.last_error = msg
            return False, msg

        self.collateral_assets.append(asset)
        gate = self.evaluate_gate()
        self.last_error = None
        if self.is_shocked and gate.is_satisfied:
            self.was_shocked_and_cured = True
        self._record_audit("MAKER", "PLEDGE_COLLATERAL", f"Pledged {asset.asset_id} (${asset.market_value:,.2f})")
        return True, "OK"

    def drawdown(self) -> ConvergenceGateResult:
        """Disburse loan notional via ACTUS Initial Exchange Date (IED) event if covenant permits."""
        # Check projected gate before drawdown
        sim_state = ActusContractState(
            nominal_value=self.loan.notional,
            accrued_interest=Decimal("0.00"),
            nominal_rate=self.loan.nominal_rate,
        )
        gate = self.composer.evaluate_2i_collateral_gate(
            loan_state=sim_state,
            collateral_portfolio=self.collateral_assets,
            max_ltv_covenant=self.max_ltv_covenant,
            schedule=self.schedule,
        )
        if not gate.is_satisfied:
            return gate

        self.loan_state, _ = self.loan.apply_event(self.loan_state, ActusEventType.IED)
        self.is_drawn = True
        self.term_cumulative_drawn += self.loan.notional
        self.loan_status = "ACTIVE PERFORMING"
        return gate

    def repay_principal(self, amount: Decimal, role: str = "MAKER", facility_id: str = "FAC-TERM-01") -> Tuple[bool, str]:
        """Execute principal paydown (ACTUS PR / CLM repay) to reduce exposure or cure an LTV breach."""
        with self._lock:
            pay = Decimal(str(amount)).quantize(Decimal("0.01"), rounding=ROUND_HALF_UP)
            if facility_id == "FAC-RCF-01":
                if self.rcf_state.drawn_balance <= Decimal("0.00"):
                    return False, "No active RCF drawn balance to repay"
                if pay <= Decimal("0.00") or pay > self.rcf_state.drawn_balance:
                    return False, f"Repayment amount must be between $0.01 and ${self.rcf_state.drawn_balance:,.2f}"
                self.rcf_state, _ = self.rcf.repay(self.rcf_state, pay)
                gate = self.evaluate_gate()
                if gate.is_satisfied:
                    self.margin_region_state = "HEALTHY"
                    if self.is_shocked:
                        self.was_shocked_and_cured = True
                        self.is_shocked = False
                self._record_audit(role, "RCF_REPAYMENT", f"Repaid ${pay:,.2f} on {facility_id}; remaining ${self.rcf_state.drawn_balance:,.2f}")
                return True, f"Repaid ${pay:,.2f}"

            if not self.is_drawn or self.loan_state.nominal_value <= Decimal("0.00"):
                return False, "No active drawn balance to repay"
            if pay <= Decimal("0.00") or pay > self.loan_state.nominal_value:
                return False, f"Repayment amount must be between $0.01 and ${self.loan_state.nominal_value:,.2f}"

            new_nominal = (self.loan_state.nominal_value - pay).quantize(Decimal("0.01"), rounding=ROUND_HALF_UP)
            self.loan_state = ActusContractState(
                nominal_value=new_nominal,
                accrued_interest=self.loan_state.accrued_interest,
                nominal_rate=self.loan_state.nominal_rate,
                performance=self.loan_state.performance,
            )
            if new_nominal == Decimal("0.00"):
                self.loan_status = "REPAID"
            gate = self.evaluate_gate()
            if gate.is_satisfied:
                self.margin_region_state = "HEALTHY"
                if self.is_shocked:
                    self.was_shocked_and_cured = True
                    self.is_shocked = False
            self._record_audit(role, "PRINCIPAL_REPAYMENT", f"Repaid ${pay:,.2f} (ACTUS PR); remaining ${new_nominal:,.2f}")
            return True, f"Repaid ${pay:,.2f}"

    def shock_market(self) -> ConvergenceGateResult:
        """Simulate market price shock reducing existing collateral values by 16.67%."""
        factor = Decimal("5") / Decimal("6")
        self.collateral_assets = [
            CollateralAsset(
                asset_id=a.asset_id,
                asset_class=a.asset_class,
                currency=a.currency,
                market_value=(Decimal(str(a.market_value)) * factor).quantize(Decimal("0.01"), rounding=ROUND_HALF_UP),
                credit_rating=a.credit_rating,
                maturity_years=a.maturity_years,
            )
            for a in self.collateral_assets
        ]
        self.is_shocked = True
        self.was_shocked_and_cured = False
        self.last_error = None
        self._record_audit("SYSTEM", "MARKET_SHOCK", "Applied -16.67% mark-to-market shock to collateral pool")
        gate = self.evaluate_gate()
        if gate.breach_alert_required:
            self.margin_region_state = "MARGIN_CALL_PENDING"
            self.valuation_retries = 0
        return gate

    def retry_margin_valuation(
        self, oracle_ok: bool, cure_amount: Decimal = Decimal("0.00"), role: str = "MAKER"
    ) -> Tuple[bool, str]:
        """Guarded retry statechart for async margin valuation & convergence."""
        if role not in ("MAKER", "CHECKER"):
            return False, "Authentication required"
        if self.margin_region_state != "MARGIN_CALL_PENDING":
            return False, f"Cannot retry valuation from state {self.margin_region_state}"
        gate = self.evaluate_gate()
        if oracle_ok and (not gate.breach_alert_required or cure_amount >= gate.collateral_shortfall):
            if cure_amount > Decimal("0.00"):
                self.pledge_collateral(
                    CollateralAsset(
                        asset_id=f"CURE-CASH-{self.valuation_retries + 1}",
                        asset_class=AssetClass.CASH,
                        currency="USD",
                        market_value=cure_amount,
                        credit_rating="AAA",
                    )
                )
            self.margin_region_state = "HEALTHY"
            self.valuation_retries = 0
            self.is_shocked = False
            self.was_shocked_and_cured = True
            self._record_audit(role, "VALUATION_CONVERGED", "Margin call cured via async valuation")
            return True, "Converged to HEALTHY"
        self.valuation_retries += 1
        if self.valuation_retries >= self.max_valuation_retries:
            self.margin_region_state = "ESCALATED_RISK_REVIEW"
            self._record_audit(role, "VALUATION_ESCALATED", f"Retries exhausted ({self.valuation_retries})")
            return False, "Escalated to ESCALATED_RISK_REVIEW"
        self._record_audit(role, "VALUATION_RETRY", f"Transient valuation failure #{self.valuation_retries}")
        return False, f"Retry {self.valuation_retries}/{self.max_valuation_retries} pending"

    def resolve_escalated_margin(self, role: str = "CHECKER") -> Tuple[bool, str]:
        """Checker-only override to resolve an escalated margin review."""
        if role != "CHECKER":
            raise PermissionError("Only CHECKER role can resolve escalated margin reviews")
        if self.margin_region_state != "ESCALATED_RISK_REVIEW":
            return False, f"Not in ESCALATED_RISK_REVIEW (current: {self.margin_region_state})"
        self.margin_region_state = "HEALTHY"
        self.valuation_retries = 0
        self.is_shocked = False
        self._record_audit(role, "ESCALATION_RESOLVED", "Checker resolved escalated margin review")
        return True, "Resolved to HEALTHY"

    def propose_limit_amendment(self, facility_id: str, new_limit: Decimal, role: str = "MAKER") -> Tuple[bool, str, int]:
        """Propose a post-approval facility limit amendment under Maker-Checker control."""
        with self._lock:
            if facility_id not in ("FAC-TERM-01", "FAC-RCF-01"):
                return False, f"Unknown facility_id: {facility_id}", 422
            lim = Decimal(str(new_limit)).quantize(Decimal("0.01"), rounding=ROUND_HALF_UP)
            if lim < Decimal("1.00"):
                return False, "new_limit must be >= 1", 422
            utilized = self._facility_utilized(facility_id)
            pending = self.pending_rcf_drawdown or Decimal("0.00") if facility_id == "FAC-RCF-01" else (self.loan.notional if self.pending_drawdown else Decimal("0.00"))
            if lim < utilized + pending:
                return False, f"new_limit ${lim:,.2f} cannot be below utilized + pending (${utilized + pending:,.2f})", 409
            self.pending_limit_amendments[facility_id] = lim
            self._record_audit(role, "PROPOSE_LIMIT_AMEND", f"Proposed {facility_id} limit -> ${lim:,.2f}")
            return True, "Limit amendment proposed", 200

    def authorize_limit_amendment(self, facility_id: str, approved: bool = True, role: str = "CHECKER") -> Tuple[bool, str, int]:
        """Authorize or reject a pending facility limit amendment (CHECKER only)."""
        with self._lock:
            if role != "CHECKER":
                return False, "Forbidden: CHECKER role required", 403
            if facility_id not in ("FAC-TERM-01", "FAC-RCF-01"):
                return False, f"Unknown facility_id: {facility_id}", 422
            if facility_id not in self.pending_limit_amendments:
                return False, f"No pending limit amendment for {facility_id}", 409
            lim = self.pending_limit_amendments.pop(facility_id)
            if not approved:
                self._record_audit(role, "REJECT_LIMIT_AMEND", f"Rejected {facility_id} limit amendment")
                return True, "Limit amendment rejected", 200
            utilized = self._facility_utilized(facility_id)
            if lim < utilized:
                return False, f"new_limit ${lim:,.2f} is below utilized ${utilized:,.2f}", 409
            if facility_id == "FAC-RCF-01":
                self.rcf = ActusCLM(
                    facility_id="FAC-RCF-01",
                    facility_limit=lim,
                    drawn_rate=self.rcf.drawn_rate,
                    commitment_fee_rate=self.rcf.commitment_fee_rate,
                )
                self.rcf_state = ClmState(
                    facility_limit=lim,
                    drawn_balance=self.rcf_state.drawn_balance,
                    undrawn_limit=max(Decimal("0.00"), lim - self.rcf_state.drawn_balance),
                    drawn_rate=self.rcf_state.drawn_rate,
                    commitment_fee_rate=self.rcf_state.commitment_fee_rate,
                    accrued_drawn_interest=self.rcf_state.accrued_drawn_interest,
                    accrued_commitment_fee=self.rcf_state.accrued_commitment_fee,
                    performance=self.rcf_state.performance,
                )
            else:
                self.loan = ActusPAM(contract_id=self.loan.contract_id, notional=lim, nominal_rate=self.loan.nominal_rate)
            self._record_audit(role, "AUTHORIZE_LIMIT_AMEND", f"Authorized {facility_id} limit -> ${lim:,.2f}")
            return True, "Limit amendment authorized", 200

    def set_facility_freeze(self, facility_id: str, frozen: bool, role: str = "CHECKER") -> Tuple[bool, str, int]:
        """Manually freeze or unfreeze a facility (CHECKER only)."""
        with self._lock:
            if role != "CHECKER":
                return False, "Forbidden: CHECKER role required", 403
            if facility_id not in ("FAC-TERM-01", "FAC-RCF-01"):
                return False, f"Unknown facility_id: {facility_id}", 422
            if not frozen:
                gate = self.evaluate_gate()
                if self.margin_region_state != "HEALTHY" or not gate.is_satisfied:
                    return False, "Cannot unfreeze facility while margin call or LTV breach is active", 409
            self.facility_frozen[facility_id] = frozen
            action = "FREEZE_FACILITY" if frozen else "UNFREEZE_FACILITY"
            self._record_audit(role, action, f"{'Froze' if frozen else 'Unfroze'} {facility_id}")
            return True, f"Facility {facility_id} {'frozen' if frozen else 'unfrozen'}", 200

    def revalue_collateral(self, asset_id: str, market_value: Decimal, role: str = "MAKER") -> Tuple[bool, str, int]:
        """Mark-to-market revaluation of a pledged collateral asset."""
        with self._lock:
            mv = Decimal(str(market_value)).quantize(Decimal("0.01"), rounding=ROUND_HALF_UP)
            if mv < Decimal("1.00"):
                return False, "market_value must be >= 1", 422
            found = False
            updated: List[CollateralAsset] = []
            for a in self.collateral_assets:
                if a.asset_id == asset_id:
                    found = True
                    updated.append(CollateralAsset(
                        asset_id=a.asset_id, asset_class=a.asset_class, currency=a.currency,
                        market_value=mv, credit_rating=a.credit_rating, maturity_years=a.maturity_years,
                    ))
                else:
                    updated.append(a)
            if not found:
                return False, f"Collateral asset {asset_id} not found", 404
            self.collateral_assets = updated
            gate = self.evaluate_gate()
            if not gate.is_satisfied:
                self.margin_region_state = "MARGIN_CALL_PENDING"
                self.is_shocked = True
                self.valuation_retries = 0
            else:
                self.margin_region_state = "HEALTHY"
                self.is_shocked = False
            self._record_audit(role, "REVALUE_COLLATERAL", f"Revalued {asset_id} to ${mv:,.2f} (LTV {(gate.current_ltv * 100):.2f}%)")
            return True, "Collateral revalued", 200

    def propose_collateral_substitution(self, release_asset_id: str, new_asset: CollateralAsset, role: str = "MAKER") -> Tuple[bool, str, int]:
        """Propose atomic collateral substitution (release old asset + pledge new asset)."""
        with self._lock:
            if not any(a.asset_id == release_asset_id for a in self.collateral_assets):
                return False, f"Active collateral {release_asset_id} not found", 409
            if release_asset_id in self.pending_releases:
                return False, f"Asset {release_asset_id} has a pending release", 409
            if not self.schedule.is_eligible(new_asset):
                return False, f"Replacement asset {new_asset.asset_id} failed CDM eligibility", 422
            projected_pool = [a for a in self.collateral_assets if a.asset_id != release_asset_id] + [new_asset]
            gate = self.composer.evaluate_2i_collateral_gate(
                loan_state=self._effective_exposure_state(),
                collateral_portfolio=projected_pool,
                max_ltv_covenant=self.max_ltv_covenant,
                schedule=self.schedule,
            )
            if not gate.is_satisfied:
                return False, f"Substitution blocked: projected LTV {(gate.current_ltv * 100):.2f}% exceeds {self.max_ltv_covenant * 100:.2f}%", 409
            self.pending_substitutions[release_asset_id] = new_asset
            self._record_audit(role, "PROPOSE_SUBSTITUTION", f"Proposed replacing {release_asset_id} with {new_asset.asset_id}")
            return True, "Substitution proposed", 200

    def authorize_collateral_substitution(self, release_asset_id: str, approved: bool = True, role: str = "CHECKER") -> Tuple[bool, str, int]:
        """Authorize or reject pending atomic collateral substitution (CHECKER only)."""
        with self._lock:
            if role != "CHECKER":
                return False, "Forbidden: CHECKER role required", 403
            if release_asset_id not in self.pending_substitutions:
                return False, f"No pending substitution for {release_asset_id}", 409
            new_asset = self.pending_substitutions.pop(release_asset_id)
            if not approved:
                self._record_audit(role, "REJECT_SUBSTITUTION", f"Rejected substitution of {release_asset_id}")
                return True, "Substitution rejected", 200
            if not any(a.asset_id == release_asset_id for a in self.collateral_assets) or not self.schedule.is_eligible(new_asset):
                return False, "Preconditions drifted before authorization", 409
            projected_pool = [a for a in self.collateral_assets if a.asset_id != release_asset_id] + [new_asset]
            gate = self.composer.evaluate_2i_collateral_gate(
                loan_state=self._effective_exposure_state(),
                collateral_portfolio=projected_pool,
                max_ltv_covenant=self.max_ltv_covenant,
                schedule=self.schedule,
            )
            if not gate.is_satisfied:
                return False, "Substitution would breach LTV at authorization time", 409
            self.collateral_assets = projected_pool
            if gate.is_satisfied:
                self.margin_region_state = "HEALTHY"
                self.is_shocked = False
            self._record_audit(role, "AUTHORIZE_SUBSTITUTION", f"Substituted {release_asset_id} -> {new_asset.asset_id}")
            return True, "Substitution authorized", 200

    def _effective_exposure_state(self) -> ActusContractState:
        term_exposure = (
            self.loan_state
            if self.is_drawn
            else ActusContractState(
                nominal_value=self.loan.notional,
                accrued_interest=Decimal("0.00"),
                nominal_rate=self.loan.nominal_rate,
            )
        )
        rcf_exposure = (
            self.rcf_state.drawn_balance
            + self.rcf_state.accrued_drawn_interest
            + self.rcf_state.accrued_commitment_fee
        )
        return ActusContractState(
            nominal_value=term_exposure.nominal_value + rcf_exposure,
            accrued_interest=term_exposure.accrued_interest,
            nominal_rate=term_exposure.nominal_rate,
        )

    def evaluate_gate(self) -> ConvergenceGateResult:
        """Evaluate 2i convergence gate against current or projected aggregate exposure."""
        return self.composer.evaluate_2i_collateral_gate(
            loan_state=self._effective_exposure_state(),
            collateral_portfolio=self.collateral_assets,
            max_ltv_covenant=self.max_ltv_covenant,
            schedule=self.schedule,
        )

    def get_state(self) -> Dict[str, Any]:
        """Return structured state representation."""
        gate = self.evaluate_gate()
        
        assets_list = []
        total_gross = Decimal("0.00")
        total_net = Decimal("0.00")
        for asset in self.collateral_assets:
            h = self.composer.cdm_evaluator.haircut_matrix.get_haircut(asset)
            m_val = Decimal(str(asset.market_value))
            n_val = (m_val * (Decimal("1.00") - h)).quantize(Decimal("0.01"), rounding=ROUND_HALF_UP)
            total_gross += m_val
            total_net += n_val
            assets_list.append({
                "asset_id": asset.asset_id,
                "asset_class": asset.asset_class.name if hasattr(asset.asset_class, "name") else str(asset.asset_class),
                "market_value": f"{m_val:.2f}",
                "haircut_pct": f"{h:.4f}",
                "net_value": f"{n_val:.2f}",
            })

        blended_haircut = (
            ((total_gross - total_net) / total_gross).quantize(Decimal("0.0001"), rounding=ROUND_HALF_UP)
            if total_gross > Decimal("0.00")
            else Decimal("0.0000")
        )

        first_asset = self.collateral_assets[0] if self.collateral_assets else None
        first_haircut = (
            self.composer.cdm_evaluator.haircut_matrix.get_haircut(first_asset)
            if first_asset
            else Decimal("0.00")
        )

        pending_collateral_list = []
        for asset in self.pending_collateral:
            h = self.composer.cdm_evaluator.haircut_matrix.get_haircut(asset)
            m_val = Decimal(str(asset.market_value))
            n_val = (m_val * (Decimal("1.00") - h)).quantize(Decimal("0.01"), rounding=ROUND_HALF_UP)
            pending_collateral_list.append({
                "asset_id": asset.asset_id,
                "asset_class": asset.asset_class.name if hasattr(asset.asset_class, "name") else str(asset.asset_class),
                "market_value": f"{m_val:.2f}",
                "haircut_pct": f"{h:.4f}",
                "net_value": f"{n_val:.2f}",
                "status": "PROPOSED",
            })

        return {
            "margin_region_state": self.margin_region_state,
            "valuation_retries": self.valuation_retries,
            "max_valuation_retries": self.max_valuation_retries,
            "pending_drawdown": self.pending_drawdown,
            "pending_collateral": pending_collateral_list,
            "pending_releases": list(self.pending_releases),
            "pending_limit_amendments": {k: f"{v:.2f}" for k, v in self.pending_limit_amendments.items()},
            "pending_substitutions": {k: v.asset_id for k, v in self.pending_substitutions.items()},
            "facilities": {
                "FAC-TERM-01": {
                    "facility_id": "FAC-TERM-01",
                    "revolving": False,
                    "limit": f"{self.loan.notional:.2f}",
                    "utilized": f"{(self.loan_state.nominal_value if self.is_drawn else Decimal('0.00')):.2f}",
                    "cumulative_drawn": f"{self.term_cumulative_drawn:.2f}",
                    "available_headroom": f"{max(Decimal('0.00'), self.loan.notional - self.term_cumulative_drawn):.2f}",
                    "is_frozen": self.facility_frozen.get("FAC-TERM-01", False),
                    "effective_frozen": self.effective_frozen("FAC-TERM-01"),
                },
                "FAC-RCF-01": {
                    "facility_id": "FAC-RCF-01",
                    "revolving": True,
                    "limit": f"{self.rcf_state.facility_limit:.2f}",
                    "utilized": f"{self.rcf_state.drawn_balance:.2f}",
                    "available_headroom": f"{self.rcf_state.undrawn_limit:.2f}",
                    "is_frozen": self.facility_frozen.get("FAC-RCF-01", False),
                    "effective_frozen": self.effective_frozen("FAC-RCF-01"),
                },
            },
            "audit_log": list(self.audit_log),
            "loan": {
                "contract_id": self.loan.contract_id,
                "notional_limit": f"{self.loan.notional:.2f}",
                "nominal_value": f"{self.loan_state.nominal_value:.2f}",
                "nominal_rate": f"{self.loan.nominal_rate}",
                "status": self.loan_status,
                "pending_drawdown": self.pending_drawdown,
            },
            "collateral": {
                "asset_id": first_asset.asset_id if first_asset else "",
                "asset_class": (
                    first_asset.asset_class.name
                    if hasattr(first_asset.asset_class, "name")
                    else str(first_asset.asset_class)
                ) if first_asset else "",
                "market_value": f"{first_asset.market_value:.2f}" if first_asset else "0.00",
                "haircut_pct": f"{first_haircut:.4f}",
                "net_value": f"{gate.net_collateral_value:.2f}",
                "total_gross_value": f"{total_gross:.2f}",
                "blended_haircut_pct": f"{blended_haircut:.4f}",
                "total_net_value": f"{gate.net_collateral_value:.2f}",
                "assets": assets_list,
                "pending_collateral": pending_collateral_list,
            },
            "covenant": {
                "max_ltv": f"{self.max_ltv_covenant:.2f}",
                "current_ltv": f"{gate.current_ltv:.4f}",
                "status": "COMPLIANT" if gate.is_satisfied else "BREACH",
                "drawdown_permitted": gate.drawdown_permitted and not self.is_drawn and not self.pending_drawdown,
                "shortfall": f"{gate.collateral_shortfall:.2f}",
            },
        }

    def render_html(
        self,
        query_params: Optional[Dict[str, List[str]]] = None,
        role: str = "MAKER",
        path: str = "/dashboard",
    ) -> str:
        """Render accessible HTML cockpit tailored for MAKER or CHECKER institutional role."""
        state = self.get_state()
        loan = state["loan"]
        collateral = state["collateral"]
        covenant = state["covenant"]

        is_breach = covenant["status"] == "BREACH"
        is_checker = role.upper() == "CHECKER"
        display_role = "Checker" if is_checker else "Maker"
        is_dashboard = "/dashboard" in path

        query_params = query_params or {}
        error_param = query_params.get("error", [""])[0]
        status_param = query_params.get("status", [""])[0]
        reason_param = query_params.get("reason", [""])[0]

        alert_html = ""
        if error_param == "ineligible":
            reason = html.escape(reason_param or self.last_error or "Credit rating BB is below required investment grade BBB")
            alert_html = f'<div role="alert">Collateral Ineligible: {reason}</div>'
        elif is_breach:
            ltv_pct = Decimal(covenant["current_ltv"]) * Decimal("100")
            covenant_pct = Decimal(covenant["max_ltv"]) * Decimal("100")
            shortfall_val = Decimal(covenant["shortfall"])
            alert_html = (
                f'<div role="alert">Margin Call Deficit: Pledged collateral LTV ({ltv_pct:.2f}%) '
                f'exceeds {covenant_pct:.2f}% covenant! Shortfall: ${shortfall_val:,.2f}</div>'
            )

        nom_val = Decimal(loan["nominal_value"])
        notional = Decimal(loan["notional_limit"])
        mkt_val = Decimal(collateral["market_value"])
        net_val = Decimal(collateral["net_value"])
        ltv_val = Decimal(covenant["current_ltv"]) * Decimal("100")
        cov_val = Decimal(covenant["max_ltv"]) * Decimal("100")

        status_cured_html = ""
        if status_param == "cured" or (not is_breach and self.was_shocked_and_cured):
            status_cured_html = (
                f'<div role="status">Covenant Restored: Collateral pledged successfully. '
                f'Current LTV ({ltv_val:.2f}%) compliant.</div>'
            )

        notification_html = ""
        if status_param == "collateral_proposed":
            notification_html = (
                '<div role="status" style="background: #ebf8ff; color: #2b6cb0; border-left: 4px solid #3182ce; padding: 12px 16px; border-radius: 6px; font-weight: bold; margin-bottom: 20px;">'
                '✓ Collateral proposed: Pending Verification (Dual Control: Awaiting Checker Authorization)'
                '</div>'
            )
        elif status_param == "collateral_authorized":
            notification_html = (
                '<div role="status" style="background: #c6f6d5; color: #22543d; border-left: 4px solid #38a169; padding: 12px 16px; border-radius: 6px; font-weight: bold; margin-bottom: 20px;">'
                '✓ Collateral allocation approved by Checker: Asset added to active portfolio.'
                '</div>'
            )
        elif status_param == "drawdown_proposed":
            notification_html = (
                '<div role="status" style="background: #ebf8ff; color: #2b6cb0; border-left: 4px solid #3182ce; padding: 12px 16px; border-radius: 6px; font-weight: bold; margin-bottom: 20px;">'
                '✓ Drawdown proposed: Pending Checker Authorization'
                '</div>'
            )
        elif status_param == "disbursed":
            notification_html = (
                '<div role="status" style="background: #c6f6d5; color: #22543d; border-left: 4px solid #38a169; padding: 12px 16px; border-radius: 6px; font-weight: bold; margin-bottom: 20px;">'
                '✓ Loan Drawdown Authorized: Funds Disbursed and ACTUS Contract Active'
                '</div>'
            )

        status_html = ""
        if loan["status"] == "ACTIVE PERFORMING":
            status_html = '<div role="status">ACTIVE PERFORMING</div>'
        elif status_param == "drawdown_proposed" or self.pending_drawdown:
            status_html = '<div role="status">Drawdown Pending Checker Authorization</div>'
        elif status_param == "collateral_proposed":
            status_html = '<div role="status">Collateral proposed: Pending Verification</div>'
        elif status_param == "collateral_authorized":
            status_html = '<div role="status">Collateral allocation approved by Checker</div>'
        elif status_param == "drawdown_rejected":
            status_html = '<div role="status">Drawdown proposal rejected by Checker</div>'
        elif status_param == "drawdown_cancelled":
            status_html = '<div role="status">Drawdown proposal recalled by Maker</div>'
        elif status_param == "collateral_cancelled":
            status_html = '<div role="status">Collateral proposal recalled by Maker</div>'
        elif status_param == "release_proposed":
            status_html = '<div role="status">Collateral release proposed: Pending Verification</div>'
        elif status_param == "release_authorized":
            status_html = '<div role="status">Collateral release processed by Checker</div>'
        elif status_param == "repaid":
            status_html = '<div role="status">Principal repayment applied (ACTUS PR)</div>'

        # Role bar (Dashboard header)
        if is_dashboard:
            role_bar = f"""<div style="display: flex; justify-content: space-between; align-items: center; background: #edf2f7; padding: 10px 16px; border-radius: 6px; margin: 16px 0;">
        <div role="status">Active Role: <strong>{display_role}</strong></div>
        <div><a href="/logout" style="color: #c53030; text-decoration: none; font-weight: 600;">Sign Out</a></div>
    </div>"""
        else:
            role_bar = ""

        # Drawdown controls
        if is_dashboard:
            if is_checker:
                if self.pending_drawdown and not self.is_drawn:
                    if not is_breach:
                        button_form = (
                            '<form action="/loan/drawdown/authorize" method="POST" style="display:inline-block; margin: 12px 6px 12px 0;">'
                            '<input type="hidden" name="action" value="approve">'
                            '<button type="submit" style="background:#2b6cb0; color:white;">Authorize Disbursement</button>'
                            '</form>'
                            '<form action="/loan/drawdown/authorize" method="POST" style="display:inline-block; margin: 12px 0;">'
                            '<input type="hidden" name="action" value="reject">'
                            '<input type="text" name="reason" aria-label="Rejection reason (optional)" placeholder="Rejection reason (optional)" style="padding:6px; margin-right:4px;" />'
                            '<button type="submit" style="background:#e53e3e; color:white;">Reject Drawdown</button>'
                            '</form>'
                        )
                    else:
                        button_form = (
                            '<button disabled style="background:#edf2f7; color:#a0aec0;">Authorize Disbursement (Blocked: LTV Breach)</button>'
                            '<form action="/loan/drawdown/authorize" method="POST" style="display:inline-block; margin-left: 8px;">'
                            '<input type="hidden" name="action" value="reject">'
                            '<button type="submit" style="background:#e53e3e; color:white;">Reject Drawdown</button>'
                            '</form>'
                        )
                elif self.is_drawn:
                    button_form = '<button disabled>Disbursed</button>'
                else:
                    button_form = '<span style="color: #718096; font-size: 13px;">Awaiting drawdown proposal from Maker</span>'
            else:
                # Maker view on dashboard
                if self.pending_drawdown and not self.is_drawn:
                    button_form = (
                        '<button disabled>Propose $2M Drawdown</button>'
                        '<form action="/loan/drawdown/cancel" method="POST" style="display:inline-block; margin-left: 8px;">'
                        '<button type="submit">Withdraw Drawdown Proposal</button>'
                        '</form>'
                    )
                elif self.is_drawn or is_breach:
                    button_form = '<button disabled>Propose $2M Drawdown</button>'
                else:
                    button_form = (
                        '<form action="/loan/drawdown/propose" method="POST" style="margin: 12px 0;">'
                        '<button type="submit">Propose $2M Drawdown</button>'
                        '</form>'
                    )
        else:
            # Direct view on /
            if self.is_drawn or is_breach:
                button_form = '<button disabled>Request $2M Drawdown</button>'
            else:
                button_form = (
                    '<form action="/drawdown" method="POST" style="margin: 12px 0;">'
                    '<button type="submit">Request $2M Drawdown</button>'
                    '</form>'
                )

        assets_list_html = ""
        for a in collateral["assets"]:
            a_mkt = Decimal(a["market_value"])
            a_h = Decimal(a["haircut_pct"]) * Decimal("100")
            a_net = Decimal(a["net_value"])
            safe_id = html.escape(str(a["asset_id"]))
            release_btn = ""
            if is_dashboard and not is_checker and a["asset_id"] not in self.pending_releases:
                release_btn = (
                    f' <form action="/collateral/release/propose" method="POST" style="display:inline-block; margin-left: 6px;">'
                    f'<input type="hidden" name="asset_id" value="{safe_id}">'
                    f'<button type="submit" style="padding:2px 8px; font-size:12px;">Propose Release</button>'
                    f'</form>'
                )
            assets_list_html += (
                f'<li class="metric">'
                f'• Asset ID: <strong>{safe_id}</strong> ({a["asset_class"]}) | '
                f'Market Value: <strong>${a_mkt:,.2f}</strong> | Haircut: <strong>{a_h:.2f}%</strong> | '
                f'Net Value: <strong>${a_net:,.2f}</strong>'
                f'{release_btn}'
                f'</li>'
            )
        if assets_list_html:
            assets_list_html = f'<ul style="list-style:none; padding-left:12px; margin:4px 0;">{assets_list_html}</ul>'

        pending_collateral_inline_html = ""
        if self.pending_collateral:
            items_inline = []
            for a in self.pending_collateral:
                h = self.composer.cdm_evaluator.haircut_matrix.get_haircut(a)
                a_mkt = Decimal(str(a.market_value))
                a_net = (a_mkt * (Decimal("1.00") - h)).quantize(Decimal("0.01"), rounding=ROUND_HALF_UP)
                a_h = h * Decimal("100")
                safe_id = html.escape(str(a.asset_id))
                safe_class = html.escape(str(a.asset_class.name if hasattr(a.asset_class, "name") else a.asset_class))
                items_inline.append(
                    f'<div class="metric" style="margin-left: 12px; color: #2b6cb0;">'
                    f'• Proposed Asset: <strong>{safe_id}</strong> ({safe_class}) | '
                    f'Market Value: <strong>${a_mkt:,.2f}</strong> | Haircut: <strong>{a_h:.2f}%</strong> | '
                    f'Net Value: <strong>${a_net:,.2f}</strong> '
                    f'<span style="background: #feebc8; color: #7b341e; padding: 2px 6px; border-radius: 4px; font-size: 12px; font-weight: 600;">(Pending Verification)</span>'
                    f'</div>'
                )
            pending_collateral_inline_html = (
                f'<div style="margin: 12px 0; padding: 10px; background: #ebf8ff; border: 1px dashed #3182ce; border-radius: 6px;">'
                f'<div style="font-weight: 600; color: #2b6cb0; margin-bottom: 6px;">Candidate Collateral Proposals (Awaiting Checker Authorization):</div>'
                f'{"".join(items_inline)}'
                f'<div style="font-size: 12px; color: #4a5568; margin-top: 6px;">* In accordance with BIAN & FINOS CDM Dual-Control standards, proposed collateral remains unallocated and does not increase borrowing base until approved by Checker.</div>'
                f'</div>'
            )

        # Pending authorizations section
        pending_html = ""
        if is_dashboard:
            pending_items = []
            if is_checker and self.pending_drawdown and not self.is_drawn:
                if not is_breach:
                    pending_items.append(
                        '<div style="margin: 8px 0;">'
                        '<strong>Pending Loan Drawdown Proposal:</strong> $2,000,000.00 PAM Drawdown awaiting authorization.'
                        '</div>'
                    )
                else:
                    pending_items.append(
                        '<div style="margin: 8px 0; color: #c53030;">'
                        '<strong>Pending Loan Drawdown:</strong> Blocked by LTV covenant breach (cure with collateral before authorizing).'
                        '</div>'
                    )

            if self.pending_collateral:
                collateral_items = ""
                for a in self.pending_collateral:
                    h = self.composer.cdm_evaluator.haircut_matrix.get_haircut(a)
                    a_mkt = Decimal(str(a.market_value))
                    a_net = (a_mkt * (Decimal("1.00") - h)).quantize(Decimal("0.01"), rounding=ROUND_HALF_UP)
                    a_h = h * Decimal("100")
                    safe_id = html.escape(str(a.asset_id))
                    safe_class = html.escape(str(a.asset_class.name if hasattr(a.asset_class, "name") else a.asset_class))
                    if is_checker:
                        actions = (
                            f'<form action="/collateral/authorize" method="POST" style="display:inline-block; margin-left: 8px;">'
                            f'<input type="hidden" name="asset_id" value="{safe_id}">'
                            f'<input type="hidden" name="action" value="approve">'
                            f'<button type="submit" style="background:#38a169; color:white;">Approve Allocation</button>'
                            f'</form>'
                            f'<form action="/collateral/authorize" method="POST" style="display:inline-block; margin-left: 4px;">'
                            f'<input type="hidden" name="asset_id" value="{safe_id}">'
                            f'<input type="hidden" name="action" value="reject">'
                            f'<button type="submit" style="background:#e53e3e; color:white;">Reject</button>'
                            f'</form>'
                        )
                    else:
                        actions = (
                            f'<span style="color:#718096; margin-left:8px;">(Pending Verification)</span>'
                            f'<form action="/collateral/cancel" method="POST" style="display:inline-block; margin-left: 6px;">'
                            f'<input type="hidden" name="asset_id" value="{safe_id}">'
                            f'<button type="submit" style="padding:2px 8px; font-size:12px;">Withdraw Proposal</button>'
                            f'</form>'
                        )

                    collateral_items += (
                        f'<div class="metric" style="margin-left: 12px; margin-bottom: 6px;">'
                        f'• Asset ID: <strong>{safe_id}</strong> ({safe_class}) | '
                        f'Market Value: <strong>${a_mkt:,.2f}</strong> | Haircut: <strong>{a_h:.2f}%</strong> | '
                        f'Net Value: <strong>${a_net:,.2f}</strong>'
                        f'{actions}'
                        f'</div>'
                    )
                pending_items.append(
                    f'<div style="margin: 8px 0;"><strong>Candidate Collateral Allocations:</strong></div>'
                    f'{collateral_items}'
                )

            if self.pending_releases:
                rel_items = ""
                for rel_id in self.pending_releases:
                    safe_rel = html.escape(rel_id)
                    if is_checker:
                        rel_actions = (
                            f'<form action="/collateral/release/authorize" method="POST" style="display:inline-block; margin-left: 8px;">'
                            f'<input type="hidden" name="asset_id" value="{safe_rel}">'
                            f'<input type="hidden" name="action" value="approve">'
                            f'<button type="submit" style="background:#38a169; color:white;">Approve Release</button>'
                            f'</form>'
                            f'<form action="/collateral/release/authorize" method="POST" style="display:inline-block; margin-left: 4px;">'
                            f'<input type="hidden" name="asset_id" value="{safe_rel}">'
                            f'<input type="hidden" name="action" value="reject">'
                            f'<button type="submit" style="background:#e53e3e; color:white;">Reject Release</button>'
                            f'</form>'
                        )
                    else:
                        rel_actions = '<span style="color:#718096; margin-left:8px;">(Pending Release Verification)</span>'
                    rel_items += f'<div class="metric" style="margin-left: 12px;">• Release Asset: <strong>{safe_rel}</strong>{rel_actions}</div>'
                pending_items.append(f'<div style="margin: 8px 0;"><strong>Pending Collateral Releases:</strong></div>{rel_items}')

            if pending_items:
                pending_html = (
                    f'<div style="margin-top: 20px;">'
                    f'<h2>Pending Authorizations</h2>'
                    f'{"".join(pending_items)}'
                    f'</div>'
                )
            elif is_checker:
                pending_html = (
                    f'<div style="margin-top: 20px;">'
                    f'<h2>Pending Authorizations</h2>'
                    f'<div>No pending authorizations requiring Four-Eyes review.</div>'
                    f'</div>'
                )

        # Collateral form section
        if is_dashboard:
            if not is_checker:
                # Maker view: Propose Collateral Asset
                suggested_id = f"CASH-00{len(self.pending_collateral) + len(collateral['assets']) + 1}"
                collateral_form_action = "/collateral/propose"
                collateral_form_heading = "Pledge New Collateral Asset"
                collateral_submit_text = "Submit Collateral Proposal"
                collateral_form_html = f"""<div>
        <h2>{collateral_form_heading}</h2>
        <form action="{collateral_form_action}" method="POST">
            <div style="margin: 8px 0;">
                <label for="asset_class">Asset Type</label>
                <select id="asset_class" name="asset_class">
                    <option value="CASH">CASH</option>
                    <option value="SOVEREIGN_BOND">SOVEREIGN_BOND</option>
                    <option value="CORPORATE_BOND">CORPORATE_BOND</option>
                    <option value="EQUITY">EQUITY</option>
                </select>
            </div>
            <div style="margin: 8px 0;">
                <label for="asset_id">Asset Identifier</label>
                <input type="text" id="asset_id" name="asset_id" value="{suggested_id}" />
            </div>
            <div style="margin: 8px 0;">
                <label for="market_value">Market Value ($)</label>
                <input type="text" inputmode="decimal" id="market_value" name="market_value" value="300000.00" />
            </div>
            <div style="margin: 8px 0;">
                <label for="currency">Currency</label>
                <select id="currency" name="currency">
                    <option value="USD">USD</option>
                    <option value="EUR">EUR</option>
                    <option value="GBP">GBP</option>
                </select>
            </div>
            <div style="margin: 8px 0;">
                <label for="credit_rating">Credit Rating (Optional)</label>
                <input type="text" id="credit_rating" name="credit_rating" placeholder="AAA, BBB, BB..." />
            </div>
            <div style="margin: 8px 0;">
                <label for="maturity_years">Maturity (Years, Optional)</label>
                <input type="text" inputmode="decimal" id="maturity_years" name="maturity_years" placeholder="5.0" />
            </div>
            <div style="margin: 8px 0;">
                <label for="esg_score">ESG Score (Optional)</label>
                <input type="text" inputmode="numeric" id="esg_score" name="esg_score" placeholder="75" />
            </div>
            <div style="margin: 12px 0;">
                <button type="submit">{collateral_submit_text}</button>
            </div>
        </form>
    </div>"""
            else:
                collateral_form_html = ""
        else:
            # Direct view on /
            collateral_form_action = "/collateral/create"
            collateral_form_heading = "Pledge New Collateral Asset"
            collateral_submit_text = "Pledge Collateral Asset"
            collateral_form_html = f"""<div>
        <h2>{collateral_form_heading}</h2>
        <form action="{collateral_form_action}" method="POST">
            <div style="margin: 8px 0;">
                <label for="asset_class">Asset Type</label>
                <select id="asset_class" name="asset_class">
                    <option value="CASH">CASH</option>
                    <option value="SOVEREIGN_BOND">SOVEREIGN_BOND</option>
                    <option value="CORPORATE_BOND">CORPORATE_BOND</option>
                    <option value="EQUITY">EQUITY</option>
                </select>
            </div>
            <div style="margin: 8px 0;">
                <label for="asset_id">Asset Identifier</label>
                <input type="text" id="asset_id" name="asset_id" value="CASH-001" />
            </div>
            <div style="margin: 8px 0;">
                <label for="market_value">Market Value ($)</label>
                <input type="text" inputmode="decimal" id="market_value" name="market_value" value="300000.00" />
            </div>
            <div style="margin: 8px 0;">
                <label for="currency">Currency</label>
                <select id="currency" name="currency">
                    <option value="USD">USD</option>
                    <option value="EUR">EUR</option>
                    <option value="GBP">GBP</option>
                </select>
            </div>
            <div style="margin: 8px 0;">
                <label for="credit_rating">Credit Rating (Optional)</label>
                <input type="text" id="credit_rating" name="credit_rating" placeholder="AAA, BBB, BB..." />
            </div>
            <div style="margin: 8px 0;">
                <label for="maturity_years">Maturity (Years, Optional)</label>
                <input type="text" inputmode="decimal" id="maturity_years" name="maturity_years" placeholder="5.0" />
            </div>
            <div style="margin: 8px 0;">
                <label for="esg_score">ESG Score (Optional)</label>
                <input type="text" inputmode="numeric" id="esg_score" name="esg_score" placeholder="75" />
            </div>
            <div style="margin: 12px 0;">
                <button type="submit">{collateral_submit_text}</button>
            </div>
        </form>
    </div>"""

        repay_form_html = ""
        if self.is_drawn and nom_val > Decimal("0.00"):
            repay_form_html = (
                '<form action="/loan/repay" method="POST" style="margin: 10px 0;">'
                '<label for="repay_amount">Principal Repayment ($)</label> '
                '<input type="text" inputmode="decimal" id="repay_amount" name="amount" value="250000.00" style="width:120px; padding:4px;" /> '
                '<button type="submit">Repay Principal</button>'
                '</form>'
            )

        blended_h_pct = Decimal(collateral["blended_haircut_pct"]) * Decimal("100")
        audit_rows = "".join(
            f'<tr><td style="padding:4px 8px; border-bottom:1px solid #e2e8f0;">#{e["seq"]}</td>'
            f'<td style="padding:4px 8px; border-bottom:1px solid #e2e8f0;">{html.escape(e["role"])}</td>'
            f'<td style="padding:4px 8px; border-bottom:1px solid #e2e8f0;">{html.escape(e["action"])}</td>'
            f'<td style="padding:4px 8px; border-bottom:1px solid #e2e8f0;">{html.escape(e["detail"])}</td>'
            f'<td style="padding:4px 8px; border-bottom:1px solid #e2e8f0;">{html.escape(e["ltv"])}</td></tr>'
            for e in self.audit_log[-10:]
        )
        audit_html = (
            f'<div style="margin-top: 24px;"><h2>Audit Trail (BIAN / ACTUS / CDM Events)</h2>'
            f'<table style="width:100%; border-collapse:collapse; font-size:13px;">'
            f'<thead><tr style="text-align:left; background:#edf2f7;"><th style="padding:4px 8px;">#</th><th style="padding:4px 8px;">Role</th><th style="padding:4px 8px;">Action</th><th style="padding:4px 8px;">Detail</th><th style="padding:4px 8px;">LTV</th></tr></thead>'
            f'<tbody>{audit_rows or "<tr><td colspan=5 style=padding:6px;color:#718096;>No events recorded yet.</td></tr>"}</tbody></table></div>'
        )

        sign_out_footer = "" if is_dashboard else '<div style="margin-top: 30px;"><a href="/logout" style="color: #c53030; text-decoration: none; font-weight: 600;">Sign Out</a></div>'

        return f"""<!DOCTYPE html>
<html lang="en">
<head>
    <meta charset="utf-8">
    <title>Commercial Lending Cockpit</title>
    <style>
        body {{ font-family: -apple-system, BlinkMacSystemFont, "Segoe UI", Roboto, sans-serif; margin: 30px; max-width: 800px; }}
        h1 {{ color: #1a365d; }}
        h2 {{ color: #2b6cb0; border-bottom: 2px solid #e2e8f0; padding-bottom: 6px; }}
        div[role="alert"] {{ background: #fed7d7; color: #9b2c2c; padding: 12px; border-radius: 6px; font-weight: bold; margin-bottom: 20px; }}
        div[role="status"] {{ background: #c6f6d5; color: #22543d; padding: 6px 12px; display: inline-block; border-radius: 4px; font-weight: bold; margin-bottom: 10px; }}
        .metric {{ margin: 6px 0; }}
        button {{ padding: 8px 16px; font-size: 14px; font-weight: 600; cursor: pointer; border-radius: 4px; border: 1px solid #cbd5e0; }}
        button:disabled {{ background: #edf2f7; color: #a0aec0; cursor: not-allowed; }}
    </style>
</head>
<body>
    <h1>Commercial Lending & Collateral Cockpit</h1>
    {role_bar}
    {notification_html}
    {alert_html}
    {status_cured_html}
    <div>
        <h2>Corporate Loan Facility</h2>
        <div class="metric">Facility ID: <strong>{loan["contract_id"]}</strong></div>
        <div class="metric">Notional Limit: <strong>${notional:,.2f}</strong></div>
        <div class="metric">Interest Rate: <strong>5.50% Fixed</strong></div>
        <div class="metric">Outstanding Balance: <strong>${nom_val:,.2f}</strong></div>
        {status_html}
        <div>
            {button_form}
            {repay_form_html}
        </div>
    </div>

    <div>
        <h2>Pledged Collateral Assets</h2>
        <div class="metric">Primary Asset: <strong>{html.escape(collateral["asset_id"])} ({html.escape(collateral["asset_class"])}, {len(collateral["assets"])} active)</strong></div>
        <div class="metric">Market Value: <strong>${mkt_val:,.2f}</strong></div>
        <div class="metric">FINOS CDM Haircut: <strong>{blended_h_pct:.2f}%</strong></div>
        <div class="metric">Net Collateral Value: <strong>${net_val:,.2f}</strong></div>
        <div class="metric">Current LTV: <strong>{ltv_val:.2f}%</strong> (Max Covenant: {cov_val:.2f}%)</div>
        <div style="margin: 8px 0;"><strong>Portfolio Assets:</strong></div>
        {assets_list_html}
        {pending_collateral_inline_html}
        <form action="/shock" method="POST" style="margin: 12px 0;">
            <button type="submit">Simulate Market Price Shock (-20%)</button>
        </form>
    </div>

    {pending_html}

    {"".join(f'<div style="background:#fef2f2;border:1px solid #dc2626;padding:10px;margin:10px 0;"><strong>{html.escape(f["status"])}</strong>: Facility {html.escape(f["facility_id"])} Shortfall ${html.escape(f["shortfall"])} (Quarantined: {len(getattr(self, "quarantined_records", []))})</div>' for f in getattr(self, "headroom_failures", []))}
    {f'<div style="background:#fff7ed;border:1px solid #ea580c;padding:8px;margin:8px 0;">Batch Reval: <strong>{html.escape(getattr(self, "reval_status", "IDLE"))}</strong> | Headroom Calc: <strong>{html.escape(getattr(self, "headroom_calc_status", "IDLE"))}</strong> | Quarantined: <strong>{len(getattr(self, "quarantined_records", []))}</strong></div>' if getattr(self, "reval_status", "IDLE") != "IDLE" or getattr(self, "quarantined_records", []) else ""}

    {collateral_form_html}

    <div>
        <h2>Facility & Limit Management</h2>
        <div>
            <div><strong>FAC-TERM-01 (Non-Revolving Term):</strong> Limit ${Decimal(state['facilities']['FAC-TERM-01']['limit']):,.2f} | Utilized ${Decimal(state['facilities']['FAC-TERM-01']['utilized']):,.2f} | Headroom ${Decimal(state['facilities']['FAC-TERM-01']['available_headroom']):,.2f} | Frozen: {state['facilities']['FAC-TERM-01']['effective_frozen']}</div>
            <div><strong>FAC-RCF-01 (Revolving Credit):</strong> Limit ${Decimal(state['facilities']['FAC-RCF-01']['limit']):,.2f} | Utilized ${Decimal(state['facilities']['FAC-RCF-01']['utilized']):,.2f} | Headroom ${Decimal(state['facilities']['FAC-RCF-01']['available_headroom']):,.2f} | Frozen: {state['facilities']['FAC-RCF-01']['effective_frozen']}</div>
        </div>
        <form action="/facility/limit/amend/propose" method="POST" style="margin: 12px 0;">
            <label for="amend_facility_id">Amend Facility</label>
            <select id="amend_facility_id" name="facility_id">
                <option value="FAC-RCF-01">FAC-RCF-01</option>
                <option value="FAC-TERM-01">FAC-TERM-01</option>
            </select>
            <label for="new_limit">New Facility Limit ($)</label>
            <input id="new_limit" name="new_limit" type="text" value="3500000.00" />
            <button type="submit">Propose Limit Amendment</button>
        </form>
    </div>

    <div>
        <h2>Collateral Substitution & Mark-to-Market</h2>
        <form action="/collateral/substitute/propose" method="POST" style="margin: 12px 0;">
            <label for="sub_release_asset_id">Release Asset ID</label>
            <input id="sub_release_asset_id" name="release_asset_id" type="text" value="UST-5Y-001" />
            <label for="sub_asset_id">New Collateral ID</label>
            <input id="sub_asset_id" name="asset_id" type="text" value="UST-10Y-UI" />
            <label for="sub_asset_class">New Collateral Class</label>
            <select id="sub_asset_class" name="asset_class">
                <option value="SOVEREIGN_BOND">SOVEREIGN_BOND</option>
                <option value="INVESTMENT_GRADE_CORP">INVESTMENT_GRADE_CORP</option>
                <option value="CASH_USD">CASH_USD</option>
            </select>
            <label for="sub_currency">Substitute FX</label>
            <select id="sub_currency" name="currency">
                <option value="USD">USD</option>
                <option value="EUR">EUR</option>
            </select>
            <label for="sub_market_value">New Collateral Value ($)</label>
            <input id="sub_market_value" name="market_value" type="text" value="3500000.00" />
            <label for="sub_credit_rating">New Collateral Rating</label>
            <input id="sub_credit_rating" name="credit_rating" type="text" value="AAA" />
            <label for="sub_maturity_years">New Collateral Maturity (Years)</label>
            <input id="sub_maturity_years" name="maturity_years" type="text" value="10.0" />
            <button type="submit">Propose Collateral Substitution</button>
        </form>
    </div>

    {audit_html}

    {sign_out_footer}
</body>
</html>"""


class LendingAppHandler(BaseHTTPRequestHandler):
    """HTTP Request Handler for commercial lending sample app."""

    model: LendingAppModel = LendingAppModel()

    def _get_session_role(self) -> Optional[str]:
        cookie_header = self.headers.get("Cookie", "")
        cookies = {}
        for item in cookie_header.split(";"):
            item = item.strip()
            if "=" in item:
                k, v = item.split("=", 1)
                cookies[k.strip()] = v.strip()
        role = cookies.get("session_role")
        if role in ("MAKER", "CHECKER"):
            return role
        return None

    @staticmethod
    def _render_login_html() -> str:
        return """<!DOCTYPE html>
<html lang="en">
<head>
    <meta charset="utf-8">
    <title>Institutional Lending Portal - Sign In</title>
    <style>
        body { font-family: -apple-system, BlinkMacSystemFont, "Segoe UI", Roboto, sans-serif; margin: 60px auto; max-width: 500px; text-align: center; }
        h1 { color: #1a365d; font-size: 24px; margin-bottom: 20px; }
        .role-btn { display: block; width: 100%; padding: 14px; margin: 12px 0; font-size: 16px; font-weight: bold; border-radius: 6px; cursor: pointer; border: 1px solid #cbd5e0; background: #3182ce; color: white; }
        .role-btn.checker { background: #2b6cb0; }
        .role-btn:hover { opacity: 0.9; }
    </style>
</head>
<body>
    <h1>Institutional Lending Portal - Sign In</h1>
    <form action="/login" method="POST">
        <input type="hidden" name="role" value="MAKER">
        <button type="submit" class="role-btn">Sign In as Maker (Lending Operations)</button>
    </form>
    <form action="/login" method="POST">
        <input type="hidden" name="role" value="CHECKER">
        <button type="submit" class="role-btn checker">Sign In as Checker (Credit Risk Officer)</button>
    </form>
</body>
</html>"""

    def do_GET(self) -> None:
        parsed = urlparse(self.path)
        self.model.current_as_of = (self.headers.get("X-As-Of-Date") or "").strip() or "CURRENT"
        role = self._get_session_role()

        if parsed.path in ("/", "/dashboard", "/index.html"):
            if not role:
                self.send_response(303)
                self.send_header("Location", "/login")
                self.end_headers()
                return
            query_params = urllib.parse.parse_qs(parsed.query)
            html = self.model.render_html(query_params=query_params, role=role, path=parsed.path)
            self._send_html(html, status=200)
        elif parsed.path == "/login":
            self._send_html(self._render_login_html(), status=200)
        elif parsed.path == "/logout":
            self.send_response(303)
            self.send_header("Location", "/login")
            self.send_header("Set-Cookie", "session_role=; Path=/; Max-Age=0")
            self.end_headers()
        elif parsed.path == "/api/headroom/failures":
            failures = getattr(self.model, "headroom_failures", [])
            quarantined = getattr(self.model, "quarantined_records", [])
            self._send_json({
                "headroom_breaches": len(failures),
                "failures": failures,
                "quarantined_count": len(quarantined),
                "quarantined_records": quarantined,
                "reval_status": getattr(self.model, "reval_status", "IDLE"),
                "headroom_calc_status": getattr(self.model, "headroom_calc_status", "IDLE"),
                "core_data_clean": getattr(self.model, "core_data_clean", True),
                "audit_log_count": len(self.model.audit_log),
            }, status=200)
        elif parsed.path == "/api/state":
            state = self.model.get_state()
            state["standard_refs"] = {"bian_domain": "CollateralAssetAdministration", "cdm_schedule": self.model.schedule.schedule_id, "actus_contract_type": "PAM"}
            if getattr(self.model, "batch_sweep", None) is not None:
                state["batch_sweep"] = self.model.batch_sweep
            self._send_json(state, status=200)
        elif parsed.path == "/external/collateral":
            ext = getattr(self.model, "external_collateral", None)
            if not ext:
                self.model._record_audit("EXTERNAL_REG", "EXTERNAL_COLLATERAL_MISS", "GET /external/collateral -> 404 Not seeded")
            self._send_json(ext or {"error": "Not seeded"}, status=200 if ext else 404)
        elif parsed.path.startswith("/external/bureau/status/"):
            jid = parsed.path.rsplit("/", 1)[-1]
            job = getattr(self.model, "bureau_jobs", {}).get(jid)
            if not job:
                self.model._record_audit("EXTERNAL_BUREAU", "BUREAU_STATUS_MISS", f"GET /external/bureau/status/{jid} -> 404 Unknown job")
            elif job.get("status") == "FAILED":
                self.model._record_audit("EXTERNAL_BUREAU", "BUREAU_JOB_FAILED", f"Polled job {jid} -> status=FAILED, credit_score={job.get('credit_score')}")
            self._send_json(job or {"error": "Unknown job"}, status=200 if job else 404)
        elif parsed.path == "/openapi.json":
            self._send_json({
                "openapi": "3.0.3",
                "info": {"title": "Commercial Lending Cockpit API", "version": "1.0.0"},
                "paths": {
                    "/api/state": {"get": {"summary": "Retrieve loan, collateral, and covenant state", "responses": {"200": {"description": "OK"}}}},
                    "/collateral/create": {"post": {"summary": "Pledge collateral asset", "responses": {"303": {"description": "Redirect"}}}},
                    "/collateral/propose": {"post": {"summary": "Propose collateral (Maker)", "responses": {"303": {"description": "Redirect"}, "403": {"description": "Forbidden"}}}},
                    "/loan/repay": {"post": {"summary": "Execute principal repayment", "responses": {"303": {"description": "Redirect"}}}},
                },
            }, status=200)
        else:
            self._send_html("<h1>404 Not Found</h1>", status=404)

    def do_POST(self) -> None:
        _bian_map = {
            "/CommercialLoan/CollateralAdministration/CR-001/Collateral/Create": "/collateral/create",
            "/CommercialLoan/CollateralAdministration/CR-001/Collateral/Propose": "/collateral/propose",
            "/CommercialLoan/CollateralAdministration/CR-001/Collateral/Authorize": "/collateral/authorize",
            "/CommercialLoan/CollateralAdministration/CR-001/Drawdown/Execute": "/drawdown",
            "/CommercialLoan/CollateralAdministration/CR-001/Facility/Onboard": "/facility/onboard",
        }
        parsed = urlparse(self.path)
        self.model.current_as_of = (self.headers.get("X-As-Of-Date") or "").strip() or "CURRENT"
        parsed = parsed._replace(path=_bian_map.get(parsed.path, parsed.path))
        role = self._get_session_role()

        if parsed.path == "/login":
            content_length = int(self.headers.get("Content-Length", 0))
            post_data = self.rfile.read(content_length).decode("utf-8") if content_length > 0 else ""
            params = urllib.parse.parse_qs(post_data)
            role_param = params.get("role", [""])[0].strip().upper()
            if not role_param:
                query_params = urllib.parse.parse_qs(parsed.query)
                role_param = query_params.get("role", [""])[0].strip().upper()
            if role_param not in ("MAKER", "CHECKER"):
                role_param = "MAKER"
            self.send_response(303)
            self.send_header("Location", "/dashboard")
            self.send_header("Set-Cookie", f"session_role={role_param}; Path=/; HttpOnly")
            self.end_headers()
            return

        elif parsed.path == "/loan/drawdown/propose":
            if role != "MAKER":
                self.send_response(403)
                self.send_header("Content-Type", "text/plain")
                self.end_headers()
                self.wfile.write(b"Forbidden: Maker role required to propose drawdown")
                return
            params, is_json = self._parse_body()
            facility_id = params.get("facility_id", "FAC-TERM-01").strip() or "FAC-TERM-01"
            amt_raw = params.get("amount", "").strip()
            amt = None
            if amt_raw:
                try:
                    amt = Decimal(amt_raw.replace(",", "").replace("$", ""))
                except Exception:
                    self._reject_or_redirect(is_json, "/dashboard?error=invalid_amount", "Invalid drawdown amount", status=422)
                    return
            ok, msg = self.model.propose_drawdown(facility_id=facility_id, amount=amt)
            if not ok:
                err_code = 409 if "frozen" in msg.lower() or "already drawn" in msg.lower() or "headroom" in msg.lower() else 422
                self._reject_or_redirect(is_json, f"/dashboard?error=drawdown_blocked&reason={quote(msg)}", msg, status=err_code)
                return
            self.send_response(303)
            self.send_header("Location", "/dashboard?status=drawdown_proposed")
            self.end_headers()
            return

        elif parsed.path == "/loan/drawdown/cancel":
            if role != "MAKER":
                self.send_response(403)
                self.send_header("Content-Type", "text/plain")
                self.end_headers()
                self.wfile.write(b"Forbidden: Maker role required to cancel drawdown")
                return
            self.model.cancel_drawdown()
            self.send_response(303)
            self.send_header("Location", "/dashboard?status=drawdown_cancelled")
            self.end_headers()
            return

        elif parsed.path == "/loan/drawdown/authorize":
            if role != "CHECKER":
                self.model._record_audit(role or "ANONYMOUS", "RBAC_DENIED", "POST /loan/drawdown/authorize -> 403 Checker role required")
                self.send_response(403)
                self.send_header("Content-Type", "text/plain")
                self.end_headers()
                self.wfile.write(b"Forbidden: Checker role required to authorize drawdown")
                return
            if self.model.outages.get("CORE_LEDGER"):
                self.model._record_audit("SYSTEM", "ONLINE_SYSTEM_OUTAGE", "POST /loan/drawdown/authorize -> 503 CORE_LEDGER unavailable")
                self._send_json({"error": "CORE_LEDGER service unavailable"}, status=503)
                return
            params, is_json = self._parse_body()
            facility_id = params.get("facility_id", "FAC-TERM-01").strip() or "FAC-TERM-01"
            action = params.get("action", "approve").strip().lower()
            reason = params.get("reason", "").strip()
            if action not in ("approve", "reject"):
                self._reject_or_redirect(is_json, "/dashboard?error=invalid_action", f"Invalid action: {action}")
                return
            if action == "reject" and not reason:
                self._reject_or_redirect(is_json, "/dashboard?error=missing_reason", "Rejection reason is required")
                return
            approved = action != "reject"
            try:
                self.model.authorize_drawdown(approved=approved, role="CHECKER", reason=reason, facility_id=facility_id)
            except ValueError as exc:
                self._reject_or_redirect(is_json, f"/dashboard?error=drawdown_blocked&reason={quote(str(exc))}", str(exc), status=409)
                return
            self.send_response(303)
            self.send_header("Location", "/dashboard?status=disbursed" if approved else "/dashboard?status=drawdown_rejected")
            self.end_headers()
            return

        elif parsed.path in ("/collateral/propose", "/collateral/create"):
            if parsed.path == "/collateral/propose" and role != "MAKER":
                self.model._record_audit(role or "ANONYMOUS", "RBAC_DENIED", "POST /collateral/propose -> 403 Maker role required")
                self.send_response(403)
                self.send_header("Content-Type", "text/plain")
                self.end_headers()
                self.wfile.write(b"Forbidden: Maker role required to propose collateral")
                return
            params, is_json = self._parse_body()

            asset_id = params.get("asset_id", "").strip()
            asset_class_str = params.get("asset_class", "").strip()
            currency = params.get("currency", "USD").strip()
            market_value_str = params.get("market_value", "0").strip().replace(",", "").replace("$", "")
            credit_rating = params.get("credit_rating", "").strip() or None
            maturity_years_str = params.get("maturity_years", "").strip() or None

            is_direct_pledge = parsed.path == "/collateral/create"
            was_breach = not self.model.evaluate_gate().is_satisfied
            loc_prefix = "/?" if is_direct_pledge else "/dashboard?"

            if not asset_id:
                reason = "Missing required asset_id"
                self._reject_or_redirect(is_json, f"{loc_prefix}error=ineligible&reason={quote(reason)}", reason)
                return

            try:
                asset_class = (
                    AssetClass[asset_class_str]
                    if asset_class_str in AssetClass.__members__
                    else AssetClass(asset_class_str)
                )
            except (KeyError, ValueError):
                reason = f"Invalid asset class: {asset_class_str}"
                self._reject_or_redirect(is_json, f"{loc_prefix}error=ineligible&reason={quote(reason)}", reason)
                return

            if currency not in ("USD", "EUR"):
                reason = f"Unsupported currency: {currency}"
                self._reject_or_redirect(is_json, f"{loc_prefix}error=ineligible&reason={quote(reason)}", reason)
                return

            try:
                market_value = Decimal(market_value_str)
                if market_value < 1:
                    raise ValueError("must be >= 1")
            except Exception:
                reason = f"Invalid market value: {market_value_str}"
                self._reject_or_redirect(is_json, f"{loc_prefix}error=ineligible&reason={quote(reason)}", reason)
                return

            try:
                maturity_years = Decimal(maturity_years_str) if maturity_years_str else None
                if maturity_years is not None and maturity_years < Decimal("0.5"):
                    raise ValueError("must be >= 0.5")
            except Exception:
                reason = f"Invalid maturity years: {maturity_years_str}"
                self._reject_or_redirect(is_json, f"{loc_prefix}error=ineligible&reason={quote(reason)}", reason)
                return

            asset = CollateralAsset(
                asset_id=asset_id,
                asset_class=asset_class,
                currency=currency,
                market_value=market_value,
                credit_rating=credit_rating,
                maturity_years=maturity_years,
            )

            if is_direct_pledge:
                success, reason = self.model.pledge_collateral(asset)
            else:
                success, reason = self.model.propose_collateral(asset)

            if not success:
                self.model._record_audit(role or "SYSTEM", "COLLATERAL_PLEDGE_FAILED", f"{parsed.path} asset={asset_id} -> 422 {reason}")
                self._reject_or_redirect(is_json, f"{loc_prefix}error=ineligible&reason={quote(reason)}", reason)
                return

            if is_direct_pledge:
                gate_after = self.model.evaluate_gate()
                if was_breach and gate_after.is_satisfied:
                    redirect_url = "/?status=cured"
                else:
                    redirect_url = "/?status=pledged"
            else:
                redirect_url = "/dashboard?status=collateral_proposed"

            self.send_response(303)
            self.send_header("Location", redirect_url)
            self.end_headers()
            return

        elif parsed.path == "/collateral/authorize":
            if role != "CHECKER":
                self.model._record_audit(role or "ANONYMOUS", "RBAC_DENIED", "POST /collateral/authorize -> 403 Checker role required")
                self.send_response(403)
                self.send_header("Content-Type", "text/plain")
                self.end_headers()
                self.wfile.write(b"Forbidden: Checker role required to authorize collateral")
                return

            params, is_json = self._parse_body()

            asset_id = params.get("asset_id", "").strip()
            action = params.get("action", "approve").strip().lower()
            if not asset_id:
                self._reject_or_redirect(is_json, "/dashboard?error=invalid_asset_id", "Missing required asset_id")
                return
            if action not in ("approve", "reject"):
                self._reject_or_redirect(is_json, "/dashboard?error=invalid_action", f"Invalid action: {action}")
                return
            if action == "reject" and not reason:
                self._reject_or_redirect(is_json, "/dashboard?error=missing_reason", "Rejection reason is required")
                return
            approved = action != "reject"

            was_breach = not self.model.evaluate_gate().is_satisfied
            success, reason = self.model.authorize_collateral(asset_id=asset_id, approved=approved, role="CHECKER")
            gate_after = self.model.evaluate_gate()

            if was_breach and gate_after.is_satisfied:
                redirect_url = "/dashboard?status=cured"
            else:
                redirect_url = "/dashboard?status=collateral_authorized"

            self.send_response(303)
            self.send_header("Location", redirect_url)
            self.end_headers()
            return

        elif parsed.path == "/collateral/cancel":
            if role != "MAKER":
                self.send_response(403)
                self.send_header("Content-Type", "text/plain")
                self.end_headers()
                self.wfile.write(b"Forbidden: Maker role required to cancel collateral proposal")
                return
            params, is_json = self._parse_body()
            asset_id = params.get("asset_id", "").strip()
            if not asset_id:
                self._reject_or_redirect(is_json, "/dashboard?error=invalid_asset_id", "Missing required asset_id")
                return
            self.model.cancel_collateral(asset_id)
            self.send_response(303)
            self.send_header("Location", "/dashboard?status=collateral_cancelled")
            self.end_headers()
            return

        elif parsed.path == "/collateral/release/propose":
            if role != "MAKER":
                self.send_response(403)
                self.send_header("Content-Type", "text/plain")
                self.end_headers()
                self.wfile.write(b"Forbidden: Maker role required to propose collateral release")
                return
            content_length = int(self.headers.get("Content-Length", 0))
            post_data = self.rfile.read(content_length).decode("utf-8") if content_length > 0 else ""
            asset_id = urllib.parse.parse_qs(post_data).get("asset_id", [""])[0].strip()
            ok, reason = self.model.propose_release_collateral(asset_id)
            loc = "/dashboard?status=release_proposed" if ok else f"/dashboard?error=ineligible&reason={quote(reason)}"
            self.send_response(303)
            self.send_header("Location", loc)
            self.end_headers()
            return

        elif parsed.path == "/collateral/release/authorize":
            if role != "CHECKER":
                self.model._record_audit(role or "ANONYMOUS", "RBAC_DENIED", "POST /collateral/release/authorize -> 403 Checker role required")
                self.send_response(403)
                self.send_header("Content-Type", "text/plain")
                self.end_headers()
                self.wfile.write(b"Forbidden: Checker role required to authorize collateral release")
                return
            params, is_json = self._parse_body()
            asset_id = params.get("asset_id", "").strip()
            action = params.get("action", "approve").strip().lower()
            if "asset_id" in params and not asset_id:
                self._send_json({"error": "Missing required asset_id"}, status=422)
                return
            if action not in ("approve", "reject"):
                self._send_json({"error": f"Invalid action: {action}"}, status=422)
                return
            approved = action != "reject"
            ok, reason = self.model.authorize_release_collateral(asset_id=asset_id, approved=approved, role="CHECKER")
            if not ok:
                self.model._record_audit(role or "CHECKER", "RELEASE_AUTHORIZE_CONFLICT", f"asset={asset_id} -> 409 {reason}")
                self._send_json({"error": reason}, status=409)
                return
            self.send_response(303)
            self.send_header("Location", "/dashboard?status=release_authorized")
            self.end_headers()
            return

        elif parsed.path == "/loan/repay":
            params, is_json = self._parse_body()
            facility_id = params.get("facility_id", "FAC-TERM-01").strip() or "FAC-TERM-01"
            amt_str = params.get("amount", "0").strip().replace(",", "").replace("$", "")
            was_breach = not self.model.evaluate_gate().is_satisfied
            try:
                amt = Decimal(amt_str)
                if amt < 1:
                    raise ValueError("amount must be >= 1")
                ok, reason = self.model.repay_principal(amt, role=role or "MAKER", facility_id=facility_id)
            except Exception:
                ok, reason = False, f"Invalid repayment amount: {amt_str}"
            referer = self.headers.get("Referer", "")
            base = "/dashboard" if "/dashboard" in referer else "/"
            if not ok:
                self.model._record_audit(role or "MAKER", "REPAYMENT_REJECTED", f"amount={amt_str} -> 422 {reason}")
                self._reject_or_redirect(is_json, f"{base}?error=ineligible&reason={quote(reason)}", reason)
                return
            elif was_breach and self.model.evaluate_gate().is_satisfied:
                loc = f"{base}?status=cured"
            else:
                loc = f"{base}?status=repaid"
            self.send_response(303)
            self.send_header("Location", loc)
            self.end_headers()
            return

        elif parsed.path == "/drawdown":
            if self.model.outages.get("CORE_LEDGER"):
                self.model._record_audit("SYSTEM", "ONLINE_SYSTEM_OUTAGE", "POST /drawdown -> 503 CORE_LEDGER unavailable")
                self._send_json({"error": "CORE_LEDGER service unavailable"}, status=503)
                return
            gate = self.model.drawdown()
            if not gate.is_satisfied:
                msg = self.model.last_error or f"LTV {gate.current_ltv:.2%} exceeds max_ltv {self.model.max_ltv_covenant:.2%}"
                self.model._record_audit(role or "SYSTEM", "DRAWDOWN_BLOCKED", f"POST /drawdown blocked: {msg}")
            referer = self.headers.get("Referer", "")
            redirect_target = "/dashboard?status=disbursed" if "/dashboard" in referer else "/?status=disbursed"
            self.send_response(303)
            self.send_header("Location", redirect_target)
            self.end_headers()
            return

        elif parsed.path == "/shock":
            self.model.shock_market()
            referer = self.headers.get("Referer", "")
            redirect_target = "/dashboard?status=shocked" if "/dashboard" in referer else "/?status=shocked"
            self.send_response(303)
            self.send_header("Location", redirect_target)
            self.end_headers()
            return

        elif parsed.path == "/collateral/valuation/retry":
            if role not in ("MAKER", "CHECKER"):
                self.model._record_audit(role or "ANONYMOUS", "RBAC_DENIED", "POST /collateral/valuation/retry -> 403 Authentication required")
                self._send_json({"error": "Authentication required"}, status=403)
                return
            if self.model.outages.get("VALUATION_ORACLE"):
                self.model._record_audit(role, "ONLINE_SYSTEM_OUTAGE", "POST /collateral/valuation/retry -> 503 VALUATION_ORACLE unavailable")
                self._send_json({"error": "VALUATION_ORACLE service unavailable"}, status=503)
                return
            params, _ = self._parse_body()
            oracle_raw = params.get("oracle_ok", "false").strip().lower()
            if oracle_raw not in ("true", "false"):
                self._send_json({"error": f"Invalid boolean oracle_ok: {oracle_raw}"}, status=422)
                return
            oracle_ok = oracle_raw == "true"
            cure_amt = Decimal(params.get("cure_amount", "0"))
            if cure_amt < 0:
                self._send_json({"error": "cure_amount must be >= 0"}, status=422)
                return
            ok, msg = self.model.retry_margin_valuation(oracle_ok=oracle_ok, cure_amount=cure_amt, role=role)
            status = 200 if ok or self.model.margin_region_state in ("MARGIN_CALL_PENDING", "ESCALATED_RISK_REVIEW") else 409
            self._send_json({"ok": ok, "message": msg, "margin_region_state": self.model.margin_region_state, "valuation_retries": self.model.valuation_retries}, status=status)
            return

        elif parsed.path == "/collateral/valuation/escalate/resolve":
            if role != "CHECKER":
                self.model._record_audit(role or "ANONYMOUS", "RBAC_DENIED", "POST /collateral/valuation/escalate/resolve -> 403 CHECKER role required")
                self._send_json({"error": "Forbidden: CHECKER role required"}, status=403)
                return
            params, _ = self._parse_body()
            action = params.get("action", "approve").strip().lower()
            if action not in ("approve", "reject"):
                self._send_json({"error": f"Invalid action: {action}"}, status=422)
                return
            if not str(params.get("resolution_note") or "").strip():
                self._send_json({"error": "resolution_note is required"}, status=422)
                return
            ok, msg = self.model.resolve_escalated_margin(role=role)
            if not ok:
                self.model._record_audit(role, "ESCALATION_RESOLVE_CONFLICT", f"POST /collateral/valuation/escalate/resolve -> 409 {msg}")
            self._send_json({"ok": ok, "message": msg, "margin_region_state": self.model.margin_region_state}, status=200 if ok else 409)
            return

        elif parsed.path == "/facility/onboard":
            data, _ = self._parse_body(preserve_types=True)
            app_id = str(data.get("application_id", "CORP-LOAN")).strip()
            notional = Decimal(str(data.get("requested_amount", "2000000.00")))
            max_ltv = Decimal(str(data.get("max_ltv_covenant", "0.75")))
            as_of = (self.headers.get("X-As-Of-Date") or "").strip()
            max_cap = Decimal("0.80") if as_of >= "2026-01-01" else (Decimal("0.90") if as_of.startswith("2019") else Decimal("1"))
            esg_raw = data.get("esg_score")
            try:
                esg_ok = as_of < "2026-01-01" or (esg_raw is not None and not isinstance(esg_raw, bool) and 50 <= float(esg_raw) <= 100)
            except (TypeError, ValueError):
                esg_ok = False
            if not app_id or notional < 1 or not (0 < max_ltv <= max_cap) or not esg_ok:
                self.model._record_audit("BIAN_HANDOFF", "ONBOARD_REJECTED", f"app={app_id} -> 422 Invalid facility onboarding parameters (as_of={as_of or 'none'}, esg_ok={esg_ok}, max_ltv={max_ltv})")
                self._send_json({"error": "Invalid facility onboarding parameters"}, status=422)
                return
            asset = None
            if data.get("asset_id"):
                try:
                    ac = AssetClass(str(data.get("asset_class", "SOVEREIGN_BOND")))
                    mv, mat = Decimal(str(data.get("market_value", "1000000.00"))), Decimal(str(data.get("maturity_years", "10")))
                except Exception:
                    self.model._record_audit("BIAN_HANDOFF", "ONBOARD_REJECTED", f"app={app_id} asset={data.get('asset_id')} -> 422 Invalid asset parameters")
                    self._send_json({"error": "Invalid asset parameters"}, status=422)
                    return
                if mv < 1 or mat < Decimal("0.5"):
                    self.model._record_audit("BIAN_HANDOFF", "ONBOARD_REJECTED", f"app={app_id} asset={data.get('asset_id')} -> 422 market_value={mv}, maturity_years={mat}")
                    self._send_json({"error": "market_value must be > 0 and maturity_years >= 0.5"}, status=422)
                    return
                asset = CollateralAsset(
                    asset_id=str(data["asset_id"]), asset_class=ac,
                    currency=str(data.get("currency", "USD")), market_value=mv,
                    credit_rating=str(data.get("credit_rating", "AA")), maturity_years=mat,
                )
                if not self.model.schedule.is_eligible(asset):
                    self.model._record_audit("BIAN_HANDOFF", "ONBOARD_REJECTED", f"app={app_id} asset={asset.asset_id} class={ac.value} rating={asset.credit_rating} -> 422 CDM ineligible collateral")
                    self._send_json({"error": f"CDM ineligible collateral: {asset.asset_id}"}, status=422)
                    return
            self.model.loan = ActusPAM(contract_id=app_id, notional=notional, nominal_rate=Decimal("0.055"))
            self.model.loan_state = self.model.loan.initial_state()
            self.model.max_ltv_covenant = Decimal(str(data.get("max_ltv_covenant", "0.75")))
            if asset is not None:
                self.model.collateral_assets.append(asset)
            self.model.loan_status = "APPROVED_ONBOARDED"
            self.model._record_audit("BIAN_HANDOFF", "ONBOARD_FACILITY", f"Onboarded {app_id} (${notional:,.2f}) + CDM collateral")
            gate = self.model.evaluate_gate()
            self._send_json({"status": "onboarded", "contract_id": app_id, "notional": str(notional), "ltv_satisfied": gate.is_satisfied}, status=200)
            return

        elif parsed.path == "/external/seed":
            self.model.external_collateral = {"asset_id": "EXT-SOV-01", "status": "VERIFIED"}
            self._send_json({"seeded": True, "asset_id": "EXT-SOV-01"}, status=200)
            return

        elif parsed.path == "/external/bureau/check":
            if self.model.outages.get("BUREAU_GATEWAY"):
                self.model._record_audit("EXTERNAL_BUREAU", "ONLINE_SYSTEM_OUTAGE", "POST /external/bureau/check -> 503 BUREAU_GATEWAY unavailable")
                self._send_json({"error": "BUREAU_GATEWAY service unavailable"}, status=503)
                return
            params, _ = self._parse_body(preserve_types=True)
            raw_id = params.get("application_id")
            app_id = raw_id.strip() if isinstance(raw_id, str) else ""
            raw_amt = params.get("requested_amount")
            try:
                req_amt = -1.0 if isinstance(raw_amt, bool) or raw_amt is None else float(raw_amt)
            except (TypeError, ValueError):
                req_amt = -1.0
            as_of = (self.headers.get("X-As-Of-Date") or "").strip()
            tax_missing = as_of >= "2026-01-01" and not str(params.get("tax_id") or "").strip()
            esg_raw = params.get("esg_score")
            try:
                esg_ok = as_of < "2026-01-01" or (esg_raw is not None and not isinstance(esg_raw, bool) and 50 <= float(esg_raw) <= 100)
            except (TypeError, ValueError):
                esg_ok = False
            if not app_id or req_amt < 1.0 or tax_missing or not esg_ok:
                self.model._record_audit("EXTERNAL_BUREAU", "BUREAU_CHECK_REJECTED", f"app={app_id or 'missing'} as_of={as_of or 'none'} tax_missing={tax_missing} esg_ok={esg_ok} -> 422 Invalid bureau check payload")
                self._send_json({"error": "Invalid bureau check payload"}, status=422)
                return
            jobs = getattr(self.model, "bureau_jobs", {})
            if app_id.startswith("APP-FAIL-"):
                jid = "bureau-fail"
                jobs[jid] = {"job_id": jid, "status": "FAILED", "credit_score": 0}
            else:
                jid = "bureau-1"
                jobs[jid] = {"job_id": jid, "status": "completed", "credit_score": 760}
            self.model.bureau_jobs = jobs
            self.model._record_audit("EXTERNAL_BUREAU", "BUREAU_CHECK_QUEUED", f"app={app_id} job_id={jid} -> 202 PENDING")
            self._send_json({"job_id": jid, "status": "PENDING"}, status=202)
            return

        elif parsed.path == "/facility/limit/amend/propose":
            if role != "MAKER":
                self._send_json({"error": "Forbidden: Maker role required"}, status=403)
                return
            params, is_json = self._parse_body(preserve_types=True)
            fid = str(params.get("facility_id", "")).strip()
            raw_lim = params.get("new_limit", "")
            try:
                if isinstance(raw_lim, bool) or str(raw_lim).strip() == "":
                    raise ValueError("missing new_limit")
                new_lim = Decimal(str(raw_lim).replace(",", "").replace("$", ""))
            except Exception:
                self._reject_or_redirect(is_json, "/dashboard?error=invalid_limit", "Invalid new_limit", status=422)
                return
            ok, msg, code = self.model.propose_limit_amendment(fid, new_lim, role=role)
            if not ok:
                self._reject_or_redirect(is_json, f"/dashboard?error=limit_amend&reason={quote(msg)}", msg, status=code)
                return
            if is_json:
                self._send_json({"ok": True, "message": msg, "facility_id": fid, "new_limit": f"{new_lim:.2f}"}, status=200)
            else:
                self.send_response(303)
                self.send_header("Location", "/dashboard?status=limit_amend_proposed")
                self.end_headers()
            return

        elif parsed.path == "/facility/limit/amend/authorize":
            if role != "CHECKER":
                self._send_json({"error": "Forbidden: Checker role required"}, status=403)
                return
            params, is_json = self._parse_body(preserve_types=True)
            fid = str(params.get("facility_id", "")).strip()
            action = str(params.get("action", "")).strip().lower()
            if action not in ("approve", "reject"):
                self._reject_or_redirect(is_json, "/dashboard?error=invalid_action", f"Invalid action: {action}", status=422)
                return
            ok, msg, code = self.model.authorize_limit_amendment(fid, approved=(action == "approve"), role=role)
            if not ok:
                self._reject_or_redirect(is_json, f"/dashboard?error=limit_amend&reason={quote(msg)}", msg, status=code)
                return
            self._send_json({"ok": True, "message": msg, "facility_id": fid}, status=200)
            return

        elif parsed.path in ("/facility/freeze", "/facility/unfreeze"):
            if role != "CHECKER":
                self._send_json({"error": "Forbidden: Checker role required"}, status=403)
                return
            params, is_json = self._parse_body(preserve_types=True)
            fid = str(params.get("facility_id", "")).strip()
            if not fid:
                self._send_json({"error": "Missing facility_id"}, status=422)
                return
            frozen = parsed.path == "/facility/freeze"
            ok, msg, code = self.model.set_facility_freeze(fid, frozen=frozen, role=role)
            self._send_json({"ok": ok, "message": msg, "facility_id": fid} if ok else {"error": msg}, status=code)
            return

        elif parsed.path == "/collateral/revalue":
            if role != "MAKER":
                self._send_json({"error": "Forbidden: Maker role required"}, status=403)
                return
            params, _ = self._parse_body(preserve_types=True)
            aid = str(params.get("asset_id", "")).strip()
            raw_mv = params.get("market_value", "")
            if not aid:
                self._send_json({"error": "Missing asset_id"}, status=422)
                return
            try:
                if isinstance(raw_mv, bool) or str(raw_mv).strip() == "":
                    raise ValueError("missing market_value")
                mv = Decimal(str(raw_mv).replace(",", "").replace("$", ""))
            except Exception:
                self._send_json({"error": "Invalid market_value"}, status=422)
                return
            ok, msg, code = self.model.revalue_collateral(aid, mv, role=role)
            if not ok:
                self._send_json({"error": msg}, status=code)
                return
            self._send_json({"ok": True, "message": msg, "margin_region_state": self.model.margin_region_state}, status=200)
            return

        elif parsed.path == "/collateral/substitute/propose":
            if role != "MAKER":
                self._send_json({"error": "Forbidden: Maker role required"}, status=403)
                return
            params, is_json = self._parse_body(preserve_types=True)
            rel_id = str(params.get("release_asset_id", "")).strip()
            aid = str(params.get("asset_id", "")).strip()
            ac_str = str(params.get("asset_class", "")).strip()
            cur = str(params.get("currency", "")).strip().upper()
            rating = str(params.get("credit_rating", "AAA")).strip() or "AAA"
            if not rel_id or not aid:
                self._reject_or_redirect(is_json, "/dashboard?error=missing_asset_id", "Missing release_asset_id or asset_id", status=422)
                return
            if ac_str not in ("SOVEREIGN_BOND", "INVESTMENT_GRADE_CORP", "CASH_USD"):
                self._reject_or_redirect(is_json, "/dashboard?error=ineligible", f"Invalid asset_class: {ac_str}", status=422)
                return
            try:
                ac = AssetClass[ac_str] if ac_str in AssetClass.__members__ else AssetClass(ac_str)
            except Exception:
                self._reject_or_redirect(is_json, "/dashboard?error=ineligible", f"Invalid asset_class: {ac_str}", status=422)
                return
            if cur not in ("USD", "EUR"):
                self._reject_or_redirect(is_json, "/dashboard?error=ineligible", f"Unsupported currency: {cur}", status=422)
                return
            if RATING_TIERS.get(rating.upper(), 0) < RATING_TIERS.get("BBB", 0):
                self._reject_or_redirect(is_json, "/dashboard?error=ineligible", f"Ineligible credit_rating: {rating}", status=422)
                return
            try:
                raw_mv = params.get("market_value", "")
                raw_mat = params.get("maturity_years", "5.0")
                if isinstance(raw_mv, bool) or isinstance(raw_mat, bool):
                    raise ValueError("bool not allowed")
                mv = Decimal(str(raw_mv).replace(",", "").replace("$", ""))
                mat = Decimal(str(raw_mat))
                if mv < Decimal("1") or mat < Decimal("0.5"):
                    raise ValueError("out of range")
            except Exception:
                self._reject_or_redirect(is_json, "/dashboard?error=ineligible", "Invalid market_value or maturity_years", status=422)
                return
            new_asset = CollateralAsset(
                asset_id=aid, asset_class=ac, currency=cur, market_value=mv,
                credit_rating=rating, maturity_years=mat,
            )
            ok, msg, code = self.model.propose_collateral_substitution(rel_id, new_asset, role=role)
            if not ok:
                self._reject_or_redirect(is_json, f"/dashboard?error=substitution_blocked&reason={quote(msg)}", msg, status=code)
                return
            if is_json:
                self._send_json({"ok": True, "message": msg, "release_asset_id": rel_id, "asset_id": aid}, status=200)
            else:
                self.send_response(303)
                self.send_header("Location", "/dashboard?status=substitution_proposed")
                self.end_headers()
            return

        elif parsed.path == "/collateral/substitute/authorize":
            if role != "CHECKER":
                self._send_json({"error": "Forbidden: Checker role required"}, status=403)
                return
            params, is_json = self._parse_body(preserve_types=True)
            rel_id = str(params.get("release_asset_id", "")).strip()
            action = str(params.get("action", "")).strip().lower()
            if not rel_id:
                self._send_json({"error": "Missing release_asset_id"}, status=422)
                return
            if action not in ("approve", "reject"):
                self._send_json({"error": f"Invalid action: {action}"}, status=422)
                return
            ok, msg, code = self.model.authorize_collateral_substitution(rel_id, approved=(action == "approve"), role=role)
            self._send_json({"ok": ok, "message": msg} if ok else {"error": msg}, status=code)
            return

        elif parsed.path == "/external/product-feed":
            data, _ = self._parse_body(preserve_types=True)
            staged, quarantined, q_reasons = [], [], []
            for rec in (data.get("records") or []):
                fid = str(rec.get("facility_id") or "").strip() if isinstance(rec, dict) else ""
                try:
                    u_delta = float(rec.get("utilization_delta", -1))
                    m_factor = float(rec.get("collateral_market_factor", 0))
                    valid = bool(fid) and u_delta >= 0 and 0 < m_factor <= 2.0
                except (TypeError, ValueError):
                    valid = False
                if valid:
                    staged.append(rec)
                else:
                    quarantined.append(rec)
                    q_reasons.append(f"{fid or 'UNKNOWN'}(u_delta={rec.get('utilization_delta') if isinstance(rec, dict) else 'bad'}, m_factor={rec.get('collateral_market_factor') if isinstance(rec, dict) else 'bad'})")
            self.model.product_feed_staged = staged
            self.model.quarantined_records = quarantined
            self.model.simulate_reval_infra_fail = bool(data.get("simulate_infra_failure"))
            self.model.reval_status = "IDLE"
            self.model.headroom_calc_status = "IDLE"
            self.model.headroom_failures = []
            self.model.core_data_clean = True
            q_detail = f"; quarantined_details=[{', '.join(q_reasons)}]" if q_reasons else ""
            self.model._record_audit("EXTERNAL_FEED", "INGEST_PRODUCT_FEED", f"Staged {len(staged)} records, quarantined {len(quarantined)}{q_detail}")
            self._send_json({"staged": len(staged), "quarantined": len(quarantined)}, status=200)
            return

        elif parsed.path == "/batch/collateral-reval":
            if getattr(self.model, "simulate_reval_infra_fail", False):
                self.model.reval_status = "FAILED"
                self.model.reval_effective_limit = None
                self.model.core_data_clean = True
                self.model._record_audit("BATCH_1", "COLLATERAL_REVAL_FAILED", "REVAL_INFRA_DOWN (503): simulated DB/compute failure rolled back cleanly, core_data_clean=True")
                self._send_json({"error": "Batch collateral revaluation infrastructure failure (rolled back)"}, status=503)
                return
            as_of = (self.headers.get("X-As-Of-Date") or "").strip()
            thresh = Decimal("0.80") if as_of >= "2026-01-01" else (Decimal("0.90") if as_of.startswith("2019") else Decimal("0.75"))
            staged = getattr(self.model, "product_feed_staged", [])
            factor = Decimal(str(staged[-1]["collateral_market_factor"])) if staged else Decimal("1.0")
            u_delta = Decimal(str(sum(float(r["utilization_delta"]) for r in staged)))
            net_val = Decimal(str(self.model.evaluate_gate().net_collateral_value)) * factor
            self.model.reval_effective_limit = (net_val * thresh).quantize(Decimal("0.01"))
            self.model.staged_utilization_delta = u_delta
            self.model.reval_status = "COMPLETED"
            self.model._record_audit("BATCH_1", "COLLATERAL_REVAL_OK", f"Effective limit ${self.model.reval_effective_limit}")
            self._send_json({"status": "COMPLETED", "effective_limit": str(self.model.reval_effective_limit)}, status=200)
            return

        elif parsed.path == "/batch/headroom-calc":
            if getattr(self.model, "reval_status", "IDLE") != "COMPLETED":
                self.model.headroom_calc_status = "BLOCKED_DEPENDENCY"
                self.model.core_data_clean = True
                self.model._record_audit("BATCH_2", "HEADROOM_BLOCKED", "Upstream Batch 1 FAILED/incomplete")
                self._send_json({"error": "Upstream Batch 1 (collateral-reval) has not completed"}, status=409)
                return
            eff_limit = self.model.reval_effective_limit
            drawn = self.model.loan_state.nominal_value if (self.model.is_drawn and self.model.loan_state) else Decimal("0.00")
            total_util = drawn + getattr(self.model, "staged_utilization_delta", Decimal("0.00"))
            headroom = (eff_limit - total_util).quantize(Decimal("0.01"))
            failures = []
            if headroom < Decimal("0.00"):
                failures.append({"facility_id": "CR-001", "status": "HEADROOM_BREACH", "shortfall": f"{abs(headroom):.2f}"})
            self.model.headroom_failures = failures
            self.model.headroom_calc_status = "COMPLETED"
            self.model._record_audit("BATCH_2", "HEADROOM_CALC_OK", f"Headroom ${headroom}, breaches={len(failures)}")
            self._send_json({"status": "COMPLETED", "headroom": str(headroom), "headroom_breaches": len(failures)}, status=200)
            return

        elif parsed.path == "/batch/covenant-sweep":
            as_of = (self.headers.get("X-As-Of-Date") or "").strip()
            thresh = Decimal("0.80") if as_of >= "2026-01-01" else (Decimal("0.90") if as_of.startswith("2019") else Decimal("0.75"))
            ltv = self.model.evaluate_gate().current_ltv
            breaches = 1 if ltv > thresh else 0
            res = {"swept": True, "covenant_breaches": breaches, "max_ltv_threshold": f"{thresh:.2f}"}
            self.model.batch_sweep = res
            self.model._record_audit("BATCH_SWEEP", "COVENANT_SWEEP", f"breaches={breaches}, threshold={thresh:.2f}")
            self._send_json(res, status=200)
            return

        elif parsed.path == "/system/outage":
            data, _ = self._parse_body(preserve_types=True)
            service = str(data.get("service") or "").strip().upper()
            down = bool(data.get("down", True))
            if not service:
                self._send_json({"error": "service is required"}, status=422)
                return
            self.model.outages[service] = down
            self.model._record_audit("SYSTEM", "SYSTEM_OUTAGE_TOGGLE", f"service={service} down={down}")
            self._send_json({"service": service, "down": down}, status=200)
            return

        elif parsed.path == "/reset":
            self.model.reset()
            self.model.outages = {}
            self.model.external_collateral = None
            self.model.bureau_jobs = {}
            self.model.batch_sweep = None
            self.model.product_feed_staged = []
            self.model.quarantined_records = []
            self.model.simulate_reval_infra_fail = False
            self.model.reval_status = "IDLE"
            self.model.headroom_calc_status = "IDLE"
            self.model.headroom_failures = []
            self.model.reval_effective_limit = None
            self.model.staged_utilization_delta = Decimal("0.00")
            self.model.core_data_clean = True
            referer = self.headers.get("Referer", "")
            redirect_target = "/dashboard" if "/dashboard" in referer else "/"
            self.send_response(303)
            self.send_header("Location", redirect_target)
            self.end_headers()
            return

        else:
            self._send_html("<h1>404 Not Found</h1>", status=404)

    def _parse_body(self, preserve_types: bool = False) -> Tuple[Dict[str, Any], bool]:
        length = int(self.headers.get("Content-Length", "0") or 0)
        raw = self.rfile.read(length).decode("utf-8") if length > 0 else ""
        is_json = "application/json" in self.headers.get("Content-Type", "")
        if is_json and raw:
            data = json.loads(raw)
            if not isinstance(data, dict):
                return {}, True
            return (data if preserve_types else {k: str(v) for k, v in data.items()}), True
        return {k: v[0] for k, v in urllib.parse.parse_qs(raw).items()}, False

    def _reject_or_redirect(self, is_json: bool, loc: str, reason: str, status: int = 422) -> None:
        if is_json:
            self._send_json({"error": reason}, status=status)
        else:
            self.send_response(303)
            self.send_header("Location", loc)
            self.end_headers()

    def _send_html(self, content: str, status: int = 200) -> None:
        data = content.encode("utf-8")
        self.send_response(status)
        self.send_header("Content-Type", "text/html; charset=utf-8")
        self.send_header("Content-Length", str(len(data)))
        self.end_headers()
        self.wfile.write(data)

    def _send_json(self, payload: Any, status: int = 200) -> None:
        data = json.dumps(payload, indent=2).encode("utf-8")
        self.send_response(status)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(data)))
        self.end_headers()
        self.wfile.write(data)

    def log_message(self, format: str, *args: Any) -> None:
        """Suppress default stdout logging in tests."""
        return


def create_lending_server(port: int = 0) -> Tuple[HTTPServer, int]:
    """Create and start an ephemeral HTTPServer on a background daemon thread."""
    handler = LendingAppHandler
    handler.model = LendingAppModel()
    server = HTTPServer(("127.0.0.1", port), handler)
    assigned_port = server.server_address[1]
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    return server, assigned_port


if __name__ == "__main__":
    import sys
    port = int(sys.argv[1]) if len(sys.argv) > 1 else 8000
    handler = LendingAppHandler
    handler.model = LendingAppModel()
    server = HTTPServer(("127.0.0.1", port), handler)
    print(f"Commercial Lending Cockpit running at http://127.0.0.1:{port}/")
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        print("\nShutting down server.")
        server.server_close()

