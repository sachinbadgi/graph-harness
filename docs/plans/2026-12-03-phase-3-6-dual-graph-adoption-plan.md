# Phase 3–6 Adoption & Dual-Graph Selective Integration Plan (Revised)

> **For Antigravity:** REQUIRED SUB-SKILL: Load executing-plans to implement this plan task-by-task.
> **Status:** Revised after architectural critique. No code or config changes will be made without explicit user approval.

**Goal:** Selectively integrate high-value Dual-Graph concepts (Data Mastery/Ownership, OpenAPI Drift Detection) into `symphony-svts` Phases 3–6 while preserving 100% zero-LLM determinism, zero new third-party dependencies, and strict 3-layer isolation—at ~50% lower LOC than the initial draft.

**Architecture:** Reuse existing `symphony_svts` primitives (`verify_liveness`, `merge_specs`, `ExternalService`, `generate_boundary_values`) rather than building parallel engines. Keep core `src/symphony_svts/*.py` under a tight `< 720` LOC ceiling and isolate developer tooling (`lint`, `schema_gen`, `drift`) in `src/symphony_svts/tooling/` (`< 250` LOC budget).

**Tech Stack:** Python 3.10+, `networkx`, `pydantic` v2, `PyYAML`, `Jinja2`, `pytest`, `pytest-playwright`, `pytest-archon`.

---

## 1. Step-by-Step Critique & Optimization Summary

| Step | Initial Assumption | Critique / Flaw Found | Optimization Applied | LOC Saved |
| :--- | :--- | :--- | :--- | :---: |
| **Task 1** (Budget) | Raise core budget to `< 1150` LOC or add `tooling/` at `< 450` LOC. | Raising core to `1150` invites bloat and defeats the lean-glue invariant. | Keep core `<= 720` LOC; cap `tooling/` at `< 250` LOC with `pytest-archon` isolation. | Discipline |
| **Task 2** (Phase 3 Rules/FSM/`2i`) | Custom runtime AST interpreter (~85 LOC), $2^N$ `itertools.product` truth table, new `validate_entity_fsm()`. | (1) `codegen.py` emits Python `assert`s—only compile-time `ast.parse` *safety validation* is needed, not a runtime interpreter; (2) $2^N$ explodes for $N>3$ and contradicts `minimize_tests()`; (3) `graph.py:verify_liveness()` already checks reachability/sinks. | Use `ast.parse` as a ~25-LOC safety validator + inline `assert`; use $N+2$ MCDC/single-flip cases; reuse `verify_liveness()`. | **-40 to -55 LOC** |
| **Task 3** (Data Mastery & Negatives) | New `DataFieldModel` (`mastery`, `channels`) + generic `generate_negative_data()` engine. | `mastery: external` without a binding is passive metadata; random negative data has no assertion oracle. `behavior.py` already has `ExternalService` and `codegen.py` has `generate_boundary_values()`. | Wire `mastery: external` directly to `ExternalService` / `seed_endpoint`; restrict negatives to rule-anchored boundary violations (`b - eps`, `max + eps`) with explicit `expect_status`/`expect_alert`. | **-30 to -35 LOC** |
| **Task 4** (Phase 5 Story Union & Lint) | Separate `lint.py` (~110 LOC) + committed `spec-schema.json`. | `schema.py:merge_specs()` already exists, but silently overwrites conflicting keys and `NodeModel` defaults `type="ViewState"` on anchor-only refs (corrupting `Role`/`Endpoint` merges). Committed JSON schemas cause git churn. | Fix `merge_specs()` to preserve anchor refs and raise/collect key conflicts (~40 LOC); emit `build/spec-schema.json` (gitignored). | **-45 to -50 LOC** |
| **Task 5** (Phase 6 TDD & Drift) | Custom `**/api/**` wildcard mocker, custom ARIA drift, premature `ui`/`api`/`hybrid` channel matrix. | `ExternalService` (`behavior.py:111`) already mocks `**/api/*`; Playwright's `to_match_aria_snapshot()` already performs ARIA drift checking; nodes are single-channel today (YAGNI). | Add `deferred: true` on `Endpoint` reusing `ExternalService` (~10 LOC); implement `--story` delta filter (~20 LOC) + OpenAPI path/method diff (~40 LOC). | **-70 to -80 LOC** |

