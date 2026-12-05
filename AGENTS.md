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
   - `how.yaml`: only `HOW_TYPES` (`Role`, `ScreenState`, `ViewState`, `ApiEndpointState`, `Endpoint`, `ExternalService`, etc.). Parameterize inputs via `What` `bindings[].inputs` rather than duplicating `How` nodes.
   - `what.yaml`: only `WHAT_TYPES` (`Requirement`, `Rule`, `ConvergenceGate`, etc.) + `bindings`.
3. **Lint, measure gaps, and generate tests deterministically:**
   ```bash
   .venv/bin/python -m symphony_svts.tooling.cli lint examples/shopping
   .venv/bin/python -m symphony_svts.tooling.cli coverage <spec_or_dir> --report-dir build/reports
   .venv/bin/python -m symphony_svts.tooling.cli generate <spec_or_dir> --out tests/generated
   ```
   Iterate until `unbound_whats == []`, `binding_satisfaction == 1.0`, `how_node_coverage == 1.0`, `how_edge_coverage == 1.0`, and `rbac_matrix_coverage == 1.0`.
4. **Verify tests & architectural budgets:**
   ```bash
   .venv/bin/pytest tests/test_architecture.py tests/test_finance_architecture.py tests/test_dual_graph_optimization.py -q
   ```
   Note: `test_lean_glue_code_budget` enforces strict LOC limits: `< 1060` on `src/symphony_svts/*.py`, `< 650` on `finance/`, and `< 250` on `tooling/`.
