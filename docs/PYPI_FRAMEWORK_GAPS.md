# SYMPHONY-SVTS Framework Gaps Log (Live `https://pypi.org` Assessment)

**Date:** 2026-12-05  
**Target Site:** `https://pypi.org` (public UI + JSON API, no login)  
**Test Outcome:** 8/8 generated Playwright tests passed in `5.11s` after spec refinement; `1.0` coverage across `binding_satisfaction`, `how_node_coverage`, `how_edge_coverage`, and `rbac_matrix_coverage`.

---

## Identified Framework Gaps

### 1. `BindingModel.how_targets` Requires Single-Path Co-Occurrence
- **Location:** [src/symphony_svts/dual_graph.py](file:///Users/sachinbadgi/code/graph-harness/src/symphony_svts/dual_graph.py#L56-L59)
- **Observed Behavior:** `_matches(skel)` checks `set(b.how_targets).issubset(path_set)`. When a single `What` node lists both a UI target and an API target (`how_targets: [How_ProjectPlaywright, How_ApiProjectPlaywright]`) that branch off `How_Home` as separate edges, no single skeleton path contains both targets.
- **Impact:** `coverage` reports the binding as unsatisfied (`binding_satisfaction < 1.0`) even when both branches exist in `how.yaml`, forcing authors to either artificially chain unrelated UI and API nodes or duplicate `What` nodes per channel.
- **Suggested Fix:** Support `policy: any_target` or evaluate `how_targets` across the union of selected skeletons for `all_variants` hybrid bindings.

### 2. `ExternalService` Misclassified as `"ui"` Channel
- **Location:** [src/symphony_svts/dual_graph.py](file:///Users/sachinbadgi/code/graph-harness/src/symphony_svts/dual_graph.py#L31-L34)
- **Observed Behavior:** `_skeleton_channel(skel)` only checks `("Endpoint", "ApiEndpointState")` for `has_api`. A path `ScreenState -> ExternalService` (`How_Home -> How_MockExternalApi`) has `has_ui=True` and `has_api=False`, so it is classified as `"ui"`.
- **Impact:** Any `What` binding targeting an `ExternalService` with `channel: api` fails to match and is reported as unsatisfied by `coverage`.
- **Suggested Fix:** Include `"ExternalService"` in `has_api` (or treat `ExternalService` as `"hybrid"`-compatible).

### 3. `assert_payload` Only Supports Top-Level JSON Keys
- **Location:** [src/symphony_svts/behavior.py](file:///Users/sachinbadgi/code/graph-harness/src/symphony_svts/behavior.py#L144-L145)
- **Observed Behavior:** `default_endpoint_handler` emits `assert payload.get("key") == value` for each entry in `assert_payload`.
- **Impact:** Real-world APIs like `https://pypi.org/pypi/playwright/json` nest data under objects (e.g., `info.name`, `info.license`). Nested fields cannot be asserted declaratively without custom handlers.
- **Suggested Fix:** Support dot-path traversal (e.g., `"info.name": "playwright"`) in `assert_payload` and `capture`.

### 4. Limited UI Action Vocabulary in `ViewState` / `ScreenState`
- **Location:** [src/symphony_svts/behavior.py](file:///Users/sachinbadgi/code/graph-harness/src/symphony_svts/behavior.py#L50-L83)
- **Observed Behavior:** `default_viewstate_handler` only supports `fill` (`get_by_label`), `form` (`get_by_label` + `get_by_role("button")`), and `click` (`get_by_role("button")`).
- **Impact:** Common real-world web interactions—clicking `<a>` navigation links (`get_by_role("link")`), pressing `Enter` to submit forms, selecting `<select>` dropdowns, or waiting on dynamic elements—cannot be expressed natively in `how.yaml`.
- **Suggested Fix:** Add optional `click_link`, `press`, `select`, and `wait_for` fields to `default_viewstate_handler`.

### 5. `capture_text` Triggers Playwright Strict-Mode Violations on Non-Unique Selectors
- **Location:** [src/symphony_svts/behavior.py](file:///Users/sachinbadgi/code/graph-harness/src/symphony_svts/behavior.py#L81-L82)
- **Observed Behavior:** `capture_text` emits `page.locator(sel).inner_text()`. On `https://pypi.org/project/playwright/`, `capture_text: {pkg_heading: "h1"}` failed with Playwright's strict-mode error because both the package header `<h1 class="project-header__name">` and the README's `<h1>` matched.
- **Impact:** Generic element selectors fail at runtime unless authors inspect the live DOM for unique classes/IDs.
- **Suggested Fix:** Either emit `.first.inner_text()` or allow an explicit `first: true` / `role` option in `capture_text`.

### 6. No `generate` Subcommand in CLI
- **Location:** [src/symphony_svts/tooling/cli.py](file:///Users/sachinbadgi/code/graph-harness/src/symphony_svts/tooling/cli.py)
- **Observed Behavior:** `python -m symphony_svts.tooling.cli` provides `lint`, `schema`, `drift`, `scaffold`, `scaffold-what`, and `coverage`, but no subcommand to invoke `generate_tests()`.
- **Impact:** Users and CI pipelines must write a custom Python one-liner to emit pytest files from a merged spec.
- **Suggested Fix:** Add a `generate <spec.yaml> --out <dir> [--coverage edge|prime|full] [--strict]` subcommand to `cli.py`.

### 7. Unregistered Custom Pytest Markers in Generated Files
- **Location:** [src/symphony_svts/codegen.py](file:///Users/sachinbadgi/code/graph-harness/src/symphony_svts/codegen.py#L20-L28)
- **Observed Behavior:** Generated tests are decorated with `@pytest.mark.one_p`, `@pytest.mark.pi`, etc.
- **Impact:** Running `pytest` outside a `pyproject.toml` that registers those markers produces `PytestUnknownMarkWarning` on every generated test.
- **Suggested Fix:** Register the topology markers in the `symphony_svts` pytest plugin (`pytest_configure`) so warnings never appear regardless of working directory.
