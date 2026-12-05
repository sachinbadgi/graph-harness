# SYMPHONY-SVTS

A lean, open-source-first framework for capturing software requirements as a **typed What/How Knowledge Graph** and generating deterministic `pytest-playwright` tests via **Symbolically Verifiable Topology Synthesis (SVTS)**.

## Core Principles
1. **No LLM in verification loop:** 100% deterministic graph reasoning, cost-weighted set-cover, and symbolic oracles.
2. **Typed Dual-Graph (`What` ↔ `How`):**
   - **`What` Graph:** `Requirement`, `Rule`, `ConvergenceGate`, `ServiceDomain`, `BusinessEntity`, `AlertBarrier`, `ContractState`.
   - **`How` Graph:** `Role`, `ScreenState`, `ViewState`, `ModalState`, `ApiEndpointState`, `Endpoint`, `AuthSessionState`, `ExternalService`, `BatchJobState`, `AsyncQueueState`.
   - **Many-to-Many `BindingModel`:** Supports `policy: any_how` (cost-minimized: prefers low-cost API over UI), `policy: all_variants` (retains all channels), `inputs` (parameterizing reusable `How` nodes), and `invariant` assertions.
3. **Decoupled 3-Layer Architecture:**
   - **Layer 1:** Graph Engine & SVTS Solver (`symphony_svts.graph`, `symphony_svts.solver`)
   - **Layer 2:** Dual-Graph, Domain Schema & Codegen (`symphony_svts.dual_graph`, `symphony_svts.schema`, `symphony_svts.behavior`, `symphony_svts.codegen`)
   - **Layer 3:** Execution, Plugin & Tooling (`symphony_svts.plugin`, `symphony_svts.runtime`, `symphony_svts.tooling`)

## Quickstart

```bash
# Run unit, dual-graph, and architecture tests
.venv/bin/pytest tests/test_architecture.py tests/test_dual_graph_optimization.py -q

# Run live sample apps (Shopping & Commercial Lending)
.venv/bin/pytest tests/test_shopping_dual_graph.py tests/test_live_commercial_lending_ui.py -q
```

## CLI Tooling (`symphony_svts.tooling.cli`)

```bash
# Scaffold starter How graph from OpenAPI, then starter What graph from How
.venv/bin/python -m symphony_svts.tooling.cli scaffold openapi.json --out how.yaml
.venv/bin/python -m symphony_svts.tooling.cli scaffold-what how.yaml --out what.yaml

# Export typed JSON Schema (see pre-generated schemas/spec-schema.json)
.venv/bin/python -m symphony_svts.tooling.cli schema how.yaml --out schemas/spec-schema.json

# Lint modular specs and check OpenAPI drift
.venv/bin/python -m symphony_svts.tooling.cli lint examples/shopping
.venv/bin/python -m symphony_svts.tooling.cli drift spec.yaml openapi.json

# Measure dual-graph coverage & write JSON/HTML report
.venv/bin/python -m symphony_svts.tooling.cli coverage examples/commercial_lending_fullstack_spec.yaml --report-dir build/reports

# Generate standalone pytest-playwright tests from a merged spec YAML
.venv/bin/python -m symphony_svts.tooling.cli generate examples/commercial_lending_fullstack_spec.yaml --out tests/generated
```

## Sample Applications
- **Online Shopping (`shopping_app/` + `examples/shopping/`):** Demonstrates a frozen [how.yaml](examples/shopping/how.yaml) composed with three independent `What` specs ([what_base.yaml](examples/shopping/what_base.yaml), [what_thorough.yaml](examples/shopping/what_thorough.yaml), [what_rules.yaml](examples/shopping/what_rules.yaml)) without modifying `How`.
- **Commercial Lending (`lending_app/` + [examples/commercial_lending_fullstack_spec.yaml](examples/commercial_lending_fullstack_spec.yaml)):** Full-stack ACTUS/CDM/BIAN lending cockpit with Maker–Checker SoD, ARIA snapshots, and 100% dual-graph + RBAC coverage.

## Documentation & Agent Artifacts
- [AGENTS.md](AGENTS.md) — Agent entry point, invariants, and workflow
- [docs/AUTHORING_GUIDE.md](docs/AUTHORING_GUIDE.md) — Typed schema reference and AI/human authoring prompts
- [schemas/spec-schema.json](schemas/spec-schema.json) — Typed JSON Schema artifact
