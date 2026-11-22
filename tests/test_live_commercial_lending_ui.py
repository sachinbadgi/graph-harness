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
    page.context.add_cookies([{"name": "session_role", "value": "CHECKER", "url": live_lending_url}])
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
    page.context.add_cookies([{"name": "session_role", "value": "CHECKER", "url": live_lending_url}])
    page.goto(f"{live_lending_url}/")

    # Click drawdown button
    page.get_by_role("button", name="Request $2M Drawdown").click()
    page.wait_for_url(f"{live_lending_url}/?status=disbursed*")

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
    page.context.add_cookies([{"name": "session_role", "value": "CHECKER", "url": live_lending_url}])
    page.goto(f"{live_lending_url}/")

    # Click market shock button
    page.get_by_role("button", name="Simulate Market Price Shock (-20%)").click()
    page.wait_for_url(f"{live_lending_url}/?status=shocked*")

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


def test_live_pledge_collateral_rejection_on_sub_investment_grade_rating(page: Page, live_lending_url: str):
    """Submitting sub-investment grade collateral is rejected with accessible alert and preserves net value."""
    page.context.add_cookies([{"name": "session_role", "value": "CHECKER", "url": live_lending_url}])
    page.goto(f"{live_lending_url}/")

    # Fill the "Pledge New Collateral Asset" form
    page.get_by_role("combobox", name="Asset Type").select_option("CORPORATE_BOND")
    page.get_by_role("textbox", name="Asset Identifier").fill("CORP-BOND-JUNK-01")
    page.get_by_role("textbox", name="Market Value ($)").fill("500000.00")
    page.get_by_role("textbox", name="Credit Rating (Optional)").fill("BB")
    page.get_by_role("button", name="Pledge Collateral Asset").click()

    # Verify page redirects to ?error=ineligible
    page.wait_for_url(f"{live_lending_url}/?error=ineligible*")
    assert "?error=ineligible" in page.url

    # Assert alert is visible: "Collateral Ineligible: Credit rating BB is below required investment grade BBB"
    alert = page.get_by_role("alert")
    expect(alert).to_be_visible()
    expect(alert).to_contain_text(
        "Collateral Ineligible: Credit rating BB is below required investment grade BBB"
    )

    # Verify ARIA tree snapshot matches spec
    expect(page.locator("body")).to_match_aria_snapshot("""
      - heading "Commercial Lending & Collateral Cockpit" [level=1]
      - alert: "Collateral Ineligible: Credit rating BB is below required investment grade BBB"
      - heading "Pledge New Collateral Asset" [level=2]
      - button "Pledge Collateral Asset"
    """)

    # Verify net collateral value is unchanged ($2,940,000.00)
    expect(page.locator("body")).to_contain_text("Net Collateral Value: $2,940,000.00")


def test_live_pledge_cash_collateral_cures_covenant_breach(page: Page, live_lending_url: str):
    """Pledging curative CASH collateral cures breach, restores LTV compliance, and re-enables drawdown."""
    page.context.add_cookies([{"name": "session_role", "value": "CHECKER", "url": live_lending_url}])
    page.goto(f"{live_lending_url}/")

    # First trigger market shock: click "Simulate Market Price Shock (-20%)"
    page.get_by_role("button", name="Simulate Market Price Shock (-20%)").click()
    page.wait_for_url(f"{live_lending_url}/?status=shocked*")

    # Verify breach alert is present and "Request $2M Drawdown" button is disabled
    breach_alert = page.get_by_role("alert")
    expect(breach_alert).to_be_visible()
    expect(breach_alert).to_contain_text("Margin Call Deficit")
    expect(page.get_by_role("button", name="Request $2M Drawdown")).to_be_disabled()

    # Now pledge curative collateral: $300,000.00 Cash with 0% haircut brings net to $2,750,000.00
    page.get_by_role("combobox", name="Asset Type").select_option("CASH")
    page.get_by_role("textbox", name="Asset Identifier").fill("CASH-RESERVE-01")
    page.get_by_role("textbox", name="Market Value ($)").fill("300000.00")
    page.get_by_role("button", name="Pledge Collateral Asset").click()

    # Verify page redirects to ?status=cured
    page.wait_for_url(f"{live_lending_url}/?status=cured*")
    assert "?status=cured" in page.url

    # Verify status message
    status_elem = page.get_by_role("status")
    expect(status_elem).to_be_visible()
    expect(status_elem).to_contain_text(
        "Covenant Restored: Collateral pledged successfully. Current LTV (72.73%) compliant."
    )

    # Match W3C Accessibility Tree Snapshot for cured state
    expect(page.locator("body")).to_match_aria_snapshot("""
      - heading "Commercial Lending & Collateral Cockpit" [level=1]
      - status: "Covenant Restored: Collateral pledged successfully. Current LTV (72.73%) compliant."
      - heading "Corporate Loan Facility" [level=2]
      - button "Request $2M Drawdown"
    """)

    # Verify breach alert has disappeared
    expect(page.get_by_role("alert")).to_have_count(0)

    # Verify button "Request $2M Drawdown" is enabled (NOT disabled)
    drawdown_btn = page.get_by_role("button", name="Request $2M Drawdown")
    expect(drawdown_btn).to_be_enabled()

    # Verify /api/state returns covenant status "COMPLIANT" and drawdown_permitted true
    api_response = page.request.get(f"{live_lending_url}/api/state")
    assert api_response.ok
    state = api_response.json()
    assert state["covenant"]["status"] == "COMPLIANT"
    assert state["covenant"]["drawdown_permitted"] is True