---

## 2. Revised LOC & Config Estimate

### Production Code (`src/symphony_svts/`)
| Phase | Target Modules | Initial Est. | Revised Est. |
| :--- | :--- | :---: | :---: |
| **Phase 3** (AST safety + MCDC `2i` + Mastery/Boundary Negatives) | `schema.py`, `solver.py`, `codegen.py` | +160 to +210 | **+100 to +125 LOC** |
| **Phase 4** (BIAN/CDM/ACTUS) | Already in `finance/` (649 LOC) | +0 to +45 | **0 LOC** (done) |
| **Phase 5** (`merge_specs` anchor/conflict fix + `build/spec-schema.json`) | `schema.py`, `tooling/lint.py` | +130 to +170 | **+75 to +90 LOC** |
| **Phase 6** (`--story` filter, `deferred` reuse, OpenAPI drift) | `plugin.py`, `behavior.py`, `tooling/drift.py` | +150 to +200 | **+70 to +85 LOC** |
| **Total New `src/`** | | **+440 to +625** | **+245 to +300 LOC** |

### Config & Spec YAML
- **Spec YAML (`examples/*.yaml`):** **+15 to +40 lines** per domain spec (only optional `condition`/`rule`, `seed_endpoint`, `deferred: true` where used; backward-compatible via `extra="allow"`).
- **Generated Schema:** `build/spec-schema.json` (gitignored, generated on demand).
- **`pyproject.toml`:** **0 lines** required (everything runs via `pytest` flags `--spec`, `--story`, `--check-drift`, or `python -m symphony_svts.tooling...`).

### Tests (`tests/`)
- **Revised Test LOC:** **+280 to +360 LOC** (down from +410 to +560 LOC) across 3 focused test files + `test_architecture.py` budget/isolation updates.
- **Total Revised Repo Delta:** **+525 to +660 LOC** (down ~45% from +882 to +1,267 LOC).

---

## 3. Revised Phased Implementation Plan

### Task 1: Tighten Architectural Budgets & Subpackage Isolation

**Files:**
- Modify: `tests/test_architecture.py:280-305`

**Step 1: Update `test_lean_glue_code_budget()` & add `tooling` isolation rule**
- Set `src/symphony_svts/*.py` ceiling to `< 720` LOC (currently 598; accommodates ~100 LOC of Phase 3/5/6 hooks in `schema.py`, `solver.py`, `codegen.py`, `behavior.py`, `plugin.py`).
- Add `src/symphony_svts/tooling/*.py` ceiling of `< 250` LOC and an `archrule` ensuring `symphony_svts` core never imports `symphony_svts.tooling.*` (one-way dependency: `tooling` → `core`).

**Step 2: Verify baseline**
Run: `.venv/bin/pytest tests/test_architecture.py -v`
Expected: PASS.

---

### Task 2: Phase 3 — Compile-Time AST Safety Validator & MCDC `2i` Combinatorics

**Files:**
- Modify: `src/symphony_svts/codegen.py` (+30 LOC: `validate_safe_expr(expr)` via `ast.parse(expr, mode="eval")` + `assert` emission)
- Modify: `src/symphony_svts/solver.py` (+35 LOC: `synthesize_mcdc_2i(conditions)` producing $N+2$ cases + `verify_liveness` reuse for entity states)
- Test: `tests/test_phase3_rules_and_mastery.py`

