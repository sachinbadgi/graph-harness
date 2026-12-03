"""Live E2E verification of new framework features against lending_app."""

from pathlib import Path
from playwright.sync_api import Playwright, expect

from lending_app.app import create_lending_server
from symphony_svts.codegen import render_skeleton_test
from symphony_svts.plugin import ensure_storage_states
from symphony_svts.schema import DomainSpec
from symphony_svts.solver import TopologyPattern, TopologySkeleton


def test_live_headless_api_endpoint_state_and_xstate_retry_escalation(playwright: Playwright):
    server, port = create_lending_server(port=0)
    base = f"http://127.0.0.1:{port}"
    try:
        # 1. Verify rendered ApiEndpointState code runs headlessly via playwright.request.new_context(base_url=...)
        skel = TopologySkeleton(
            TopologyPattern.ONE_P, "live_api_state", ["ApiState"], set(), {},
            step_nodes=[{"id": "ApiState", "type": "ApiEndpointState", "endpoint": "/api/state", "method": "get", "assert_payload": {"margin_region_state": "HEALTHY"}}],
        )
        code = render_skeleton_test(skel, base_url=base)
        assert "page: Page" not in code
        ns = {"expect": expect}
        exec(compile(code, "<live_api_state>", "exec"), ns)
        ns["test_svts_1p_live_api_state"](playwright)

        # 2. Live HTTP flow: /shock -> /collateral/valuation/retry x2 -> ESCALATED_RISK_REVIEW -> Maker 403 -> Checker 200
        maker_ctx = playwright.request.new_context(base_url=base)
        checker_ctx = playwright.request.new_context(base_url=base)
        try:
            maker_ctx.post("/login", form={"role": "MAKER"})
            checker_ctx.post("/login", form={"role": "CHECKER"})
            maker_ctx.post("/drawdown")
            maker_ctx.post("/shock")

            r1 = maker_ctx.post("/collateral/valuation/retry", form={"oracle_ok": "false"})
            assert r1.json()["margin_region_state"] == "MARGIN_CALL_PENDING"
            r2 = maker_ctx.post("/collateral/valuation/retry", form={"oracle_ok": "false"})
            assert r2.json()["margin_region_state"] == "ESCALATED_RISK_REVIEW"

            # Maker blocked (403)
            r_forbidden = maker_ctx.post("/collateral/valuation/escalate/resolve")
            assert r_forbidden.status == 403

            # Checker resolves (200) -> HEALTHY
            r_ok = checker_ctx.post("/collateral/valuation/escalate/resolve")
            assert r_ok.status == 200
            assert r_ok.json()["margin_region_state"] == "HEALTHY"
        finally:
            maker_ctx.dispose()
            checker_ctx.dispose()
    finally:
        server.shutdown()


def test_live_ensure_storage_states_and_reuse(playwright: Playwright, tmp_path: Path):
    server, port = create_lending_server(port=0)
    base = f"http://127.0.0.1:{port}"
    auth_file = tmp_path / ".auth" / "maker.json"
    try:
        spec = DomainSpec(
            domain="LendingAuth",
            base_url=base,
            nodes=[{
                "id": "RoleMaker",
                "type": "Role",
                "role": "MAKER",
                "storage_state": str(auth_file),
                "login_url": "/login",
                "login_button": "Sign In as Maker (Lending Operations)",
            }],
            edges=[],
        )
        created = ensure_storage_states(spec, playwright)
        assert created == [auth_file] and auth_file.exists()

        # Reuse saved storage_state in a fresh browser context without /login
        browser = playwright.chromium.launch()
        try:
            ctx = browser.new_context(base_url=base, storage_state=str(auth_file))
            page = ctx.new_page()
            page.goto("/dashboard")
            expect(page.locator("body")).to_contain_text("Active Role: Maker")
        finally:
            browser.close()
    finally:
        server.shutdown()
