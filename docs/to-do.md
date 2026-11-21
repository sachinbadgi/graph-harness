# SYMPHONY-SVTS: Framework Roadmap & Engineering To-Do List

This document captures the comprehensive architectural vision, implemented baselines, enterprise extensions, and upcoming implementation milestones discussed for the **SYMPHONY-SVTS** (Symbolically Verifiable Topology Synthesis) Graph-Driven Testing Framework.

---

## Architecture Overview & Core Tenets

```
┌────────────────────────────────────────────────────────────────────────────────────────┐
│                          REQUIREMENTS KNOWLEDGE GRAPH (spec.yaml)                      │
│            Captures strictly the "Why & What" (Processes, Entities, Rules, UI)          │
└───────────────────────────────────────────┬────────────────────────────────────────────┘
                                            │
                                            ▼
┌────────────────────────────────────────────────────────────────────────────────────────┐
│                        SVTS ENGINE (symphony_svts.solver & graph)                      │
│     Samples 6 Canonical EoG Reasoning Motifs (1p, 2p, 3p, 2i, ip, pi) & Set-Cover Cover│
└───────────────────────────────────────────┬────────────────────────────────────────────┘
                                            │
                                            ▼
┌────────────────────────────────────────────────────────────────────────────────────────┐
│                       BEHAVIOR BINDING REGISTRY (symphony_svts.behavior)               │
│          Bridges "Why & What" to Operational "How" (Playwright Aria Trees & API)       │
└───────────────────────────────────────────┬────────────────────────────────────────────┘
                                            │
                                            ▼
┌────────────────────────────────────────────────────────────────────────────────────────┐
│                           PYTEST-PLAYWRIGHT EXECUTION RUNTIME                          │
│     Unified Full-Stack E2E Browser & APIRequestContext Execution (<2.7s for 50 tests)  │
└────────────────────────────────────────────────────────────────────────────────────────┘
```

- **Strict Zero-LLM Invariant**: 100% deterministic graph theory and set queries. Zero non-deterministic prompt loops.
- **Lean Code Budget**: Core framework glue code maintained under **350 LOC** (currently 332 LOC verified by `pytest-archon`).
- **Semantic UI/UX Decoupling**: Pure W3C Accessibility Trees (`to_match_aria_snapshot`), eliminating brittle CSS/XPath locators and Page Object Models.
- **Unified Full-Stack Verification**: UI screens, backend APIs, entity state lifecycles, and mathematical invariants verified in the same test runner.

---

## Phase 1: Completed & Verified Baseline ✅

- [x] **Layer 1: Knowledge Graph Engine (`src/symphony_svts/graph.py`)**
  - [x] In-memory `networkx.DiGraph` builder (`build_kg`).
  - [x] Deterministic DAG cycle validation (`validate_dag`, `CycleDetectedError`).
  - [x] Min-cut fault isolation diagnostic (`diagnose_failure`) for post-failure root cause analysis.
- [x] **Layer 1: SVTS Reasoning Solver (`src/symphony_svts/solver.py`)**
  - [x] Full synthesis of the 6 canonical EoG reasoning topologies:
    - [x] $1p$ (Single projection / atomic step).
    - [x] $2p$ & $3p$ (Chained multi-hop journeys).
    - [x] $2i$ (Two-way convergent intersection / conjunctive multi-condition gate).
    - [x] $ip$ (Intersection $\to$ projection / hand-off).
    - [x] $pi$ (Projection $\to$ intersection / negation & security barrier).
  - [x] Greedy edge set-cover minimization (`minimize_tests`) guaranteeing 100% edge coverage with minimal test count.
  - [x] Graph coverage calculator (`compute_coverage`).
- [x] **Layer 2: Domain Schema & Codegen (`src/symphony_svts/schema.py`, `codegen.py`)**
  - [x] Pydantic v2 schemas (`NodeModel`, `EdgeModel`, `DomainSpec`) with `extra="allow"` for arbitrary domain attributes.
  - [x] Deterministic boundary value calculator (`generate_boundary_values`) for edge threshold testing ($\pm \epsilon$).
  - [x] Jinja2 test template compiler (`render_skeleton_test`, `generate_tests`).
- [x] **Layer 2: Behavior Binding Registry (`src/symphony_svts/behavior.py`)**
  - [x] Extensible decorators (`@register_node_handler`, `@register_relation_handler`).
  - [x] Default handlers for `ViewState` (Aria snapshots), `Endpoint` (`page.request`), and generic `Invariant` relations.
- [x] **Layer 3: Runtime & Pytest Plugin (`src/symphony_svts/plugin.py`, `runtime.py`)**
  - [x] Pytest CLI flags: `--spec`, `--generate-only`, `--out`.
  - [x] `ExecutionTraceLogger` for graph traversal event logging.
