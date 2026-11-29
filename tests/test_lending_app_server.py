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
    req = urllib.request.Request(f"{lending_server}/", headers={"Cookie": "session_role=MAKER"})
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
    req = urllib.request.Request(
        f"{lending_server}/drawdown",
        data=b"",
        method="POST",
        headers={"Cookie": "session_role=MAKER"},
    )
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
    req_drawdown = urllib.request.Request(
        f"{lending_server}/drawdown",
        data=b"",
        method="POST",
        headers={"Cookie": "session_role=MAKER"},
    )
    urllib.request.urlopen(req_drawdown)

    # Now shock
    req_shock = urllib.request.Request(
        f"{lending_server}/shock",
        data=b"",
        method="POST",
        headers={"Cookie": "session_role=MAKER"},
    )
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


def test_maker_checker_session_auth_and_login_redirect(lending_server: str):
    """Verifies session cookie authentication, redirects to /login, and login/logout cookie handling."""
    class NoRedirect(urllib.request.HTTPRedirectHandler):
        def redirect_request(self, req, fp, code, msg, headers, newurl):
            return None

        def http_error_303(self, req, fp, code, msg, headers):
            return fp

    opener = urllib.request.build_opener(NoRedirect)

    # 1. GET /dashboard without cookies returns 303 Redirect to /login
    req_unauth = urllib.request.Request(f"{lending_server}/dashboard")
    resp_unauth = opener.open(req_unauth)
    assert resp_unauth.status == 303
    assert resp_unauth.headers.get("Location") == "/login"

    # 2. POST /login with role=MAKER sets Cookie session_role=MAKER and redirects to /dashboard
    login_maker_data = urllib.parse.urlencode({"role": "MAKER"}).encode("utf-8")
    req_maker = urllib.request.Request(f"{lending_server}/login", data=login_maker_data, method="POST")
    resp_maker = opener.open(req_maker)
    assert resp_maker.status == 303
    assert resp_maker.headers.get("Location") == "/dashboard"
    cookie_maker = resp_maker.headers.get("Set-Cookie", "")
    assert "session_role=MAKER" in cookie_maker

    # 3. POST /login with role=CHECKER sets Cookie session_role=CHECKER and redirects to /dashboard
    login_checker_data = urllib.parse.urlencode({"role": "CHECKER"}).encode("utf-8")
    req_checker = urllib.request.Request(f"{lending_server}/login", data=login_checker_data, method="POST")
    resp_checker = opener.open(req_checker)
    assert resp_checker.status == 303
    assert resp_checker.headers.get("Location") == "/dashboard"
    cookie_checker = resp_checker.headers.get("Set-Cookie", "")
    assert "session_role=CHECKER" in cookie_checker

    # 4. GET /logout clears session_role cookie and redirects to /login
    req_logout = urllib.request.Request(f"{lending_server}/logout")
    resp_logout = opener.open(req_logout)
    assert resp_logout.status == 303
    assert resp_logout.headers.get("Location") == "/login"
    cookie_logout = resp_logout.headers.get("Set-Cookie", "")
    assert "session_role=" in cookie_logout


def test_maker_checker_drawdown_dual_control():
    """Unit test for Maker-Checker dual control on loan drawdown."""
    model = LendingAppModel()
    init_state = model.get_state()
    assert init_state["loan"]["nominal_value"] == "0.00"
    assert init_state["loan"]["status"] == "INITIAL"
    assert init_state["pending_drawdown"] is False

    # Maker proposes drawdown -> loan_status becomes DRAWDOWN_PROPOSED, nominal balance remains 0.00
    model.propose_drawdown()
    prop_state = model.get_state()
    assert prop_state["loan"]["nominal_value"] == "0.00"
    assert prop_state["loan"]["status"] == "DRAWDOWN_PROPOSED"
    assert prop_state["pending_drawdown"] is True

    # Maker attempts to authorize drawdown -> PermissionError
    with pytest.raises(PermissionError):
        model.authorize_drawdown(role="MAKER")

    # Checker authorizes drawdown -> verifies 2i LTV gate, applies ACTUS IED, balance becomes $2,000,000.00
    gate = model.authorize_drawdown(role="CHECKER")
    assert gate.is_satisfied is True
    auth_state = model.get_state()
    assert auth_state["loan"]["nominal_value"] == "2000000.00"
    assert auth_state["loan"]["status"] == "ACTIVE PERFORMING"
    assert auth_state["pending_drawdown"] is False


