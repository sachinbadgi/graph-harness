# SYMPHONY-SVTS Typed Dual-Graph Authoring Guide

This guide defines the **typed `How` and `What` schemas**, the **framework scaffolding commands** to generate initial YAML files deterministically, and **prompts/guidelines** for humans or AI agents to populate and refine them until coverage gates pass.

---

## 1. Framework Scaffolding (Start Here)

Generate initial `how.yaml`, `what.yaml`, and IDE JSON Schema directly from the framework before editing by hand:

```bash
# 1. Scaffold starter How graph from OpenAPI
python -m symphony_svts.tooling.cli scaffold openapi.json --out examples/app/how.yaml

# 2. Scaffold starter What graph + BindingModels from How
python -m symphony_svts.tooling.cli scaffold-what examples/app/how.yaml --out examples/app/what.yaml

# 3. Export typed JSON Schema (What/How node types, node IDs, relations, BindingModel)
python -m symphony_svts.tooling.cli schema examples/app --out build/spec-schema.json

# 4. Lint modular specs for conflicts
python -m symphony_svts.tooling.cli lint examples/app

# 5. Measure coverage & pinpoint gaps deterministically (accepts YAML file or modular directory)
python -m symphony_svts.tooling.cli coverage examples/app --report-dir build/reports

# 6. Generate pytest-playwright test files (supports --coverage edge|prime|full and --strict)
python -m symphony_svts.tooling.cli generate examples/app --out tests/generated
```

### Coverage Gate Matrix (Enforced by `cli coverage` & CI)
Every spec directory must reach `1.0` across all six gated deterministic metrics in `compute_dual_coverage` (plus `sod_matrix_coverage`, `boundary_coverage`, `resilience_coverage`, and `temporal_matrix_coverage` when applicable, exported to `svts-report.json` / `svts-report.html` and gated in `.github/workflows/ci.yml`):
- **`binding_satisfaction == 1.0`** (with `unbound_whats == []`): Every `What` node is bound and every `BindingModel` obligation is satisfied.
- **`how_node_coverage == 1.0`** (`uncovered_how_nodes == []`): Every `How` node is exercised.
- **`how_edge_coverage == 1.0`** (`uncovered_how_edges == []`): Every `How` transition is traversed.
- **`rbac_matrix_coverage == 1.0`** (`rbac_gaps == []`): Every `Role × restricted Endpoint` pair is tested (allowed paths + `403` `PI` barriers).
- **`auth_matrix_coverage == 1.0`** (`auth_gaps == []`): Every anonymous role against restricted endpoints is tested.
- **`state_matrix_coverage == 1.0`** (`state_gaps == []`): Every declared `lifecycle` state transition is covered.

---

## 2. Typed Graph Schema Reference

### `How` Graph (`how.yaml`) — Execution & UI/API Mechanics
Only use `HOW_TYPES` in `how.yaml` (zero business rules, requirements, or business assertions—`assert_payload`, `expect_text`, and `expect_alert` on `how*.yaml` nodes are rejected by `symphony-svts lint`):
- **`Role`**: `role`, `login_url`, `login_button`, optional `storage_state`, `post_login_route`
- **`ScreenState` / `ViewState` / `ModalState`**: `route`, optional `click` (button), `click_link` (link), `fill`, `select`, `form`, `press`, `wait_for`, `within` / `within_role`, `expect_url`, `capture_text` (selector or `{selector, first: true}`), `aria_snapshot` (structural heading landmarks for UI observability)
- **`ApiEndpointState` / `Endpoint`**: `endpoint` (required unless `deferred: true`), `method` (`get`|`post`|`put`|`patch`|`delete`|`head`|`options`), optional `data`, `headers` (`Content-Type: application/x-www-form-urlencoded` emits Playwright `form=` payloads), `allowed_roles`, `expect_status`, `capture` (supports dot-path keys), `deferred`
- **`AuthSessionState` / `ExternalService` / `BatchJobState` / `AsyncQueueState`**:
  - `ExternalService`: `intercept_url` or `url` (one required), `status`, `response`, `mode` (`online`|`offline`), optional `local_stub: true` + `method` (routes via `svts_local_stub` for backend-to-backend HTTP instead of `page.route()`; compatible with `api` and `hybrid` channels)
  - `AsyncQueueState`: `poll_endpoint` (required; supports `{captured}` interpolation), `expect_status_text`, optional `timeout_ms` (runs headless `api_only` when paired with API nodes)
