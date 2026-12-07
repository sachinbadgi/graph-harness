"""Zero-dependency HTTP API backend for the Corporate Credit Application experiment.

Deeply integrates all four modules of symphony_svts.finance:
- BIAN: parse_bian_openapi() ServiceDomain, ControlRecord, and BehaviorQualifier routing
- FINOS CDM: EligibleCollateralSchedule.from_cdm_json(), multi-asset portfolios, HaircutMatrix
- ACTUS: ActusCLM (drawdown, repay, accrue_interest_and_fees) & ActusPAM (IED, IP, RR, MD)
- Dispatcher: FinancialInvariantComposer 2i collateral-vs-exposure LTV convergence gate
"""

from decimal import Decimal, InvalidOperation
from http.cookies import SimpleCookie
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import json
import mimetypes
from pathlib import Path
import threading
from typing import Any, Dict, List, Optional, Tuple
from urllib.parse import urlparse

from symphony_svts.finance import (
    ActusCLM,
    ActusContractState,
    ActusEventType,
    ActusPAM,
    AssetClass,
    CdmCollateralEvaluator,
    CollateralAsset,
    ContractPerformance,
    EligibleCollateralSchedule,
    FinancialInvariantComposer,
    FinancialStandardDispatcher,
    MarginStatus,
    parse_bian_openapi,
)
from symphony_svts.finance.cdm import RATING_TIERS
from credit_app.standards_adapter import (
    CdmJsonHaircutMatrix,
    build_actus_contract_payload,
    check_concentration_limits,
    check_standard_compliance,
    extract_bian_field_rules,
    extract_cdm_rules,
    generate_actus_schedule_with_adapter,
)

_SPEC_DIR = Path(__file__).resolve().parent.parent / "examples" / "corporate_credit"


