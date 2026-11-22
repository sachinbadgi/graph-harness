# Multi-Type Collateral Creation & FINOS CDM Rules Implementation Plan

> **For Antigravity:** REQUIRED SUB-SKILL: Load executing-plans to implement this plan task-by-task.

**Goal:** Implement multi-type collateral creation (`CASH`, `SOVEREIGN_BOND`, `CORPORATE_BOND`, `EQUITY`) with FINOS CDM haircut matrices and eligibility schedule rules across the full-stack spec graph, sample application, and live Playwright E2E verification suite.

**Architecture:** Extend `lending_app/app.py` with an `EligibleCollateralSchedule` and `/collateral/create` endpoint, update the requirements knowledge graph in `examples/commercial_lending_fullstack_spec.yaml` with `CollateralEligibilityRejectionAlertScreen` and `CovenantCuredScreen`, and verify live browser ARIA tree transitions with Playwright.

**Tech Stack:** Python 3.11+, standard library `http.server`, `pytest`, `pytest-playwright`, `symphony_svts.finance.cdm`.

---

### Task 1: Extend Full-Stack Spec with Collateral Creation & Rejection ViewStates

**Files:**
- Modify: `examples/commercial_lending_fullstack_spec.yaml`
- Modify: `tests/test_commercial_lending_spec.py`

**Step 1: Write the failing test**
Add tests in `tests/test_commercial_lending_spec.py` asserting:
- `PledgeCollateralFormScreen`, `CollateralEligibilityRejectionAlertScreen`, and `CovenantCuredScreen` exist in spec nodes.
- Graph edges connect `LendingCockpitScreen` $\xrightarrow{\text{PLEDGES\_INVALID\_COLLATERAL}}$ `CollateralEligibilityRejectionAlertScreen`.
- Graph edges connect `CovenantBreachAlertScreen` $\xrightarrow{\text{PLEDGES\_CURATIVE\_COLLATERAL}}$ `CovenantCuredScreen`.

**Step 2: Run test to verify it fails**
Run: `.venv/bin/pytest tests/test_commercial_lending_spec.py -k "test_commercial_lending_collateral_creation_spec" -v`  
Expected: FAIL (Test not found or assertion failed)

**Step 3: Write minimal implementation**
Update `examples/commercial_lending_fullstack_spec.yaml` with the new ViewState nodes and transition edges.

**Step 4: Run test to verify it passes**
Run: `.venv/bin/pytest tests/test_commercial_lending_spec.py -v`  
Expected: PASS

**Step 5: Commit**
`git add examples/commercial_lending_fullstack_spec.yaml tests/test_commercial_lending_spec.py && git commit -m "feat(spec): add multi-type collateral creation and rejection ViewStates to full-stack spec"`

---

### Task 2: Multi-Type Collateral Domain Model & Eligibility Rules

**Files:**
- Modify: `lending_app/app.py`
- Modify: `tests/test_lending_app_server.py`

**Step 1: Write the failing test**
Add unit and server tests in `tests/test_lending_app_server.py` verifying:
- `model.pledge_collateral(...)` accepts valid `CASH`, `CORPORATE_BOND` (rating $\ge$ BBB), `SOVEREIGN_BOND`, and `EQUITY`.
- FINOS CDM haircuts are applied correctly: 0% USD cash, 6% BBB corporate bond, 2% 5-yr sovereign bond, 15% equity.
- Rejection of sub-investment grade bond (e.g. rating `"BB"`) by `EligibleCollateralSchedule` returning `(False, "Credit rating BB is below required investment grade BBB")`.
- `POST /collateral/create` successfully adds valid asset and redirects to `/?status=pledged` (or `/?status=cured`).
- `POST /collateral/create` rejects ineligible asset and redirects to `/?error=ineligible`.

**Step 2: Run test to verify it fails**
Run: `.venv/bin/pytest tests/test_lending_app_server.py -k "test_lending_app_pledge_collateral" -v`  
Expected: FAIL (`AttributeError: 'LendingAppModel' object has no attribute 'pledge_collateral'`)

**Step 3: Write minimal implementation**
Implement `pledge_collateral` in `LendingAppModel`, wire `EligibleCollateralSchedule(min_credit_rating="BBB", allowed_currencies={"USD", "EUR", "GBP"})`, and handle `POST /collateral/create` in `LendingAppHandler`.

**Step 4: Run test to verify it passes**
Run: `BypassSandbox=true .venv/bin/pytest tests/test_lending_app_server.py -v`  
Expected: PASS

**Step 5: Commit**
`git add lending_app/app.py tests/test_lending_app_server.py && git commit -m "feat(app): implement multi-type collateral pledging with FINOS CDM eligibility rules"`

---

### Task 3: Interactive UI Dynamic Form & Live Playwright Verification

**Files:**
- Modify: `lending_app/app.py`
- Modify: `tests/test_live_commercial_lending_ui.py`

**Step 1: Write the failing test**
In `tests/test_live_commercial_lending_ui.py`, add:
- `test_live_pledge_collateral_rejection_on_sub_investment_grade_rating`:
  Fills `"Pledge New Collateral Asset"` form with Corporate Bond rating `"BB"`, submits, and asserts accessible error banner `to_match_aria_snapshot`.
- `test_live_pledge_cash_collateral_cures_covenant_breach`:
  Triggers market shock, pledges `$300,000.00` Cash, verifies 0% haircut, net collateral rises to `$2,750,000.00`, LTV drops to `72.73%`, alert clears, and `"Request $2M Drawdown"` button re-enables.

**Step 2: Run test to verify it fails**
Run: `BypassSandbox=true .venv/bin/pytest tests/test_live_commercial_lending_ui.py -k "test_live_pledge" -v`  
Expected: FAIL (Elements or handlers missing)

**Step 3: Complete UI implementation in `lending_app/app.py`**
Add the accessible HTML form and alert banner in `render_html()`.

**Step 4: Run test to verify it passes**
Run: `BypassSandbox=true .venv/bin/pytest tests/test_live_commercial_lending_ui.py -v`  
Expected: PASS (All browser tests pass in $< 2.5\text{s}$)

**Step 5: Commit**
`git add lending_app/app.py tests/test_live_commercial_lending_ui.py && git commit -m "test(e2e): verify live multi-type collateral creation and breach curing with Playwright"`