- [x] **Reference Application & Verification (`example_app/app.py`, `tests/`)**
  - [x] Standalone ShopSphere web app with W3C accessible UI and JSON APIs.
  - [x] ArchUnit tests (`test_architecture.py`) enforcing layer isolation, banned LLM packages, and code budget (< 350 LOC).
  - [x] 50 tests fully green in 2.60s.

---

## Phase 2: Enterprise Integration & Multi-Stage Journey Engine ✅

- [x] **3rd-Party External Service Integration (Available vs. Unavailable)**
  - [x] Added `ExternalService` node representation in graph and Behavior Registry.
  - [x] Native Playwright network routing (`page.route()`) simulating:
    - [x] **Online Mode (`200 OK`)**: Successful third-party authorization.
    - [x] **Offline Mode (`503 Service Unavailable` / timeout)**: Graceful degradation, circuit breakers, and deferred retry alerts.
  - [x] Demonstrated with payment gateway integration tests in `test_integrations_and_dynamic_journeys.py`.
- [x] **Generic Dynamic Test Data Generation**
  - [x] Built domain-agnostic `generate_dynamic_data(schema)` in `codegen.py` parameter-driven by field types (`uuid`, `token`, `timestamp`, `email`, `string`).
  - [x] Generates non-colliding runtime payloads for isolated journey execution.
- [x] **Multi-Stage Journeys Across Distinct User Actors**
  - [x] Multi-context session isolation (`browser.new_context()`).
  - [x] Demonstrated end-to-end: Customer creates dynamic order in Stage 1 $\to$ Admin inspects and fulfills that specific order in Stage 2 via Aria Snapshots.

---

## Phase 3: Formal Business Rules & Expression Evaluator Engine 🔲

- [ ] **Common Expression Language (CEL) / Python AST Expression Evaluator**
  - [ ] Add support for inline boolean/computational expressions on edge conditions (e.g. `condition: "cart_total >= 100.0 && tier == 'gold'"`).
  - [ ] Use Python's built-in `ast.parse(expr, mode='eval')` to validate and compile expressions into native assertions without third-party parser dependencies.
  - [ ] Support cross-field mathematical invariants (e.g., `rule: "withdrawal + fee <= current_balance"`).
- [ ] **Entity Lifecycle State Machine Validator**
  - [ ] Add explicit state transition validation for `BusinessEntity` nodes:
    - [ ] `entity.states`: `["DRAFT", "PENDING_APPROVAL", "APPROVED", "REJECTED", "DISBURSED"]`.
    - [ ] `edge.transition`: `from_state` $\to$ `to_state`.
  - [ ] Detect invalid or orphaned state transitions at graph compilation time.
- [ ] **Truth-Table Combinatorial Generator for $2i$ Motifs**
  - [ ] Automatically synthesize full truth-table permutation matrices for multi-condition convergent gates:
    - [ ] Condition A = False, Condition B = False $\implies$ Rejection.
    - [ ] Condition A = True,  Condition B = False $\implies$ Rejection.
    - [ ] Condition A = False, Condition B = True  $\implies$ Rejection.
    - [ ] Condition A = True,  Condition B = True   $\implies$ Gate Pass.

---

## Phase 4: BIAN & FINOS-CDM Industry Standard Ingestors 🔲

- [ ] **BIAN (Banking Industry Architecture Network) Ingestor**
  - [ ] Create a lightweight CLI utility (`symphony-svts ingest-bian --spec=openapi.json`) to convert BIAN v12 OpenAPI specifications into SYMPHONY graph nodes:
    - [ ] BIAN Service Domains $\to$ `ServiceDomain` nodes with `control_record` attributes.
    - [ ] BIAN Semantic Operations (`Initiate`, `Execute`, `Update`, `Retrieve`) $\to$ `Endpoint` nodes.
    - [ ] Input/Output Control Record schemas $\to$ `BusinessEntity` payload models.
  - [ ] Provide sample BIAN specification slice for `Payment Execution` and `Current Account`.
- [ ] **FINOS-CDM (Common Domain Model) Integration**
  - [ ] Ingest FINOS-CDM JSON Schemas into `BusinessEntity` nodes for capital markets products (e.g., `InterestRateSwap`, `RepurchaseAgreement`).
  - [ ] Map CDM trade lifecycle events (`ContractFormation`, `Allocation`, `Settlement`) to process steps and state transition edges.
  - [ ] Bind official open-source `finos-cdm` Python bindings in the Behavior Registry to compute mathematical cash flow and settlement oracles.

---

## Phase 5: "1 Story = 1 YAML" BA Tooling & IDE Intellisense 🔲

- [ ] **Delta Story Subgraph Loader (Multi-File Graph Union)**
  - [ ] Enable `load_spec()` to accept directory glob patterns (e.g., `--spec="stories/**/*.yaml"`).
  - [ ] Implement graph union algorithm:
    $$G_{\text{full}} = G_{\text{core}} \cup \Delta G_{\text{story\_1}} \cup \Delta G_{\text{story\_2}} \dots$$
  - [ ] Support referencing existing anchor nodes by bare `id` without re-declaring existing properties.
