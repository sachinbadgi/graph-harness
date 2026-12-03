# Dual-Graph Enterprise Test Framework Architecture

## 1. Core Architectural Vision
An enterprise-grade, graph-based testing framework that bridges abstract requirements (**"What"**) and concrete system execution (**"How"**). It combines:
- **Deterministic policy enforcement** via **XState** statecharts (guards, hierarchy, retries, async convergence).
- **AI Explorer Agents** for bounded, policy-guided path discovery and initial mapping.
- **Deterministic Replay Runners** (powered by **Playwright** and non-web adapters) for fast, repeatable regression runs.
- **Many-to-many bindings** connecting requirements to execution paths across web and non-web surfaces.

---

## 2. Symmetric Dual-Graph Model

### A. Typed "What" Graph (Requirements, State & Data Model)
Defines *what* capabilities, lifecycles, rules, and data contracts must hold:
- **Requirements & State Transitions:** Target outcomes, lifecycle states, and legal transitions.
- **Business Rules & Validation Constraints:** Domain invariants, thresholds, and positive/negative conditions.
- **Data Model & Ownership Metadata:**
  - Entities, attributes, types, cardinalities, and lifecycle constraints.
  - **System of Record (Mastery):** Whether data elements are mastered locally by the application under test or externally.
  - **Inbound & Outbound Mutation Channels:** How data enters or leaves via synchronous APIs, batch/ETL jobs, or asynchronous events/queues, including read-only/immutability rules and eventual-consistency expectations.

### B. Typed "How" Graph (Execution & Environment Surface)
Mirrors the schema-typed structure on the execution side so exploration and completion are measurable:
- **Web & API Nodes (Playwright-backed):** `ScreenState` (canonicalized to avoid dynamic ID/timestamp state explosion), `ModalState`, `AuthSessionState`, `ApiEndpointState`.
- **Non-Web Nodes:** `BatchJobState`, `ExternalSystemState`, `EnvironmentState`.
- **Typed Edges:**
  - Web/API: `UiActionEdge`, `ApiCallEdge`.
  - Non-Web & Cross-System: `BatchTriggerEdge`, `ApiIntegrationEdge`, `EnvMutationEdge`, `AssertionProbeEdge`.
  - Policy/Preconditions: `GuardOrPreconditionEdge`, `ObservationEdge`.

### C. What–How Binding Registry (Many-to-Many)
- **Many Hows for One What:** A requirement or transition can map to multiple execution paths (e.g., UI flow, headless API call, role/channel variant, or fallback path).
- **Many Whats for One How:** A single action or workflow can satisfy or advance multiple requirements/rules when its assertions hold.
- **Lifecycle Status:** Tracks channel (`ui`, `api`, `batch`, `async`, `hybrid`), mode (`explored`, `deterministic_replay`), preconditions, assertions, and health (`verified`, `stale`, `broken`).

---

## 3. Dynamic Test Data Generation
Driven directly by the **What** graph's data schema and ownership rules:
- **Generation Modes:** Valid/happy-path data, boundary/equivalence-partition data, and targeted negative/rule-violation data.
- **Ownership-Aware Sourcing:** Synthesizes freely for locally mastered data; seeds, stubs, or drives upstream/environment edges for externally mastered or read-only data; verifies inbound and outbound propagation across batch, API, and async channels.

---

## 4. Defining "When Are We Done?" (Completion & Drift)
Exploration and test runs are evaluated against formal completion criteria rather than ad-hoc heuristics:
1. **Requirement & Channel Coverage:** In-scope `What` edges/rules meet their coverage policy (existential *any-how* or *all-required-variants* across UI, API, batch, async, and roles).
2. **Typed Frontier Exhaustion:** Reachable `How` nodes have no remaining schema-permitted actions within XState guardrails and relevant requirement scope, or have hit explicit exploration/depth/time/cost budgets.
3. **Data & Environment Integrity:** Required data classes (valid, boundary, negative) are exercised, cross-system effects are verified, and controlled environment mutations (`EnvMutationEdge`) are cleanly reset/reverted.
4. **Zero Unresolved Drift:** Broken or stale bindings caused by UI, API, schema, or integration changes are re-explored/updated or explicitly retired, producing an uncovered-frontier report for anything remaining.

---

## 5. Final System Design Diagram

```mermaid
flowchart TB
    subgraph WHAT["Typed What Graph (YAML / Schema)"]
        REQ["Requirements & Lifecycle Transitions"]
        RULES["Business Rules & Validation Constraints"]
        DATA["Data Model (Mastery + Inbound/Outbound Batch, API, Async)"]
        REQ --> RULES
        RULES --> DATA
    end

    REG[("What–How Binding Registry\n(Many-to-Many)")]

    subgraph HOW["Typed How Graph (Runtime / Canonicalized)"]
        direction LR
        WEB["Playwright UI & API\nScreenState, ModalState,\nAuthSessionState, ApiEndpointState\nUiActionEdge, ApiCallEdge"]
        NONWEB["Non-Web & Cross-System\nBatchJobState, ExternalSystemState,\nEnvironmentState\nBatchTriggerEdge, ApiIntegrationEdge,\nEnvMutationEdge, AssertionProbeEdge"]
    end

    DDG["Dynamic Test Data Generator\n(Valid, Boundary, Negative)"]
    ORC["Orchestrator"]
    XSTATE["XState Statechart Policy Engine\n(Guards, Hierarchy, Retries, Async)"]
    AGENT["AI Explorer Agent\n(Bounded Frontier Discovery)"]
    REPLAY["Deterministic Replay Runner\n(Playwright & Non-Web Adapters)"]
    SUT["Target Systems Under Test\n(Web UI, APIs, Batch, External, Env)"]
    EVAL["Dual-Graph Completion & Drift Evaluator\n(Coverage, Frontier, Data/Channel, Drift)"]

    WHAT <--> REG
    REG <--> HOW

    DATA --> DDG
    DDG --> ORC
    ORC --> XSTATE
    XSTATE --> AGENT
    XSTATE --> REPLAY

    AGENT <--> SUT
    REPLAY <--> SUT

    AGENT -->|"Save/Update Bindings & How Nodes"| REG
    AGENT -->|"Discover Nodes/Edges"| HOW
    REPLAY -->|"Execute & Probe"| HOW

    SUT --> EVAL
    REG --> EVAL
    HOW --> EVAL
    WHAT --> EVAL
    EVAL -->|"Uncovered Gaps / Stale Bindings"| ORC
```