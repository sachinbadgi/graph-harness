# Claude Code Instructions: UX Design, Standards & Playwright Design Taste

Use this document alongside [CLAUDE_CODE_RECREATION_INSTRUCTIONS.md](./CLAUDE_CODE_RECREATION_INSTRUCTIONS.md) when recreating SYMPHONY-SVTS in a new repository. It specifies how **UX architecture**, **W3C/OMG standards**, **zero-flake semantic Playwright generation**, and **UI observability/parity gates** work together so generated UIs and Playwright tests reflect disciplined design taste.

---

## 1. UX Design Philosophy & Non-Negotiable Principles

1. **Standards-Driven UI, Not Ad-Hoc Markup**: Every screen, form control, and user flow is grounded in **OMG IFML 1.0** (`standards/ifml/ifml_patterns.yaml`) for macro interaction structure and **W3C MBUI + WAI-ARIA APG + ISO 9241-210** (`standards/ifml/mbui_controls.yaml`) for concrete control selection and accessibility roles.
2. **Zero-Flake Semantic Locators Only** (enforced by `test_zero_flake_semantic_locators_invariant`):
   - `behavior.py` must emit **only** semantic Playwright locators (`get_by_role`, `get_by_label`, `to_match_aria_snapshot`, `to_contain_text`, `to_have_url`, and scoped `get_by_role(...).filter(has_text=...)`).
   - Never emit brittle CSS `#id` selectors or XPath `//` selectors in default `ViewState` / `ScreenState` / `ModalState` codegen.
3. **Chow's FSM Output Law (`verify_state_observability`)**: Every UI transition in `how.yaml` must produce a verifiable observable delta—no silent transitions.
4. **Separation of Structure (`How`) and Oracles (`What`)**:
   - `how*.yaml` `ScreenState` / `ViewState` / `ModalState` nodes hold **structural** UX mechanics (`route`, `form`, `click`, `click_link`, `click_tab`, `within`/`within_role`, `aria_snapshot` heading landmarks) and **never** embed business oracles (`expect_text`, `expect_alert`, `assert_payload`).
   - `what*.yaml` `bindings[].invariant` and `bindings[].inputs` hold business assertions and scenario-specific form inputs.

---

## 2. UX Standards Files to Recreate (`standards/ifml/`)

### 2.1 Macro Interaction Patterns (`standards/ifml/ifml_patterns.yaml` — OMG IFML 1.0)
Include the 5 canonical IFML patterns used by Product Owners and spec authors when designing `how.yaml` screens and routes:

| Pattern | Route Structure | View Components & Events | Best For |
| :--- | :--- | :--- | :--- |
| **`ListAndDetails`** | `/` (worklist), `/intake`, `/facility/:id` | `KPIStrip`, `EntityListTable`, `CreationForm`, `ReadOnlySummary`, `LifecycleActions`, `ScopedTabList` (`sub_tabs`); `SelectionEvent` → Detail, `CreateEvent` → Intake | Entity-centric servicing & post-approval operations |
| **`WorklistQueue`** | `/` | `PendingQueueTable`, `ContextPreview`, `ApproveRejectActions` | Four-eyes Maker-Checker approval inboxes & exception remediation |
| **`WizardFlow`** | `/wizard/:step` | `StepProgress`, `StepForm`, `NextBackControls` | Multi-step onboarding / origination funnels |
| **`MasterDetailTabs`** | `/:tab` | `MasterSelector`, `TabPanel` | Small fixed-entity portfolios |
| **`OverviewDashboard`** | `/` | `KPIGrid`, `ExceptionAlertCards` | Read-heavy risk and portfolio monitoring |

### 2.2 Abstract-to-Concrete UI Control Rules (`standards/ifml/mbui_controls.yaml` — W3C MBUI + WAI-ARIA)
Include the deterministic AUI → CUI mapping rules read by `tooling/scaffold.py`:

| Condition | CUI Element | ARIA Role | Playwright Action | Visual / HTML Cue |
| :--- | :--- | :--- | :--- | :--- |
| `schema.enum` OR `cdm.eligibleCurrency` OR `cdm.asset_taxonomy` OR `entity_reference` | `select` | `combobox` | `select_option` | — |
| `schema.type == 'number'` OR `schema.minimum != null` | `input[type=number]` | `spinbutton` | `fill` | — |
| `schema.type == 'string'` | `input[type=text]` | `textbox` | `fill` | — |
| `field in schema.required` | — | — | — | `required` attr / `* Required` |
| `field not in schema.required` | — | — | — | `Optional` |
| `field in response_200.properties` AND not in `requestBody.properties` | — | — | — | `readonly` attr / `READ-ONLY` |
| `entity_collection` | `table` | `table` | — | — |
| `capacity_ratio` (`drawn / limit`) | `progressbar` | `progressbar` | — | — |

---

## 3. Scaffolding UX & Rules from Standards (`tooling/scaffold.py`)

1. **OpenAPI + MBUI → `How` Graph (`scaffold_from_openapi(..., standards_dir=..., include_ui=True)`)**:
   - Reads `standards/ifml/mbui_controls.yaml` (`control_mappings`).
   - For each OpenAPI operation with `application/json` `requestBody.schema.properties`, when `include_ui=True`, generates a `ViewState` node (`Ui_<safe_path>`) with `route` and `form.fields[]`:
     - Maps `enum` properties via `_mbui_field_type` → `"select"` (or matching `cui_element` from `mbui_controls.yaml`).
     - Maps `number`/`integer` properties → `"number"`.
     - Maps remaining properties → `"text"`.
     - Labels fields with `fn.replace("_", " ").title()` and attaches `submit_button: "Submit"`.
2. **`How` → `What` Graph (`scaffold_what_from_how(..., standards_dir=...)`)**:
   - Infers `dynamic_schema` (`uuid`, `email`, `token`, `timestamp`) from form field names.
   - Extracts `factors` from `select` field `options`/`allowed` lists for greedy pairwise test generation (`synthesize_pairwise_cases`).
   - When `standards/fibo` exists, loads `symphony_svts.finance.fibo:register_finance_plugin` and runs `scaffold_hooks` to emit `Rule` nodes from FIBO/Basel III constraints (`extract_standard_constraints`).
   - Auto-generates `Rule_<node>_<field>` (`op: "in"` for `select`, `op: ">="` for `number`, `on_fail: {expect_status: 422}`) for uncovered form fields.

---

## 4. Playwright UI Codegen & Design-Taste Mechanics (`behavior.py`, `codegen.py`, `plugin.py`)

### 4.1 `ViewState` / `ScreenState` / `ModalState` Code Emission (`behavior.py`)
Implement `default_viewstate_handler(node, context)` with exact ordering and zero brittle selectors:
1. **Actor & Route Transition**:
   - Calls `_ensure_actor(node.get("actor") or context.pop("edge_actor", None), context)` to switch/login browser context only when needed (respecting `ANONYMOUS` and `pi` barrier role pinning).
   - Navigates via `{p}.goto(route)` only if `route` differs from `context["routes"][p]` (avoiding redundant reloads).
2. **Form & Input Binding**:
   - Merges `node["fill"]` and `What` `bindings[].inputs` (`_case_inputs`), emitting `{p}.get_by_label(label).fill(...)` and `{p}.get_by_label(label).select_option(...)`.
   - For `node["form"]`: iterates `fields[]`, choosing `select_option` when `field["type"] == "select"` else `fill`, and clicks `get_by_role("button", name=form["submit_button"])`.
   - Supports `{var}` template interpolation from `captured` dict (`_fmt_captured`).
3. **Scoped & Semantic Interactions**:
   - `within` / `within_role` (default `"listitem"`): scopes clicks via `{p}.get_by_role(within_role).filter(has_text=...)`.
   - `wait_for`: `{p}.locator(wait_for).wait_for()`.
   - `click` (`button`), `click_link` (`link`), `click_tab` (`tab`): `{scope}.get_by_role(role_name, name=item).click()`.
   - `press`: `{p}.keyboard.press(...)`.
4. **Structural Observability & Capture**:
   - `aria_snapshot`: `expect({p}.locator("body")).to_match_aria_snapshot(...)` (preferred structural contract).
   - `expect_url`: `expect({p}).to_have_url(...)` (when `aria_snapshot` is not set).
   - `capture_text`: stores `.inner_text()` into `captured[var]`.