- **Edges**:
  - `edge_type: UiActionEdge` (cost `10.0`) or `ApiCallEdge` (cost `1.0`)
  - Every UI edge MUST be observable (`observable_delta`, `invariant`, target `aria_snapshot` heading change, or target `ApiEndpointState`)
  - RBAC negative barriers: `relation: BLOCKED_BY`, `invariant: {expect_alert: ...}` or `{expect_status: 403}`

### `What` Graph (`what.yaml`) — Requirements, Rules & Bindings
Only use `WHAT_TYPES` in `what.yaml`:
- **`Requirement` / `Rule` / `ConvergenceGate` / `ServiceDomain` / `BusinessEntity` / `AlertBarrier` / `ContractState`** (optional PO/BA dashboard fields: `title`, `description`, `story_id`, `feature`)
- Optional rule & data metadata on `What` nodes:
  - `conditions: [cond_a, cond_b]` (MCDC synthesis, `coverage="full"`)
  - `constraint: {min, max, boundary, epsilon}` + `oracle: {expect_status, expect_alert}` (negative boundary tests in `edge`; clamped positive boundaries + malformed `null`/`"   "`/`"__INVALID_NUM__"` negatives in `coverage="full"`)
  - `mastery: external` (requires `seed_endpoint`, `external_service`, or `intercept_url`; `seed_endpoint` is auto-emitted as a pre-test POST call) and `dynamic_schema: {field: uuid|token|timestamp|email|string}` (auto-synthesizes non-colliding `inputs` for bound `How` nodes; `scaffold-what` infers `dynamic_schema` and `factors` from form fields)
- **`bindings` (`BindingModel`)**:
  - `what_id`: ID of a `What` node
  - `how_targets`: List of `How` node IDs that must appear in the selected path
  - `channel`: `ui` | `api` | `hybrid` | `code`
  - `policy`: `any_how` (cost-minimized: picks cheapest channel) | `all_variants` (retains all bound paths; evaluates `how_targets` across the union of selected skeletons, supporting hybrid UI + API targets in one binding)
  - `inputs` *(optional)*: Per-node or flat payload overrides (e.g. `inputs: {How_ApiCheckout: {promo_code: "PROMO10"}}`)
  - `invariant` *(optional)*: `expect_text`, `expect_alert`, `expect_url`, `expect_status`, `assert_payload`

---

## 3. Prompt Templates for AI Agents / Authors

### Prompt A: Populate `how.yaml` from Application Code
> Read the application routes, HTML forms/buttons, and API endpoints. Starting from the scaffolded `how.yaml` (generated by `symphony-svts scaffold`), complete the **How** graph using strictly `HOW_TYPES` (`Role`, `ScreenState`, `ApiEndpointState`).
> Rules:
> 1. Do NOT put business requirements, pricing rules, `WHAT_TYPES`, or business assertions (`assert_payload`, `expect_text`, `expect_alert`) in `how.yaml` (enforced by `symphony-svts lint`).
> 2. Keep `ApiEndpointState` nodes reusable—avoid duplicating endpoints for different input payloads or assertions (those belong in `What` `bindings[].inputs` and `bindings[].invariant`).
> 3. Every UI transition must include `observable_delta` (or distinct `aria_snapshot` headings) so `verify_state_observability` reports 0 silent transitions.
> 4. Declare `allowed_roles` on restricted endpoints and `BLOCKED_BY` edges for unauthorized roles.
> 5. Set `base_url` on `how.yaml` if needed; `merge_specs` preserves `how.yaml`'s `base_url` when `what.yaml` omits it.

### Prompt B: Populate `what.yaml` & Close Gaps Using `coverage` Output
> Read the product requirements and the frozen `how.yaml`. Starting from `symphony-svts scaffold-what`, author `what.yaml` using strictly `WHAT_TYPES` and `bindings`:
> 1. Model each requirement, business rule, and RBAC gate as a distinct `What` node (`Requirement`, `Rule`, `ConvergenceGate`).
> 2. Use `policy: any_how` when any channel suffices (the solver picks the lowest-cost API path) and `policy: all_variants` when both UI and API must be verified.
> 3. Reuse generic `How` nodes by passing scenario-specific payloads in `bindings[].inputs` and assertions in `bindings[].invariant` (`expect_status`, `assert_payload`, `expect_text`, `expect_alert`).
> 4. Run `python -m symphony_svts.tooling.cli coverage <merged.yaml>` and iterate until:
>    - `unbound_whats == []` and `binding_satisfaction == 1.0`
>    - `uncovered_how_nodes == []` (`how_node_coverage == 1.0`)
>    - `uncovered_how_edges == []` (`how_edge_coverage == 1.0`)
>    - `rbac_gaps == []` (`rbac_matrix_coverage == 1.0`)