def test_maker_checker_collateral_allocation_dual_control():
    """Unit test for Maker-Checker dual control on collateral proposal and authorization."""
    model = LendingAppModel()
    init_state = model.get_state()
    assert init_state["collateral"]["net_value"] == "2940000.00"
    assert len(init_state["pending_collateral"]) == 0

    # Maker proposes eligible CASH asset -> added to pending_collateral, net collateral value unchanged
    cash_asset = CollateralAsset(
        asset_id="CASH-PENDING-001",
        asset_class=AssetClass.CASH,
        currency="USD",
        market_value=Decimal("300000.00"),
    )
    ok, msg = model.propose_collateral(cash_asset)
    assert ok is True
    prop_state = model.get_state()
    assert prop_state["collateral"]["net_value"] == "2940000.00"
    assert len(prop_state["pending_collateral"]) == 1
    assert prop_state["pending_collateral"][0]["asset_id"] == "CASH-PENDING-001"
    assert prop_state["pending_collateral"][0]["status"] == "PROPOSED"

    # Maker proposes sub-investment grade (BB) -> rejected
    junk_bond = CollateralAsset(
        asset_id="JUNK-001",
        asset_class=AssetClass.CORPORATE_BOND,
        currency="USD",
        market_value=Decimal("500000.00"),
        credit_rating="BB",
    )
    ok_bad, msg_bad = model.propose_collateral(junk_bond)
    assert ok_bad is False
    assert "below required investment grade" in msg_bad
    assert len(model.pending_collateral) == 1

    # Maker attempts to authorize collateral -> PermissionError
    with pytest.raises(PermissionError):
        model.authorize_collateral("CASH-PENDING-001", approved=True, role="MAKER")

    # Checker authorizes collateral -> moves asset into active collateral and updates net collateral
    ok_auth, msg_auth = model.authorize_collateral("CASH-PENDING-001", approved=True, role="CHECKER")
    assert ok_auth is True
    auth_state = model.get_state()
    assert len(auth_state["pending_collateral"]) == 0
    # 2,940,000 + 300,000 = 3,240,000
    assert auth_state["collateral"]["net_value"] == "3240000.00"


