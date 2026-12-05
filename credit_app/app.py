"""Zero-dependency HTTP API backend for the Corporate Credit Application experiment.

Wires BIAN-style credit origination, FINOS CDM collateral eligibility & haircut
evaluation, and ACTUS PAM facility activation with zero HTML/UI routes.
"""

from decimal import Decimal, InvalidOperation
from http.cookies import SimpleCookie
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import json
import threading
from typing import Any, Dict, Optional, Tuple
from urllib.parse import urlparse

from symphony_svts.finance import (
    ActusEventType,
    ActusPAM,
    AssetClass,
    CdmCollateralEvaluator,
    CollateralAsset,
    EligibleCollateralSchedule,
    MarginStatus,
)


class CreditApplicationService:
    """In-memory corporate credit origination & facility service backed by FINOS CDM and ACTUS."""

    def __init__(self) -> None:
        self._lock = threading.Lock()
        self.schedule = EligibleCollateralSchedule(
            schedule_id="CORP-CREDIT-CDM-2026",
            allowed_asset_classes={
                AssetClass.CASH,
                AssetClass.SOVEREIGN_BOND,
                AssetClass.CORPORATE_BOND,
            },
            allowed_currencies={"USD"},
            min_credit_rating="BBB",
        )
        self.evaluator = CdmCollateralEvaluator()
        self.reset()

    def reset(self) -> None:
        """Reset service state and seed baseline APPLIED application APP-001 for 3p mid-lifecycle slices."""
        with self._lock:
            self.applications: Dict[str, Dict[str, Any]] = {}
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

    def apply(self, payload: Dict[str, Any]) -> Tuple[int, Dict[str, Any]]:
        """Validate inputs & FINOS CDM collateral schedule/margin and record application."""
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

        asset = CollateralAsset(
            asset_id=str(payload.get("asset_id", "COL-01")),
            asset_class=asset_class,
            currency=str(payload.get("currency", "USD")),
            market_value=market_value,
            credit_rating=payload.get("rating"),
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
            "application_status": "APPLIED",
            "cdm_eligible": True,
            "net_collateral_value": float(margin.net_collateral_value),
        }

    def underwrite(self, payload: Dict[str, Any]) -> Tuple[int, Dict[str, Any]]:
        """Run FINOS CDM underwriting check and transition application to UNDERWRITTEN."""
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
        """Checker approval gate prior to ACTUS facility activation."""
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
        """Activate an approved corporate facility as an ACTUS PAM contract."""
        app_id = str(payload.get("application_id", "")).strip()
        with self._lock:
            app = self.applications.get(app_id)
            if not app:
                return 404, {"error": f"Unknown application: {app_id}"}
            if app["application_status"] != "APPROVED":
                return 409, {"error": f"Cannot activate application in status {app['application_status']}"}
            pam = ActusPAM(
                contract_id=f"PAM-{app_id}",
                notional=Decimal(str(app["requested_amount"])),
                nominal_rate=Decimal("0.055"),
            )
            state, _ = pam.apply_event(pam.initial_state(), ActusEventType.IED)
            app["application_status"] = "ACTIVE"
            self.facility_status = "ACTIVE"
            self.actus_contract_type = "PAM"
            self.active_contract_state = {
                "contract_id": pam.contract_id,
                "nominal_value": float(state.nominal_value),
                "nominal_rate": float(state.nominal_rate),
                "performance": state.performance.value,
            }
            return 200, {
                "application_id": app_id,
                "facility_status": self.facility_status,
                "actus_contract_type": self.actus_contract_type,
                "cdm_eligible": app["cdm_eligible"],
                "contract": self.active_contract_state,
            }

    def snapshot(self) -> Dict[str, Any]:
        """Return current JSON state for /api/state assertions."""
        with self._lock:
            return {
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
                self._send_json(200, {
                    "openapi": "3.0.0",
                    "info": {"title": "Corporate Credit API", "version": "0.1.0"},
                    "paths": {
                        "/api/state": {"get": {}},
                        "/credit/apply": {"post": {}},
                        "/credit/underwrite": {"post": {}},
                        "/credit/approve": {"post": {}},
                        "/credit/activate": {"post": {}},
                    },
                })
            elif path == "/api/state":
                self._send_json(200, service.snapshot())
            else:
                self._send_json(404, {"error": "Not found"})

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

            if path == "/credit/apply":
                if role != "MAKER":
                    self._send_json(403, {"error": "MAKER role required"})
                    return
                status, body = service.apply(payload)
                self._send_json(status, body)
            elif path == "/credit/underwrite":
                if role != "MAKER":
                    self._send_json(403, {"error": "MAKER role required"})
                    return
                status, body = service.underwrite(payload)
                self._send_json(status, body)
            elif path == "/credit/approve":
                if role != "CHECKER":
                    self._send_json(403, {"error": "CHECKER role required"})
                    return
                status, body = service.approve(payload)
                self._send_json(status, body)
            elif path == "/credit/activate":
                if role != "MAKER":
                    self._send_json(403, {"error": "MAKER role required"})
                    return
                status, body = service.activate(payload)
                self._send_json(status, body)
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
