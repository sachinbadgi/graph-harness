# AGENTS.md — SYMPHONY-SVTS Contributor & Agent Guide

## Core Invariant
**100% deterministic verification loop.** Never introduce LLM calls into `src/symphony_svts/`. AI agents may draft or refine YAML specs upstream; the framework compiles, measures coverage, synthesizes tests, and executes Playwright assertions deterministically.

**Specification-First & Red-Green-Refactor (MANDATORY — never jump directly to application code).**
1. **Spec First:** For any new feature or enhancement, update `openapi.json`, `how.yaml`, and `what.yaml` **before** editing application code (`lending_app/`, `shopping_app/`, etc.).
2. **Generate & Verify RED:** Run `lint`, `coverage` (`1.0` across all gates), and `cli generate`, then execute the generated Playwright/pytest suite against the unmodified app and observe **RED** failures for the new requirements.
3. **Implement to GREEN:** Only after the generated tests fail RED, implement the minimal application code to turn every generated test **GREEN**, then re-run full verification.

**No manual app or E2E tests.** Never write manual `tests/test_*.py` files that import `lending_app`, `shopping_app`, or `example_app` (enforced by `test_no_manual_sample_app_tests` in `tests/test_architecture.py` and `.github/workflows/ci.yml`). All application and E2E tests must be generated deterministically from YAML specs via `symphony_svts.tooling.cli generate`.

## Repository Map
- `src/symphony_svts/` — Core engine (`graph.py`, `solver.py`, `dual_graph.py`, `schema.py`, `behavior.py`, `codegen.py`, `plugin.py`, `runtime.py`)
- `src/symphony_svts/temporal/` — `G_when` temporal slicing & epoch diffing (`when_graph.py`, `diff.py`)
- `src/symphony_svts/profiles/` — Default composable starter profiles (`how_profiles.py`, `when_profiles.py`, `code_how_profiles.py`, `init_app.py`)
- `src/symphony_svts/advisors/` — Zero-runtime-coupling design-time advisors (`__init__.py`, `ux_ifml.py`, `finance.py`) via `symphony_svts.design`
- `src/symphony_svts/fixtures/` — Opt-in runtime fixture manager (`FixtureManager` topo setup + LIFO teardown), context loader, and `LocalStubServer`
- `src/symphony_svts/verify/` — Fail-closed executed-evidence verification (`__init__.py`), progressive SDLC depth (`depth.py`), and lazy CLI extensions (`cli_ext.py`)
- `src/symphony_svts/tooling/` — CLI & developer tools (`cli.py`, `scaffold.py`, `lint.py`, `report.py`, `drift.py`)
- `src/symphony_svts/reverse/` — AST reverse-engineering & `CodeHow` bridge (`indexer.py`, `extractors.py`, `emitter.py`, `bridge.py`, `unit_codegen.py`)
- `src/symphony_svts/finance/` — Isolated opt-in domain extension subpackage (`symphony_svts.domains`, never auto-loaded or imported by Core/Tooling)
- `standards/profiles/` — Built-in declarative starter profile catalogs (`how.yaml`, `when.yaml`, `code_how.yaml`)
- `examples/lal_kitab_plugin/` & `examples/property_search_plugin/` — Decoupled app-specific design-time advisor plugins (moved out of core)
- `examples/property_search/` — Decoupled Tri-Graph sample (`how.yaml`, `what.yaml`, `when.yaml`, `code_how.yaml`) consuming the `karaka-kg` property domain
- `examples/lal_kitab/` — Live Tri-Graph + `CodeHow` sample targeting sibling `lal-kitab-v4` app
- `examples/commercial_lending/` — Decoupled Commercial Lending Tri-Graph sample (`how.yaml` + `what.yaml` + `when.yaml` + `code_how.yaml`, `1.0` coverage & RBAC)
- `examples/commercial_lending_fullstack_spec.yaml` — Legacy monolithic lending spec (referenced by `tests/test_architecture.py`)
- `.github/workflows/ci.yml` — Automated CI enforcing `lint`, `1.0` coverage, `generate`, and architecture suites
- `shopping_app/` & `lending_app/` — Zero-dependency Python HTTP sample apps
- `schemas/spec-schema.json` — Typed JSON Schema for `DomainSpec`, `WHAT_TYPES`, `HOW_TYPES`, and `BindingModel`
- `docs/AUTHORING_GUIDE.md` — Typed schema reference & prompt templates for drafting `how.yaml` / `what.yaml`