def test_maker_checker_http_action_endpoints(lending_server: str):
    """Verifies Maker-Checker dual control HTTP endpoints with session cookies."""
    class NoRedirect(urllib.request.HTTPRedirectHandler):
        def redirect_request(self, req, fp, code, msg, headers, newurl):
            return None

        def http_error_303(self, req, fp, code, msg, headers):
            return fp

    opener = urllib.request.build_opener(NoRedirect)

    # 1. Maker proposes drawdown
    req_prop_dd = urllib.request.Request(
        f"{lending_server}/loan/drawdown/propose",
        data=b"",
        method="POST",
        headers={"Cookie": "session_role=MAKER"},
    )
    resp_prop_dd = opener.open(req_prop_dd)
    assert resp_prop_dd.status == 303
    assert "/dashboard?status=drawdown_proposed" in resp_prop_dd.headers.get("Location")

    # Verify state: pending_drawdown is True, balance still 0.00
    api_req = urllib.request.Request(f"{lending_server}/api/state")
    with urllib.request.urlopen(api_req) as api_resp:
        state = json.loads(api_resp.read().decode("utf-8"))
        assert state["pending_drawdown"] is True
        assert state["loan"]["nominal_value"] == "0.00"

    # 2. Maker attempts to authorize drawdown -> 403 Forbidden
    req_auth_maker = urllib.request.Request(
        f"{lending_server}/loan/drawdown/authorize",
        data=b"",
        method="POST",
        headers={"Cookie": "session_role=MAKER"},
    )
    with pytest.raises(urllib.error.HTTPError) as exc_info:
        urllib.request.urlopen(req_auth_maker)
    assert exc_info.value.code == 403

    # 3. Checker authorizes drawdown -> 303 to /dashboard?status=disbursed
    req_auth_checker = urllib.request.Request(
        f"{lending_server}/loan/drawdown/authorize",
        data=b"",
        method="POST",
        headers={"Cookie": "session_role=CHECKER"},
    )
    resp_auth_checker = opener.open(req_auth_checker)
    assert resp_auth_checker.status == 303
    assert "/dashboard?status=disbursed" in resp_auth_checker.headers.get("Location")

    with urllib.request.urlopen(api_req) as api_resp:
        state = json.loads(api_resp.read().decode("utf-8"))
        assert state["loan"]["nominal_value"] == "2000000.00"
        assert state["loan"]["status"] == "ACTIVE PERFORMING"
        assert state["pending_drawdown"] is False

    # 4. Maker proposes collateral
    prop_col_data = urllib.parse.urlencode({
        "asset_id": "CASH-HTTP-001",
        "asset_class": "CASH",
        "currency": "USD",
        "market_value": "200000.00",
        "credit_rating": "",
        "maturity_years": "",
    }).encode("utf-8")
    req_prop_col = urllib.request.Request(
        f"{lending_server}/collateral/propose",
        data=prop_col_data,
        method="POST",
        headers={"Cookie": "session_role=MAKER"},
    )
    resp_prop_col = opener.open(req_prop_col)
    assert resp_prop_col.status == 303
    assert "/dashboard?status=collateral_proposed" in resp_prop_col.headers.get("Location")

    with urllib.request.urlopen(api_req) as api_resp:
        state = json.loads(api_resp.read().decode("utf-8"))
        assert len(state["pending_collateral"]) == 1
        assert state["pending_collateral"][0]["asset_id"] == "CASH-HTTP-001"

    # 5. Maker attempts to authorize collateral -> 403 Forbidden
    auth_col_data = urllib.parse.urlencode({
        "asset_id": "CASH-HTTP-001",
        "action": "approve",
    }).encode("utf-8")
    req_col_maker = urllib.request.Request(
        f"{lending_server}/collateral/authorize",
        data=auth_col_data,
        method="POST",
        headers={"Cookie": "session_role=MAKER"},
    )
    with pytest.raises(urllib.error.HTTPError) as exc_info:
        urllib.request.urlopen(req_col_maker)
    assert exc_info.value.code == 403

    # 6. Checker authorizes collateral -> 303 to /dashboard?status=collateral_authorized
    req_col_checker = urllib.request.Request(
        f"{lending_server}/collateral/authorize",
        data=auth_col_data,
        method="POST",
        headers={"Cookie": "session_role=CHECKER"},
    )
    resp_col_checker = opener.open(req_col_checker)
    assert resp_col_checker.status == 303
    assert "/dashboard?status=collateral_authorized" in resp_col_checker.headers.get("Location")

    with urllib.request.urlopen(api_req) as api_resp:
        state = json.loads(api_resp.read().decode("utf-8"))
        assert len(state["pending_collateral"]) == 0
        asset_ids = [a["asset_id"] for a in state["collateral"]["assets"]]
        assert "CASH-HTTP-001" in asset_ids


