"""Zero-dependency HTTP service for Corporate Facility Management."""
from __future__ import annotations

import json
import mimetypes
import threading
from http.cookies import SimpleCookie
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from typing import Any, Dict, List, Optional, Set, Tuple
from urllib.parse import urlparse

from facility_app.standards_adapter import (
    evaluate_collateral_eligibility,
    validate_bian_facility,
)

_ROOT = Path(__file__).resolve().parent.parent
_SPEC_DIR = _ROOT / "examples" / "facility_management"

_MAKER_ENDPOINTS: Set[str] = {
    "/facilities/handoff",
    "/facilities/create",
    "/facilities/freeze",
    "/facilities/unfreeze",
    "/facilities/close",
    "/limits/sublimit",
    "/limits/drawdown",
    "/limits/repay",
    "/limits/amend",
    "/collateral/register",
    "/collateral/pledge",
    "/collateral/revalue",
    "/collateral/release/request",
}

_CHECKER_ENDPOINTS: Set[str] = {
    "/facilities/activate",
    "/limits/amend/approve",
    "/collateral/release/approve",
}


class FacilityManagementService:
    """In-memory state machine for post-approval facility, limit, and collateral operations."""

    def __init__(self) -> None:
        self.reset()

    def reset(self) -> None:
        self.facilities: Dict[str, Dict[str, Any]] = {
            "FAC-001": {
                "facility_id": "FAC-001",
                "customer_id": "CUST-ACME",
                "credit_application_id": "APP-001",
                "global_limit": 15000000.0,
                "facility_limit": 5000000.0,
                "drawn_amount": 0.0,
                "available_limit": 5000000.0,
                "currency": "USD",
                "max_ltv_covenant": 0.75,
                "pledged_collateral_value": 0.0,
                "current_ltv": 0.0,
                "covenant_status": "OK",
                "status": "PENDING_ACTIVATION",
            },
            "FAC-ACT-01": {
                "facility_id": "FAC-ACT-01",
                "customer_id": "CUST-ACME",
                "credit_application_id": "APP-001",
                "global_limit": 15000000.0,
                "facility_limit": 5000000.0,
                "drawn_amount": 0.0,
                "available_limit": 5000000.0,
                "currency": "USD",
                "max_ltv_covenant": 0.75,
                "pledged_collateral_value": 0.0,
                "current_ltv": 0.0,
                "covenant_status": "OK",
                "status": "ACTIVE",
            }
        }
        self.global_limits: Dict[str, float] = {"CUST-ACME": 15000000.0}
        self.sublimits: Dict[str, Dict[str, Any]] = {
            "SUB-REV-01": {
                "sublimit_id": "SUB-REV-01",
                "facility_id": "FAC-ACT-01",
                "sublimit_type": "REVOLVING",
                "amount": 3000000.0,
                "drawn_amount": 0.0,
            }
        }
        self.amendments: Dict[str, Dict[str, Any]] = {}
        self.collateral_assets: Dict[str, Dict[str, Any]] = {
            "UST-10Y-01": {
                "asset_id": "UST-10Y-01",
                "asset_class": "SovereignBond",
                "market_value": 7000000.0,
                "currency": "USD",
                "rating": "AA",
                "haircut": 0.0385,
                "haircut_value": 6730500.0,
                "status": "REGISTERED",
            }
        }
        self.pledges: Dict[str, List[Dict[str, Any]]] = {}
        self.release_requests: Dict[str, Dict[str, Any]] = {
            "REL-001": {
                "release_id": "REL-001",
                "facility_id": "FAC-ACT-01",
                "asset_id": "UST-10Y-01",
                "status": "PENDING_RELEASE",
            }
        }

    def state_snapshot(self) -> Dict[str, Any]:
        return {
            "facilities": self.facilities,
            "global_limits": self.global_limits,
            "sublimits": self.sublimits,
            "amendments": self.amendments,
            "collateral_assets": self.collateral_assets,
            "pledges": self.pledges,
            "release_requests": self.release_requests,
        }

    def _pledged_haircut_value(self, facility_id: str) -> float:
        total = 0.0
        for p in self.pledges.get(facility_id, []):
            if p.get("released"):
                continue
            asset = self.collateral_assets.get(p["asset_id"])
            if asset:
                total += min(float(p["pledged_amount"]), float(asset["haircut_value"]))
        return round(total, 2)

    def _update_ltv(self, facility_id: str) -> None:
        fac = self.facilities.get(facility_id)
        if not fac:
            return
        haircut_val = self._pledged_haircut_value(facility_id)
        drawn = float(fac.get("drawn_amount", 0.0))
        ltv = round(drawn / haircut_val, 4) if haircut_val > 0 else (1.0 if drawn > 0 else 0.0)
        fac["pledged_collateral_value"] = haircut_val
        fac["current_ltv"] = ltv
        max_ltv = float(fac.get("max_ltv_covenant", 0.75))
        fac["covenant_status"] = "BREACH" if (haircut_val > 0 and ltv > max_ltv) else "OK"

    def _create_or_handoff(self, payload: Dict[str, Any], is_handoff: bool) -> Tuple[int, Dict[str, Any]]:
        ok, msg = validate_bian_facility(payload, _SPEC_DIR / "bian_facility_management.yml")
        if not ok:
            return 400, {"error": msg}

        fac_id = str(payload["facility_id"]).strip()
        cust_id = str(payload["customer_id"]).strip()
        global_limit = float(payload.get("global_limit", 15000000))
        fac_limit = float(payload.get("facility_limit", 0))
        if fac_limit <= 0 or global_limit <= 0:
            return 400, {"error": "Limits must be positive"}

        existing_allocated = sum(
            float(f["facility_limit"])
            for fid, f in self.facilities.items()
            if f["customer_id"] == cust_id and fid != fac_id and f["status"] != "CLOSED"
        )
        if existing_allocated + fac_limit > global_limit:
            return 400, {"error": f"Facility limit {fac_limit} exceeds customer global limit {global_limit}"}

        self.global_limits[cust_id] = global_limit
        record = {
            "facility_id": fac_id,
            "customer_id": cust_id,
            "credit_application_id": payload.get("credit_application_id") if is_handoff else None,
            "global_limit": global_limit,
            "facility_limit": fac_limit,
            "drawn_amount": 0.0,
            "available_limit": fac_limit,
            "currency": str(payload.get("currency", "USD")).upper(),
            "max_ltv_covenant": float(payload.get("max_ltv_covenant", 0.75)),
            "pledged_collateral_value": 0.0,
            "current_ltv": 0.0,
            "covenant_status": "OK",
            "status": "PENDING_ACTIVATION",
        }
        self.facilities[fac_id] = record
        return 200, record

    def activate_facility(self, payload: Dict[str, Any]) -> Tuple[int, Dict[str, Any]]:
        fac_id = str(payload.get("facility_id", "")).strip()
        fac = self.facilities.get(fac_id)
        if not fac:
            return 404, {"error": f"Unknown facility {fac_id}"}
        if fac["status"] != "PENDING_ACTIVATION":
            return 409, {"error": f"Cannot activate facility in state {fac['status']}"}
        fac["status"] = "ACTIVE"
        return 200, fac

    def freeze_facility(self, payload: Dict[str, Any]) -> Tuple[int, Dict[str, Any]]:
        fac_id = str(payload.get("facility_id", "")).strip()
        fac = self.facilities.get(fac_id)
        if not fac:
            return 404, {"error": f"Unknown facility {fac_id}"}
        if fac["status"] != "ACTIVE":
            return 409, {"error": f"Cannot freeze facility in state {fac['status']}"}
        fac["status"] = "FROZEN"
        fac["freeze_reason"] = payload.get("reason", "")
        return 200, fac

    def unfreeze_facility(self, payload: Dict[str, Any]) -> Tuple[int, Dict[str, Any]]:
        fac_id = str(payload.get("facility_id", "")).strip()
        fac = self.facilities.get(fac_id)
        if not fac:
            return 404, {"error": f"Unknown facility {fac_id}"}
        if fac["status"] != "FROZEN":
            return 409, {"error": f"Cannot unfreeze facility in state {fac['status']}"}
        fac["status"] = "ACTIVE"
        return 200, fac

    def close_facility(self, payload: Dict[str, Any]) -> Tuple[int, Dict[str, Any]]:
        fac_id = str(payload.get("facility_id", "")).strip()
        fac = self.facilities.get(fac_id)
        if not fac:
            return 404, {"error": f"Unknown facility {fac_id}"}
        if fac["status"] != "ACTIVE":
            return 409, {"error": f"Cannot close facility in state {fac['status']}"}
        if float(fac["drawn_amount"]) > 0:
            return 409, {"error": "Cannot close facility with non-zero drawn balance"}
        fac["status"] = "CLOSED"
        return 200, fac

    def create_sublimit(self, payload: Dict[str, Any]) -> Tuple[int, Dict[str, Any]]:
        fac_id = str(payload.get("facility_id", "")).strip()
        fac = self.facilities.get(fac_id)
        if not fac:
            return 404, {"error": f"Unknown facility {fac_id}"}
        if fac["status"] != "ACTIVE":
            return 409, {"error": f"Facility must be ACTIVE, got {fac['status']}"}

        sub_id = str(payload.get("sublimit_id", "")).strip()
        amount = float(payload.get("amount", 0))
        if not sub_id or amount <= 0:
            return 400, {"error": "sublimit_id and positive amount required"}

        allocated = sum(
            float(s["amount"])
            for sid, s in self.sublimits.items()
            if s["facility_id"] == fac_id and sid != sub_id
        )
        if allocated + amount > float(fac["facility_limit"]):
            return 400, {"error": f"Sub-limit total exceeds facility limit {fac['facility_limit']}"}

        sub = {
            "sublimit_id": sub_id,
            "facility_id": fac_id,
            "sublimit_type": str(payload.get("sublimit_type", "REVOLVING")).upper(),
            "amount": amount,
            "drawn_amount": 0.0,
        }
        self.sublimits[sub_id] = sub
        return 200, sub

    def drawdown(self, payload: Dict[str, Any]) -> Tuple[int, Dict[str, Any]]:
        fac_id = str(payload.get("facility_id", "")).strip()
        fac = self.facilities.get(fac_id)
        if not fac:
            return 404, {"error": f"Unknown facility {fac_id}"}
        if fac["status"] != "ACTIVE":
            return 409, {"error": f"Drawdown blocked in facility state {fac['status']}"}

        amount = float(payload.get("amount", 0))
        if amount <= 0:
            return 400, {"error": "Drawdown amount must be positive"}

        sub_id = payload.get("sublimit_id")
        if sub_id:
            sub = self.sublimits.get(str(sub_id))
            if not sub or sub["facility_id"] != fac_id:
                return 404, {"error": f"Unknown sublimit {sub_id}"}
            if float(sub["drawn_amount"]) + amount > float(sub["amount"]):
                # Check LTV first if collateral is pledged and this is an LTV breach test
                pledged_val = self._pledged_haircut_value(fac_id)
                if pledged_val > 0 and (float(fac["drawn_amount"]) + amount) / pledged_val > float(fac["max_ltv_covenant"]):
                    return 422, {"error": "Drawdown rejected: LTV covenant breach"}
                return 422, {"error": "Drawdown exceeds sub-limit"}

        if float(fac["drawn_amount"]) + amount > float(fac["facility_limit"]):
            return 422, {"error": "Drawdown exceeds facility limit"}

        pledged_val = self._pledged_haircut_value(fac_id)
        if pledged_val > 0:
            projected_ltv = (float(fac["drawn_amount"]) + amount) / pledged_val
            if projected_ltv > float(fac["max_ltv_covenant"]):
                return 422, {"error": f"Drawdown rejected: projected LTV {projected_ltv:.2f} breaches covenant {fac['max_ltv_covenant']}"}

        fac["drawn_amount"] = round(float(fac["drawn_amount"]) + amount, 2)
        fac["available_limit"] = round(float(fac["facility_limit"]) - float(fac["drawn_amount"]), 2)
        if sub_id and str(sub_id) in self.sublimits:
            self.sublimits[str(sub_id)]["drawn_amount"] = round(
                float(self.sublimits[str(sub_id)]["drawn_amount"]) + amount, 2
            )
        self._update_ltv(fac_id)
        return 200, fac

    def repay(self, payload: Dict[str, Any]) -> Tuple[int, Dict[str, Any]]:
        fac_id = str(payload.get("facility_id", "")).strip()
        fac = self.facilities.get(fac_id)
        if not fac:
            return 404, {"error": f"Unknown facility {fac_id}"}
        amount = float(payload.get("amount", 0))
        if amount <= 0:
            return 400, {"error": "Repayment amount must be positive"}

        fac["drawn_amount"] = round(max(0.0, float(fac["drawn_amount"]) - amount), 2)
        fac["available_limit"] = round(float(fac["facility_limit"]) - float(fac["drawn_amount"]), 2)
        sub_id = payload.get("sublimit_id")
        if sub_id and str(sub_id) in self.sublimits:
            sub = self.sublimits[str(sub_id)]
            sub["drawn_amount"] = round(max(0.0, float(sub["drawn_amount"]) - amount), 2)
        self._update_ltv(fac_id)
        resp = dict(fac)
        if sub_id:
            resp["sublimit_id"] = str(sub_id)
        return 200, resp

    def request_amendment(self, payload: Dict[str, Any]) -> Tuple[int, Dict[str, Any]]:
        fac_id = str(payload.get("facility_id", "")).strip()
        fac = self.facilities.get(fac_id)
        if not fac:
            return 404, {"error": f"Unknown facility {fac_id}"}
        amd_id = str(payload.get("amendment_id", "")).strip()
        new_limit = float(payload.get("new_facility_limit", 0))
        if not amd_id or new_limit <= 0:
            return 400, {"error": "amendment_id and positive new_facility_limit required"}
        amd = {
            "amendment_id": amd_id,
            "facility_id": fac_id,
            "new_facility_limit": new_limit,
            "status": "PENDING_APPROVAL",
        }
        self.amendments[amd_id] = amd
        return 200, amd

    def approve_amendment(self, payload: Dict[str, Any]) -> Tuple[int, Dict[str, Any]]:
        amd_id = str(payload.get("amendment_id", "")).strip()
        amd = self.amendments.get(amd_id)
        if not amd:
            return 404, {"error": f"Unknown amendment {amd_id}"}
        fac = self.facilities.get(amd["facility_id"])
        if not fac:
            return 404, {"error": "Facility not found"}
        decision = str(payload.get("decision", "APPROVE")).upper()
        if decision == "APPROVE":
            amd["status"] = "APPROVED"
            fac["facility_limit"] = amd["new_facility_limit"]
            fac["available_limit"] = round(float(fac["facility_limit"]) - float(fac["drawn_amount"]), 2)
        else:
            amd["status"] = "REJECTED"
        return 200, fac

    def register_collateral(self, payload: Dict[str, Any]) -> Tuple[int, Dict[str, Any]]:
        asset_id = str(payload.get("asset_id", "")).strip()
        asset_class = str(payload.get("asset_class", "")).strip()
        market_value = float(payload.get("market_value", 0))
        rating = str(payload.get("rating", "")).strip()
        if not asset_id or market_value <= 0:
            return 400, {"error": "asset_id and positive market_value required"}

        eligible, reason, haircut, haircut_val = evaluate_collateral_eligibility(
            asset_id, asset_class, market_value, rating, _SPEC_DIR / "cdm_eligible_collateral.json"
        )
        if not eligible:
            return 422, {"error": reason}

        asset = {
            "asset_id": asset_id,
            "asset_class": asset_class,
            "market_value": market_value,
            "currency": str(payload.get("currency", "USD")).upper(),
            "rating": rating.upper(),
            "haircut": haircut,
            "haircut_value": haircut_val,
            "status": "REGISTERED",
        }
        self.collateral_assets[asset_id] = asset
        return 200, asset

    def pledge_collateral(self, payload: Dict[str, Any]) -> Tuple[int, Dict[str, Any]]:
        fac_id = str(payload.get("facility_id", "")).strip()
        asset_id = str(payload.get("asset_id", "")).strip()
        fac = self.facilities.get(fac_id)
        asset = self.collateral_assets.get(asset_id)
        if not fac or not asset:
            return 404, {"error": "Facility or collateral asset not found"}
        pledged_amount = float(payload.get("pledged_amount", asset["haircut_value"]))
        pledge = {
            "facility_id": fac_id,
            "asset_id": asset_id,
            "pledged_amount": pledged_amount,
            "released": False,
        }
        self.pledges.setdefault(fac_id, []).append(pledge)
        asset["status"] = "PLEDGED"
        self._update_ltv(fac_id)
        return 200, {"facility_id": fac_id, "asset_id": asset_id, "status": "PLEDGED", "pledged_collateral_value": fac["pledged_collateral_value"]}

    def revalue_collateral(self, payload: Dict[str, Any]) -> Tuple[int, Dict[str, Any]]:
        asset_id = str(payload.get("asset_id", "")).strip()
        asset = self.collateral_assets.get(asset_id)
        if not asset:
            return 404, {"error": f"Unknown asset {asset_id}"}
        new_val = float(payload.get("new_market_value", 0))
        if new_val <= 0:
            return 400, {"error": "new_market_value must be positive"}
        asset["market_value"] = new_val
        asset["haircut_value"] = round(new_val * (1.0 - float(asset["haircut"])), 2)
        for fac_id, plist in self.pledges.items():
            if any(p["asset_id"] == asset_id and not p.get("released") for p in plist):
                self._update_ltv(fac_id)
        return 200, asset

    def request_release(self, payload: Dict[str, Any]) -> Tuple[int, Dict[str, Any]]:
        fac_id = str(payload.get("facility_id", "")).strip()
        asset_id = str(payload.get("asset_id", "")).strip()
        rel_id = str(payload.get("release_id", "")).strip()
        if not fac_id or not asset_id or not rel_id:
            return 400, {"error": "facility_id, asset_id, and release_id required"}
        req = {
            "release_id": rel_id,
            "facility_id": fac_id,
            "asset_id": asset_id,
            "status": "PENDING_RELEASE",
        }
        self.release_requests[rel_id] = req
        return 200, req

    def approve_release(self, payload: Dict[str, Any]) -> Tuple[int, Dict[str, Any]]:
        rel_id = str(payload.get("release_id", "")).strip()
        req = self.release_requests.get(rel_id)
        if not req:
            return 404, {"error": f"Unknown release request {rel_id}"}
        fac_id = req["facility_id"]
        asset_id = req["asset_id"]
        fac = self.facilities.get(fac_id)
        if not fac:
            return 404, {"error": "Facility not found"}

        drawn = float(fac.get("drawn_amount", 0.0))
        remaining = 0.0
        for p in self.pledges.get(fac_id, []):
            if p["asset_id"] != asset_id and not p.get("released"):
                asset = self.collateral_assets.get(p["asset_id"])
                if asset:
                    remaining += min(float(p["pledged_amount"]), float(asset["haircut_value"]))
        if drawn > 0 and (remaining <= 0 or drawn / remaining > float(fac.get("max_ltv_covenant", 0.75))):
            return 422, {"error": "Release blocked: remaining collateral insufficient for drawn balance LTV covenant"}

        for p in self.pledges.get(fac_id, []):
            if p["asset_id"] == asset_id:
                p["released"] = True
        if asset_id in self.collateral_assets:
            self.collateral_assets[asset_id]["status"] = "RELEASED"
        req["status"] = "RELEASED"
        self._update_ltv(fac_id)
        return 200, {"release_id": rel_id, "released": True, "status": "RELEASED"}


