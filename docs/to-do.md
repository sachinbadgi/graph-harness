# SYMPHONY-SVTS: Framework Roadmap & Engineering To-Do List

This document captures the architectural vision, implemented milestones (Phases 1–6), and remaining enhancements for the **SYMPHONY-SVTS** (Symbolically Verifiable Topology Synthesis) Graph-Driven Testing Framework.

---

## Architecture Overview & Core Tenets

```
┌────────────────────────────────────────────────────────────────────────────────────────┐
│                   TYPED DUAL-GRAPH SPECIFICATIONS (how.yaml + what.yaml)               │
│     What Graph (Requirement, Rule, ConvergenceGate) ↔ How Graph (ScreenState, API)     │
└───────────────────────────────────────────┬────────────────────────────────────────────┘
                                            │
                                            ▼
┌────────────────────────────────────────────────────────────────────────────────────────┐
│                  SVTS & DUAL-GRAPH SOLVER (solver.py, dual_graph.py, graph.py)         │
│   Samples 6 Canonical EoG Motifs (1p, 2p, 3p, 2i, ip, pi) & Cost-Weighted Set-Cover   │
└───────────────────────────────────────────┬────────────────────────────────────────────┘
                                            │
                                            ▼
┌────────────────────────────────────────────────────────────────────────────────────────┐
│                 BEHAVIOR BINDING REGISTRY & CODEGEN (behavior.py, codegen.py)          │
│     Bridges What/How Bindings to Playwright ARIA Trees, APIRequestContext & Mocks      │
└───────────────────────────────────────────┬────────────────────────────────────────────┘
                                            │
                                            ▼
┌────────────────────────────────────────────────────────────────────────────────────────┐
│                   PYTEST-PLAYWRIGHT RUNTIME & CLI (plugin.py, tooling/)                │
│     Deterministic Execution, Dual-Graph Coverage Reports, Lint, Scaffold & Drift       │
└────────────────────────────────────────────────────────────────────────────────────────┘
```

- **Strict Zero-LLM Invariant**: 100% deterministic graph theory, cost-weighted set-cover, and symbolic oracles. Zero LLM calls in `src/symphony_svts/`.
- **Lean Code Budget**: Core (`src/symphony_svts/*.py`) `< 1090` LOC, `finance/` `< 650` LOC, and `tooling/` `< 375` LOC (verified by `tests/test_architecture.py::test_lean_glue_code_budget` and `pytest-archon`).
- **Semantic UI/UX Decoupling**: Pure W3C Accessibility Trees (`to_match_aria_snapshot`, `get_by_role`, `get_by_label`), eliminating brittle CSS/XPath locators.
- **Unified Full-Stack Verification**: UI screens, backend APIs, RBAC SoD matrices, entity state lifecycles, and mathematical invariants verified in one runner.

---

## Phase 1: Baseline Knowledge Graph & SVTS Solver ✅

- [x] **Layer 1: Knowledge Graph Engine (`src/symphony_svts/graph.py`)**
  - [x] `networkx.DiGraph` builder (`build_kg`), DAG cycle validation (`validate_dag`), state observability (`verify_state_observability`), and min-cut fault isolation (`diagnose_failure`).
- [x] **Layer 1: SVTS Reasoning Solver (`src/symphony_svts/solver.py`)**
  - [x] Synthesis of 6 canonical EoG reasoning topologies (`1p`, `2p`, `3p`, `2i`, `ip`, `pi`) and RBAC negative barriers (`synthesize_rbac_barriers`).
  - [x] Greedy edge set-cover minimization (`minimize_tests`) and coverage calculation (`compute_coverage`).
- [x] **Layer 2: Domain Schema & Codegen (`src/symphony_svts/schema.py`, `codegen.py`)**
  - [x] Pydantic v2 schemas (`NodeModel`, `EdgeModel`, `BindingModel`, `DomainSpec`) with `extra="allow"`, plus table-driven `REQUIRED_NODE_FIELDS` / `_HTTP_METHODS` validation in `validate_nodes()` (chosen over 17-type discriminated unions to preserve modular `{id}` stubs, custom node types, and the `< 1090` LOC budget).
  - [x] Deterministic boundary value calculator (`generate_boundary_values`) and Jinja2 test compiler (`render_skeleton_test`, `generate_tests`) with `pi` barrier `expect_status` override and node-level `actor` detection.