def test_lending_app_extended_commercial_journeys():
    """Verify drawdown rejection/recall, collateral release, principal paydown cure, non-destructive shock, and audit log."""
    model = LendingAppModel()

    # 1. Maker proposes and recalls drawdown
    ok, _ = model.propose_drawdown()
    assert ok and model.pending_drawdown
    ok, _ = model.cancel_drawdown()
    assert ok and not model.pending_drawdown

    # 2. Maker proposes drawdown, Checker rejects with reason
    model.propose_drawdown()
    model.authorize_drawdown(approved=False, role="CHECKER", reason="Missing credit memo")
    assert not model.pending_drawdown and not model.is_drawn

    # 3. Maker proposes and recalls collateral
    cash = CollateralAsset("CASH-EXT-1", AssetClass.CASH, "USD", Decimal("300000.00"))
    model.propose_collateral(cash)
    assert len(model.pending_collateral) == 1
    ok, _ = model.cancel_collateral("CASH-EXT-1")
    assert ok and len(model.pending_collateral) == 0

    # 4. Drawdown, non-destructive market shock, and cure via principal paydown (ACTUS PR)
    model.drawdown()
    model.pledge_collateral(cash)
    gate_shock = model.shock_market()
    assert len(model.collateral_assets) == 2  # Shock must not wipe out CASH-EXT-1
    assert gate_shock.current_ltv < Decimal("0.75")

    # Reset and test pure principal paydown cure on baseline $2M loan / $2.45M shocked collateral
    model.reset()
    model.drawdown()
    assert model.shock_market().is_satisfied is False
    ok, _ = model.repay_principal(Decimal("200000.00"), role="MAKER")
    assert ok
    assert model.evaluate_gate().is_satisfied is True
    assert model.was_shocked_and_cured is True

    # 5. Collateral release: blocked if it breaches LTV, permitted when surplus exists
    ok, msg = model.propose_release_collateral("UST-5Y-001")
    assert not ok and "Release blocked" in msg

    model.pledge_collateral(CollateralAsset("CASH-SURPLUS", AssetClass.CASH, "USD", Decimal("3000000.00")))
    ok, _ = model.propose_release_collateral("UST-5Y-001")
    assert ok and "UST-5Y-001" in model.pending_releases
    ok, _ = model.authorize_release_collateral("UST-5Y-001", approved=True, role="CHECKER")
    assert ok and all(a.asset_id != "UST-5Y-001" for a in model.collateral_assets)

    # 6. Audit log and HTML rendering include new journeys
    assert len(model.audit_log) == 4
    checker_html = model.render_html(role="CHECKER", path="/dashboard")
    assert "Audit Trail" in checker_html
    assert "Principal Repayment" in checker_html


def test_lending_server_checker_blocked_from_maker_endpoints(lending_server: str):
    """Checker role receives 403 Forbidden on Maker-only proposal and recall endpoints."""
    for path, body in [
        ("/loan/drawdown/propose", b""),
        ("/loan/drawdown/cancel", b""),
        ("/collateral/propose", b"asset_id=X&asset_class=CASH&market_value=100"),
        ("/collateral/cancel", b"asset_id=X"),
        ("/collateral/release/propose", b"asset_id=UST-5Y-001"),
    ]:
        req = urllib.request.Request(
            f"{lending_server}{path}",
            data=body,
            method="POST",
            headers={"Cookie": "session_role=CHECKER"},
        )
        with pytest.raises(urllib.error.HTTPError) as exc_info:
            urllib.request.urlopen(req)
        assert exc_info.value.code == 403


@pytest.mark.parametrize("bad_amount", [Decimal("0.00"), Decimal("-100.00"), Decimal("2000000.01")])
def test_lending_app_repay_boundary_rejections(bad_amount: Decimal):
    """Parametrized boundary checks ensuring invalid principal repayments are rejected."""
    model = LendingAppModel()
    model.drawdown()
    ok, msg = model.repay_principal(bad_amount, role="MAKER")
    assert ok is False
    assert "Repayment amount must be between" in msg
    assert model.loan_state.nominal_value == Decimal("2000000.00")