class CreditApplicationService:
    """Corporate credit origination & servicing backed by BIAN, CDM JSON, ACTUS CLM/PAM, and 2i gates."""

    def __init__(self, external_pricing_url: Optional[str] = None, lending_app_url: Optional[str] = None) -> None:
        self._lock = threading.Lock()
        self.external_pricing_url = external_pricing_url
        self.lending_app_url = lending_app_url
        self.bian_domain = parse_bian_openapi(_SPEC_DIR / "bian_corporate_loan.yml")
        self.cdm_rules = extract_cdm_rules(_SPEC_DIR / "cdm_eligible_collateral.json")
        self.schedule = EligibleCollateralSchedule.from_cdm_json(
            str(_SPEC_DIR / "cdm_eligible_collateral.json"),
            min_credit_rating=self.cdm_rules.get("min_credit_rating", "BBB"),
        )
        self.evaluator = CdmCollateralEvaluator(
            haircut_matrix=CdmJsonHaircutMatrix(_SPEC_DIR / "cdm_eligible_collateral.json")
        )
        self.composer = FinancialInvariantComposer(self.evaluator)
        self.dispatcher = FinancialStandardDispatcher()
        self.reset()

    def reset(self) -> None:
        """Reset service state and seed baseline APPLIED APP-001 and active CLM APP-CLM-01."""
        with self._lock:
            self.applications: Dict[str, Dict[str, Any]] = {}
            self.clm_contracts: Dict[str, Tuple[ActusCLM, Any]] = {}
            self.pam_contracts: Dict[str, Tuple[ActusPAM, ActusContractState]] = {}
            self.facility_status = "INACTIVE"
            self.actus_contract_type: Optional[str] = None
            self.active_contract_state: Optional[Dict[str, Any]] = None
            self.active_pam_state: Optional[Dict[str, Any]] = None
            self.last_gate: Optional[Dict[str, Any]] = None
            self.last_lending_sync: Optional[Dict[str, Any]] = None
            self.valuation_jobs: Dict[str, Dict[str, Any]] = {}

            base_asset = CollateralAsset(
                asset_id="UST-10Y-01",
                asset_class=AssetClass.SOVEREIGN_BOND,
                currency="USD",
                market_value=Decimal("7000000"),
                credit_rating="AA",
                maturity_years=Decimal("10"),
            )
            self.applications["APP-001"] = {
                "application_id": "APP-001",
                "borrower": "Acme Corp",
                "requested_amount": 5000000.0,
                "max_ltv_covenant": 0.75,
                "portfolio": [base_asset],
                "application_status": "APPLIED",
                "cdm_eligible": True,
            }
            clm = ActusCLM("CLM-APP-CLM-01", Decimal("10000000"), Decimal("0.065"), Decimal("0.005"))
            self.clm_contracts["APP-CLM-01"] = (clm, clm.initial_state())
            pam = ActusPAM("PAM-APP-CLM-01", Decimal("5000000"), Decimal("0.065"))
            pam_st, _ = pam.apply_event(pam.initial_state(), ActusEventType.IED)
            self.pam_contracts["APP-CLM-01"] = (pam, pam_st)
            self.applications["APP-CLM-01"] = {
                "application_id": "APP-CLM-01",
                "borrower": "Acme Revolving",
                "requested_amount": 5000000.0,
                "max_ltv_covenant": 0.75,
                "portfolio": [base_asset],
                "application_status": "ACTIVE",
                "cdm_eligible": True,
            }

    def _serialize_clm(self, clm: ActusCLM, state: Any) -> Dict[str, Any]:
        actus_json = build_actus_contract_payload(
            "CLM", clm.facility_id, float(state.facility_limit), float(state.drawn_rate)
        )
        return {
            "facility_id": clm.facility_id,
            "facility_limit": float(state.facility_limit),
            "drawn_balance": float(state.drawn_balance),
            "undrawn_limit": float(state.undrawn_limit),
            "drawn_rate": float(state.drawn_rate),
            "commitment_fee_rate": float(state.commitment_fee_rate),
            "accrued_drawn_interest": float(state.accrued_drawn_interest),
            "accrued_commitment_fee": float(state.accrued_commitment_fee),
            "performance": state.performance.value,
            "actus_contract_payload": actus_json,
            "actus_server_events": generate_actus_schedule_with_adapter(actus_json),
        }

    def _serialize_pam(self, pam: ActusPAM, state: ActusContractState) -> Dict[str, Any]:
        actus_json = build_actus_contract_payload(
            "PAM", pam.contract_id, float(state.nominal_value), float(state.nominal_rate)
        )
        return {
            "contract_id": pam.contract_id,
            "nominal_value": float(state.nominal_value),
            "accrued_interest": float(state.accrued_interest),
            "actus_contract_payload": actus_json,
            "actus_server_events": generate_actus_schedule_with_adapter(actus_json),
            "nominal_rate": float(state.nominal_rate),
            "performance": state.performance.value,
        }

    def _evaluate_2i(self, app_id: str, exposure_val: Decimal, accrued_val: Decimal) -> Dict[str, Any]:
        app = self.applications.get(app_id)
        portfolio = app["portfolio"] if app else []
        covenant = Decimal(str(app.get("max_ltv_covenant", 0.75))) if app else Decimal("0.75")
        loan_state = ActusContractState(
            nominal_value=exposure_val,
            accrued_interest=accrued_val,
            nominal_rate=Decimal("0.065"),
        )
        gate = self.composer.evaluate_2i_collateral_gate(
            loan_state, portfolio, max_ltv_covenant=covenant, schedule=self.schedule
        )
        return {
            "is_satisfied": gate.is_satisfied,
            "current_ltv": float(gate.current_ltv),
            "max_ltv_covenant": float(gate.max_ltv_covenant),
            "loan_exposure": float(gate.loan_exposure),
            "net_collateral_value": float(gate.net_collateral_value),
            "drawdown_permitted": gate.drawdown_permitted,
            "breach_alert_required": gate.breach_alert_required,
            "collateral_shortfall": float(gate.collateral_shortfall),
        }

    def request_valuation(self, payload: Dict[str, Any]) -> Tuple[int, Dict[str, Any]]:
        """Enqueue an asynchronous third-party collateral valuation job (202 Accepted)."""
        app_id = str(payload.get("application_id") or "APP-CLM-01").strip()
        with self._lock:
            if app_id not in self.applications:
                return 404, {"error": f"Unknown application: {app_id}"}
            job_id = f"val-{len(self.valuation_jobs) + 1}"
            self.valuation_jobs[job_id] = {"job_id": job_id, "application_id": app_id, "status": "PENDING"}

        def _worker() -> None:
            import time as _time
            import urllib.request as _urlreq
            _time.sleep(0.05)
            try:
                if payload.get("simulate_outage"):
                    raise RuntimeError("External pricing provider returned 503")
                data = dict(payload)
                if self.external_pricing_url:
                    with _urlreq.urlopen(f"{self.external_pricing_url}/ext/valuation", timeout=2) as resp:
                        data.update(json.loads(resp.read().decode("utf-8")))
                with self._lock:
                    app = self.applications[app_id]
                    new_mv = Decimal(str(data.get("market_value", app["portfolio"][0].market_value)))
                    new_rat = str(data.get("rating", app["portfolio"][0].credit_rating or "AA"))
                    a0 = app["portfolio"][0]
                    app["portfolio"][0] = CollateralAsset(a0.asset_id, a0.asset_class, a0.currency, new_mv, new_rat, a0.maturity_years)
                    exp = Decimal(str(app.get("requested_amount", 5000000)))
                    gate = self._evaluate_2i(app_id, exp, Decimal("0"))
                    self.last_gate = gate
                    self.valuation_jobs[job_id] = {"job_id": job_id, "application_id": app_id, "status": "COMPLETED", **gate}
            except Exception as exc:
                with self._lock:
                    self.valuation_jobs[job_id] = {"job_id": job_id, "application_id": app_id, "status": "FAILED", "error": str(exc)}

        threading.Thread(target=_worker, daemon=True).start()
        return 202, {"job_id": job_id, "status": "PENDING"}

    def _parse_asset(self, payload: Dict[str, Any]) -> Tuple[Optional[CollateralAsset], Optional[str]]:
        raw_class = str(payload.get("asset_class", "")).strip().upper()
        try:
            asset_class = AssetClass(raw_class)
        except ValueError:
            return None, f"Ineligible asset class: {raw_class}"
        try:
            market_value = Decimal(str(payload.get("market_value", "")))
            mat_raw = payload.get("maturity_years")
            maturity_years = Decimal(str(mat_raw)) if mat_raw not in (None, "") else Decimal("10")
        except InvalidOperation:
            return None, "market_value and maturity_years must be valid numbers"
        if market_value <= 0:
            return None, "requested_amount and market_value must be positive"
        asset = CollateralAsset(
            asset_id=str(payload.get("asset_id", "COL-01")),
            asset_class=asset_class,
            currency=str(payload.get("currency", "USD")).upper(),
            market_value=market_value,
            credit_rating=payload.get("rating"),
            maturity_years=maturity_years,
        )
        if not self.schedule.is_eligible(asset):
            return None, "Collateral failed FINOS CDM eligibility schedule"
        return asset, None

    def apply(self, payload: Dict[str, Any]) -> Tuple[int, Dict[str, Any]]:
        """BIAN Initiate: validate inputs & FINOS CDM JSON schedule/margin and record application."""
        app_id = str(payload.get("application_id", "")).strip()
        borrower = str(payload.get("borrower", "")).strip()
        guarantor = str(payload.get("guarantor", "")).strip()
        if not app_id or not borrower:
            return 422, {"error": "application_id and borrower are required"}
        if guarantor and guarantor.lower() == borrower.lower():
            return 422, {"error": "Borrower and guarantor must be distinct legal entities"}
        import re
        bian_rules = extract_bian_field_rules(_SPEC_DIR / "bian_corporate_loan.yml")
        app_pat = bian_rules.get("application_id", {}).get("pattern")
        if app_pat and not re.match(app_pat, app_id):
            return 422, {"error": f"application_id must match BIAN pattern {app_pat}"}
        try:
            requested = Decimal(str(payload.get("requested_amount", "")))
            covenant = Decimal(str(payload.get("max_ltv_covenant", "0.75")))
        except InvalidOperation:
            return 422, {"error": "requested_amount and max_ltv_covenant must be valid numbers"}
        if requested <= 0:
            return 422, {"error": "requested_amount and market_value must be positive"}

        asset, err = self._parse_asset(payload)
        if err or asset is None:
            return 422, {"error": err or "Invalid collateral"}

        portfolio = [asset]
        summary = self.evaluator.evaluate_portfolio(portfolio, schedule=self.schedule)
        margin = self.evaluator.check_margin_coverage(portfolio, requested, schedule=self.schedule)
        if margin.status == MarginStatus.DEFICIT:
            return 422, {
                "error": "Insufficient net collateral after CDM haircut",
                "net_collateral_value": float(margin.net_collateral_value),
                "required_coverage": float(margin.required_coverage),
            }

        with self._lock:
            self.applications[app_id] = {
                "application_id": app_id,
                "borrower": borrower,
                "requested_amount": float(requested),
                "max_ltv_covenant": float(covenant),
                "portfolio": portfolio,
                "application_status": "APPLIED",
                "cdm_eligible": True,
                "net_collateral_value": float(summary.net_collateral_value),
                "blended_haircut_percentage": float(summary.blended_haircut_percentage),
            }
            self.last_gate = self._evaluate_2i(app_id, Decimal("0.00"), Decimal("0.00"))
        return 200, {
            "application_id": app_id,
            "bian_domain": self.bian_domain.name,
            "control_record": "CreditFacility",
            "application_status": "APPLIED",
            "cdm_eligible": True,
            "net_collateral_value": float(summary.net_collateral_value),
            "blended_haircut_percentage": float(summary.blended_haircut_percentage),
        }

    def pledge_collateral(self, payload: Dict[str, Any]) -> Tuple[int, Dict[str, Any]]:
        """FINOS CDM: pledge an additional asset into the application's collateral portfolio."""
        app_id = str(payload.get("application_id", "")).strip()
        asset, err = self._parse_asset(payload)
        if err or asset is None:
            return 422, {"error": err or "Invalid collateral"}
        with self._lock:
            app = self.applications.get(app_id)
            if not app:
                return 404, {"error": f"Unknown application: {app_id}"}
            app["portfolio"].append(asset)
            summary = self.evaluator.evaluate_portfolio(app["portfolio"], schedule=self.schedule)
            app["net_collateral_value"] = float(summary.net_collateral_value)
            app["blended_haircut_percentage"] = float(summary.blended_haircut_percentage)
            clm_pair = self.clm_contracts.get(app_id)
            exp = clm_pair[1].drawn_balance if clm_pair else Decimal("0.00")
            acc = clm_pair[1].accrued_drawn_interest if clm_pair else Decimal("0.00")
            self.last_gate = self._evaluate_2i(app_id, exp, acc)
            return 200, {
                "application_id": app_id,
                "portfolio_count": len(app["portfolio"]),
                "net_collateral_value": float(summary.net_collateral_value),
                "blended_haircut_percentage": float(summary.blended_haircut_percentage),
                "convergence_gate": self.last_gate,
            }

    def underwrite(self, payload: Dict[str, Any]) -> Tuple[int, Dict[str, Any]]:
        """BIAN Update: run FINOS CDM portfolio & 2i LTV underwriting check."""
        app_id = str(payload.get("application_id", "")).strip()
        with self._lock:
            app = self.applications.get(app_id)
            if not app:
                return 404, {"error": f"Unknown application: {app_id}"}
            if app["application_status"] != "APPLIED":
                return 409, {"error": f"Cannot underwrite application in status {app['application_status']}"}
            margin = self.evaluator.check_margin_coverage(
                app["portfolio"], Decimal(str(app["requested_amount"])), schedule=self.schedule
            )
            if margin.status == MarginStatus.DEFICIT:
                return 422, {"error": "Margin deficit during underwriting"}
            app["application_status"] = "UNDERWRITTEN"
            app["cdm_eligible"] = True
            self.last_gate = self._evaluate_2i(app_id, Decimal("0.00"), Decimal("0.00"))
            return 200, {
                "application_id": app_id,
                "application_status": "UNDERWRITTEN",
                "cdm_eligible": True,
                "net_collateral_value": float(margin.net_collateral_value),
                "convergence_gate": self.last_gate,
            }

    def approve(self, payload: Dict[str, Any]) -> Tuple[int, Dict[str, Any]]:
        """BIAN Control: Checker approval gate prior to ACTUS activation."""
        app_id = str(payload.get("application_id", "")).strip()
        decision = str(payload.get("decision", "APPROVE")).upper()
        with self._lock:
            app = self.applications.get(app_id)
            if not app:
                return 404, {"error": f"Unknown application: {app_id}"}
            if app["application_status"] != "UNDERWRITTEN":
                return 409, {"error": f"Cannot approve application in status {app['application_status']}"}
            if decision != "APPROVE":
                app["application_status"] = "REJECTED"
                return 200, {"application_id": app_id, "application_status": "REJECTED"}
            app["application_status"] = "APPROVED"
            asset = app["portfolio"][0] if app.get("portfolio") else None
            cdm_ok = app["cdm_eligible"]
        sync_info: Dict[str, Any] = {"triggered": False}
        if self.lending_app_url and asset is not None:
            import urllib.request as _urlreq
            body = json.dumps({
                "application_id": app_id,
                "borrower": app.get("borrower", ""),
                "requested_amount": app.get("requested_amount", 5000000),
                "max_ltv_covenant": app.get("max_ltv_covenant", 0.75),
                "asset_id": f"{app_id}-{asset.asset_id}",
                "asset_class": asset.asset_class.value,
                "currency": asset.currency,
                "market_value": str(asset.market_value),
                "credit_rating": asset.credit_rating or "AA",
                "maturity_years": str(asset.maturity_years or 10),
            }).encode("utf-8")
            req = _urlreq.Request(f"{self.lending_app_url.rstrip('/')}/CommercialLoan/CollateralAdministration/CR-001/Facility/Onboard", data=body, headers={"Content-Type": "application/json"}, method="POST")
            with _urlreq.build_opener(_urlreq.ProxyHandler({})).open(req, timeout=3) as resp:
                sync_info = {"triggered": True, "status": resp.status, "target": self.lending_app_url, "payload": json.loads(resp.read().decode("utf-8"))}
            with self._lock:
                self.last_lending_sync = sync_info
        return 200, {
            "application_id": app_id,
            "application_status": "APPROVED",
            "cdm_eligible": cdm_ok,
            "lending_sync": sync_info,
        }

    def activate(self, payload: Dict[str, Any]) -> Tuple[int, Dict[str, Any]]:
        """BIAN Activate: initialize ACTUS CLM revolving credit-line and PAM schedule mirror."""
        app_id = str(payload.get("application_id", "")).strip()
        with self._lock:
            app = self.applications.get(app_id)
            if not app:
                return 404, {"error": f"Unknown application: {app_id}"}
            if app["application_status"] != "APPROVED":
                return 409, {"error": f"Cannot activate application in status {app['application_status']}"}
            drawn_rate = Decimal(str(payload.get("drawn_rate", "0.065")))
            fee_rate = Decimal(str(payload.get("commitment_fee_rate", "0.005")))
            notional = Decimal(str(app["requested_amount"]))

            clm = ActusCLM(f"CLM-{app_id}", notional, drawn_rate, fee_rate)
            clm_state = clm.initial_state()
            self.clm_contracts[app_id] = (clm, clm_state)

            pam = ActusPAM(f"PAM-{app_id}", notional, drawn_rate)
            pam_state, _ = pam.apply_event(pam.initial_state(), ActusEventType.IED)
            self.pam_contracts[app_id] = (pam, pam_state)

            app["application_status"] = "ACTIVE"
            self.facility_status = "ACTIVE"
            self.actus_contract_type = "CLM"
            self.active_contract_state = self._serialize_clm(clm, clm_state)
            self.active_pam_state = self._serialize_pam(pam, pam_state)
            self.last_gate = self._evaluate_2i(app_id, Decimal("0.00"), Decimal("0.00"))
            return 200, {
                "application_id": app_id,
                "facility_status": self.facility_status,
                "actus_contract_type": self.actus_contract_type,
                "cdm_eligible": app["cdm_eligible"],
                "contract": self.active_contract_state,
                "pam_contract": self.active_pam_state,
                "convergence_gate": self.last_gate,
            }

    def drawdown(self, payload: Dict[str, Any]) -> Tuple[int, Dict[str, Any]]:
        """BIAN BQ Disbursement Execute: draw funds against ACTUS CLM, gated by 2i LTV covenant."""
        app_id = str(payload.get("application_id", "")).strip()
        with self._lock:
            pair = self.clm_contracts.get(app_id)
            if not pair:
                return 409, {"error": f"Facility {app_id} is not active"}
            clm, state = pair
            try:
                amt = Decimal(str(payload.get("amount", 0)))
                if amt <= 0:
                    return 422, {"error": "Drawdown amount must be positive"}
                new_state, cashflow = clm.drawdown(state, amt)
            except (InvalidOperation, ValueError) as exc:
                return 422, {"error": str(exc)}
            if app_id in self.applications:
                gate = self._evaluate_2i(app_id, new_state.drawn_balance, new_state.accrued_drawn_interest)
                self.last_gate = gate
                if not gate["drawdown_permitted"]:
                    return 422, {"error": f"2i LTV covenant breach ({gate['current_ltv']} > {gate['max_ltv_covenant']})", "convergence_gate": gate}
            self.clm_contracts[app_id] = (clm, new_state)
            self.active_contract_state = self._serialize_clm(clm, new_state)
            return 200, {
                "application_id": app_id,
                "cashflow": float(cashflow),
                "actus_contract_type": "CLM",
                "contract": self.active_contract_state,
                "convergence_gate": self.last_gate,
            }

    def repay(self, payload: Dict[str, Any]) -> Tuple[int, Dict[str, Any]]:
        """BIAN BQ Repayment Execute: accrue interest/fees and repay ACTUS CLM principal."""
        app_id = str(payload.get("application_id", "")).strip()
        days = int(payload.get("days_elapsed", 30))
        with self._lock:
            pair = self.clm_contracts.get(app_id)
            if not pair:
                return 409, {"error": f"Facility {app_id} is not active"}
            clm, state = pair
            try:
                amt = Decimal(str(payload.get("amount", 0)))
                if amt <= 0:
                    return 422, {"error": "Repayment amount must be positive"}
                accrued = clm.accrue_interest_and_fees(state, days_elapsed=days)
                new_state, cashflow = clm.repay(accrued, amt)
            except (InvalidOperation, ValueError) as exc:
                return 422, {"error": str(exc)}
            self.clm_contracts[app_id] = (clm, new_state)
            self.active_contract_state = self._serialize_clm(clm, new_state)
            if app_id in self.applications:
                self.last_gate = self._evaluate_2i(app_id, new_state.drawn_balance, new_state.accrued_drawn_interest)
            return 200, {
                "application_id": app_id,
                "cashflow": float(cashflow),
                "actus_contract_type": "CLM",
                "contract": self.active_contract_state,
                "convergence_gate": self.last_gate,
            }

    def pam_event(self, payload: Dict[str, Any]) -> Tuple[int, Dict[str, Any]]:
        """ACTUS PAM lifecycle event execution (IP, RR, MD)."""
        app_id = str(payload.get("application_id", "")).strip()
        ev_raw = str(payload.get("event_type", "IP")).upper()
        days = int(payload.get("days_elapsed", 30))
        with self._lock:
            pair = self.pam_contracts.get(app_id)
            if not pair:
                return 409, {"error": f"PAM contract {app_id} is not active"}
            pam, state = pair
            try:
                ev = ActusEventType(ev_raw)
                new_rate = Decimal(str(payload["new_rate"])) if payload.get("new_rate") not in (None, "") else None
                new_state, cashflow = pam.apply_event(state, ev, days_elapsed=days, new_rate=new_rate)
            except (ValueError, InvalidOperation) as exc:
                return 422, {"error": str(exc)}
            self.pam_contracts[app_id] = (pam, new_state)
            self.active_pam_state = self._serialize_pam(pam, new_state)
            return 200, {
                "application_id": app_id,
                "event_type": ev.value,
                "cashflow": float(cashflow),
                "pam_contract": self.active_pam_state,
            }

    def snapshot(self) -> Dict[str, Any]:
        """Return full BIAN, CDM portfolio, ACTUS CLM/PAM, and 2i gate JSON state."""
        with self._lock:
            apps_out: Dict[str, Any] = {}
            for k, v in self.applications.items():
                summary = self.evaluator.evaluate_portfolio(v["portfolio"], schedule=self.schedule)
                margin = self.evaluator.check_margin_coverage(
                    v["portfolio"], Decimal(str(v["requested_amount"])), schedule=self.schedule
                )
                apps_out[k] = {
                    "application_id": v["application_id"],
                    "borrower": v["borrower"],
                    "requested_amount": v["requested_amount"],
                    "max_ltv_covenant": v["max_ltv_covenant"],
                    "application_status": v["application_status"],
                    "cdm_eligible": v["cdm_eligible"],
                    "gross_market_value": float(summary.gross_market_value),
                    "net_collateral_value": float(summary.net_collateral_value),
                    "blended_haircut_percentage": float(summary.blended_haircut_percentage),
                    "margin_status": margin.status.value,
                    "excess_collateral": float(margin.excess_collateral),
                    "margin_deficit": float(margin.margin_deficit),
                    "concentration_breaches": check_concentration_limits(v["portfolio"], self.cdm_rules),
                    "portfolio": [
                        {
                            "asset_id": a.asset_id,
                            "asset_class": a.asset_class.value,
                            "currency": a.currency,
                            "maturity_years": float(a.maturity_years) if a.maturity_years is not None else None,
                            "credit_rating": a.credit_rating,
                            "market_value": float(a.market_value),
                            "haircut_pct": float(self.evaluator.haircut_matrix.get_haircut(a)),
                        }
                        for a in v["portfolio"]
                    ],
                }
            return {
                "bian_domain": self.bian_domain.name,
                "bian_version": self.bian_domain.version,
                "bian_operations": [
                    {
                        "operation_id": op.operation_id,
                        "method": op.http_method,
                        "path": op.path,
                        "control_record": op.control_record,
                        "behavior_qualifier": op.behavior_qualifier,
                    }
                    for op in self.bian_domain.operations
                ],
                "cdm_schedule_id": self.schedule.schedule_id,
                "cdm_allowed_classes": sorted(c.value for c in self.schedule.allowed_asset_classes),
                "cdm_allowed_currencies": sorted(self.schedule.allowed_currencies),
                "cdm_min_credit_rating": self.schedule.min_credit_rating,
                "cdm_rating_tiers": list(RATING_TIERS.keys()),
                "bian_field_rules": extract_bian_field_rules(_SPEC_DIR / "bian_corporate_loan.yml"),
                "cdm_rules": extract_cdm_rules(_SPEC_DIR / "cdm_eligible_collateral.json"),
                "standards_compliance": check_standard_compliance(_SPEC_DIR),
                "actus_events": [e.value for e in ActusEventType],
                "actus_performances": [p.value for p in ContractPerformance],
                "facility_status": self.facility_status,
                "actus_contract_type": self.actus_contract_type,
                "active_contract": self.active_contract_state,
                "active_pam_contract": self.active_pam_state,
                "convergence_gate": self.last_gate,
                "applications": apps_out,
            }


