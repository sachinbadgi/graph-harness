# Tri-Graph (`What × How × When`) Implementation Plan

> **For Antigravity:** REQUIRED SUB-SKILL: Load `executing-plans`, `test-driven-development`, and `svts-layer-change-guardrails` to implement this plan task-by-task using strict RED → GREEN → REFACTOR and ArchUnit-first verification.

**Goal:** Add an optional `When` (`G_when`) temporal overlay to SYMPHONY-SVTS so multi-epoch specs, bulk historical data migrations, and cross-system data-quality reconciliation are verified deterministically—while preserving a zero-config 2-graph fast path for simple applications.

**Architecture:** `G_when` lives in a dedicated `src/symphony_svts/temporal/` subpackage (isolated via `pytest-archon` just like `finance/` and `reverse/`), keeping `src/symphony_svts/*.py` lean. When `when*.yaml` is absent, `dual_graph.py` and `solver.py` execute the existing 2-graph set-cover unchanged; when `when*.yaml` is present, `temporal/` slices `(G_what(t), G_how(t))` per baseline, bridges evolving FSMs/SoD rules, drives deterministic `as_of` clock injection in `codegen.py`, and tracks cross-system data-quality discrepancies in `svts-report.json`.

**Tech Stack:** Python 3.11+, NetworkX, Pydantic v2, Jinja2, Pytest, Playwright, `pytest-archon`.

---

## 1. Cross-System Data Quality & Corruption Tracking

When a new system (strict data model & quality rules) integrates with or migrates from a legacy system (weaker/older controls):
1. **Versioned Quality Rules (`What @ When`):** Legacy data is validated against `What(When_legacy)` (explaining why historical rows exist in their current shape), while target ingestion is validated against `What(When_target)`.
2. **Automated Quality-Control Diff (`temporal/diff.py`):** Comparing `(What, How)` across `When_legacy -> When_target` deterministically surfaces **schema & constraint deltas** (newly required fields, tightened min/max bounds, renamed/split enums, timezone/format normalizations) before migration runs.
3. **Quarantine, Coercion & Parity Reporting (`MigrationBatch` + `report.py`):** `MigrationBatch` / `ReconciliationState` asserts aggregate parity (`row_count_match`, `sum_match`, `checksum_match`) and categorizes non-conforming legacy rows into structured discrepancy buckets (`quarantined`, `coerced`, `defaulted`, `orphaned`) per `When` epoch in `svts-report.json` / `svts-report.html`—making data-quality debt measurable and trackable over time until legacy exceptions are retired.

---

## 2. Reuse & Deletion Audit (Keep Core Lean)

### Existing Framework Capabilities Reused (Not Rebuilt)
- **`graph.py` (`build_kg`, `validate_dag`, `validate_entity_fsm`, `verify_liveness`):** `temporal/when_graph.py` reuses `build_kg(..., allow_cycles=False)` for `G_when` DAG validation and `validate_entity_fsm()` for per-epoch FSM checks.
- **`dual_graph.py` (`nx.subgraph_view`, `what_cases`, `TypeRegistry.spec_hooks`):** Baseline slicing `(G_what(t), G_how(t))` reuses zero-copy `nx.subgraph_view` instead of copying graphs, and `what_cases` already carries per-case `inputs` + `invariant` onto skeletons.
- **`behavior.py` (`BatchJobState`, `AsyncQueueState`, `Endpoint`):** No new `MigrationBatch` or `ReconciliationState` node types needed—reuse `BatchJobState` (run migration), `AsyncQueueState` (poll completion), and `Endpoint` (reconcile aggregates) parameterized via `what_cases`.
- **`schema.py` (`load_spec_directory`, `merge_specs`):** Already merges all `*.yaml` files in a spec directory; `when*.yaml` loads through the same path with zero new YAML-reading code.

### Old Logic Deleted or Consolidated
- **Delete `import time` & `int(time.time())` in `codegen.py` (`L8`, `L138–139`):** Replace non-deterministic wall-clock timestamps with a deterministic `clock_anchor` (fixed default epoch on the 2-graph fast path; `as_of` when `When` is active).
- **Consolidate static `spec.lifecycle` / `spec.sod_config` lookups (`report.py:L70,L84`):** Replace direct top-level reads with a single epoch-aware resolver so single-epoch and multi-epoch specs share one code path.
- **Drop redundant `MigrationBatch` / `ReconciliationState` handler proposal:** Eliminates ~22 LOC of duplicate handler code in `behavior.py`.

---

## 3. Exact Module-by-Module LOC & Config Impact

