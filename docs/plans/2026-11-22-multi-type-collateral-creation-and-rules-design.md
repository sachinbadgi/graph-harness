# Design Specification: Multi-Type Collateral Creation & FINOS CDM Rules

**Date**: 2026-11-22  
**Status**: Approved  
**Framework**: SYMPHONY-SVTS  
**Scope**: Full-Stack Multi-Type Collateral Pledging (`CASH`, `SOVEREIGN_BOND`, `CORPORATE_BOND`, `EQUITY`), FINOS CDM Eligibility Schedules & Haircut Matrices, Dynamic UI ViewStates, and Playwright Verification.  

---

## 1. Executive Summary

This design specification extends the SYMPHONY-SVTS commercial lending verification suite with **Multi-Type Collateral Creation and Rule Enforcement**.

The objective is to showcase and test the core capabilities of the SYMPHONY-SVTS framework:
1. **Multi-Standard Regulatory Modeling**: Seamlessly combining FINOS Common Domain Model (CDM) haircut matrices and eligible collateral schedules with ACTUS debt contract states and BIAN service boundaries.
2. **Framework Barrier Testing**: Validating $\pi$ security barriers that block non-compliant state transitions (e.g., sub-investment grade collateral assets) via formal accessible ARIA tree assertions.
3. **Dynamic Invariant Convergence (2i Gates)**: Demonstrating restorative financial journeys where pledging compliant collateral cures covenant breach deficits and re-enables loan drawdowns.

---

## 2. FINOS CDM Domain Rules & Data Contracts

All collateral types and evaluation rules conform to the FINOS Common Domain Model in `src/symphony_svts/finance/cdm.py`:

### 2.1 Eligible Collateral Schedule (`EligibleCollateralSchedule`)
* **Schedule ID**: `"CRE-LENDING-SCHEDULE-2026"`
* **Allowed Asset Classes**: `CASH`, `SOVEREIGN_BOND`, `CORPORATE_BOND`, `EQUITY`
* **Allowed Currencies**: `USD`, `EUR`, `GBP`
* **Minimum Credit Rating**: `BBB` (ISDA / Basel regulatory standard for investment-grade pledged debt)

### 2.2 Haircut Discount Schedule (`HaircutMatrix`)
* **`CASH`**:
  - Base currency (`USD`): `0.00%` haircut.
  - Cross-currency (`EUR`, `GBP`): `8.00%` haircut.
* **`SOVEREIGN_BOND`**:
  - Tenor $\le 1.0$ year: `0.50%` haircut.
  - Tenor $\le 5.0$ years: `2.00%` haircut.
  - Tenor $> 5.0$ years: `4.00%` haircut.
  - Cross-currency: $+8.00\%$.
* **`CORPORATE_BOND`**:
  - Investment Grade ($\ge$ `BBB`): `6.00%` haircut.
  - Sub-Investment Grade (< `BBB`): Rejected by schedule (violates eligibility).
  - Cross-currency: $+8.00\%$.
* **`EQUITY`**:
  - Main Index Equities: `15.00%` flat haircut.
  - Cross-currency: $+8.00\%$.

---

## 3. Requirements Knowledge Graph: ViewState Topologies

In `examples/commercial_lending_fullstack_spec.yaml`, the UI requirements are extended with formal ViewState screens and transition edges:

### 3.1 New ViewState Nodes
1. **`PledgeCollateralFormScreen`**:
   - Represents the interactive collateral creation form on the cockpit dashboard.
   - Accessible ARIA elements:
     - Heading: `"Pledge New Collateral Asset"` [level=2]
     - Combobox: `"Asset Type"` (`CASH`, `SOVEREIGN_BOND`, `CORPORATE_BOND`, `EQUITY`)
     - Textbox: `"Asset Identifier"`
     - Textbox: `"Market Value ($)"`
     - Combobox: `"Currency"`
     - Textbox: `"Credit Rating"` (for bonds)
     - Textbox: `"Maturity (Years)"` (for sovereign debt)
     - Button: `"Pledge Collateral"`

2. **`CollateralEligibilityRejectionAlertScreen`** (`route: "/?error=ineligible"`):
   - Proves $\pi$ barrier detection in the framework.
   - Role Alert: `"FINOS CDM Invariant Violation: Pledged asset failed eligibility schedule (Reason: Credit rating BB is below required investment grade BBB)"`
   - Preserves existing portfolio net collateral without modification.

3. **`CovenantCuredScreen`** (`route: "/?status=cured"`):
   - Demonstrates 2i convergence restoration:
     1. Initial shock drops net collateral to `$2,450,000.00` (LTV 81.63%, `$216,666.67` shortfall).
     2. Borrower pledges `$300,000.00` Cash (0% haircut).
     3. Total net collateral increases to `$2,750,000.00`.
     4. Current LTV drops to $72.73\% \le 75.00\%$.
     5. Breach alert clears and `"Request $2M Drawdown"` button is unblocked.

### 3.2 Transitions (Edges)
* `LendingCockpitScreen` $\xrightarrow{\text{PLEDGES\_INVALID\_COLLATERAL}}$ `CollateralEligibilityRejectionAlertScreen`
* `CovenantBreachAlertScreen` $\xrightarrow{\text{PLEDGES\_CURATIVE\_COLLATERAL}}$ `CovenantCuredScreen`

---

## 4. Sample App Architecture (`lending_app/app.py`)

### 4.1 In-Memory Model Updates (`LendingAppModel`)
* Holds `schedule: EligibleCollateralSchedule`.
* Maintains `collateral_assets: List[CollateralAsset]`.
* Method `pledge_collateral(asset: CollateralAsset) -> Tuple[bool, str]`:
  - Evaluates `schedule.is_eligible(asset)`.
  - Rejection: Returns `(False, "Credit rating <rating> is below required investment grade BBB")` or currency error.
  - Acceptance: Appends asset to `self.collateral_assets`, evaluates 2i gate, returns `(True, "OK")`.

### 4.2 HTTP Server Endpoints
* `POST /collateral/create`:
  - Parses form submission.
  - On failure: 303 Redirect to `/?error=ineligible&reason=...`
  - On success: 303 Redirect to `/?status=pledged` (or `/?status=cured` if returning from breach).
* `GET /api/state`:
  - Returns expanded `collateral` array with individual asset haircuts, total gross value, blended haircut %, and total net value.

---

## 5. Automated Verification & Testing Strategy

**Test File**: `tests/test_live_commercial_lending_ui.py`

1. **`test_live_pledge_collateral_rejection_on_sub_investment_grade_rating`**:
   - Pledges `CORPORATE_BOND` with credit rating `"BB"`.
   - Asserts accessible alert: `"Credit rating BB is below required investment grade BBB"`.
   - Asserts net collateral value does not increase.
2. **`test_live_pledge_cash_collateral_cures_covenant_breach`**:
   - Shocks market to trigger covenant breach.
   - Pledges `$300,000.00` `CASH` (`USD`).
   - Asserts 0% haircut, net collateral increases to `$2,750,000.00`, LTV drops to `72.73%`.
   - Asserts alert banner clears and drawdown button is re-enabled.
3. **Performance Requirement**: All live browser tests complete in $< 2.5\text{s}$.
