"""Zero-dependency HTTP API backend for the Corporate Credit Application experiment.

Wires BIAN CorporateLoan OpenAPI Service Domain operations, FINOS CDM JSON
EligibleCollateralSchedule evaluation, and ACTUS CLM revolving credit-line
cashflow events (drawdown, interest/commitment-fee accrual, and repayment).
"""

from decimal import Decimal, InvalidOperation
from http.cookies import SimpleCookie
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import json
import mimetypes
from pathlib import Path
import threading
from typing import Any, Dict, Optional, Tuple
from urllib.parse import urlparse

from symphony_svts.finance import (
    ActusCLM,
    AssetClass,
    CdmCollateralEvaluator,
    CollateralAsset,
    EligibleCollateralSchedule,
    MarginStatus,
    parse_bian_openapi,
)

_SPEC_DIR = Path(__file__).resolve().parent.parent / "examples" / "corporate_credit"


class CreditApplicationService:
    """Corporate credit origination & CLM servicing backed by BIAN, FINOS CDM JSON, and ACTUS."""

    def __init__(self) -> None:
        self._lock = threading.Lock()
        self.bian_domain = parse_bian_openapi(_SPEC_DIR / "bian_corporate_loan.yml")
        self.schedule = EligibleCollateralSchedule.from_cdm_json(
            str(_SPEC_DIR / "cdm_eligible_collateral.json"),
            allowed_currencies={"USD", "EUR", "GBP"},
            min_credit_rating="BBB",
        )
        self.evaluator = CdmCollateralEvaluator()
        self.reset()

    def reset(self) -> None:
        """Reset service state and seed baseline APPLIED application APP-001."""
        with self._lock:
            self.applications: Dict[str, Dict[str, Any]] = {}
            self.clm_contracts: Dict[str, Tuple[ActusCLM, Any]] = {}
            self.facility_status = "INACTIVE"
            self.actus_contract_type: Optional[str] = None
            self.active_contract_state: Optional[Dict[str, Any]] = None
            self.applications["APP-001"] = {
                "application_id": "APP-001",
                "borrower": "Acme Corp",
                "requested_amount": 5000000.0,
                "asset": CollateralAsset(
                    asset_id="UST-10Y-01",
                    asset_class=AssetClass.SOVEREIGN_BOND,
                    currency="USD",
                    market_value=Decimal("7000000"),
                    credit_rating="AA",
                ),
                "application_status": "APPLIED",
                "cdm_eligible": True,
            }
            clm = ActusCLM("CLM-APP-CLM-01", Decimal("5000000"), Decimal("0.065"), Decimal("0.005"))
            self.clm_contracts["APP-CLM-01"] = (clm, clm.initial_state())

    def _serialize_clm(self, clm: ActusCLM, state: Any) -> Dict[str, Any]:
        return {
            "facility_id": clm.facility_id,
            "facility_limit": float(state.facility_limit),
            "drawn_balance": float(state.drawn_balance),
            "undrawn_limit": float(state.undrawn_limit),
            "accrued_drawn_interest": float(state.accrued_drawn_interest),
            "accrued_commitment_fee": float(state.accrued_commitment_fee),
            "performance": state.performance.value,
        }

    def apply(self, payload: Dict[str, Any]) -> Tuple[int, Dict[str, Any]]:
        """BIAN Initiate: validate inputs & FINOS CDM JSON schedule/margin and record application."""
        app_id = str(payload.get("application_id", "")).strip()
        borrower = str(payload.get("borrower", "")).strip()
        if not app_id or not borrower:
            return 422, {"error": "application_id and borrower are required"}
        try:
            requested = Decimal(str(payload.get("requested_amount", "")))
            market_value = Decimal(str(payload.get("market_value", "")))
        except InvalidOperation:
            return 422, {"error": "requested_amount and market_value must be valid numbers"}
        if requested <= 0 or market_value <= 0:
            return 422, {"error": "requested_amount and market_value must be positive"}

        raw_class = str(payload.get("asset_class", "")).strip().upper()
        try:
            asset_class = AssetClass(raw_class)
        except ValueError:
            return 422, {"error": f"Ineligible asset class: {raw_class}"}

        mat_raw = payload.get("maturity_years")
        try:
            maturity_years = Decimal(str(mat_raw)) if mat_raw not in (None, "") else Decimal("10")
        except InvalidOperation:
            return 422, {"error": "maturity_years must be a valid number"}

        asset = CollateralAsset(
            asset_id=str(payload.get("asset_id", "COL-01")),
            asset_class=asset_class,
            currency=str(payload.get("currency", "USD")),
            market_value=market_value,
            credit_rating=payload.get("rating"),
            maturity_years=maturity_years,
        )
        if not self.schedule.is_eligible(asset):
            return 422, {"error": "Collateral failed FINOS CDM eligibility schedule"}

        margin = self.evaluator.check_margin_coverage([asset], requested, schedule=self.schedule)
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
                "asset": asset,
                "application_status": "APPLIED",
                "cdm_eligible": True,
                "net_collateral_value": float(margin.net_collateral_value),
            }
        return 200, {
            "application_id": app_id,
            "bian_domain": self.bian_domain.name,
            "control_record": "CreditFacility",
            "application_status": "APPLIED",
            "cdm_eligible": True,
            "net_collateral_value": float(margin.net_collateral_value),
        }

    def underwrite(self, payload: Dict[str, Any]) -> Tuple[int, Dict[str, Any]]:
        """BIAN Update: run FINOS CDM underwriting check and transition to UNDERWRITTEN."""
        app_id = str(payload.get("application_id", "")).strip()
        with self._lock:
            app = self.applications.get(app_id)
            if not app:
                return 404, {"error": f"Unknown application: {app_id}"}
            if app["application_status"] != "APPLIED":
                return 409, {"error": f"Cannot underwrite application in status {app['application_status']}"}
            margin = self.evaluator.check_margin_coverage(
                [app["asset"]], Decimal(str(app["requested_amount"])), schedule=self.schedule
            )
            if margin.status == MarginStatus.DEFICIT:
                return 422, {"error": "Margin deficit during underwriting"}
            app["application_status"] = "UNDERWRITTEN"
            app["cdm_eligible"] = True
            return 200, {
                "application_id": app_id,
                "application_status": "UNDERWRITTEN",
                "cdm_eligible": True,
                "net_collateral_value": float(margin.net_collateral_value),
            }

    def approve(self, payload: Dict[str, Any]) -> Tuple[int, Dict[str, Any]]:
        """BIAN Control: Checker approval gate prior to ACTUS CLM activation."""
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
            return 200, {
                "application_id": app_id,
                "application_status": "APPROVED",
                "cdm_eligible": app["cdm_eligible"],
            }

    def activate(self, payload: Dict[str, Any]) -> Tuple[int, Dict[str, Any]]:
        """BIAN Activate: initialize an ACTUS CLM revolving credit-line facility."""
        app_id = str(payload.get("application_id", "")).strip()
        with self._lock:
            app = self.applications.get(app_id)
            if not app:
                return 404, {"error": f"Unknown application: {app_id}"}
            if app["application_status"] != "APPROVED":
                return 409, {"error": f"Cannot activate application in status {app['application_status']}"}
            drawn_rate = Decimal(str(payload.get("drawn_rate", "0.065")))
            fee_rate = Decimal(str(payload.get("commitment_fee_rate", "0.005")))
            clm = ActusCLM(
                facility_id=f"CLM-{app_id}",
                facility_limit=Decimal(str(app["requested_amount"])),
                drawn_rate=drawn_rate,
                commitment_fee_rate=fee_rate,
            )
            state = clm.initial_state()
            self.clm_contracts[app_id] = (clm, state)
            app["application_status"] = "ACTIVE"
            self.facility_status = "ACTIVE"
            self.actus_contract_type = "CLM"
            self.active_contract_state = self._serialize_clm(clm, state)
            return 200, {
                "application_id": app_id,
                "facility_status": self.facility_status,
                "actus_contract_type": self.actus_contract_type,
                "cdm_eligible": app["cdm_eligible"],
                "contract": self.active_contract_state,
            }

    def drawdown(self, payload: Dict[str, Any]) -> Tuple[int, Dict[str, Any]]:
        """BIAN BQ Disbursement Execute: draw funds against an active ACTUS CLM facility."""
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
            self.clm_contracts[app_id] = (clm, new_state)
            self.active_contract_state = self._serialize_clm(clm, new_state)
            return 200, {
                "application_id": app_id,
                "cashflow": float(cashflow),
                "actus_contract_type": "CLM",
                "contract": self.active_contract_state,
            }

    def repay(self, payload: Dict[str, Any]) -> Tuple[int, Dict[str, Any]]:
        """BIAN BQ Repayment Execute: accrue 30-day interest/fees and repay ACTUS CLM principal."""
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
            return 200, {
                "application_id": app_id,
                "cashflow": float(cashflow),
                "actus_contract_type": "CLM",
                "contract": self.active_contract_state,
            }

    def snapshot(self) -> Dict[str, Any]:
        """Return current JSON state for /api/state assertions."""
        with self._lock:
            return {
                "bian_domain": self.bian_domain.name,
                "bian_operations": [op.operation_id for op in self.bian_domain.operations],
                "cdm_schedule_id": self.schedule.schedule_id,
                "facility_status": self.facility_status,
                "actus_contract_type": self.actus_contract_type,
                "active_contract": self.active_contract_state,
                "applications": {
                    k: {
                        "application_id": v["application_id"],
                        "borrower": v["borrower"],
                        "requested_amount": v["requested_amount"],
                        "application_status": v["application_status"],
                        "cdm_eligible": v["cdm_eligible"],
                    }
                    for k, v in self.applications.items()
                },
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
                elif action == "Disbursement/Execute":
                    self._dispatch("MAKER", service.drawdown, merged, role)
                elif action == "Repayment/Execute":
                    self._dispatch("MAKER", service.repay, merged, role)
                else:
                    self._send_json(404, {"error": "Not found"})
            else:
                self._send_json(404, {"error": "Not found"})

    return CreditApiHandler


def create_app_server(port: int = 8010) -> Tuple[ThreadingHTTPServer, int]:
    """Start the Corporate Credit API server on a background daemon thread."""
    service = CreditApplicationService()
    server = ThreadingHTTPServer(("127.0.0.1", port), _make_handler(service))
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    return server, server.server_address[1]
