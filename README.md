# SYMPHONY-SVTS

A lean, open-source-first framework for capturing software requirements as a Knowledge Graph and generating deterministic automated tests via Symbolically Verifiable Topology Synthesis (SVTS).

## Core Principles
1. **No LLM in verification loop:** 100% deterministic graph reasoning and symbolic oracles.
2. **Open-source first:** Leverages `networkx`, `pydantic`, `Jinja2`, `pytest`, `pytest-playwright`.
3. **Decoupled 3-layer architecture:**
   - Layer 1: Graph Engine & SVTS Solver (`symphony_svts.graph`, `symphony_svts.solver`)
   - Layer 2: Domain Schema & Code Generation (`symphony_svts.schema`, `symphony_svts.codegen`)
   - Layer 3: Test Execution & Fixtures (`symphony_svts.plugin`, `symphony_svts.runtime`)
