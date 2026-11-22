"""Unit tests for the zero-dependency commercial lending sample application."""

from decimal import Decimal
import json
import urllib.request
import urllib.parse
import pytest

from lending_app.app import create_lending_server, LendingAppModel
from symphony_svts.finance.cdm import AssetClass, CollateralAsset


@pytest.fixture
def lending_server():
    """Starts the lending app server on an ephemeral port and yields its base URL."""
    server, port = create_lending_server(port=0)
    base_url = f"http://127.0.0.1:{port}"
    try:
        yield base_url
    finally:
        server.shutdown()
        server.server_close()


def test_lending_app_model_unit():
    """Unit test for LendingAppModel domain transitions and calculations."""
    model = LendingAppModel()
    state = model.get_state()

    assert state["loan"]["nominal_value"] == "0.00"
    assert state["collateral"]["net_value"] == "2940000.00"
    assert state["covenant"]["current_ltv"] == "0.6803"
    assert state["covenant"]["status"] == "COMPLIANT"

    # Drawdown
    model.drawdown()
    state_after_drawdown = model.get_state()
    assert state_after_drawdown["loan"]["nominal_value"] == "2000000.00"
    assert state_after_drawdown["loan"]["status"] == "ACTIVE PERFORMING"

    # Market shock
    model.shock_market()
    state_after_shock = model.get_state()
    assert state_after_shock["collateral"]["net_value"] == "2450000.00"
    assert state_after_shock["covenant"]["current_ltv"] == "0.8163"
    assert state_after_shock["covenant"]["status"] == "BREACH"
    assert state_after_shock["covenant"]["shortfall"] == "216666.67"

    # Reset
    model.reset()
    state_reset = model.get_state()
    assert state_reset["loan"]["nominal_value"] == "0.00"
    assert state_reset["covenant"]["status"] == "COMPLIANT"


def test_lending_server_get_cockpit(lending_server: str):
    """GET / returns HTML cockpit with semantic headings and interactive buttons."""
    req = urllib.request.Request(f"{lending_server}/")
    with urllib.request.urlopen(req) as resp:
        assert resp.status == 200
        content = resp.read().decode("utf-8")
        assert "Commercial Lending & Collateral Cockpit" in content
        assert "Corporate Loan Facility" in content
        assert "Pledged Collateral Assets" in content
        assert "Request $2M Drawdown" in content
        assert "Simulate Market Price Shock (-20%)" in content


def test_lending_server_post_drawdown(lending_server: str):
    """POST /drawdown executes ACTUS IED and updates outstanding balance."""
    req = urllib.request.Request(f"{lending_server}/drawdown", data=b"", method="POST")
    with urllib.request.urlopen(req) as resp:
        assert resp.status == 200
        content = resp.read().decode("utf-8")
        assert "$2,000,000.00" in content
        assert "ACTIVE PERFORMING" in content

    # Verify JSON API state
    api_req = urllib.request.Request(f"{lending_server}/api/state")
    with urllib.request.urlopen(api_req) as resp:
        assert resp.status == 200
        data = json.loads(resp.read().decode("utf-8"))
        assert data["loan"]["nominal_value"] == "2000000.00"
        assert data["loan"]["status"] == "ACTIVE PERFORMING"


def test_lending_server_post_shock_triggers_breach(lending_server: str):
    """POST /shock triggers margin deficit alert and disables drawdown."""
    # First disburse loan
    req_drawdown = urllib.request.Request(f"{lending_server}/drawdown", data=b"", method="POST")
    urllib.request.urlopen(req_drawdown)

    # Now shock
    req_shock = urllib.request.Request(f"{lending_server}/shock", data=b"", method="POST")
    with urllib.request.urlopen(req_shock) as resp:
        assert resp.status == 200
        content = resp.read().decode("utf-8")
        assert "Margin Call Deficit" in content
        assert "81.63%" in content
        assert "$216,666.67" in content
        assert "disabled" in content

    # Verify JSON API state
    api_req = urllib.request.Request(f"{lending_server}/api/state")
    with urllib.request.urlopen(api_req) as resp:
        assert resp.status == 200
        data = json.loads(resp.read().decode("utf-8"))
        assert data["covenant"]["status"] == "BREACH"
        assert data["covenant"]["shortfall"] == "216666.67"