- [ ] **Deterministic Conflict Linter (`symphony-svts lint`)**
  - [ ] Detect and report conflicting node definitions across user stories:
    - [ ] E.g., Story A declares `page_dashboard` at route `/dashboard`, Story B re-declares it at `/user/dashboard`.
    - [ ] Provide clean, line-numbered linter error messages pinpointing the exact conflicting YAML files and keys.
- [ ] **Dynamic JSON Schema Generator for IDE Autocompletion**
  - [ ] Implement `symphony-svts update-schema` command that:
    - [ ] Reads all existing node IDs and relations from the base graph.
    - [ ] Outputs a standard JSON Schema (`spec-schema.json`) with `enum` definitions for known node IDs.
  - [ ] Configure Red Hat YAML Language Server (`# yaml-language-server: $schema=...`) to provide:
    - [ ] Autocompletion dropdowns for `source:` and `target:` when typing in VS Code, Cursor, or JetBrains.
    - [ ] Hover tooltips showing the route, role, and description of existing nodes.
    - [ ] Inline squiggly red warnings for misspelled node IDs or invalid relation verbs.

---

## Phase 6: Shift-Left TDD Pipeline & Progressive Fidelity 🔲

- [ ] **Story-Level TDD Test Generation (`--story` Flag)**
  - [ ] Add `--story=stories/US-102.yaml` flag to pytest plugin to generate tests strictly for newly introduced edges $\Delta E_{\text{story}}$.
  - [ ] Support generating tests that initially fail (**RED**) before backend or UI implementation exists.
- [ ] **Deferred API Contract Support (Late Technical Binding)**
  - [ ] Formalize Phase 1 (UI + Business Rules only) $\to$ Phase 2 (API Endpoint binding) transition:
    - [ ] Allow UI `ViewState` nodes to execute against wildcard mock routes (`page.route('**/api/**', ...)`) until backend engineers bind concrete endpoints.
    - [ ] Support OpenAPI diffing to detect when implemented backend APIs diverge from the requirements graph.
- [ ] **CI/CD Quality Gates & Trace Artifact Publishing**
  - [ ] Output structured test execution results via `pytest-json-report` to `build/reports/svts-report.json`.
  - [ ] Generate HTML coverage dashboard visualizing:
    - [ ] 100% edge coverage confirmation.
    - [ ] Min-cut diagnostic graphs for any failed tests.
    - [ ] Traceability matrix: User Story ID $\leftrightarrow$ Graph Edge $\leftrightarrow$ Executed Playwright Test $\leftrightarrow$ Playwright `trace.zip`.

---

## File Layout Reference

```
graph-harness/
├── src/symphony_svts/                  # Core Framework (< 350 LOC)
│   ├── __init__.py                     # Clean package exports
│   ├── graph.py                        # NetworkX DiGraph builder, DAG cycle check, min-cut
│   ├── solver.py                       # 6 EoG motifs (1p, 2p, 3p, 2i, ip, pi) & set-cover
│   ├── schema.py                       # Pydantic v2 schemas with extra="allow"
│   ├── behavior.py                     # Behavior Registry (Aria snapshots, page.request, mocks)
│   ├── codegen.py                      # Jinja2 renderer, boundary & dynamic data generator
│   ├── runtime.py                      # Execution trace logger
│   └── plugin.py                       # Pytest plugin hooks (--spec, --generate-only, --out)
│
├── example_app/                        # Reference Application
│   └── app.py                          # ShopSphere zero-dependency HTTP web app
│
├── examples/                           # Concrete Domain Specifications
│   └── ecommerce_spec.yaml             # ShopSphere full requirements knowledge graph
│
├── docs/                               # Documentation & Specifications
│   ├── design.html                     # Interactive 3-layer architecture specification
│   ├── to-do.md                        # Framework roadmap & engineering tasks (this file)
│   └── plans/                          # Implementation history & session plans
│
└── tests/                              # Comprehensive Verification Suite
    ├── test_architecture.py            # ArchUnit rules (zero LLM, layer isolation, LOC budget)
    ├── test_behavior_codegen.py        # Behavior registry statement tests
    ├── test_example_app.py             # Live HTTP server route tests
    ├── test_integrations_and_dynamic_journeys.py  # 3rd-party integration & multi-user tests
    ├── test_live_e2e_svts.py           # Live E2E Playwright verification tests
    ├── test_server_fixture.py          # Ephemeral server fixture tests
    ├── test_spec_validation.py         # Spec schema and topology discovery tests
    ├── test_svts_contract.py           # End-to-end SVTS workflow contract tests
    └── generated/                      # Automatically generated tests from spec.yaml
```
