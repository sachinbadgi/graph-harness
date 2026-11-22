# Commercial Lending UI & Sample App Implementation Plan

> **For Antigravity:** REQUIRED SUB-SKILL: Load executing-plans to implement this plan task-by-task.

**Goal:** Implement the `lending_app/` zero-dependency sample web application, define full-stack UI requirements in `examples/commercial_lending_fullstack_spec.yaml`, and verify interactive E2E flows with Playwright ARIA tree assertions.

**Architecture:** A lightweight `http.server` web app in `lending_app/app.py` coordinating `ActusPAM` loan contracts, FINOS CDM collateral valuations, and BIAN LTV covenant gates, verified by Playwright tests in `tests/test_live_commercial_lending_ui.py`.

**Tech Stack:** Python 3.11+, `http.server`, `pytest`, `pytest-playwright`, `symphony_svts.finance`.

---

### Task 1: Full-Stack Requirements Graph with UI ViewStates

**Files:**
- Create: `examples/commercial_lending_fullstack_spec.yaml`
- Create: `tests/test_commercial_lending_spec.py`

**Step 1: Write the failing test**
Write a test in `tests/test_commercial_lending_spec.py` that loads `examples/commercial_lending_fullstack_spec.yaml`, validates that all `ViewState` nodes have valid `aria_snapshot` properties, and checks that UI action edges connect `LendingCockpitScreen` $\to$ `DisbursedLoanScreen` $\to$ `CovenantBreachAlertScreen`.

**Step 2: Run test to verify it fails**
Run: `.venv/bin/pytest tests/test_commercial_lending_spec.py -v`  
Expected: FAIL (File missing)

**Step 3: Write minimal implementation**
Create `examples/commercial_lending_fullstack_spec.yaml` with the complete node/edge definitions and ARIA tree snapshots.

**Step 4: Run test to verify it passes**
Run: `.venv/bin/pytest tests/test_commercial_lending_spec.py -v`  
Expected: PASS

**Step 5: Commit**
`git add examples/commercial_lending_fullstack_spec.yaml tests/test_commercial_lending_spec.py && git commit -m "feat(spec): add full-stack commercial lending spec with ViewState ARIA trees"`

---

### Task 2: Zero-Dependency Sample App (`lending_app/app.py`)

**Files:**
- Create: `lending_app/__init__.py`
- Create: `lending_app/app.py`
- Create: `tests/test_lending_app_server.py`

**Step 1: Write the failing test**
Write tests in `tests/test_lending_app_server.py` verifying:
- Server startup via `create_lending_server()`.
- `GET /` returns semantic HTML containing expected headings and buttons.
- `POST /drawdown` triggers ACTUS IED and updates nominal balance.
- `POST /shock` reduces collateral and updates covenant state.
- `GET /api/state` returns structured JSON.

**Step 2: Run test to verify it fails**
Run: `.venv/bin/pytest tests/test_lending_app_server.py -v`  
Expected: FAIL (`ModuleNotFoundError: No module named 'lending_app'`)

**Step 3: Write minimal implementation**
Implement `lending_app/app.py` using `http.server.HTTPServer` and `BaseHTTPRequestHandler`, managing in-memory state backed by `ActusPAM`, `CollateralAsset`, and `FinancialInvariantComposer`.

**Step 4: Run test to verify it passes**
Run: `.venv/bin/pytest tests/test_lending_app_server.py -v`  
Expected: PASS

**Step 5: Commit**
`git add lending_app/ tests/test_lending_app_server.py && git commit -m "feat(app): implement zero-dependency lending_app server"`

---

### Task 3: Live Playwright E2E UI Verification Suite

**Files:**
- Create: `tests/test_live_commercial_lending_ui.py`

**Step 1: Write the failing test**
Write live Playwright tests:
- `test_live_lending_dashboard_aria_snapshot`: Verifies initial cockpit ARIA tree (`to_match_aria_snapshot`).
- `test_live_drawdown_click_updates_actus_loan_state`: Clicks `"Request $2M Drawdown"`, verifies balance becomes `$2,000,000.00`.
- `test_live_market_shock_triggers_covenant_breach_alert`: Clicks `"Simulate Market Price Shock (-20%)"`, verifies alert banner and disabled drawdown button.

**Step 2: Run test to verify it fails**
Run: `.venv/bin/pytest tests/test_live_commercial_lending_ui.py -v`  
Expected: FAIL (File missing)

**Step 3: Wire implementation and test fixture**
Provide the test implementation using the `live_lending_server` fixture.

**Step 4: Run test to verify it passes**
Run: `.venv/bin/pytest tests/test_live_commercial_lending_ui.py -v`  
Expected: PASS (All browser tests pass in `< 2.5s`)

**Step 5: Commit**
`git add tests/test_live_commercial_lending_ui.py && git commit -m "test(e2e): add live Playwright ARIA snapshot verification for commercial lending app"`