**Step 1: Write failing tests**
- Safe expressions (`"cart_total >= 100.0 and tier == 'gold'"`) pass `validate_safe_expr()` and emit valid Python `assert` statements; unsafe expressions (`"__import__('os').system('id')"`, `obj.method()`) raise `ValueError`.
- `synthesize_mcdc_2i(["A", "B", "C"])` yields 5 cases (all-True, all-False, and 3 single-condition-flip negatives) rather than $2^3=8$.

**Step 2: Run & verify failure, implement, run & verify pass**
Run: `.venv/bin/pytest tests/test_phase3_rules_and_mastery.py -v`
Expected: PASS.

---

### Task 3: Phase 3 — Mastery-Wired External Seeding & Rule-Anchored Negatives

**Files:**
- Modify: `src/symphony_svts/schema.py` (+15 LOC: optional `mastery` / `seed_endpoint` validation)
- Modify: `src/symphony_svts/codegen.py` (+25 LOC: rule-anchored boundary violation cases paired with `expect_status` / `expect_alert`, and `seed_endpoint` / `ExternalService` wiring)
- Test: `tests/test_phase3_rules_and_mastery.py`

**Step 1: Write failing tests**
- `mastery="external"` without `seed_endpoint` or `ExternalService` fails strict schema validation.
- Boundary violations (`b - eps`, `max + eps`) emit negative assertions only when `expect_alert` or `expect_status` is declared on the node/edge.

**Step 2: Run & verify failure, implement, run & verify pass**
Run: `.venv/bin/pytest tests/test_phase3_rules_and_mastery.py -v`
Expected: PASS.

---

### Task 4: Phase 5 — Fix `merge_specs()` Anchor Refs, Conflict Linter & JSON Schema

**Files:**
- Modify: `src/symphony_svts/schema.py` (+30 LOC: preserve existing node attributes on anchor-only `{id: ...}` refs; collect/raise on conflicting `route`/`type`/`role` definitions across files; support glob patterns)
- Create: `src/symphony_svts/tooling/lint.py` (~50 LOC: CLI/helper for conflict reporting + `build/spec-schema.json` generator with node ID & relation `enum`s)
- Test: `tests/test_phase5_story_lint_schema.py`

**Step 1: Write failing tests**
- Anchor-only `{id: RoleMaker}` in Story B does not overwrite `type: Role` with default `type: ViewState`.
- Conflicting `route` values for `MakerDashboardScreen` across two story files raises a file-and-key-specific `ValueError` in strict/lint mode.
- `generate_json_schema()` writes valid JSON Schema to `build/spec-schema.json`.

**Step 2: Run & verify failure, implement, run & verify pass**
Run: `.venv/bin/pytest tests/test_phase5_story_lint_schema.py -v`
Expected: PASS.

---

### Task 5: Phase 6 — `--story` Delta Filter, Deferred API Mocks & OpenAPI Drift

**Files:**
- Modify: `src/symphony_svts/plugin.py` (+25 LOC: `--story` edge filter + `--check-drift` option)
- Modify: `src/symphony_svts/behavior.py` (+10 LOC: when `Endpoint` has `deferred: true`, delegate to `default_external_service_handler` for `page.route` mocking)
- Create: `src/symphony_svts/tooling/drift.py` (~40 LOC: `detect_openapi_drift(spec, openapi_dict)` comparing `Endpoint` paths/methods against OpenAPI `paths`)
- Test: `tests/test_phase6_tdd_and_drift.py`

**Step 1: Write failing tests**
- `--story=stories/US-102.yaml` runs only skeletons containing edges from `US-102.yaml`.
- `Endpoint` with `deferred: true` emits `page.route(...)` instead of `page.request`.
- `detect_openapi_drift()` flags missing paths or HTTP method mismatches against an OpenAPI dict.

**Step 2: Run & verify failure, implement, run & verify pass**
Run: `.venv/bin/pytest -v`
Expected: PASS across all unit, contract, and `pytest-archon` architecture tests.
