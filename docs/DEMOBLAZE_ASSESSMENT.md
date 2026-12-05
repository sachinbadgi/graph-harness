# SYMPHONY-SVTS Real-World Assessment & Remediation Options

**Target Application:** `https://www.demoblaze.com` (and `https://api.demoblaze.com`) — public multi-page & modal-driven e-commerce demo requiring no login.  
**Framework Under Test:** `SYMPHONY-SVTS` (`src/symphony_svts/`)

---

## 1. Executive Summary

SYMPHONY-SVTS successfully modeled, linted, measured coverage for, synthesized, and executed deterministic `pytest-playwright` UI and API tests against a live third-party website (`demoblaze.com`). After aligning the modal state definition to the framework's step-ordering semantics, **6 / 6 generated tests passed** against the live site and backend APIs in **11.42s**, with **100% dual-graph coverage** (`how_node_coverage: 1.0`, `how_edge_coverage: 1.0`, `binding_satisfaction: 1.0`).

Testing against an unmodified third-party site also surfaced **6 concrete capability gaps** in the built-in `behavior.py` / `schema.py` layer—most notably around non-button clicks (`role="link"`), native browser `alert()` dialogs, non-standard accessibility labels, fixed action ordering, and `merge_specs` `base_url` precedence.

---

## 2. Deterministic Verification & Tooling Results

| Stage | Command / API | Result |
| :--- | :--- | :--- |
| **Static Lint** | `symphony_svts.tooling.cli lint` | **PASS** (`OK`) |
| **Coverage Analysis** | `symphony_svts.tooling.cli coverage` | **100% Coverage** (`what_nodes: 6`, `unbound_whats: []`, `binding_satisfaction: 1.0`, `how_node_coverage: 1.0`, `how_edge_coverage: 1.0`, `rbac_matrix_coverage: 1.0`) |
| **State Observability** | `verify_state_observability(spec.nodes, spec.edges)` | **1.0** (`silent_transitions: []`) |
| **Test Synthesis** | `compile_spec(..., strict=True)` + `generate_tests(...)` | **6 test files** generated (`4` `pi` UI topologies, `2` `1p` API topologies) |
| **Live Execution (Initial)** | `pytest` against `demoblaze.com` | **5 passed, 1 failed** (42.54s; modal backdrop intercepted duplicate `"Place Order"` click) |
| **Live Execution (Adjusted)** | `pytest` after removing duplicate `click` on `How_FillOrderForm` | **6 passed, 0 failed** in **11.42s** |

### Strengths Observed
1. **Clean What/How Separation & Multi-Channel Verification:** `policy: all_variants` cleanly generated both UI (`ScreenState`) and API (`ApiEndpointState`) tests for the same requirement (`Req_ViewProductDetails`) without duplicating business logic.
2. **Deterministic Cost-Weighted Synthesis:** `compile_spec` produced minimal `pi` and `1p` skeletons covering all 8 `How` nodes and 6 `How` edges with zero LLM involvement in the verification loop.
3. **Out-of-the-Box Form & JSON API Support:** `fill`, `click` (`role="button"`), `expect_text`, `headers`, `data`, `expect_status`, and `assert_payload` worked cleanly against live endpoints and Bootstrap modal fields (`Country:`, `City:`, `Credit card:`, `Month:`, `Year:`).
4. **Extensible Handler Registry:** `src/symphony_svts/behavior.py` exposes `@register_node_handler` and `@register_relation_handler`, allowing projects to add custom Playwright actions without modifying the core solver.

---

## 3. Real-World Gaps Found

1. **UI `click` Only Targets `role="button"`** (`src/symphony_svts/behavior.py`) — **Partially Resolved**
   - On `demoblaze.com`, category filters (`Phones`, `Laptops`, `Monitors`), product cards (`Sony vaio i5`), and `"Add to cart"` (`a.btn`) are `<a role="link">`. `click_link` (`get_by_role("link", name=...)`) is now supported natively in `behavior.py`; arbitrary CSS selector clicks (`css:...`) still require a custom handler.
2. **No Native Browser Dialog (`alert`/`confirm`) Handling** (`src/symphony_svts/behavior.py`) — **Open**
   - Clicking `"Add to cart"` triggers a native JS `window.alert("Product added")`. `expect_alert` in `behavior.py` hardcodes `page.get_by_role("alert")`, so native `page.expect_event("dialog")` flows cannot be tested with the built-in handler.
