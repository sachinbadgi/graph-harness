# Design Specification: Maker-Checker Dual Control & Role-Based Workspaces

**Date**: 2026-11-22  
**Status**: Approved  
**Framework**: SYMPHONY-SVTS  
**Scope**: Maker-Checker Governance (Four-Eyes Principle / Dual Authorization), BIAN `CorporateLoan` & `CollateralAllocationManagement`, FINOS CDM Invariants, Session Authentication, and Live Playwright E2E Verification.

---

## 1. Executive Summary

This design specification introduces institutional **Maker-Checker Governance (Dual Authorization / Four-Eyes Principle)** to the commercial lending sample application and SYMPHONY-SVTS requirements knowledge graph.

It addresses key enterprise banking realities:
1. **Institutional Governance**: Operations are divided between initiators (**Maker / Lending Operations**) and authorizers (**Checker / Risk Officer**). No single actor can unilaterally pledge unverified collateral or disburse corporate loan facilities.
2. **Standard Alignment**: Implements the separation between `Initiate` / `Capture` / `Request` operations and `Control` / `Exchange` / `Authorize` operations specified in BIAN `CorporateLoan`, `CollateralAssetAdministration`, and `CollateralAllocationManagement`.
3. **Framework Topology Verification**: Evaluates multi-actor sequential flows (2p), convergence gates (2i), and access control security barriers ($\pi$) via Playwright ARIA tree assertions.

---

## 2. Standards Grounding & Role Architecture

### 2.1 The Standard Personas
* **`MAKER` (`user_id: "maker_sarah"`, `display_name: "Sarah Chen (Lending Operations)"`)**:
  - BIAN Roles: Loan Initiator, Collateral Administrator.
  - Permissions: Submit loan drawdown proposals, submit new collateral asset allocations.
  - Prohibitions: Cannot approve or authorize their own proposals.
* **`CHECKER` (`user_id: "checker_marcus"`, `display_name: "Marcus Vance (Credit Risk Officer)"`)**:
  - BIAN Roles: Loan Controller, Collateral Allocation Manager, Risk Approver.
  - Permissions: Authorize or reject pending loan disbursements, approve or decline candidate collateral allocations, execute mark-to-market valuations and market stress tests.

### 2.2 Dual-Control Lifecycles
1. **Collateral Allocation (`CollateralAllocationManagement`)**:
   - `PROPOSED` (Maker submits asset $\to$ status `PENDING_VERIFICATION`). Does not inflate active net collateral.
   - `ACTIVE_ALLOCATED` (Checker evaluates FINOS CDM eligibility schedule and haircut matrix $\to$ clicks `Approve Allocation` $\to$ joins active portfolio).
   - `REJECTED` (Checker rejects non-compliant or excessive risk collateral with standard reason).
2. **Loan Disbursement (`CorporateLoan` & ACTUS `PAM`)**:
   - `INITIAL` (Notional balance = $0.00).
   - `DRAWDOWN_PROPOSED` (Maker proposes $2M drawdown $\to$ status `PENDING_AUTHORIZATION`).
   - `ACTIVE_PERFORMING` (Checker confirms 2i gate LTV $\le 75.00\% \to$ authorizes $\to$ ACTUS `IED` applied $\to$ nominal balance = $2,000,000.00$).

---

## 3. UI Views, Routes & Session Management

### 3.1 Authentication & Routes
* `GET /login`: Institutional portal with Persona SSO buttons for Maker and Checker.
* `POST /login`: Sets HTTP cookie `session_role=MAKER|CHECKER; Path=/; HttpOnly` and redirects to `/dashboard`.
* `GET /logout`: Clears session cookie and redirects to `/login`.
* `GET /dashboard`: Dynamic workspace rendering Maker or Checker layout based on active role.
* Action Endpoints:
  - `POST /loan/drawdown/propose` (Maker only)
  - `POST /loan/drawdown/authorize` (Checker only)
  - `POST /collateral/propose` (Maker only)
  - `POST /collateral/authorize` (Checker only)
  - `POST /market/shock` (Checker only)
  - `POST /reset` (Shared / Reset demo state)
* `GET /api/state`: Returns structured JSON containing session info, pending queues, active loan, and collateral.

### 3.2 Role-Tailored Dashboard Layouts
* **Maker Workspace**:
  - Portfolio summary cards.
  - Loan drawdown proposal action card.
  - Active collateral table (`ACTIVE_ALLOCATED`) and pending proposal queue (`PENDING_VERIFICATION`).
  - "Pledge New Collateral Asset" submission form.
* **Checker Workspace**:
  - Portfolio summary cards with "Pending Dual-Control Authorizations" badge.
  - **Pending Authorizations Queue**:
    - Drawdown proposals with live 2i covenant evaluation and `[Authorize Disbursement]` / `[Reject]` actions.
    - Candidate collateral proposals with FINOS CDM haircut details and `[Approve Allocation]` / `[Reject]` actions.
  - Collateral holdings inventory with per-asset audit controls.
  - Risk simulator: `[Simulate Market Price Shock (-20%)]`.

---

## 4. Requirements Knowledge Graph Topologies

In `examples/commercial_lending_fullstack_spec.yaml`:
1. **Roles**: `RoleMaker` (`role: MAKER`), `RoleChecker` (`role: CHECKER`).
2. **ViewStates**:
   - `LoginScreen` (`/login`): SSO Persona sign-in options.
   - `MakerDashboardScreen` (`/dashboard`): Proposal submission controls.
   - `CheckerApprovalQueueScreen` (`/dashboard`): Dual authorization actions.
3. **Reasoning Patterns**:
   - **2p Sequential Pattern**: Maker Proposal $\to$ Checker Approval Queue.
   - **2i Convergence Gate**: Checker evaluates Loan Exposure $\cap$ Collateral Net Value $\le 75\%$.
   - **$\pi$ Barrier Pattern**: Maker attempting direct authorization receives HTTP 403 Forbidden.

---

## 5. Automated Verification & Testing Strategy

**Test File**: `tests/test_live_commercial_lending_ui.py`
1. `test_live_unauthenticated_redirect_to_login`: Accessing `/dashboard` redirects to `/login`.
2. `test_live_maker_submits_drawdown_requires_checker_authorization`: Maker logs in, requests drawdown, status transitions to `DRAWDOWN_PROPOSED`, self-authorization is blocked.
3. `test_live_checker_approves_drawdown_and_executes_actus_loan`: Checker logs in, reviews pending queue, authorizes disbursement, ACTUS state transitions to `$2,000,000.00` `ACTIVE PERFORMING`.
4. `test_live_maker_checker_collateral_cure_workflow`: Checker shocks market $\to$ breach alert active. Maker proposes $300k Cash collateral $\to$ pending verification. Checker logs in, approves allocation $\to$ LTV restored to 72.73% compliant, alert dismissed, drawdown unblocked.
5. All live browser tests execute in $< 3.0\text{s}$.
