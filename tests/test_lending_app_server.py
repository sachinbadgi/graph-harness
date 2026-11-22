"""Unit tests for the zero-dependency commercial lending sample application."""

from decimal import Decimal
import json
import urllib.request
import urllib.parse
import pytest

from lending_app.app import create_lending_server, LendingAppModel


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
