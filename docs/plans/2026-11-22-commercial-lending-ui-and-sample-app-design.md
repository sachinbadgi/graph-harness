# Design Specification: Commercial Lending UI Requirements & Sample Application

**Date**: 2026-11-22  
**Status**: Approved  
**Framework**: SYMPHONY-SVTS  
**Scope**: Full-Stack UI Requirements (`ViewState` ARIA Trees), `lending_app/`, and Live Playwright E2E Verification  

---

## 1. Executive Summary

This design specification establishes the full-stack integration of the **Financial Services Layer** (`symphony_svts.finance`) with a live semantic user interface.

It addresses two key architectural milestones:
1. **Adding UI Requirements to the Knowledge Graph**: Elevating UI screens into formal `ViewState` nodes containing W3C Accessibility Trees (`aria_snapshot`), which are verified by Playwright via `to_match_aria_snapshot`.
2. **Building a Zero-Dependency Sample App (`lending_app/`)**: Implementing a runnable, interactive web application using Python's standard library `http.server` that integrates BIAN service boundaries, ACTUS loan calculations, and FINOS CDM haircut valuations in real time.

---

## 2. Requirements Knowledge Graph: UI & ViewState Topologies

In `examples/commercial_lending_fullstack_spec.yaml`, the UI requirements are modeled as `type: ViewState` nodes:

### 2.1 Nodes
* **`LendingCockpitScreen`** (`route: "/"`):
  - Heading: `"Commercial Lending & Collateral Cockpit"` [level=1]
  - Heading: `"Corporate Loan Facility"` [level=2] with Notional Limit, Interest Rate, and Outstanding Balance.
  - Button: `"Request $2M Drawdown"`
  - Heading: `"Pledged Collateral Assets"` [level=2] with Net Collateral Value, Current LTV, and Covenant Threshold.
  - Button: `"Simulate Market Price Shock (-20%)"`
* **`DisbursedLoanScreen`** (`route: "/?status=disbursed"`):
  - Outstanding Balance updated to `$2,000,000.00`.
  - Status updated to `"ACTIVE PERFORMING"`.
* **`CovenantBreachAlertScreen`** (`route: "/?status=shocked"`):
  - Role Alert: `"Margin Call Deficit: Pledged collateral LTV (81.63%) exceeds 75.00% covenant! Shortfall: $216,666.67"`
  - Drawdown button disabled to enforce the $pi$ security barrier.

### 2.2 Transitions (Edges)
* `LendingCockpitScreen` $\xrightarrow{\text{CLICKS\_DRAWDOWN}}$ `DisbursedLoanScreen`
* `DisbursedLoanScreen` $\xrightarrow{\text{CLICKS\_MARKET\_SHOCK}}$ `CovenantBreachAlertScreen`

---

## 3. Sample Application Architecture (`lending_app/`)

```
                             USER / PLAYWRIGHT BROWSER
                                        │
                         ┌──────────────┴──────────────┐
                         ▼                             ▼
                  [GET / (HTML UI)]             [POST /api/*]
                         │                             │
                         └──────────────┬──────────────┘
                                        │
                                        ▼
                            lending_app/app.py
                      (In-Memory State Coordinator)
                                        │
        ┌───────────────────────────────┼───────────────────────────────┐
        ▼                               ▼                               ▼
symphony_svts.finance.actus     symphony_svts.finance.cdm     symphony_svts.finance.dispatcher
   (ActusPAM State: $2M)         (Pledged Collateral: $3M)      (2i LTV Gate: 68.03% vs 75%)
```

### 3.1 Components
* **`lending_app/app.py`**:
  - Zero third-party web frameworks (built on `http.server.HTTPServer` & `BaseHTTPRequestHandler`).
  - Holds in-memory instances of `ActusPAM`, `CollateralAsset`, and `FinancialInvariantComposer`.
  - Renders semantic, accessible HTML templates matching the ARIA snapshot expectations.
* **Endpoints**:
  - `GET /`: Renders current dashboard state.
  - `POST /drawdown`: Evaluates 2i gate, applies ACTUS `IED` event, updates nominal balance to $2,000,000.00.
  - `POST /shock`: Reduces collateral market value from $3M to $2.5M, triggers covenant breach alert.
  - `POST /reset`: Resets state back to initial baseline.
  - `GET /api/state`: Returns JSON state for programmatic verification.
* **Server Runner**:
  - `create_lending_server(port=0)`: Launches server in background daemon thread on an ephemeral port.

---

## 4. Verification & Testing Strategy

**Test File**: `tests/test_live_commercial_lending_ui.py`

1. **`test_live_lending_dashboard_initial_aria_snapshot`**:
   - Matches body against initial W3C accessibility tree.
   - Confirms balance = $0.00, net collateral = $2,940,000.00, LTV = 68.03%.
2. **`test_live_drawdown_click_updates_actus_loan_state`**:
   - Clicks `"Request $2M Drawdown"`.
   - Verifies updated ARIA tree (Balance = $2,000,000.00).
   - Queries `/api/state` to verify ACTUS nominal balance.
3. **`test_live_market_shock_triggers_covenant_breach_alert`**:
   - Clicks `"Simulate Market Price Shock (-20%)"`.
   - Verifies role alert contains `"Margin Call Deficit"` and drawdown button is disabled.
   - Verifies shortfall calculation matches exact analytical Decimal value (`$216,666.67`).

**Performance Target**: All live browser tests complete in `< 2.5s`.
