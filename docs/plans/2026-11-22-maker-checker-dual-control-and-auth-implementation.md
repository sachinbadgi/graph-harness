# Maker-Checker Dual Control & Role-Based Workspaces Implementation Plan

> **For Antigravity:** REQUIRED SUB-SKILL: Load executing-plans to implement this plan task-by-task.

**Goal:** Implement institutional Maker-Checker governance (Four-Eyes Principle), session-based authentication, and role-tailored workspaces across the SYMPHONY-SVTS full-stack spec, sample app server, and Playwright verification suite.

**Architecture:** Extend `lending_app/app.py` with session cookies (`session_role=MAKER|CHECKER`), dual-control pending proposal queues for loan drawdowns and candidate collateral, role-specific UI workspaces, and verify multi-actor 2p, 2i, and $\pi$ access barrier topologies with Playwright ARIA snapshots.

**Tech Stack:** Python 3.11+, standard library `http.server`, `pytest`, `pytest-playwright`, `symphony_svts.finance`.

---

### Task 1: Full-Stack Spec Knowledge Graph with Maker-Checker Roles and Dual-Control Topologies

**Files:**
- Modify: `examples/commercial_lending_fullstack_spec.yaml`
- Modify: `tests/test_commercial_lending_spec.py`

**Step 1: Write the failing test**
In `tests/test_commercial_lending_spec.py`, add tests asserting:
- Roles exist: `RoleMaker` (`role: MAKER`), `RoleChecker` (`role: CHECKER`).
- ViewState screens exist:
  * `LoginScreen` (`route: "/login"`) with SSO persona sign-in options.
  * `MakerDashboardScreen` (`route: "/dashboard"`).
  * `CheckerApprovalQueueScreen` (`route: "/dashboard"`).
- UI transition edges exist:
  * `RoleMaker` $\to$ `MakerDashboardScreen`
  * `RoleChecker` $\to$ `CheckerApprovalQueueScreen`
  * `MakerDashboardScreen` $\xrightarrow{\text{SUBMITS\_PROPOSAL}}$ `CheckerApprovalQueueScreen`

**Step 2: Run test to verify it fails**
Run: `.venv/bin/pytest tests/test_commercial_lending_spec.py -k "test_commercial_lending_maker_checker_spec" -v`  
Expected: FAIL (Screens or roles not found)

**Step 3: Minimal implementation**
Update `examples/commercial_lending_fullstack_spec.yaml` with the new roles, ViewState nodes, and dual-control transition edges.

**Step 4: Run test to verify it passes**
Run: `.venv/bin/pytest tests/test_commercial_lending_spec.py -v`  
Expected: PASS

**Step 5: Commit**
`git add examples/commercial_lending_fullstack_spec.yaml tests/test_commercial_lending_spec.py && git commit -m "feat(spec): add maker-checker roles and dual-control topologies to full-stack spec"`

---

### Task 2: Maker-Checker Dual-Control Domain Model & Session Authentication

**Files:**
- Modify: `lending_app/app.py`
- Modify: `tests/test_lending_app_server.py`

**Step 1: Write the failing test**
In `tests/test_lending_app_server.py`, add tests verifying:
- Unauthenticated requests to `/dashboard` receive 303 Redirect to `/login`.
- `POST /login` with `role=MAKER` sets cookie `session_role=MAKER` and redirects to `/dashboard`.
- `POST /login` with `role=CHECKER` sets cookie `session_role=CHECKER` and redirects to `/dashboard`.
- `model.propose_drawdown()` sets `loan_status = "DRAWDOWN_PROPOSED"`, nominal balance remains `$0.00`.
- Maker attempting to call `authorize_drawdown()` is rejected with `PermissionError`.
- `model.authorize_drawdown()` by Checker verifies 2i LTV gate, applies ACTUS `IED`, and updates nominal balance to `$2,000,000.00`.
- `model.propose_collateral()` records asset in `pending_collateral` with status `PROPOSED`, does not increase active net collateral.
- `model.authorize_collateral(asset_id, approved=True)` by Checker verifies FINOS CDM schedule and adds asset to active portfolio, updating net collateral.

**Step 2: Run test to verify it fails**
Run: `.venv/bin/pytest tests/test_lending_app_server.py -k "maker_checker" -v`  
Expected: FAIL (`AttributeError` or missing routes)

**Step 3: Minimal implementation**
In `lending_app/app.py`:
- Add session parsing and cookie handling for `session_role` in `LendingAppHandler`.
- Add `/login`, `/logout`, `/loan/drawdown/propose`, `/loan/drawdown/authorize`, `/collateral/propose`, `/collateral/authorize`.
- Implement pending queues in `LendingAppModel` with dual-control state transitions.

**Step 4: Run test to verify it passes**
Run: `BypassSandbox=true .venv/bin/pytest tests/test_lending_app_server.py -v`  
Expected: PASS

**Step 5: Commit**
`git add lending_app/app.py tests/test_lending_app_server.py && git commit -m "feat(app): implement maker-checker dual-control model and session authentication"`

---

### Task 3: Role-Tailored Workspaces & Live Playwright E2E Dual-Control Verification Suite

**Files:**
- Modify: `lending_app/app.py`
- Modify: `tests/test_live_commercial_lending_ui.py`

**Step 1: Write the failing test**
In `tests/test_live_commercial_lending_ui.py`, add live Playwright tests:
- `test_live_unauthenticated_redirect_to_login`: Accessing `/` or `/dashboard` redirects to `/login`.
- `test_live_maker_submits_drawdown_requires_checker_authorization`:
  * Logs in via `/login` as Maker.
  * Asserts Maker dashboard shows "Active Role: Maker".
  * Submits drawdown proposal $\to$ verifies status is "Drawdown Pending Checker Authorization".
  * Asserts Maker cannot authorize drawdown.
- `test_live_checker_approves_drawdown_and_executes_actus_loan`:
  * Logs in as Checker.
  * Reviews Pending Authorizations queue $\to$ clicks "Authorize Disbursement".
  * Asserts ACTUS loan nominal balance becomes `$2,000,000.00` with `ACTIVE PERFORMING` status.
- `test_live_maker_checker_collateral_cure_workflow`:
  * Checker shocks market $\to$ breach alert active.
  * Maker logs in $\to$ submits `$300,000.00` Cash proposal $\to$ marked as Pending Verification.
  * Checker logs in $\to$ reviews candidate Cash collateral with 0% CDM haircut $\to$ clicks "Approve Allocation".
  * Net collateral rises to `$2,750,000.00`, LTV drops to 72.73% compliant, breach clears, and drawdown re-enables!

**Step 2: Run test to verify it fails**
Run: `BypassSandbox=true .venv/bin/pytest tests/test_live_commercial_lending_ui.py -k "test_live_maker_checker" -v`  
Expected: FAIL

**Step 3: Complete UI implementation in `lending_app/app.py`**
- Implement `/login` page with persona buttons.
- Implement role-specific views in `render_html()`: Maker view with proposal forms, Checker view with dual-control authorization tables.

**Step 4: Run test to verify it passes**
Run: `BypassSandbox=true .venv/bin/pytest tests/test_live_commercial_lending_ui.py -v`  
Expected: PASS (All browser tests pass in $< 3.5\text{s}$)

**Step 5: Commit**
`git add lending_app/app.py tests/test_live_commercial_lending_ui.py && git commit -m "test(e2e): verify live maker-checker dual-control workflows with Playwright"`