- [x] **Layer 2: Behavior Binding Registry (`src/symphony_svts/behavior.py`)**
  - [x] Extensible decorators (`@register_node_handler`, `@register_relation_handler`) with W3C ARIA snapshots, `page.request`, dot-path `assert_payload`/`capture`, `click_link`, `select`, `wait_for`, and `press`.
- [x] **Layer 3: Runtime & Pytest Plugin (`src/symphony_svts/plugin.py`, `runtime.py`)**
  - [x] Pytest CLI flags (`--spec`, `--generate-only`, `--emit-tests`, `--out`, `--story`, `--coverage`, `--strict-spec`, `--check-drift`) and automatic registration of topology markers in `pytest_configure`.

---

## Phase 2: Enterprise Integration & Multi-Stage Journeys ✅

- [x] **3rd-Party External Service Integration (`ExternalService`)**
  - [x] Playwright network routing (`page.route()`) for online (`200 OK`) and degraded/offline (`503`) simulations; classified as API-channel compatible in `dual_graph.py`.
- [x] **Dynamic Test Data & Multi-Actor Context Switching**
  - [x] Domain-agnostic `generate_dynamic_data(schema)` and multi-context session isolation (`browser.new_context()`) for Maker–Checker SoD and multi-actor flows.

---

## Phase 3: Formal Business Rules, MCDC & Typed Dual-Graph ✅

- [x] **Typed Dual-Graph (`src/symphony_svts/dual_graph.py`)**
  - [x] Zero-copy `(G_what, G_how)` subgraph views (`build_dual_kg`), cost-weighted greedy set-cover (`minimize_dual_tests`), and `What` invariant/input propagation (`propagate_what_meta`).
  - [x] Many-to-many `BindingModel` supporting `policy: any_how` and `policy: all_variants` (including hybrid UI + API targets across skeleton unions).
- [x] **Compile-Time AST Safety Validator & MCDC `2i` Combinatorics**
  - [x] `validate_safe_expr(expr)` via `ast.parse(..., mode="eval")` in `codegen.py`.
  - [x] MCDC $N+2$ single-flip combinatorics (`synthesize_mcdc_2i`) and rule-anchored boundary violation cases.
- [x] **Mastery-Wired External Seeding**
  - [x] `mastery="external"` validation requiring `seed_endpoint`, `external_service`, or `intercept_url`.

---

## Phase 4: Financial Industry Standards (`src/symphony_svts/finance/`) ✅

- [x] **BIAN, FINOS-CDM & ACTUS Adapters (`bian.py`, `cdm.py`, `actus.py`)**
  - [x] Standards-backed commercial lending cockpit (`lending_app/app.py` loading `standards/cdm/eligible-collateral-schedule-1.json` + decoupled `examples/commercial_lending/{how,what}.yaml`) with Maker–Checker SoD, multi-actor `edge["actor"]` RBAC/codegen, and `1.0` dual-graph + RBAC coverage.
  - [x] Automated CI & ArchUnit enforcement (`test_no_manual_sample_app_tests` in `tests/test_architecture.py` + `.github/workflows/ci.yml`) banning manual sample-app tests in favor of spec-generated tests.

---

## Phase 5: Modular Specs, Linter & JSON Schema Tooling ✅

- [x] **Multi-File Spec Composition & Conflict Linter (`schema.py`, `tooling/lint.py`)**
  - [x] `load_spec_directory` and `merge_specs` preserving anchor-only `{id: ...}` refs, `how.yaml` `base_url` precedence, and detecting key conflicts across files.
- [x] **Dynamic JSON Schema & Scaffolding (`tooling/cli.py`, `tooling/scaffold.py`)**
  - [x] `symphony-svts scaffold` (OpenAPI → `how.yaml`), `scaffold-what` (`how.yaml` → `what.yaml`), `schema` (`schemas/spec-schema.json`), `lint`, and `generate`.

---

## Phase 6: Shift-Left TDD, Deferred Mocks, Drift & Reporting ✅