def test_lending_app_pledge_collateral_types_and_haircuts():
    """Verifies pledging CASH, CORPORATE_BOND, SOVEREIGN_BOND, and EQUITY with FINOS CDM haircuts."""
    model = LendingAppModel()
    init_state = model.get_state()
    assert init_state["collateral"]["net_value"] == "2940000.00"

    # 1. CASH (USD) -> 0% haircut
    cash = CollateralAsset(
        asset_id="CASH-USD-001",
        asset_class=AssetClass.CASH,
        currency="USD",
        market_value=Decimal("100000.00"),
    )
    ok, msg = model.pledge_collateral(cash)
    assert ok is True
    assert msg == "OK"
    state = model.get_state()
    # 2,940,000 + 100,000 = 3,040,000
    assert state["collateral"]["net_value"] == "3040000.00"

    # 2. CORPORATE_BOND (BBB) -> 6% haircut
    corp = CollateralAsset(
        asset_id="CORP-BOND-BBB",
        asset_class=AssetClass.CORPORATE_BOND,
        currency="USD",
        market_value=Decimal("500000.00"),
        credit_rating="BBB",
    )
    ok, msg = model.pledge_collateral(corp)
    assert ok is True
    assert msg == "OK"
    state = model.get_state()
    # 3,040,000 + (500,000 * 0.94) = 3,040,000 + 470,000 = 3,510,000
    assert state["collateral"]["net_value"] == "3510000.00"

    # 3. SOVEREIGN_BOND (5.0 yr) -> 2% haircut
    sov = CollateralAsset(
        asset_id="UST-5Y-002",
        asset_class=AssetClass.SOVEREIGN_BOND,
        currency="USD",
        market_value=Decimal("200000.00"),
        credit_rating="AAA",
        maturity_years=Decimal("5.0"),
    )
    ok, msg = model.pledge_collateral(sov)
    assert ok is True
    assert msg == "OK"
    state = model.get_state()
    # 3,510,000 + (200,000 * 0.98) = 3,510,000 + 196,000 = 3,706,000
    assert state["collateral"]["net_value"] == "3706000.00"

    # 4. EQUITY -> 15% haircut
    eq = CollateralAsset(
        asset_id="EQ-SP500-001",
        asset_class=AssetClass.EQUITY,
        currency="USD",
        market_value=Decimal("400000.00"),
    )
    ok, msg = model.pledge_collateral(eq)
    assert ok is True
    assert msg == "OK"
    state = model.get_state()
    # 3,706,000 + (400,000 * 0.85) = 3,706,000 + 340,000 = 4,046,000
    assert state["collateral"]["net_value"] == "4046000.00"
    assert state["collateral"]["total_net_value"] == "4046000.00"
    assert state["collateral"]["total_gross_value"] == "4200000.00"
    assert len(state["collateral"]["assets"]) == 5


def test_lending_app_pledge_collateral_rejection_sub_investment_grade():
    """Verifies pledging sub-investment grade CORPORATE_BOND (BB) is rejected."""
    model = LendingAppModel()
    junk_bond = CollateralAsset(
        asset_id="CORP-HY-001",
        asset_class=AssetClass.CORPORATE_BOND,
        currency="USD",
        market_value=Decimal("500000.00"),
        credit_rating="BB",
    )
    ok, msg = model.pledge_collateral(junk_bond)
    assert ok is False
    assert "Credit rating BB is below required investment grade BBB" in msg

    # Verify not added to portfolio
    state = model.get_state()
    assert state["collateral"]["net_value"] == "2940000.00"
    assert len(model.collateral_assets) == 1


def test_lending_server_post_collateral_create_endpoints(lending_server: str):
    """Verifies POST /collateral/create endpoints handle valid pledges and ineligible rejections."""
    class NoRedirect(urllib.request.HTTPRedirectHandler):
        def redirect_request(self, req, fp, code, msg, headers, newurl):
            return None

        def http_error_303(self, req, fp, code, msg, headers):
            return fp

    opener = urllib.request.build_opener(NoRedirect)

    # 1. Successful collateral creation
    form_data = urllib.parse.urlencode({
        "asset_id": "CASH-USD-100",
        "asset_class": "CASH",
        "currency": "USD",
        "market_value": "100000.00",
        "credit_rating": "",
        "maturity_years": "",
    }).encode("utf-8")

    req = urllib.request.Request(f"{lending_server}/collateral/create", data=form_data, method="POST")
    resp = opener.open(req)
    assert resp.status == 303
    assert resp.headers.get("Location") == "/?status=pledged"

    # Verify /api/state updated
    api_req = urllib.request.Request(f"{lending_server}/api/state")
    with urllib.request.urlopen(api_req) as api_resp:
        data = json.loads(api_resp.read().decode("utf-8"))
        asset_ids = [a["asset_id"] for a in data["collateral"]["assets"]]
        assert "CASH-USD-100" in asset_ids
        assert data["collateral"]["net_value"] == "3040000.00"

    # 2. Ineligible collateral rejection (sub-investment grade BB)
    bad_data = urllib.parse.urlencode({
        "asset_id": "JUNK-BOND-01",
        "asset_class": "CORPORATE_BOND",
        "currency": "USD",
        "market_value": "200000.00",
        "credit_rating": "BB",
        "maturity_years": "3.0",
    }).encode("utf-8")

    req_bad = urllib.request.Request(f"{lending_server}/collateral/create", data=bad_data, method="POST")
    resp_bad = opener.open(req_bad)
    assert resp_bad.status == 303
    loc = resp_bad.headers.get("Location")
    assert "/?error=ineligible" in loc
    assert "Credit" in loc

    # 3. Curative collateral creation after shock
    # First shock the market to trigger breach
    req_shock = urllib.request.Request(f"{lending_server}/shock", data=b"", method="POST")
    opener.open(req_shock)

    cure_data = urllib.parse.urlencode({
        "asset_id": "CASH-CURE-01",
        "asset_class": "CASH",
        "currency": "USD",
        "market_value": "300000.00",
        "credit_rating": "",
        "maturity_years": "",
    }).encode("utf-8")
    req_cure = urllib.request.Request(f"{lending_server}/collateral/create", data=cure_data, method="POST")
    resp_cure = opener.open(req_cure)
    assert resp_cure.status == 303
    assert resp_cure.headers.get("Location") == "/?status=cured"