| Module / File | Change Type | Current LOC | Est. Delta | Post-Change LOC | Reuse / Deletion / Config Impact |
| :--- | :--- | :---: | :---: | :---: | :--- |
| `src/symphony_svts/temporal/__init__.py` | **ADD** | 0 | +12 | 12 | Exports `G_when` builder, `nx.subgraph_view` slicer, and diff API |
| `src/symphony_svts/temporal/when_graph.py` | **ADD** | 0 | +95 | 95 | Reuses `build_kg()` + `nx.subgraph_view` for `Epoch`/`Baseline`/`Cutover` DAG & `(G_what(t), G_how(t))` slicing |
| `src/symphony_svts/temporal/diff.py` | **ADD** | 0 | +70 | 70 | Cross-epoch `(What, How)` quality-rule diff & discrepancy bucketizer |
| `src/symphony_svts/schema.py` | **MODIFY** | 138 | +12 | 150 | Optional `when_id`, `effective_window`, `temporal_baselines`; reuses `load_spec_directory()` |
| `src/symphony_svts/dual_graph.py` | **MODIFY** | 105 | +10 | 115 | Thin `G_when` baseline slice hook in `build_dual_kg()`; 2-graph fast path when `when*` absent |
| `src/symphony_svts/solver.py` | **MODIFY** | 277 | +12 | 289 | Cross-epoch state-bridge traversal + per-epoch FSM/SoD (reuses `validate_entity_fsm`) |
| `src/symphony_svts/behavior.py` | **MODIFY** | 241 | +6 | 247 | Reuse `BatchJobState` & `Endpoint`; forward `as_of` / `inputs` to batch env/args |
| `src/symphony_svts/codegen.py` | **MOD / DEL** | 267 | +14 / -4 | 277 | **Delete** `import time` / `time.time()`; **Add** deterministic `clock_anchor` / `as_of` & `page.clock.install()` |
| `src/symphony_svts/tooling/lint.py` | **MODIFY** | 143 | +14 | 157 | Validate `when_id` refs, non-overlapping `effective_window`, and migration aggregate oracles |
| `src/symphony_svts/tooling/report.py` | **MODIFY** | 114 | +16 | 130 | Consolidate `lifecycle`/`sod_config` resolver; add `temporal_matrix_coverage` & discrepancy summary |
| `tests/test_architecture.py` | **MODIFY** | — | +30 | — | Add `temporal/` `pytest-archon` isolation rules; update caps: Core `< 1260`, Tooling `< 520`, Temporal `< 220` |
| `schemas/spec-schema.json` | **MODIFY** | — | +25 | — | Regenerate via `cli schema` for optional `When` fields |
| `examples/*/when.yaml` | **ADD (Optional)** | 0 | ~30–60 | 30–60 | Optional overlay only for migration/temporal specs; simple apps (`shopping`) omit completely |

**LOC Budget Summary (After Reuse & Deletions):**
- **Core (`src/symphony_svts/*.py`):** `1,186` → `~1,236` (**+50 LOC net**, down from +107 LOC; cap `< 1260`).
- **Temporal (`src/symphony_svts/temporal/*.py`):** `0` → `~177` (new cap `< 220`).
- **Tooling (`src/symphony_svts/tooling/*.py`):** `480` → `~510` (cap `< 520`).

---

## 4. Bite-Sized Implementation Tasks

### Task 1: Architecture Guardrails First (`tests/test_architecture.py`)
**Files:**
- Modify: `tests/test_architecture.py`

**Steps:**
1. Add `pytest-archon` rules:
   - `temporal/` may import `networkx`, `graph.py`, `solver.py`, `schema.py` (read-only), and NEVER `plugin`, `runtime`, `tooling`, `finance`, or `ayurveda`.
   - `graph.py` and `solver.py` (L1) must NEVER import `temporal/`.
   - Add `temporal/` LOC budget (`< 300`) and update Core (`< 1320`) / Tooling (`< 550`) caps in `test_lean_glue_code_budget`.
2. Run `.venv/bin/pytest tests/test_architecture.py -q` and confirm existing suite passes before code edits.
3. Commit: `test(arch): add temporal subpackage isolation rules and LOC budgets`.

---

### Task 2: `temporal/when_graph.py` & `temporal/diff.py`
**Files:**
- Create: `src/symphony_svts/temporal/__init__.py`
- Create: `src/symphony_svts/temporal/when_graph.py`
- Create: `src/symphony_svts/temporal/diff.py`
- Test: `tests/test_temporal_graph.py`