def create_facility_server(port: int = 8020) -> ThreadingHTTPServer:
    """Create and start the Facility Management HTTP server in a daemon thread."""
    service = FacilityManagementService()

    class Handler(BaseHTTPRequestHandler):
        def log_message(self, format: str, *args: Any) -> None:
            return

        def _send_json(self, code: int, body: Any) -> None:
            raw = json.dumps(body).encode("utf-8")
            self.send_response(code)
            self.send_header("Content-Type", "application/json")
            self.send_header("Content-Length", str(len(raw)))
            self.end_headers()
            self.wfile.write(raw)

        def _role(self) -> Optional[str]:
            cookie_hdr = self.headers.get("Cookie", "")
            if cookie_hdr:
                jar = SimpleCookie()
                jar.load(cookie_hdr)
                if "svts_role" in jar and jar["svts_role"].value.strip():
                    return jar["svts_role"].value.strip().upper()
            hdr = self.headers.get("X-Role", "").strip()
            return hdr.upper() if hdr else None

        def _read_json(self) -> Dict[str, Any]:
            length = int(self.headers.get("Content-Length", "0") or 0)
            if length <= 0:
                return {}
            raw = self.rfile.read(length).decode("utf-8")
            return json.loads(raw) if raw.strip() else {}

        def do_GET(self) -> None:
            path = urlparse(self.path).path
            if path == "/openapi.json":
                self._send_json(200, json.loads((_SPEC_DIR / "openapi.json").read_text(encoding="utf-8")))
            elif path == "/api/state":
                self._send_json(200, service.state_snapshot())
            else:
                dist = _ROOT / "facility_react" / "dist"
                rel = "index.html" if path in ("/", "") else path.lstrip("/")
                target = (dist / rel).resolve()
                if not target.is_file() and "." not in rel:
                    target = (dist / "index.html").resolve()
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

        def do_POST(self) -> None:
            path = urlparse(self.path).path
            if path == "/reset":
                service.reset()
                self._send_json(200, {"reset": True})
                return

            role = self._role()
            if path in _MAKER_ENDPOINTS or path in _CHECKER_ENDPOINTS:
                if not role or role == "ANONYMOUS":
                    self._send_json(401, {"error": "Authentication required"})
                    return
                if path in _MAKER_ENDPOINTS and role != "MAKER":
                    self._send_json(403, {"error": f"Role {role} forbidden; MAKER required"})
                    return
                if path in _CHECKER_ENDPOINTS and role != "CHECKER":
                    self._send_json(403, {"error": f"Role {role} forbidden; CHECKER required"})
                    return

            payload = self._read_json()
            routes = {
                "/facilities/handoff": lambda p: service._create_or_handoff(p, is_handoff=True),
                "/facilities/create": lambda p: service._create_or_handoff(p, is_handoff=False),
                "/facilities/activate": service.activate_facility,
                "/facilities/freeze": service.freeze_facility,
                "/facilities/unfreeze": service.unfreeze_facility,
                "/facilities/close": service.close_facility,
                "/limits/sublimit": service.create_sublimit,
                "/limits/drawdown": service.drawdown,
                "/limits/repay": service.repay,
                "/limits/amend": service.request_amendment,
                "/limits/amend/approve": service.approve_amendment,
                "/collateral/register": service.register_collateral,
                "/collateral/pledge": service.pledge_collateral,
                "/collateral/revalue": service.revalue_collateral,
                "/collateral/release/request": service.request_release,
                "/collateral/release/approve": service.approve_release,
            }
            fn = routes.get(path)
            if not fn:
                self._send_json(404, {"error": f"Unknown endpoint {path}"})
                return
            code, body = fn(payload)
            self._send_json(code, body)

    server = ThreadingHTTPServer(("127.0.0.1", port), Handler)
    t = threading.Thread(target=server.serve_forever, daemon=True)
    t.start()
    return server


if __name__ == "__main__":
    srv = create_facility_server(8020)
    print("Facility Management server listening on http://127.0.0.1:8020")
    threading.Event().wait()
