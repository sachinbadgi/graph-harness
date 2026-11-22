"""Zero-dependency commercial lending web application using standard library http.server.

Coordinates:
- ACTUS PAM loan contract state transitions.
- FINOS CDM collateral haircuts and net valuations.
- BIAN service domain boundaries and 2i LTV covenant gate evaluations.
"""

from decimal import Decimal, ROUND_HALF_UP
from http.server import HTTPServer, BaseHTTPRequestHandler
import json
import threading
from urllib.parse import urlparse
from typing import Any, Dict, List, Optional, Tuple

from symphony_svts.finance.actus import ActusPAM, ActusEventType, ActusContractState
from symphony_svts.finance.cdm import AssetClass, CollateralAsset
from symphony_svts.finance.dispatcher import FinancialInvariantComposer, ConvergenceGateResult


class LendingAppModel:
    """In-memory domain model coordinating ACTUS loan, CDM collateral, and 2i covenant gates."""

    def __init__(self) -> None:
        self.composer = FinancialInvariantComposer()
        self.max_ltv_covenant = Decimal("0.75")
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
        )

    def get_state(self) -> Dict[str, Any]:
        """Return structured state representation."""
        gate = self.evaluate_gate()
        asset = self.collateral_assets[0]
        haircut = self.composer.cdm_evaluator.haircut_matrix.get_haircut(asset)

        return {
            "loan": {
                "contract_id": self.loan.contract_id,
                "notional_limit": f"{self.loan.notional:.2f}",
                "nominal_value": f"{self.loan_state.nominal_value:.2f}",
                "nominal_rate": f"{self.loan.nominal_rate}",
                "status": self.loan_status,
            },
            "collateral": {
                "asset_id": asset.asset_id,
                "asset_class": asset.asset_class.name,
                "market_value": f"{asset.market_value:.2f}",
                "haircut_pct": f"{haircut:.4f}",
                "net_value": f"{gate.net_collateral_value:.2f}",
            },
            "covenant": {
                "max_ltv": f"{self.max_ltv_covenant:.2f}",
                "current_ltv": f"{gate.current_ltv:.4f}",
                "status": "COMPLIANT" if gate.is_satisfied else "BREACH",
                "drawdown_permitted": gate.drawdown_permitted and not self.is_drawn,
                "shortfall": f"{gate.collateral_shortfall:.2f}",
            },
        }

    def render_html(self) -> str:
        """Render accessible HTML cockpit."""
        state = self.get_state()
        loan = state["loan"]
        collateral = state["collateral"]
        covenant = state["covenant"]

        is_breach = covenant["status"] == "BREACH"
        drawdown_disabled = is_breach or self.is_drawn

        alert_html = ""
        if is_breach:
            ltv_pct = Decimal(covenant["current_ltv"]) * Decimal("100")
            covenant_pct = Decimal(covenant["max_ltv"]) * Decimal("100")
            shortfall_val = Decimal(covenant["shortfall"])
            alert_html = (
                f'<div role="alert">Margin Call Deficit: Pledged collateral LTV ({ltv_pct:.2f}%) '
                f'exceeds {covenant_pct:.2f}% covenant! Shortfall: ${shortfall_val:,.2f}</div>'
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

        nom_val = Decimal(loan["nominal_value"])
        notional = Decimal(loan["notional_limit"])
        mkt_val = Decimal(collateral["market_value"])
        net_val = Decimal(collateral["net_value"])
        ltv_val = Decimal(covenant["current_ltv"]) * Decimal("100")
        cov_val = Decimal(covenant["max_ltv"]) * Decimal("100")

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
    <main>
        <h1>Commercial Lending & Collateral Cockpit</h1>
        {alert_html}
        <section aria-labelledby="loan-heading">
            <h2 id="loan-heading">Corporate Loan Facility</h2>
            <div class="metric">Facility ID: <strong>{loan["contract_id"]}</strong></div>
            <div class="metric">Notional Limit: <strong>${notional:,.2f}</strong></div>
            <div class="metric">Interest Rate: <strong>5.50% Fixed</strong></div>
            <div class="metric">Outstanding Balance: <strong>${nom_val:,.2f}</strong></div>
            {status_html}
            <div>
                {button_form}
            </div>
        </section>

        <section aria-labelledby="collateral-heading">
            <h2 id="collateral-heading">Pledged Collateral Assets</h2>
            <div class="metric">Asset: <strong>{collateral["asset_id"]} (US Sovereign Bond, AAA)</strong></div>
            <div class="metric">Market Value: <strong>${mkt_val:,.2f}</strong></div>
            <div class="metric">FINOS CDM Haircut: <strong>2.00%</strong></div>
            <div class="metric">Net Collateral Value: <strong>${net_val:,.2f}</strong></div>
            <div class="metric">Current LTV: <strong>{ltv_val:.2f}%</strong> (Max Covenant: {cov_val:.2f}%)</div>
            <form action="/shock" method="POST" style="margin: 12px 0;">
                <button type="submit">Simulate Market Price Shock (-20%)</button>
            </form>
            <form action="/reset" method="POST" style="margin: 12px 0;">
                <button type="submit">Reset Baseline</button>
            </form>
        </section>
    </main>
</body>
</html>"""


class LendingAppHandler(BaseHTTPRequestHandler):
    """HTTP Request Handler for commercial lending sample app."""

    model: LendingAppModel = LendingAppModel()

    def do_GET(self) -> None:
        parsed = urlparse(self.path)
        if parsed.path in ("/", "/index.html"):
            html = self.model.render_html()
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