def test_live_unauthenticated_redirect_to_login(page: Page, live_lending_url: str):
    """Unauthenticated requests to protected endpoints redirect to /login with institutional personas."""
    page.goto(f"{live_lending_url}/")
    page.wait_for_url(f"{live_lending_url}/login")

    expect(page.locator("body")).to_match_aria_snapshot("""
      - heading "Institutional Lending Portal - Sign In" [level=1]
      - button "Sign In as Maker (Lending Operations)"
      - button "Sign In as Checker (Credit Risk Officer)"
    """)


def test_live_maker_submits_drawdown_requires_checker_authorization(page: Page, live_lending_url: str):
    """Maker proposes a drawdown; verify proposal enters pending queue and Maker cannot disburse."""
    page.goto(f"{live_lending_url}/login")
    page.get_by_role("button", name="Sign In as Maker (Lending Operations)").click()
    page.wait_for_url(f"{live_lending_url}/dashboard*")

    expect(page.locator("body")).to_contain_text("Active Role: Maker")

    page.get_by_role("button", name="Propose $2M Drawdown").click()
    page.wait_for_url(f"{live_lending_url}/dashboard?status=drawdown_proposed*")

    # Verify status indicates drawdown proposal is pending checker authorization
    status_elem = page.get_by_role("status").filter(has_text="Drawdown Pending Checker Authorization")
    expect(status_elem).to_be_visible()

    # Verify Maker cannot authorize disbursement
    expect(page.get_by_role("button", name="Authorize Disbursement")).to_have_count(0)
    expect(page.get_by_role("button", name="Propose $2M Drawdown")).to_be_disabled()


def test_live_checker_approves_drawdown_and_executes_actus_loan(page: Page, live_lending_url: str):
    """Checker reviews pending authorization queue and approves drawdown, executing ACTUS IED."""
    # 1. Maker proposes drawdown
    page.goto(f"{live_lending_url}/login")
    page.get_by_role("button", name="Sign In as Maker (Lending Operations)").click()
    page.wait_for_url(f"{live_lending_url}/dashboard*")
    page.get_by_role("button", name="Propose $2M Drawdown").click()
    page.wait_for_url(f"{live_lending_url}/dashboard?status=drawdown_proposed*")

    # 2. Checker signs in
    page.goto(f"{live_lending_url}/login")
    page.get_by_role("button", name="Sign In as Checker (Credit Risk Officer)").click()
    page.wait_for_url(f"{live_lending_url}/dashboard*")
    expect(page.locator("body")).to_contain_text("Active Role: Checker")

    # 3. Under pending authorizations, click Authorize Disbursement
    page.get_by_role("button", name="Authorize Disbursement").click()
    page.wait_for_url(f"{live_lending_url}/dashboard?status=disbursed*")

    # 4. Verify ACTUS loan updates to $2,000,000.00 nominal balance and ACTIVE PERFORMING
    expect(page.locator("body")).to_contain_text("Outstanding Balance: $2,000,000.00")
    status_elem = page.get_by_role("status").filter(has_text="ACTIVE PERFORMING")
    expect(status_elem).to_be_visible()

    # 5. Verify API state matches ACTUS engine
    api_resp = page.request.get(f"{live_lending_url}/api/state")
    assert api_resp.ok
    state = api_resp.json()
    assert state["loan"]["nominal_value"] == "2000000.00"
    assert state["loan"]["status"] == "ACTIVE PERFORMING"


