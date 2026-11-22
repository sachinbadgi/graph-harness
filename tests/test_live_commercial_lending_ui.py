"""Live Playwright E2E UI verification suite for the Commercial Lending sample application."""

from typing import Generator
import pytest
from playwright.sync_api import Page, expect

from lending_app.app import create_lending_server


@pytest.fixture(scope="function")
def live_lending_url() -> Generator[str, None, None]:
    """Starts the commercial lending web app on an ephemeral port for live browser testing."""
    server, port = create_lending_server(port=0)
    url = f"http://127.0.0.1:{port}"
    try:
        yield url
    finally:
        server.shutdown()
        server.server_close()


def test_live_lending_dashboard_aria_snapshot(page: Page, live_lending_url: str):
    """Verifies initial cockpit ARIA tree and baseline metrics."""
    page.goto(f"{live_lending_url}/")

    # Match W3C Accessibility Tree Snapshot
    expect(page.locator("body")).to_match_aria_snapshot("""
      - heading "Commercial Lending & Collateral Cockpit" [level=1]
      - heading "Corporate Loan Facility" [level=2]
      - button "Request $2M Drawdown"
      - heading "Pledged Collateral Assets" [level=2]
      - button "Simulate Market Price Shock (-20%)"
    """)

    # Verify baseline metrics in DOM
    expect(page.locator("body")).to_contain_text("Outstanding Balance: $0.00")
    expect(page.locator("body")).to_contain_text("Net Collateral Value: $2,940,000.00")
    expect(page.locator("body")).to_contain_text("Current LTV: 68.03%")


def test_live_drawdown_click_updates_actus_loan_state(page: Page, live_lending_url: str):
    """Clicking 'Request $2M Drawdown' executes ACTUS IED and updates nominal balance."""
    page.goto(f"{live_lending_url}/")

    # Click drawdown button
    page.get_by_role("button", name="Request $2M Drawdown").click()
    page.wait_for_url(f"{live_lending_url}/?status=disbursed")

    # Verify updated ARIA snapshot with ACTIVE PERFORMING status
    expect(page.locator("body")).to_match_aria_snapshot("""
      - heading "Commercial Lending & Collateral Cockpit" [level=1]
      - heading "Corporate Loan Facility" [level=2]
      - status: ACTIVE PERFORMING
      - heading "Pledged Collateral Assets" [level=2]
      - button "Simulate Market Price Shock (-20%)"
    """)

    # Verify balance updated in DOM
    expect(page.locator("body")).to_contain_text("Outstanding Balance: $2,000,000.00")

    # Verify API state matches ACTUS engine
    api_response = page.request.get(f"{live_lending_url}/api/state")
    assert api_response.ok
    state = api_response.json()
    assert state["loan"]["nominal_value"] == "2000000.00"
    assert state["loan"]["status"] == "ACTIVE PERFORMING"


def test_live_market_shock_triggers_covenant_breach_alert(page: Page, live_lending_url: str):
    """Clicking 'Simulate Market Price Shock (-20%)' triggers covenant breach and disables drawdown."""
    page.goto(f"{live_lending_url}/")

    # Click market shock button
    page.get_by_role("button", name="Simulate Market Price Shock (-20%)").click()
    page.wait_for_url(f"{live_lending_url}/?status=shocked")

    # Verify ARIA snapshot with alert banner and disabled drawdown button
    expect(page.locator("body")).to_match_aria_snapshot("""
      - heading "Commercial Lending & Collateral Cockpit" [level=1]
      - alert: "Margin Call Deficit: Pledged collateral LTV (81.63%) exceeds 75.00% covenant! Shortfall: $216,666.67"
      - heading "Corporate Loan Facility" [level=2]
      - button "Request $2M Drawdown" [disabled]
      - heading "Pledged Collateral Assets" [level=2]
    """)

    # Verify exact shortfall calculation in alert
    alert = page.get_by_role("alert")
    expect(alert).to_be_visible()
    expect(alert).to_contain_text("81.63%")
    expect(alert).to_contain_text("$216,666.67")

    # Verify API state confirms breach
    api_response = page.request.get(f"{live_lending_url}/api/state")
    assert api_response.ok
    state = api_response.json()
    assert state["covenant"]["status"] == "BREACH"
    assert state["covenant"]["drawdown_permitted"] is False
    assert state["covenant"]["shortfall"] == "216666.67"