### 4.2 Edge Invariants & `observable_delta` (`default_invariant_handler`)
When `request_client` is unset (browser mode), `default_invariant_handler` emits:
- `expect_url` → `expect({p}).to_have_url(...)`
- `expect_text` → `expect({p}.locator("body")).to_contain_text(...)`
- `expect_alert` → `expect({p}.get_by_role("alert")).to_contain_text(...)`
- `expect_roles` → `expect({p}.get_by_role(role, name=name)).to_be_visible()` (or `.first` when unnamed)
- `observable_delta` (`{role, contains}`) → `expect({p}.get_by_role(role).filter(has_text=contains)).to_be_visible()`

### 4.3 Multi-Role Browser Contexts & `storage_state` (`plugin.py`, `behavior.py`)
- `ensure_storage_states` (`plugin.py`): At session start (`_svts_storage_states`), logs in once per `Role`/`AuthSessionState` missing its `storage_state` JSON file.
- `multi_role` (`codegen.py`, `behavior.py`): When a skeleton involves >1 role or `storage_state` roles, `render_skeleton_test` injects Playwright's `new_context` fixture and `_login_role` creates isolated per-role pages (`page_maker`, `page_checker`, etc.) so Maker-Checker Four-Eyes flows run deterministically in separate browser contexts.

---

## 5. UX Observability, Depth & Parity Gates (`solver.py`, `tooling/report.py`, `tooling/drift.py`)

Enforce these 4 UX quality gates so generated UIs and specs maintain high design and test taste:

1. **State Observability (`verify_state_observability` in `solver.py`)**:
   - Every edge starting from a UI node (`ViewState`, `Screen`, `Role`, `Actor`) must satisfy at least one:
     - `edge.observable_delta` is set, OR
     - `edge.invariant` is set, OR
     - target is an API node (`Endpoint`/`ApiEndpointState`) with `endpoint`, OR
     - `extract_primary_heading(source.aria_snapshot) != extract_primary_heading(target.aria_snapshot)` (both non-empty `- heading ...`), OR
     - `source.aria_snapshot.strip() != target.aria_snapshot.strip()` on a route without `?` query parameters.
2. **UI Depth Coverage (`_ui_depth_stats` in `tooling/report.py`)**:
   - Regex-scans every `aria_snapshot` for interactive controls (`-\s+(?:button|link|textbox|spinbutton|combobox)\s+"([^"]+)"`).
   - Verifies each control is exercised by `click`, `click_link`, `form.submit_button`, `form.fields[].label`, `fill`, or `select`; unexercised controls emit `[UI Coverage]` PO TODOs.
   - Verifies every `ui`/`hybrid` `BindingModel` has an assertion (`expect_text`, `expect_alert`, `assert_payload`, or target `aria_snapshot`).
3. **OpenAPI ↔ UI Field Parity (`detect_schema_boundary_gaps` in `tooling/drift.py`)**:
   - Normalizes OpenAPI `requestBody.schema.properties` names (alphanumeric lowercase) and checks that each appears in UI `aria_snapshot` lines or `form.fields[].label`/`name`, reporting `missing_ui_fields` when UI lags behind the API contract.
4. **Reference Dashboard Aesthetic (`tooling/report_template.html`)**:
   - Uses semantic HTML landmarks, `color-scheme: light dark` with `@media (prefers-color-scheme: dark)` CSS custom properties, sticky table headers, accessible status badges, and zero external CDN dependencies.

---

## 6. Verification Checklist for UX & Playwright Taste

Have Claude Code verify:
1. `test_zero_flake_semantic_locators_invariant`: `get_node_behavior` on `ViewState` with `aria_snapshot` emits `to_match_aria_snapshot` and contains no `#` or `//` selectors.
2. `verify_state_observability`: Reports `observability_score == 1.0` and `silent_transitions == []` on well-formed `how.yaml` specs, and flags silent transitions when `observable_delta`, `invariant`, and heading changes are omitted.
3. `scaffold_from_openapi(..., standards_dir="standards", include_ui=True)`: Emits `ViewState` nodes with `select`/`number`/`text` form fields matching `standards/ifml/mbui_controls.yaml`.
4. `compute_dual_coverage`: Reports `ui_edge_coverage`, `ui_depth_coverage`, and `missing_ui_fields` accurately.
5. Multi-role `codegen`: Emits `new_context(...)` + `page_<role>` isolation for Maker-Checker skeletons and `get_by_role("alert")` / `to_match_aria_snapshot` assertions.
