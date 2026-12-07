# Corporate Facility Management — Dual-Graph Specification Design

**Date:** 2026-12-07  
**Scope:** Requirement & Behavioral Specifications Only (`examples/facility_management/`) — ready for deterministic test generation via `symphony_svts.tooling.cli generate`.  
**Target Future Runtime:** Standalone `facility_app/` (Python HTTP) + `facility_react/` (Vite + React 18 UI) with optional post-approval handoff from `credit_app`.

---

## 1. Domain & Scope

The **Corporate Facility Management** specification models post-credit-approval operations for corporate lending facilities, hierarchical credit limits, and collateral management:

1. **Facility Lifecycle & Credit Handoff:**
   - Intake/handoff from `credit_app` approved credit memos (`POST /facilities/handoff`) or direct facility creation (`POST /facilities/create`) in `PENDING_ACTIVATION`.
   - Checker activation (`POST /facilities/activate`) transitioning `PENDING_ACTIVATION` $\rightarrow$ `ACTIVE`.
   - Operational freeze (`POST /facilities/freeze`: `ACTIVE` $\rightarrow$ `FROZEN`), unfreeze (`POST /facilities/unfreeze`: `FROZEN` $\rightarrow$ `ACTIVE`), and closure (`POST /facilities/close`: `ACTIVE` $\rightarrow$ `CLOSED`, requiring zero drawn balance).

2. **Hierarchical Limit Management:**
   - Three-tier limit hierarchy: **Customer Global Limit** $\rightarrow$ **Facility Limit** $\rightarrow$ **Sub-Limits** (`REVOLVING`, `TERM`, `LC_GUARANTEE`).
   - Enforces $\sum \text{sub-limits} \le \text{facility limit} \le \text{global limit}$.
   - Post-approval servicing: **Drawdown** (`POST /limits/drawdown`), **Repayment** (`POST /limits/repay`), and **Maker-Checker Limit Amendment** (`POST /limits/amend` $\rightarrow$ `POST /limits/amend/approve`).

3. **Collateral & Covenant Engine:**
   - Collateral asset registration (`POST /collateral/register`) with ISDA/FINOS CDM eligibility & haircut calculation.
   - Pledge linking to facilities (`POST /collateral/pledge`) and mark-to-market revaluation (`POST /collateral/revalue`).
   - Real-time LTV and covenant breach detection (`MARGIN_CALL` / `BREACH` when `drawn / haircut_value > max_ltv_covenant`, blocking new drawdowns).
   - Maker-Checker collateral release (`POST /collateral/release/request` $\rightarrow$ `POST /collateral/release/approve`), blocked if release causes an LTV breach.

4. **RBAC & Security:**
   - `MAKER`: initiates handoff/creation, drawdowns, repayments, limit amendment requests, collateral registration/pledge/revaluation/release requests.
   - `CHECKER`: approves/rejects facility activation, limit amendments, and collateral releases; blocked (`403`) on Maker-only endpoints.
   - `ANONYMOUS`: blocked (`401`) on all protected endpoints.

5. **React UI (`facility_react/`):**
   - Single-page console with semantic ARIA landmarks/headings for deterministic Playwright generation:
     - **Facility Management Console** (`heading` level 1) with Role Switcher (`Switch to Maker` / `Switch to Checker`).
     - **Credit Handoff & Facility Lifecycle** (Handoff/Create form, Activate, Freeze, Unfreeze, Close).
     - **Hierarchical Limit Tree & Servicing** (Global Limit, Facility Limit, Sub-Limit allocation, Drawdown, Repayment, Limit Amendment).
     - **Collateral & LTV Monitor** (Register Asset, Pledge to Facility, Revalue Collateral, Request/Approve Release, Margin Call / Covenant Breach banner).

---

## 2. Specification Layout (`examples/facility_management/`)

| File | Purpose |
|---|---|
| `how.yaml` | Structural API graph (`HOW_TYPES`, `Role`, `ApiEndpointState`, `lifecycle`, `BLOCKED_BY` barriers, `ApiCallEdge` transitions) |
| `what.yaml` | API Requirements & Rules (`ServiceDomain`, `ConvergenceGate`, `ContractState`, `Requirement`, `Rule`) + `bindings` with `invariant` assertions & `inputs` |
| `how_ui.yaml` | React UI `ScreenState` nodes (`aria_snapshot`, `form`, `click`, `fill`) |
| `what_ui.yaml` | UI Requirements & Rules bound to `how_ui.yaml` |
| `openapi.json` | OpenAPI 3.0.3 contract matching `how.yaml` endpoints |
| `bian_facility_management.yml` | BIAN Credit Facility / Limit & Collateral Management BOM |
| `cdm_eligible_collateral.json` | FINOS/ISDA CDM eligible collateral & haircut schedule |
| `auth_maker.json`, `auth_checker.json`, `auth_anon.json` | Playwright cookie storage states for `MAKER`, `CHECKER`, `ANONYMOUS` |

---

## 3. Verification Gates

All specs must pass:
- `symphony_svts.tooling.cli lint examples/facility_management` (`OK`, zero `how*.yaml` assertion leakage)
- `symphony_svts.tooling.cli coverage examples/facility_management`:
  - `unbound_whats == []`, `binding_satisfaction == 1.0`
  - `how_node_coverage == 1.0`, `how_edge_coverage == 1.0`
  - `ui_edge_coverage == 1.0`, `ui_depth_coverage == 1.0`
  - `rbac_matrix_coverage == 1.0`, `auth_matrix_coverage == 1.0`, `state_matrix_coverage == 1.0`
- `symphony_svts.tooling.cli generate examples/facility_management --out tests/generated/facility_management`
