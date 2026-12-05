# AGENTS.md — SYMPHONY-SVTS Contributor & Agent Guide

## Core Invariant
**100% deterministic verification loop.** Never introduce LLM calls into `src/symphony_svts/`. AI agents may draft or refine YAML specs upstream; the framework compiles, measures coverage, synthesizes tests, and executes Playwright assertions deterministically.

**No manual app or E2E tests.** Never write manual `tests/test_*.py` files that import `lending_app`, `shopping_app`, or `example_app` (enforced by `test_no_manual_sample_app_tests` in `tests/test_architecture.py` and `.github/workflows/ci.yml`). All application and E2E tests must be generated deterministically from YAML specs via `symphony_svts.tooling.cli generate`.

## Repository Map
- `src/symphony_svts/` — Core engine (`graph.py`, `solver.py`, `dual_graph.py`, `schema.py`, `behavior.py`, `codegen.py`, `plugin.py`, `runtime.py`)
- `src/symphony_svts/tooling/` — CLI & developer tools (`cli.py`, `scaffold.py`, `lint.py`, `report.py`, `drift.py`)
- `examples/shopping/` — Decoupled Dual-Graph sample (`how.yaml` + `what_base.yaml`, `what_thorough.yaml`, `what_rules.yaml`)
- `examples/commercial_lending/` — Decoupled Commercial Lending Dual-Graph sample (`how.yaml` + `what.yaml`, `1.0` coverage & RBAC)
- `examples/commercial_lending_fullstack_spec.yaml` — Legacy monolithic lending spec (referenced by `tests/test_architecture.py`)
- `.github/workflows/ci.yml` — Automated CI enforcing `lint`, `1.0` coverage, `generate`, and architecture suites
- `shopping_app/` & `lending_app/` — Zero-dependency Python HTTP sample apps
- `schemas/spec-schema.json` — Typed JSON Schema for `DomainSpec`, `WHAT_TYPES`, `HOW_TYPES`, and `BindingModel`
- `docs/AUTHORING_GUIDE.md` — Typed schema reference & prompt templates for drafting `how.yaml` / `what.yaml`

## Standard Agent Workflow
1. **Scaffold initial graphs deterministically:**
   ```bash
   .venv/bin/python -m symphony_svts.tooling.cli scaffold <openapi.json> --out how.yaml
   .venv/bin/python -m symphony_svts.tooling.cli scaffold-what how.yaml --out what.yaml
   ```
2. **Keep `What` and `How` strictly separated:**
   - `how.yaml`: only `HOW_TYPES` (`Role`, `ScreenState`, `ViewState`, `ApiEndpointState`, `Endpoint`, `ExternalService`, etc.). Keep `How` purely structural—do **not** embed `assert_payload`, `expect_text`, or `expect_alert` on `how*.yaml` nodes (enforced by `lint`). Use `aria_snapshot` headings for UI observability and parameterize inputs via `What` `bindings[].inputs` rather than duplicating `How` nodes.
   - `what.yaml`: only `WHAT_TYPES` (`Requirement`, `Rule`, `ConvergenceGate`, etc.) + `bindings` (housing `inputs` and `invariant` business assertions).
3. **Lint, measure gaps, and generate tests deterministically:**
   ```bash
   .venv/bin/python -m symphony_svts.tooling.cli lint examples/shopping
   .venv/bin/python -m symphony_svts.tooling.cli coverage <spec_or_dir> --report-dir build/reports
   .venv/bin/python -m symphony_svts.tooling.cli generate <spec_or_dir> --out tests/generated
   ```
   Iterate until all four coverage gates pass (`1.0` / 100%, enforced by `.github/workflows/ci.yml` and reported in `build/reports/svts-report.json`):
   - `unbound_whats == []` & `binding_satisfaction == 1.0` (`What` obligations satisfied)
   - `how_node_coverage == 1.0` (`uncovered_how_nodes == []`)
   - `how_edge_coverage == 1.0` (`uncovered_how_edges == []`)
   - `rbac_matrix_coverage == 1.0` (`rbac_gaps == []` across all `Role × allowed_roles` pairs)
4. **Verify tests & architectural budgets:**
   ```bash
   .venv/bin/pytest tests/test_architecture.py tests/test_finance_architecture.py tests/test_dual_graph_optimization.py -q
   ```
   Note: `test_lean_glue_code_budget` enforces strict LOC limits: `< 1090` on `src/symphony_svts/*.py`, `< 650` on `finance/`, and `< 250` on `tooling/`.

## Architectural Decisions & Trade-offs
- **Chosen — Table-Driven Schema Validation (`schema.py`):** `REQUIRED_NODE_FIELDS` and `_HTTP_METHODS` validate core `HOW_TYPES` (`Endpoint`/`ApiEndpointState`, `ExternalService`, `AsyncQueueState`) post-merge in `validate_nodes()` / `load_spec()`, while `DomainSpec` keeps `extra="allow"` so partial modular specs and custom node types (`CustomWidget`, `Actor`) remain composable.
- **Chosen — Barrier & Form Codegen Fixes (`codegen.py`, `behavior.py`):** Edge-level `pi` barrier `expect_status` (e.g., `403`) overrides the target node's `expect_status`, `merged_invariants` `expect_status` propagates to the target step when `case_invariant` is absent, node-level `actor` triggers browser login, and `Content-Type: application/x-www-form-urlencoded` emits Playwright `form=` payloads. Core LOC cap was adjusted modestly from `1060` to `1090`.
- **Chosen — Linter Assertion Separation (`tooling/lint.py`):** `lint_spec_directory()` rejects `assert_payload`, `expect_text`, and `expect_alert` on `how*.yaml` nodes so business oracles stay unified in `What` `bindings[].invariant` rather than splitting across `How` and `What`.
- **Not Chosen — 17-Type Pydantic Discriminated Unions:** Rejected `Field(discriminator="type")` with `extra="forbid"` because it breaks omitted `type` defaults, anchor-only `{id}` merge stubs, and custom extension nodes while adding ~120–180 LOC for little downstream typing gain.
- **Deferred:** Replacing string/Jinja2 codegen with an AST/IR builder, parameterizing Layer 1 node-type strings in `solver.py`, adding `max_skeletons` bounds for large graphs, and converting `NODE_HANDLERS` into an instantiable `BehaviorRegistry`.
