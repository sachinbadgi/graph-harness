# Architecture Design: Financial Services Extension Layer (BIAN + ACTUS + FINOS CDM)

**Date**: 2026-11-22  
**Status**: Approved  
**Framework**: SYMPHONY-SVTS (Symbolically Verifiable Topology Synthesis)  
**Target Module**: `symphony_svts.finance`

---

## 1. Executive Summary

This document specifies the architecture for extending the **SYMPHONY-SVTS** framework with a modular, standards-based **Financial Services Extension Layer** (`symphony_svts.finance`). 

Rather than authoring proprietary lending requirements from scratch, the framework leverages and interweaves three foundational, open-source industry standards:
1. **BIAN (Banking Industry Architecture Network)**: Defines macro-level service domain boundaries (e.g., *Collateral Asset Administration*, *Collateral Allocation Management*, *Corporate Loan*), control records, action terms, and OpenAPI 3.x payload specifications.
2. **ACTUS (Algorithmic Contract Types Unified Standards)**: Supplies the deterministic state machine and cash-flow engine for commercial debt instruments (`PAM` - Principal at Maturity, `CLM` - Credit Line, `LAM` - Linear Amortizer).
3. **FINOS CDM (Common Domain Model)**: Supplies standardized eligible collateral schedules, haircut discount matrices, mark-to-market valuation models, and margin call/substitution workflows.

The core generic SYMPHONY-SVTS framework remains 100% domain-agnostic, lightweight, and strictly under the `<350 LOC` budget, delegating all domain logic and financial mathematics to the modular `finance` package.

---

## 2. Decoupled Architecture

```
┌────────────────────────────────────────────────────────────────────────────────────────┐
│                        CORE SYMPHONY-SVTS ENGINE (Domain-Agnostic)                     │
│                                                                                        │
│  Layer 1: Graph Engine & EoG Solver (networkx, 1p/2p/3p/2i/ip/pi, set-cover minimization)│
│  Layer 2: Domain Schema & Codegen (Pydantic v2, Jinja2 template compiler, boundary calc)│
│  Layer 3: Execution Runtime & Registry (Pytest, Playwright Aria, APIRequestContext)     │
└──────────────────────────────────────────▲─────────────────────────────────────────────┘
                                           │ Extends via adapters
┌──────────────────────────────────────────┴─────────────────────────────────────────────┐
│                   FINANCIAL SERVICES EXTENSION LAYER (symphony_svts.finance)           │
│                                                                                        │
│  ┌─────────────────────────┐  ┌───────────────────────────┐  ┌──────────────────────┐  │
│  │      BIAN Ingestor      │  │       ACTUS Engine        │  │    FINOS CDM Rule    │  │
│  │ (Service Domains, CR/BQ,│  │  (PAM/ANN/LAM/CLM State   │  │(Collateral Schedule, │  │
│  │  OpenAPI 3.x Payloads)  │  │   Machines, Cash Flows)   │  │ Valuation, Haircut)  │  │
│  └────────────┬────────────┘  └─────────────┬─────────────┘  └──────────┬───────────┘  │
│               │                             │                           │              │
│               ▼                             ▼                           ▼              │
│  ┌──────────────────────────────────────────────────────────────────────────────────┐  │
│  │                STANDARD DISPATCHER & FINANCIAL ORACLE COMPOSER                   │  │
│  │    • Ingests BIAN OpenAPI specs from bian-official/public                        │  │
│  │    • Translates BIAN Business Scenarios into SVTS EoG Topologies                 │  │
│  │    • Evaluates ACTUS and CDM mathematical state invariants at verification gates │  │
│  │    • Generates deterministic pytest suites against microservice APIs             │  │
│  └──────────────────────────────────────────────────────────────────────────────────┘  │
└────────────────────────────────────────────────────────────────────────────────────────┘
```

---

## 3. Triad Standards Responsibility Breakdown

| Aspect | BIAN (v13/14) | ACTUS | FINOS CDM |
| :--- | :--- | :--- | :--- |
| **Primary Scope** | Macro-level enterprise architecture & REST service boundaries. | Contract-level deterministic cash-flow and amortization state machines. | Post-trade lifecycle, capital markets contracts, and collateral/margin rules. |
| **Artifacts Ingested** | OpenAPI 3.x YAMLs from `bian-official/public` (`CollateralAllocationManagement.yaml`, `CorporateLoan.yaml`). | Contract Type algorithmic specifications (`PAM`, `CLM`, `LAM`) + State Transition Functions (STF). | Eligible collateral specifications, haircut tables, and Rune-compiled valuation/margin functions. |
| **Role in SVTS** | Graph nodes (Service Domains), directed edges (Action Terms), and payload models. | Symbolic invariants for loan balance, interest accruals, rate resets, and payment schedules. | Symbolic invariants for collateral eligibility, mark-to-market revaluations, and haircut discounts. |

