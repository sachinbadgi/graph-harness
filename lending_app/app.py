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

from symphony_svts.finance.actus import ActusPAM, ActusEventType, ActusContractState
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
        self.composer = FinancialInvariantComposer()
        self.max_ltv_covenant = Decimal("0.75")
        self.schedule = EligibleCollateralSchedule(
            schedule_id="CRE-LENDING-SCHEDULE-2026",
            allowed_asset_classes={
                AssetClass.CASH,
                AssetClass.SOVEREIGN_BOND,
                AssetClass.CORPORATE_BOND,
                AssetClass.EQUITY,
            },
            allowed_currencies={"USD", "EUR", "GBP"},
            min_credit_rating="BBB",
        )
        self.reset()

    def reset(self) -> None:
        """Reset state back to initial pre-drawdown baseline."""
        self.loan = ActusPAM(
            contract_id="CORP-LOAN-CRE-2026",
            notional=Decimal("2000000.00"),
            nominal_rate=Decimal("0.055"),
        )
        self.loan_state = self.loan.initial_state()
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
        self.loan_status = "ACTIVE PERFORMING"
        return gate

    def shock_market(self) -> ConvergenceGateResult:
        """Simulate market price shock reducing collateral value by 16.67% (from $3.0M to $2.5M)."""
        self.collateral_assets = [
            CollateralAsset(
                asset_id="UST-5Y-001",
                asset_class=AssetClass.SOVEREIGN_BOND,
                currency="USD",
                market_value=Decimal("2500000.00"),
                credit_rating="AAA",
                maturity_years=Decimal("5.0"),
            )
        ]
        self.is_shocked = True
        self.was_shocked_and_cured = False
        self.last_error = None
        return self.evaluate_gate()

    def evaluate_gate(self) -> ConvergenceGateResult:
        """Evaluate 2i convergence gate against current or projected exposure."""
        effective_exposure_state = (
            self.loan_state
            if self.is_drawn
            else ActusContractState(
                nominal_value=self.loan.notional,
                accrued_interest=Decimal("0.00"),
                nominal_rate=self.loan.nominal_rate,
            )
        )
        return self.composer.evaluate_2i_collateral_gate(
            loan_state=effective_exposure_state,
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

        return {
            "loan": {
                "contract_id": self.loan.contract_id,
                "notional_limit": f"{self.loan.notional:.2f}",
                "nominal_value": f"{self.loan_state.nominal_value:.2f}",
                "nominal_rate": f"{self.loan.nominal_rate}",
                "status": self.loan_status,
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
            },
            "covenant": {
                "max_ltv": f"{self.max_ltv_covenant:.2f}",
                "current_ltv": f"{gate.current_ltv:.4f}",
                "status": "COMPLIANT" if gate.is_satisfied else "BREACH",
                "drawdown_permitted": gate.drawdown_permitted and not self.is_drawn,
                "shortfall": f"{gate.collateral_shortfall:.2f}",
            },
        }

    def render_html(self, query_params: Optional[Dict[str, List[str]]] = None) -> str:
        """Render accessible HTML cockpit."""
        state = self.get_state()
        loan = state["loan"]
        collateral = state["collateral"]
        covenant = state["covenant"]

        is_breach = covenant["status"] == "BREACH"
        drawdown_disabled = is_breach or self.is_drawn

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

        status_html = ""
        if loan["status"] == "ACTIVE PERFORMING":
            status_html = '<div role="status">ACTIVE PERFORMING</div>'

        button_attr = "disabled" if drawdown_disabled else ""
        button_form = (
            f'<form action="/drawdown" method="POST" style="margin: 12px 0;">'
            f'<button type="submit" {button_attr}>Request $2M Drawdown</button>'
            f'</form>'
            if not drawdown_disabled
            else '<button disabled>Request $2M Drawdown</button>'
        )

        assets_list_html = ""
        for a in collateral["assets"]:
            a_mkt = Decimal(a["market_value"])
            a_h = Decimal(a["haircut_pct"]) * Decimal("100")
            a_net = Decimal(a["net_value"])
            safe_id = html.escape(str(a["asset_id"]))
            assets_list_html += (
                f'<div class="metric" style="margin-left: 12px;">'
                f'• Asset ID: <strong>{safe_id}</strong> ({a["asset_class"]}) | '
                f'Market Value: <strong>${a_mkt:,.2f}</strong> | Haircut: <strong>{a_h:.2f}%</strong> | '
                f'Net Value: <strong>${a_net:,.2f}</strong>'
                f'</div>'
            )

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
        </div>
    </div>

    <div>
        <h2>Pledged Collateral Assets</h2>
        <div class="metric">Asset: <strong>{collateral["asset_id"]} (US Sovereign Bond, AAA)</strong></div>
        <div class="metric">Market Value: <strong>${mkt_val:,.2f}</strong></div>
        <div class="metric">FINOS CDM Haircut: <strong>2.00%</strong></div>
        <div class="metric">Net Collateral Value: <strong>${net_val:,.2f}</strong></div>
        <div class="metric">Current LTV: <strong>{ltv_val:.2f}%</strong> (Max Covenant: {cov_val:.2f}%)</div>
        <div style="margin: 8px 0;"><strong>Portfolio Assets:</strong></div>
        {assets_list_html}
        <form action="/shock" method="POST" style="margin: 12px 0;">
            <button type="submit">Simulate Market Price Shock (-20%)</button>
        </form>
    </div>

    <div>
        <h2>Pledge New Collateral Asset</h2>
        <form action="/collateral/create" method="POST">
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
            <div style="margin: 12px 0;">
                <button type="submit">Pledge Collateral Asset</button>
            </div>
        </form>
    </div>
</body>
</html>"""


class LendingAppHandler(BaseHTTPRequestHandler):
    """HTTP Request Handler for commercial lending sample app."""

    model: LendingAppModel = LendingAppModel()

    def do_GET(self) -> None:
        parsed = urlparse(self.path)
        if parsed.path in ("/", "/index.html"):
            query_params = urllib.parse.parse_qs(parsed.query)
            html = self.model.render_html(query_params=query_params)
            self._send_html(html, status=200)
        elif parsed.path == "/api/state":
            state = self.model.get_state()
            self._send_json(state, status=200)
        else:
            self._send_html("<h1>404 Not Found</h1>", status=404)

    def do_POST(self) -> None:
        parsed = urlparse(self.path)
        if parsed.path == "/drawdown":
            self.model.drawdown()
            self.send_response(303)
            self.send_header("Location", "/?status=disbursed")
            self.end_headers()
        elif parsed.path == "/shock":
            self.model.shock_market()
            self.send_response(303)
            self.send_header("Location", "/?status=shocked")
            self.end_headers()
        elif parsed.path == "/reset":
            self.model.reset()
            self.send_response(303)
            self.send_header("Location", "/")
            self.end_headers()
        elif parsed.path == "/collateral/create":
            content_length = int(self.headers.get("Content-Length", 0))
            post_data = self.rfile.read(content_length).decode("utf-8")
            params = urllib.parse.parse_qs(post_data)

            asset_id = params.get("asset_id", [""])[0].strip()
            asset_class_str = params.get("asset_class", [""])[0].strip()
            currency = params.get("currency", ["USD"])[0].strip()
            market_value_str = params.get("market_value", ["0"])[0].strip().replace(",", "").replace("$", "")
            credit_rating = params.get("credit_rating", [""])[0].strip() or None
            maturity_years_str = params.get("maturity_years", [""])[0].strip() or None

            # Check if covenant is currently breached before pledging
            was_breach = not self.model.evaluate_gate().is_satisfied

            try:
                asset_class = (
                    AssetClass[asset_class_str]
                    if asset_class_str in AssetClass.__members__
                    else AssetClass(asset_class_str)
                )
            except (KeyError, ValueError):
                reason = f"Invalid asset class: {asset_class_str}"
                self.send_response(303)
                self.send_header("Location", f"/?error=ineligible&reason={quote(reason)}")
                self.end_headers()
                return

            try:
                market_value = Decimal(market_value_str)
            except Exception:
                reason = f"Invalid market value: {market_value_str}"
                self.send_response(303)
                self.send_header("Location", f"/?error=ineligible&reason={quote(reason)}")
                self.end_headers()
                return

            maturity_years = Decimal(maturity_years_str) if maturity_years_str else None

            asset = CollateralAsset(
                asset_id=asset_id,
                asset_class=asset_class,
                currency=currency,
                market_value=market_value,
                credit_rating=credit_rating,
                maturity_years=maturity_years,
            )

            success, reason = self.model.pledge_collateral(asset)
            if not success:
                self.send_response(303)
                self.send_header("Location", f"/?error=ineligible&reason={quote(reason)}")
                self.end_headers()
                return

            gate_after = self.model.evaluate_gate()
            if was_breach and gate_after.is_satisfied:
                redirect_url = "/?status=cured"
            else:
                redirect_url = "/?status=pledged"

            self.send_response(303)
            self.send_header("Location", redirect_url)
            self.end_headers()
        else:
            self._send_html("<h1>404 Not Found</h1>", status=404)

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