def _make_handler(service: CreditApplicationService) -> type[BaseHTTPRequestHandler]:
    class CreditApiHandler(BaseHTTPRequestHandler):
        def log_message(self, format: str, *args: Any) -> None:
            return

        def _send_json(self, status: int, body: Dict[str, Any]) -> None:
            raw = json.dumps(body).encode("utf-8")
            self.send_response(status)
            self.send_header("Content-Type", "application/json")
            self.send_header("Content-Length", str(len(raw)))
            self.end_headers()
            self.wfile.write(raw)

        def _read_json(self) -> Optional[Dict[str, Any]]:
            length = int(self.headers.get("Content-Length", "0") or 0)
            if length <= 0:
                return {}
            raw = self.rfile.read(length).decode("utf-8")
            if not raw.strip():
                return {}
            try:
                data = json.loads(raw)
                return data if isinstance(data, dict) else None
            except json.JSONDecodeError:
                return None

        def _role(self) -> Optional[str]:
            cookie_hdr = self.headers.get("Cookie", "")
            if cookie_hdr:
                jar = SimpleCookie()
                jar.load(cookie_hdr)
                if "svts_role" in jar and jar["svts_role"].value.strip():
                    return jar["svts_role"].value.strip().upper()
            hdr = self.headers.get("X-Role", "").strip()
            return hdr.upper() if hdr else None

        def do_GET(self) -> None:
            path = urlparse(self.path).path
            if path == "/openapi.json":
                self._send_json(200, service.bian_domain.raw_spec)
            elif path == "/api/state":
                self._send_json(200, service.snapshot())
            elif path.startswith("/credit/valuation/jobs/"):
                jid = path.rsplit("/", 1)[-1]
                job = service.valuation_jobs.get(jid)
                self._send_json(200 if job else 404, job or {"error": "Job not found"})
            else:
                dist = Path(__file__).resolve().parent.parent / "credit_react" / "dist"
                rel = "index.html" if path in ("/", "") else path.lstrip("/")
                target = (dist / rel).resolve()
                if dist.exists() and target.is_file() and str(target).startswith(str(dist.resolve())):
                    raw = target.read_bytes()
                    ctype = mimetypes.guess_type(str(target))[0] or "application/octet-stream"
                    self.send_response(200)
                    self.send_header("Content-Type", ctype)
                    self.send_header("Content-Length", str(len(raw)))
                    self.end_headers()
                    self.wfile.write(raw)
                else:
                    self._send_json(404, {"error": "Not found"})

        def _dispatch(self, required_role: str, fn: Any, payload: Dict[str, Any], role: str) -> None:
            if role != required_role:
                self._send_json(403, {"error": f"{required_role} role required"})
                return
            status, body = fn(payload)
            self._send_json(status, body)

        def do_POST(self) -> None:
            path = urlparse(self.path).path
            if path == "/reset":
                service.reset()
                self._send_json(200, {"status": "reset"})
                return

            role = self._role()
            if role is None:
                self._send_json(401, {"error": "Authentication required"})
                return
            payload = self._read_json()
            if payload is None:
                self._send_json(400, {"error": "Malformed JSON payload"})
                return

            parts = [p for p in path.split("/") if p]
            if path in ("/credit/apply", "/CorporateLoan/CreditFacility/Initiate"):
                self._dispatch("MAKER", service.apply, payload, role)
            elif path == "/credit/collateral/pledge":
                self._dispatch("MAKER", service.pledge_collateral, payload, role)
            elif path == "/credit/underwrite":
                self._dispatch("MAKER", service.underwrite, payload, role)
            elif path == "/credit/approve":
                self._dispatch("CHECKER", service.approve, payload, role)
            elif path == "/credit/activate":
                self._dispatch("MAKER", service.activate, payload, role)
            elif path == "/credit/drawdown":
                self._dispatch("MAKER", service.drawdown, payload, role)
            elif path == "/credit/repay":
                self._dispatch("MAKER", service.repay, payload, role)
            elif path == "/credit/pam/event":
                self._dispatch("MAKER", service.pam_event, payload, role)
            elif path == "/credit/valuation/request":
                self._dispatch("MAKER", service.request_valuation, payload, role)
            elif len(parts) >= 4 and parts[0] == "CorporateLoan" and parts[1] == "CreditFacility":
                cr_id = parts[2]
                merged = {"application_id": cr_id, **payload}
                action = "/".join(parts[3:])
                if action == "Update":
                    self._dispatch("MAKER", service.underwrite, merged, role)
                elif action == "Control":
                    self._dispatch("CHECKER", service.approve, merged, role)
                elif action == "Activate":
                    self._dispatch("MAKER", service.activate, merged, role)
                elif action == "Collateral/Pledge":
                    self._dispatch("MAKER", service.pledge_collateral, merged, role)
                elif action == "Disbursement/Execute":
                    self._dispatch("MAKER", service.drawdown, merged, role)
                elif action == "Repayment/Execute":
                    self._dispatch("MAKER", service.repay, merged, role)
                elif action == "PamEvent/Execute":
                    self._dispatch("MAKER", service.pam_event, merged, role)
                elif action == "Valuation/Request":
                    self._dispatch("MAKER", service.request_valuation, merged, role)
                else:
                    self._send_json(404, {"error": "Not found"})
            else:
                self._send_json(404, {"error": "Not found"})

    return CreditApiHandler


def create_app_server(port: int = 8010, external_pricing_url: Optional[str] = None, lending_app_url: Optional[str] = None) -> Tuple[ThreadingHTTPServer, int]:
    """Start the Corporate Credit API server on a background daemon thread."""
    service = CreditApplicationService(external_pricing_url=external_pricing_url, lending_app_url=lending_app_url)
    server = ThreadingHTTPServer(("127.0.0.1", port), _make_handler(service))
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    return server, server.server_address[1]
