# Post-Approval Facility, Limit & Collateral Management Implementation Plan

> **For Antigravity:** REQUIRED SUB-SKILL: Load executing-plans to implement this plan task-by-task.

**Goal:** Enhance `lending_app` and `examples/commercial_lending` to support post-approval multi-facility limit management (Term Loan + Revolving Credit Facility) and post-approval collateral management (mark-to-market revaluation, atomic substitution, and freeze/cure lifecycle) while maintaining 100% deterministic dual-graph coverage and full backward compatibility.

**Architecture:**
- Reuse `ActusCLM` / `ClmState` from `src/symphony_svts/finance/actus.py` for `FAC-RCF-01` (`$3,000,000`, revolving) alongside `ActusPAM` (`CORP-LOAN-CRE-2026` / `FAC-TERM-01`, `$2,000,000`, non-revolving). Keep `src/symphony_svts/finance/` untouched to respect the `< 985` LOC budget in `tests/test_architecture.py`.
- Keep all multi-facility orchestration, `threading.RLock()` concurrency safety, Maker-Checker limit amendments, manual/auto freeze, mark-to-market revaluation, and atomic collateral substitution inside `lending_app/app.py`.
- Parameterize existing `/loan/drawdown/*` and `/loan/repay` routes with optional `facility_id` (defaulting to `FAC-TERM-01`) and `amount` so existing tests remain 100% compatible, and add only the genuinely new post-approval routes.

**Tech Stack:** Python 3 standard library `http.server`, `symphony_svts.finance` (`ActusPAM`, `ActusCLM`, `EligibleCollateralSchedule`, `FinancialInvariantComposer`), `symphony_svts.tooling.cli` (`lint`, `coverage`, `generate`), Playwright + pytest.

---

### Task 1: Multi-Facility & Post-Approval Domain Model (`lending_app/app.py`)
- Add `threading.RLock()` to `LendingAppModel`.
- Model `FAC-TERM-01` (wrapping `self.loan` / `self.loan_state`, `revolving=False`, tracking `cumulative_drawn` so repayments reduce `utilized` without restoring `available_headroom`) and `FAC-RCF-01` (backed by `ActusCLM` + `ClmState`, `revolving=True`, where repayments restore `undrawn_limit`).
- Aggregate exposure across both facilities in `evaluate_gate()` against the shared CDM collateral pool (`max_ltv_covenant = 0.75`).
- Implement `effective_frozen(facility_id) = manual_frozen or (margin_region_state != "HEALTHY")`. Ensure cure actions (`repay`, `collateral/propose|authorize`, LTV-improving `substitute`) are never blocked by freeze and restore `margin_region_state = "HEALTHY"` when `gate.is_satisfied` becomes `True`.
- Add Maker-Checker `propose_limit_amendment` / `authorize_limit_amendment` (`new_limit >= utilized + pending_drawdowns`), Checker-only `set_facility_freeze(frozen=True|False)` (unfreeze blocked if `margin_region_state != "HEALTHY"` or LTV > 75%), `revalue_collateral(asset_id, new_market_value)` (updates `margin_region_state` on LTV breach), and atomic `propose_collateral_substitution` / `authorize_collateral_substitution` (validates CDM eligibility -> `422`, post-swap LTV -> `409`).
- Expose `facilities`, `pending_limit_amendments`, and `pending_substitutions` in `get_state()`.

### Task 2: HTTP Routes & Cockpit UI (`lending_app/app.py`)
- Parameterize `/loan/drawdown/propose`, `/loan/drawdown/authorize`, `/loan/drawdown/cancel`, `/loan/repay` with optional `facility_id` and `amount` (preserving existing defaults and redirects).
- Add routes:
  - `POST /facility/limit/amend/propose` (`MAKER` only)
  - `POST /facility/limit/amend/authorize` (`CHECKER` only)
  - `POST /facility/freeze` (`CHECKER` only)
  - `POST /facility/unfreeze` (`CHECKER` only)
  - `POST /collateral/revalue` (`MAKER` or `CHECKER`)
  - `POST /collateral/substitute/propose` (`MAKER` only)
  - `POST /collateral/substitute/authorize` (`CHECKER` only)
- Render `"Facility & Limit Management"` and `"Collateral Substitution & Mark-to-Market"` panels on `/dashboard` with accessible labels and forms.

### Task 3: Dual-Graph Specs (`examples/commercial_lending/`)
- Update `openapi.json`, `how.yaml` (strictly structural, `lifecycle` states/transitions, RBAC `allowed_roles`, negative `pi` barriers), and `what.yaml` (`Rule` boundary checks and `bindings[].invariant` assertions).

### Task 4: Deterministic Verification
- Run `cli lint examples/commercial_lending`, `cli coverage examples/commercial_lending --openapi examples/commercial_lending/openapi.json` (1.0 across all 11 metrics), `cli generate`, live Playwright E2E against `lending_app`, and `pytest tests/test_architecture.py tests/test_finance_architecture.py`.