def test_live_maker_checker_collateral_cure_workflow(page: Page, live_lending_url: str):
    """Full Four-Eyes workflow: market shock, Maker curative proposal, Checker verification & cure."""
    # 1. Log in as Checker, simulate market shock
    page.goto(f"{live_lending_url}/login")
    page.get_by_role("button", name="Sign In as Checker (Credit Risk Officer)").click()
    page.wait_for_url(f"{live_lending_url}/dashboard*")

    page.get_by_role("button", name="Simulate Market Price Shock (-20%)").click()
    page.wait_for_url(f"{live_lending_url}/dashboard?status=shocked*")

    # Verify breach alert is present
    breach_alert = page.get_by_role("alert")
    expect(breach_alert).to_be_visible()
    expect(breach_alert).to_contain_text("Margin Call Deficit")

    # 2. Log in as Maker (via Sign Out)
    page.get_by_role("link", name="Sign Out").click()
    page.wait_for_url(f"{live_lending_url}/login*")
    page.get_by_role("button", name="Sign In as Maker (Lending Operations)").click()
    page.wait_for_url(f"{live_lending_url}/dashboard*")
    expect(page.locator("body")).to_contain_text("Active Role: Maker")

    # 3. Fill collateral proposal form with CASH, amount 300000.00, click "Submit Collateral Proposal"
    page.get_by_role("combobox", name="Asset Type").select_option("CASH")
    page.get_by_role("textbox", name="Asset Identifier").fill("CASH-CURE-001")
    page.get_by_role("textbox", name="Market Value ($)").fill("300000.00")
    page.get_by_role("button", name="Submit Collateral Proposal").click()

    # 4. Verify it shows as pending verification
    page.wait_for_url(f"{live_lending_url}/dashboard?status=collateral_proposed*")
    expect(page.locator("body")).to_contain_text("Pending Verification")

    # 5. Log in as Checker. Review pending collateral proposal with 0% CDM haircut
    page.get_by_role("link", name="Sign Out").click()
    page.wait_for_url(f"{live_lending_url}/login*")
    page.get_by_role("button", name="Sign In as Checker (Credit Risk Officer)").click()
    page.wait_for_url(f"{live_lending_url}/dashboard*")
    expect(page.locator("body")).to_contain_text("Active Role: Checker")

    # Review pending collateral proposal with 0% CDM haircut and click "Approve Allocation"
    expect(page.locator("body")).to_contain_text("Haircut: 0.00%")
    page.get_by_role("button", name="Approve Allocation").click()
    page.wait_for_url(f"{live_lending_url}/dashboard?status=cured*")

    # 6. Verify net collateral increases to $2,750,000.00, LTV drops to 72.73% compliant, breach clears, and drawdown is re-enabled!
    expect(page.locator("body")).to_contain_text("Net Collateral Value: $2,750,000.00")
    expect(page.locator("body")).to_contain_text("72.73%")
    expect(page.get_by_role("alert")).to_have_count(0)

    # Status shows restored
    expect(page.get_by_role("status").filter(has_text="Covenant Restored")).to_be_visible()

    # Verify API confirms compliance and drawdown permitted
    api_resp = page.request.get(f"{live_lending_url}/api/state")
    assert api_resp.ok
    state = api_resp.json()
    assert state["covenant"]["status"] == "COMPLIANT"
    assert state["covenant"]["drawdown_permitted"] is True

    # Sign back in as Maker to verify Propose $2M Drawdown is enabled
    page.get_by_role("link", name="Sign Out").click()
    page.wait_for_url(f"{live_lending_url}/login*")
    page.get_by_role("button", name="Sign In as Maker (Lending Operations)").click()
    page.wait_for_url(f"{live_lending_url}/dashboard*")
    expect(page.get_by_role("button", name="Propose $2M Drawdown")).to_be_enabled()