---

## 4. Standard Dispatcher & Topology Routing

The framework selects and composes standards via the **Standard Dispatcher** in `symphony_svts.finance.dispatcher`:

### 4.1 Routing Logic
1. **Service Boundary / HTTP API Verification**: Routed to **`finance.bian`**. Validates that API endpoints conform to BIAN Semantic OpenAPI 3.x schemas and BIAN Action Terms (`Initiate`, `Update`, `Execute`, `Evaluate`, `Notify`).
2. **Debt & Cash-Flow State Invariants**: Routed to **`finance.actus`**. Evaluates whether the contract's nominal balance $N_t$, accrued interest $I_t$, and repayment schedules conform to ACTUS STF/POF definitions.
3. **Pledged Collateral & Haircut Invariants**: Routed to **`finance.cdm`**. Evaluates asset eligibility, discount rates, and margin thresholds.

### 4.2 Joint Composition: The Collateralized Lending $2i$ Convergence Motif
In commercial lending, neither ACTUS nor CDM alone solves the cross-domain verification problem. SYMPHONY-SVTS composes them using canonical **Edge-over-Graph (EoG)** motifs:

```
    [Corporate Loan State]                    [Pledged Collateral Assets]
      (ACTUS PAM / CLM)                          (FINOS CDM Portfolio)
              │                                            │
              ▼                                            ▼
    Outstanding Balance Et                       Net Haircut Collateral Ct
              │                                            │
              └─────────────────────┬──────────────────────┘
                                    │
                                    ▼
                         [BIAN Allocation Service]
                           (2i Intersection Gate)
                                    │
                           Invariant Check:
                         Ct >= Et * LTV_covenant
                                    │
                 ┌──────────────────┴──────────────────┐
                 ▼                                     ▼
             [Pass]                                 [Fail]
       Permit Drawdown                        Trigger BIAN Deficit Notice
       (Execute Loan Event)                   (pi Security Barrier)
```

---

## 5. Directory Structure & Implementation Layout

```
src/symphony_svts/
├── graph.py                 # Core DAG & graph engine (unchanged)
├── solver.py                # Core EoG motif solver & set cover (unchanged)
├── schema.py                # Core Pydantic node/edge schema models (unchanged)
├── codegen.py               # Core Jinja2 test template generator (unchanged)
├── behavior.py              # Core behavior binding registry (unchanged)
└── finance/                 # Modular Financial Services Extension
    ├── __init__.py          # Public exports
    ├── bian.py              # BIAN OpenAPI 3.x parser & scenario graph builder
    ├── actus.py             # ACTUS PAM/CLM state machine & invariant evaluator
    ├── cdm.py               # FINOS CDM collateral eligibility & haircut matrix
    ├── dispatcher.py        # Standards router & polyglot test composer
    └── schemas/             # Cached standard reference schemas
        ├── bian/            # BIAN OAS3 YAMLs (Collateral, Loan)
        └── cdm/             # CDM collateral definitions
```

---

## 6. Verification Criteria & Testing Strategy

1. **Schema Compliance**: Parsed BIAN models must pass Pydantic v2 validation against raw BIAN OAS3 YAMLs from `bian-official/public`.
2. **Mathematical Precision**: ACTUS loan amortization and CDM haircut calculations must match deterministic analytical formulas without float discrepancies (using `decimal.Decimal`).
3. **Boundary Value Coverage ($\pm \epsilon$)**: Tests automatically synthesized for LTV threshold boundaries ($LTV = LTV_{\text{covenant}} \pm 0.01\%$).
4. **Execution Performance**: 50+ synthesized financial tests must execute in `<3.0s` using `pytest`.
5. **Zero LLM Invariant**: 100% deterministic symbolic reasoning. Zero non-deterministic prompt dependencies in the verification loop.

---

## 7. Architectural Learning & TO-DO (2026-12-08)

- **Learning:** `dispatcher.py` hardcodes `StandardType` (`BIAN`, `ACTUS`, `FINOS_CDM`, `FIBO`) and `route_node()` branches, and `src/symphony_svts/finance/*.py` is at **713 non-comment LOC** (864 total lines vs. the `< 650` LOC budget in `AGENTS.md`).
- **TO-DO:**
  - [ ] Replace the closed `StandardType` routing in `src/symphony_svts/finance/dispatcher.py` with a `STANDARD_REGISTRY` + `register_standard(name, handler)` hook (mirroring `behavior.py`'s `@register_node_handler`) so new standards (`MISMO`, `ISO_20022`, `BASEL_III`, `OMG_IFML`) plug in from `standards/` or app-level `standards_adapter.py` without modifying `src/symphony_svts/finance/`.