3. **`fill` / `form` Require Exact Accessible Labels (`get_by_label`)** (`src/symphony_svts/behavior.py`) — **Open**
   - Demoblaze's `"Name:"` input (`#name`) has a broken accessibility association (`Total: 790` in the accessibility tree). Because `behavior.py` has no `locator` / `placeholder` / `test_id` fallback for `fill`, `#name` could not be filled via YAML without a custom handler.
4. **Fixed Action Ordering (`fill` Before `click`) in `ViewState` / `ModalState`** (`src/symphony_svts/behavior.py`) — **Open**
   - `default_viewstate_handler` always runs `route` → `fill` → `select` → `form` → `wait_for` → `click`/`click_link` → `press` → assertions. Putting `click: "Place Order"` on `How_FillOrderForm` caused Playwright to fill the modal and then attempt to click `"Place Order"` behind the open modal backdrop, timing out after 30s.
5. **`merge_specs` Overwrites `how.yaml` `base_url` with `what.yaml` Default** (`src/symphony_svts/schema.py#L91-L92`) — **Fixed**
   - Resolved in `merge_specs`: only specs where `"base_url" in spec.model_fields_set and spec.base_url` override `base_url`, so a `what.yaml` omitting `base_url` no longer overwrites `how.yaml`'s `base_url`.
6. **Unregistered `pytest` Marks Outside Repo Config** (`src/symphony_svts/plugin.py`) — **Fixed**
   - Resolved in `pytest_configure` inside `symphony_svts.plugin`, which registers `one_p`, `two_p`, `three_p`, `two_i`, `ip`, and `pi` automatically.

---

## 4. Solution Options

All core changes below are designed to remain within `test_lean_glue_code_budget`'s `< 1060` LOC limit in `tests/test_architecture.py`.

### Option A: Zero Core Changes (Use Existing Extension Points)
- **Custom Node Handlers:** Register project-specific handlers via `@register_node_handler("LinkClickState")` or `@register_node_handler("DialogActionState")` to emit `get_by_role("link", ...)`, `page.locator("#name").fill(...)`, or `with page.expect_event("dialog")` without modifying `src/symphony_svts/`.
- **`base_url` Workaround:** Explicitly set `base_url` on `what.yaml` (or pass it to both `DomainSpec` objects before calling `merge_specs`).
- **Modal Splitting:** Keep modal-open (`ModalState` with `click`) and modal-fill (`ModalState` without `click`) as separate `How` nodes.

### Option B: Surgical Core Improvements (~20–30 LOC total)
1. **Flexible Locators in `click` & `fill` (`behavior.py`):**
   - Preserve string shorthand (`click: "Place Order"` → `get_by_role("button", ...)`) while supporting structured dicts or prefixes:
     - `click: {role: "link", name: "Laptops"}` or `"link:Laptops"` → `get_by_role("link", name=...)`
     - `click: {selector: "a.btn"}` or `"css:a.btn"` → `page.locator(...)`
     - `fill: {"#name": "Alice"}` or `"placeholder:Name"` → `page.locator("#name").fill(...)` / `get_by_placeholder(...)`
2. **Native Browser Dialog Support (`expect_dialog` in `behavior.py`):**
   - Add `expect_dialog` (alongside DOM `expect_alert`) to wrap the step's click in `with page.expect_event("dialog") as dlg:`, assert `dlg.value.message`, and call `dlg.value.accept()`.
3. **Preserve `how.yaml` `base_url` in `merge_specs` (`schema.py`):**
   - Default `DomainSpec.base_url` to `Optional[str] = None` (falling back to `"http://localhost:3000"` in `codegen.py` / `merge_specs` only if no spec provides one), so a `what.yaml` that omits `base_url` never overwrites `how.yaml`'s `base_url`.
4. **Ordered `steps` Support for Modals/Multi-Action States (`behavior.py`):**
   - Support an optional `steps: [{click: ...}, {fill: ...}, {click: ...}]` list on `ViewState`/`ModalState` so `click` → `fill` → `click` can live in a single node without artificial state splitting.
5. **Pytest Marker Config (`codegen.py`):**
   - Optionally emit or document the `one_p`, `two_p`, `three_p`, `two_i`, `ip`, `pi` markers for standalone generated test directories.