**Steps:**
1. Write failing unit tests in `tests/test_temporal_graph.py` covering:
   - Building `G_when` from `Epoch`/`Baseline`/`Cutover` nodes and `PRECEDES`/`SUPERSEDES`/`MERGES_INTO` edges.
   - Slicing `(G_what(t), G_how(t))` for a specific baseline `t` (plus default single eternal baseline when `when` is omitted).
   - `diff_epochs(baseline_old, baseline_new)` detecting tightened `Rule` constraints and added/deprecated `How` fields.
2. Run `.venv/bin/pytest tests/test_temporal_graph.py -v` (confirm FAIL).
3. Implement `when_graph.py` and `diff.py` (pure NetworkX + dataclasses).
4. Run `.venv/bin/pytest tests/test_temporal_graph.py -v` (confirm PASS) and commit.

---

### Task 3: Optional `When` Overlay in `schema.py` & `dual_graph.py`
**Files:**
- Modify: `src/symphony_svts/schema.py`
- Modify: `src/symphony_svts/dual_graph.py`
- Test: `tests/test_temporal_dual_graph.py`

**Steps:**
1. Write failing tests verifying:
   - Specs **without** `when*` take the **2-graph fast path** with identical output to `main`.
   - Specs **with** `when*` / `when_id` / `effective_window` resolve per-baseline `lifecycle` and `sod_config`, and `build_dual_kg()` slices active `(G_what(t), G_how(t))` per epoch.
2. Implement optional `when_id`, `effective_window`, `temporal_baselines` in `schema.py` and baseline routing in `dual_graph.py`.
3. Regenerate `schemas/spec-schema.json` via `.venv/bin/python -m symphony_svts.tooling.cli schema --out schemas/spec-schema.json`.
4. Run tests and commit.

---

### Task 4: Time-Scoped FSM & State-Bridge Solving (`solver.py`)
**Files:**
- Modify: `src/symphony_svts/solver.py`
- Test: `tests/test_temporal_solver.py`

**Steps:**
1. Write failing tests for per-epoch `verify_state_observability()` / `verify_trajectory_sod()` and cross-epoch state-bridge paths (`Legacy_InFlight -> Target_Review`).
2. Update `solver.py` (keeping L1 pure NetworkX—zero L2 imports).
3. Run tests and commit.

---

### Task 5: Deterministic Clock, `MigrationBatch`, & Wall-Clock Removal (`behavior.py`, `codegen.py`)
**Files:**
- Modify: `src/symphony_svts/behavior.py`
- Modify: `src/symphony_svts/codegen.py`
- Test: `tests/test_temporal_codegen.py`

**Steps:**
1. Write failing tests verifying:
   - `generate_dynamic_data()` no longer uses wall-clock `time.time()` and instead uses `clock_anchor` / `as_of`.
   - `MigrationBatch` / `ReconciliationState` emit `seed -> migrate -> reconcile` steps asserting `row_count_match`, `sum_match`, `checksum_match`, and discrepancy buckets.
   - `codegen.py` emits `X-As-Of-Date` / `page.clock.install()` when `When` is active, and standard codegen when `When` is absent.
2. Implement changes in `behavior.py` and `codegen.py`, verify generated code passes `ast.parse()`, and commit.

---

### Task 6: Temporal Lint & Coverage Gates (`tooling/lint.py`, `tooling/report.py`)
**Files:**
- Modify: `src/symphony_svts/tooling/lint.py`
- Modify: `src/symphony_svts/tooling/report.py`
- Test: `tests/test_temporal_tooling.py`

**Steps:**
1. Write failing tests for `lint_spec_directory()` catching invalid `when_id` / overlapping `effective_window`, and `compute_dual_coverage()` reporting `temporal_matrix_coverage` + `data_quality_discrepancies` (while returning `1.0` / empty when `when*` is omitted).
2. Implement in `lint.py` and `report.py`, run tests, and commit.

---

### Task 7: Full Verification Gate
Run the full architecture and regression suite:
```bash
.venv/bin/pytest tests/test_architecture.py tests/test_finance_architecture.py tests/test_dual_graph_optimization.py tests/test_framework_refinements.py tests/test_all_10_gaps.py tests/test_temporal_graph.py tests/test_temporal_dual_graph.py tests/test_temporal_solver.py tests/test_temporal_codegen.py tests/test_temporal_tooling.py -q
```
Verify `examples/shopping` and `examples/commercial_lending` still lint, hit `1.0` coverage, and generate tests cleanly with zero `when*.yaml` changes required.
