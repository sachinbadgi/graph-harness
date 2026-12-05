# SYMPHONY-SVTS Framework Gaps Log (Live `https://pypi.org` Assessment)

**Date:** 2026-12-05  
**Target Site:** `https://pypi.org` (public UI + JSON API, no login)  
**Test Outcome:** 8/8 generated Playwright tests passed in `5.11s` after spec refinement; `1.0` coverage across `binding_satisfaction`, `how_node_coverage`, `how_edge_coverage`, and `rbac_matrix_coverage`.  
**Resolution Status:** All 7 gaps below were **resolved** in commit `3acdc9d` (verified by `tests/test_framework_refinements.py` and `tests/test_architecture.py`).

---

## Identified Framework Gaps (Resolved)

### 1. `BindingModel.how_targets` Requires Single-Path Co-Occurrence — **Fixed**
- **Location:** [src/symphony_svts/dual_graph.py](file:///Users/sachinbadgi/code/graph-harness/src/symphony_svts/dual_graph.py), [src/symphony_svts/tooling/report.py](file:///Users/sachinbadgi/code/graph-harness/src/symphony_svts/tooling/report.py)
- **Fix Applied:** `minimize_dual_tests` and `compute_dual_coverage` now evaluate `how_targets` across the union of selected skeletons when `policy: all_variants` is used.

### 2. `ExternalService` Misclassified as `"ui"` Channel — **Fixed**
- **Location:** [src/symphony_svts/dual_graph.py](file:///Users/sachinbadgi/code/graph-harness/src/symphony_svts/dual_graph.py#L31-L34)
- **Fix Applied:** `_skeleton_channel` now includes `"ExternalService"` in `has_api`, classifying `ExternalService` paths as `"api"` (or `"hybrid"` when combined with UI nodes).

### 3. `assert_payload` Only Supports Top-Level JSON Keys — **Fixed**
- **Location:** [src/symphony_svts/behavior.py](file:///Users/sachinbadgi/code/graph-harness/src/symphony_svts/behavior.py#L116-L160)
- **Fix Applied:** Added `_json_get(path)` helper supporting dot-path traversal (e.g., `"info.name"`) in both `assert_payload` and `capture`.

### 4. Limited UI Action Vocabulary in `ViewState` / `ScreenState` — **Fixed**
- **Location:** [src/symphony_svts/behavior.py](file:///Users/sachinbadgi/code/graph-harness/src/symphony_svts/behavior.py#L61-L77)
- **Fix Applied:** `default_viewstate_handler` now supports `select`, `wait_for`, `click_link` (`get_by_role("link")`), and `press` (`keyboard.press`).

### 5. `capture_text` Triggers Playwright Strict-Mode Violations on Non-Unique Selectors — **Fixed**
- **Location:** [src/symphony_svts/behavior.py](file:///Users/sachinbadgi/code/graph-harness/src/symphony_svts/behavior.py#L87-L89)
- **Fix Applied:** `capture_text` now accepts `{selector: "...", first: true}` to emit `.first.inner_text()`.

### 6. No `generate` Subcommand in CLI — **Fixed**
- **Location:** [src/symphony_svts/tooling/cli.py](file:///Users/sachinbadgi/code/graph-harness/src/symphony_svts/tooling/cli.py#L26)
- **Fix Applied:** Added `generate <spec> --out <dir>` subcommand invoking `generate_tests()`.

### 7. Unregistered Custom Pytest Markers in Generated Files — **Fixed**
- **Location:** [src/symphony_svts/plugin.py](file:///Users/sachinbadgi/code/graph-harness/src/symphony_svts/plugin.py)
- **Fix Applied:** `pytest_configure` in `symphony_svts.plugin` now registers all topology markers (`one_p`, `two_p`, `three_p`, `two_i`, `ip`, `pi`) automatically regardless of `pyproject.toml`.