- [x] **Story-Level TDD (`--story`), Deferred API Mocks & OpenAPI Drift (`tooling/drift.py`)**
  - [x] `--story` skeleton delta filtering in `plugin.py`, `deferred: true` endpoint mocking in `behavior.py`, and `detect_openapi_drift` in `tooling/drift.py`.
- [x] **Dual-Graph Coverage Reports (`tooling/report.py`) & Live E2E CI (`.github/workflows/ci.yml`)**
  - [x] `compute_dual_coverage` and `write_svts_report` outputting `unbound_whats`, `binding_satisfaction`, `how_node_coverage`, `how_edge_coverage`, `rbac_matrix_coverage`, `auth_matrix_coverage`, and `state_matrix_coverage` (backed by explicit `DomainSpec.lifecycle` propagation in `schema.py` / `merge_specs`).
  - [x] Security barrier role pinning in `_ensure_actor` (`behavior.py`), `BLOCKED`/`DENIED` filtering on `2i` intersections (`solver.py`), and live Playwright E2E execution against `shopping_app` and `lending_app` in CI.

---

## Remaining / Future Enhancements 🔲

- [ ] **Native Browser Dialog Support (`expect_dialog`)**
  - [ ] Wrap clicks in `with page.expect_event("dialog")` for `window.alert()` / `confirm()` flows (see [DEMOBLAZE_ASSESSMENT.md](DEMOBLAZE_ASSESSMENT.md)).
- [ ] **Ordered `steps` & CSS/Placeholder Fallbacks in `ViewState` / `ModalState`**
  - [ ] Support explicit `steps: [{click: ...}, {fill: ...}, {click: ...}]` ordering and `css:` / `placeholder:` fallbacks for legacy non-ARIA forms.
- [ ] **Scaling & Layer 1 Hygiene (Deferred)**
  - [ ] Parameterize hardcoded Layer 2 node-type strings in `solver.py`, add `max_skeletons` bounds to `sample_topologies` / `compute_prime_paths` for large graphs, and convert `NODE_HANDLERS` / `RELATION_HANDLERS` to an instantiable `BehaviorRegistry` when needed.

---

## File Layout Reference

```
graph-harness/
├── src/symphony_svts/
│   ├── __init__.py                     # Package exports
│   ├── graph.py                        # NetworkX DiGraph builder, DAG check, min-cut
│   ├── solver.py                       # 6 EoG motifs, MCDC 2i, RBAC barriers, set-cover
│   ├── dual_graph.py                   # What/How views, cost-weighted set-cover, propagation
│   ├── schema.py                       # Pydantic v2 schemas, merge_specs, directory loader
│   ├── behavior.py                     # Behavior Registry (ARIA, APIRequestContext, mocks)
│   ├── codegen.py                      # Jinja2 renderer, AST validator, boundary & dynamic data
│   ├── runtime.py                      # Execution trace logger
│   ├── plugin.py                       # Pytest plugin hooks & marker registration
│   ├── finance/                        # BIAN, FINOS-CDM, ACTUS adapters
│   └── tooling/                        # CLI (cli.py, scaffold.py, lint.py, report.py, drift.py)
│
├── shopping_app/ & examples/shopping/            # Frozen how.yaml + swappable what_*.yaml sample
├── lending_app/ & examples/commercial_lending/   # Commercial lending decoupled how.yaml + what.yaml & app
├── schemas/spec-schema.json            # Generated typed JSON Schema
├── docs/                               # AUTHORING_GUIDE.md, assessments, plans, to-do.md
└── tests/                              # Architecture, unit, contract, and live Playwright suites
```

---

## Core Framework / Finance Layer Backlog

- [ ] **Pluggable Finance Standards Registry (`src/symphony_svts/finance/dispatcher.py`):** Replace hardcoded `StandardType` enum & `route_node()` branches with a `STANDARD_REGISTRY` + `register_standard(name, handler)` hook (mirroring `behavior.py`'s `@register_node_handler`) so additional standards (`MISMO`, `ISO_20022`, `BASEL_III`, `OMG_IFML`) plug in without modifying `src/symphony_svts/finance/` (currently 713 non-comment LOC vs. `< 650` budget). See [2026-12-08-pluggable-finance-standards-registry.md](learnings/2026-12-08-pluggable-finance-standards-registry.md).
