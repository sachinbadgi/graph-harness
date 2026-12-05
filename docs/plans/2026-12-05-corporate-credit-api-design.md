# API-Only Corporate Credit Application Experiment — Design

**Date:** 2026-12-05
**Status:** Approved

## Goal
Build a standalone corporate credit application experiment (`examples/corporate_credit/` + `credit_app/app.py`) using the framework's finance domain layer (`src/symphony_svts/finance/`), strictly via specification-first and TDD, with **zero UI specification** (`ScreenState`/`ViewState`) to prove the API backend is fully functional end-to-end.

## Isolation Constraint
Do not modify `lending_app/app.py` or `examples/commercial_lending/`. All spec files, backend code, and generated tests for this experiment live in their own directories.

## Architecture
1. **Specifications (`examples/corporate_credit/`):**
   - `how.yaml`: Pure API-only `How` graph (`ApiEndpointState` and `Role` nodes, `ApiCallEdge` transitions, `allowed_roles` RBAC barriers, `/reset`, `/openapi.json`, `/api/state`, `/login`, `/credit/*`). Zero UI nodes.
   - `what.yaml`: Domain `What` graph modeling:
     - **BIAN (`ServiceDomain`):** Corporate credit application intake and underwriting.
     - **FINOS CDM (`ConvergenceGate`):** Collateral eligibility and haircut evaluation (`CdmCollateralEvaluator`, `HaircutMatrix`) gating approval.
     - **ACTUS (`ContractState`):** Facility activation (`ActusPAM`) upon approval.
2. **Backend (`credit_app/app.py`):**
   - Zero-dependency Python `http.server` exposing JSON API endpoints only (no HTML/UI routes), wired to `symphony_svts.finance`.
3. **Spec-First TDD Loop:**
   - **Red:** Author `how.yaml` + `what.yaml`, pass `lint` and `1.0` across all 4 coverage gates, run `generate` to emit deterministic E2E tests in `tests/generated/`, and confirm they fail before `credit_app/app.py` is implemented.
   - **Green:** Implement `credit_app/app.py` until all generated happy-path, ineligible-collateral, and Maker-Checker `403` RBAC journeys pass.
   - **Verify:** Run generated E2E tests and framework architecture suites (`tests/test_architecture.py`, `tests/test_finance_architecture.py`, `tests/test_dual_graph_optimization.py`).