## Standard Agent Workflow
1. **Scaffold initial graphs deterministically:**
   ```bash
   .venv/bin/python -m symphony_svts.tooling.cli init-app <openapi.json> --repo-root <repo> --out <spec_dir> --domain <Name>
   .venv/bin/python -m symphony_svts.tooling.cli scaffold <openapi.json> --out how.yaml
   .venv/bin/python -m symphony_svts.tooling.cli scaffold-what how.yaml --out what.yaml
   ```
   - Domain plugins are **strictly opt-in** per spec via `plugins:` (core `WHAT_TYPES` contains only `CORE_WHAT_TYPES`; finance types live in `symphony_svts.finance`).
   - Design-time advisors (`design-guide`, `design-check`) use `symphony_svts.design` entry points and `params.design.<plugin>_bindings`.
   - Additional CLI commands: `generate-arch-tests`, `verify --evidence <trace.jsonl> --fail-on-unverified`, `depth-check` / `--depth L1|L2|L3` on `lint` and `coverage`.
2. **Keep `What` and `How` strictly separated:**
   - `how.yaml`: only `HOW_TYPES` (`Role`, `ScreenState`, `ViewState`, `ApiEndpointState`, `Endpoint`, `ExternalService`, etc.). Keep `How` purely structural—do **not** embed `assert_payload`, `expect_text`, or `expect_alert` on `how*.yaml` nodes (enforced by `lint`). Use `aria_snapshot` headings for UI observability and parameterize inputs via `What` `bindings[].inputs` rather than duplicating `How` nodes.
   - `what.yaml`: only `WHAT_TYPES` (`Requirement`, `Rule`, `ConvergenceGate`, etc.) + `bindings` (housing `inputs` and `invariant` business assertions).
   - **Upstream EGM Spec Gate (`svts-egm-spec-gate`):** When drafting `what.yaml` from a PO/BA brief or `standards/` (FIBO, BIAN, ACTUS, Basel III, FINOS CDM), use `egm-brainstorm` + `egm-review` (`egm-zoom-out`, `egm-codebase-details`, `egm-design`) upstream to verify requirement completeness and accuracy while blocking scope creep, gold-plating, and duplicate rules—never inside `src/symphony_svts/`.
   - **High-Level `What` / Deep Test Generation / Tracked TODOs:** Keep `what.yaml` concise and business-level; push deep operator, boundary, and matrix invariants into `code_how.yaml` and generated tests. Unaligned logic (`unbound_how` / `unbound_what`) is automatically emitted by `generate_tests()` as `alignment_todos.json` and `test_svts_alignment_todos.py` (`TODO[UPLIFT_OR_DISCARD]`) so every gap is triaged as a requirement uplift or a clean discard.
3. **Lint, measure gaps, and generate tests deterministically:**
   ```bash
   .venv/bin/python -m symphony_svts.tooling.cli lint examples/commercial_lending --strict-completeness
   .venv/bin/python -m symphony_svts.tooling.cli coverage <spec_or_dir> --report-dir build/reports
   .venv/bin/python -m symphony_svts.tooling.cli generate <spec_or_dir> --out tests/generated
   ```
   Iterate until all coverage gates pass (`1.0` / 100%, enforced by `.github/workflows/ci.yml` and reported in `build/reports/svts-report.json`):
   - `unbound_whats == []` & `binding_satisfaction == 1.0` (`What` obligations satisfied)
   - `how_node_coverage == 1.0` (`uncovered_how_nodes == []`)
   - `how_edge_coverage == 1.0` (`uncovered_how_edges == []`)
   - `rbac_matrix_coverage == 1.0` (`rbac_gaps == []` across all `Role × allowed_roles` pairs)
   - `auth_matrix_coverage == 1.0` (`auth_gaps == []`) & `state_matrix_coverage == 1.0` (`state_gaps == []`)
4. **Verify tests & architectural budgets:**
   ```bash
   .venv/bin/pytest tests/test_architecture.py tests/test_finance_architecture.py tests/test_dual_graph_optimization.py tests/test_framework_refinements.py -q
   ```
   Note: `test_lean_glue_code_budget` enforces strict LOC limits: `< 1380` on `src/symphony_svts/*.py`, `< 560` on `tooling/`, `< 680` on `reverse/`, `< 985` on `finance/`, `< 220` on `temporal/`, `< 420` on `profiles/`, `< 320` on `advisors/`, `< 300` on `verify/`, and `< 220` on `fixtures/`.

## Architecture Terminology
- **SVTS Tri-Graph (`What` ↔ `TestHow`/`CodeHow` ↔ `When`):** Deterministic test-synthesis graph (`G_what` requirements/rules, `G_how` UI/API/Code mechanics, `G_when` temporal epochs). Note: `docs/Evolve-on-Graph (EoG)...md` describes an upstream LLM-guided `G_macro ↔ G_micro` knowledge-graph research architecture, which is separate from the zero-LLM deterministic SVTS engine.
- **Canonical Topology Motifs:** `1p`/`2p`/`3p` (1/2/3-hop paths), `2i` (convergent multi-predecessor intersection), `ip` (multi-branch path), `pi` (path into negative/RBAC `403` barrier).

## Architectural Decisions & Trade-offs
- **Chosen — Table-Driven Schema Validation & Explicit `lifecycle` (`schema.py`, `tooling/report.py`):** `REQUIRED_NODE_FIELDS` and `_HTTP_METHODS` validate core `HOW_TYPES` (`Endpoint`/`ApiEndpointState`, `ExternalService`, `AsyncQueueState`) post-merge in `validate_nodes()` / `load_spec()`, `NodeModel`/`EdgeModel` keep `extra="allow"` so partial modular specs and custom node types remain composable, and `DomainSpec` declares `lifecycle: Optional[Dict[str, Any]] = None` (propagated by `merge_specs`) so `compute_dual_coverage` evaluates `state_matrix_coverage` rather than returning `1.0` vacuously.
- **Chosen — Barrier Role Pinning & Positive `2i` Predecessors (`behavior.py`, `solver.py`, `codegen.py`):** Edge-level `pi` barrier `expect_status` (e.g., `403`) overrides the target node's `expect_status`, `merged_invariants` `expect_status` propagates to the target step when `case_invariant` is absent, node-level `actor` triggers browser login (while `_ensure_actor` pins `ANONYMOUS` and active `pi` barrier roles so `node.actor` never bypasses security barriers), `sample_topologies` excludes `BLOCKED`/`DENIED`/`negation` predecessors from `2i` convergent intersections, and `Content-Type: application/x-www-form-urlencoded` emits Playwright `form=` payloads.
- **Chosen — Live E2E CI Gate (`.github/workflows/ci.yml`):** CI gates `auth_matrix_coverage` and `state_matrix_coverage` at `1.0` and executes generated Playwright suites against live `shopping_app` (`27/27`) and `lending_app` (`97/97`) servers.
- **Chosen — Linter Assertion Separation (`tooling/lint.py`):** `lint_spec_directory()` rejects `assert_payload`, `expect_text`, and `expect_alert` on `how*.yaml` nodes so business oracles stay unified in `What` `bindings[].invariant` rather than splitting across `How` and `What`.
- **Not Chosen — 17-Type Pydantic Discriminated Unions:** Rejected `Field(discriminator="type")` with `extra="forbid"` because it breaks omitted `type` defaults, anchor-only `{id}` merge stubs, and custom extension nodes while adding ~120–180 LOC for little downstream typing gain.
- **Not Chosen — Full Python AST Codegen Compiler:** Explicitly rejected replacing Jinja2/string-based codegen with an AST builder; doing so would require rewriting all `behavior.py` handlers and break the lean glue-code budget (`< 1380` core LOC). `StepIR` + `ast.parse()` verification provide structural safety without the rewrite.
- **Resolved:** `ui_types`/`api_types` and `role_type` from `TypeRegistry` are now forwarded into `verify_state_observability()` and `compile_spec()` (`codegen.py`), `is_negative_edge()` is wired, and untrusted `--registry` / `validate_code_how` adapter imports require explicit `--allow-untrusted-plugins` / `--allow-untrusted-adapters`.
