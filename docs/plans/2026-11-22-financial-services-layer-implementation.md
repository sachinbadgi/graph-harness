# Financial Services Layer (BIAN + ACTUS + FINOS CDM) Implementation Plan

> **For Antigravity:** REQUIRED SUB-SKILL: Load executing-plans to implement this plan task-by-task.

**Goal:** Implement the modular `symphony_svts.finance` extension package, integrating BIAN OpenAPI scenario parsing, ACTUS contract state simulation, and FINOS CDM collateral haircut evaluation into the SYMPHONY-SVTS test synthesis engine.

**Architecture:** A clean extension package under `src/symphony_svts/finance/` providing three specialized standards adapters (`bian.py`, `actus.py`, `cdm.py`) orchestrated by a `dispatcher.py`. Architectural rules and boundaries are strictly governed by `tests/test_finance_architecture.py` (via `pytest-archon`), keeping the core framework architecture tests in `tests/test_architecture.py` 100% decoupled.

**Tech Stack:** Python 3.11+, Pydantic v2, PyYAML, `decimal.Decimal`, `networkx`, `pytest`, `pytest-archon`.

---

### Task 1: ACTUS Deterministic Contract State Machine (`symphony_svts.finance.actus`)

**Files:**
- Create: `src/symphony_svts/finance/actus.py`
- Create: `tests/test_finance_actus.py`

**Step 1: Write the failing tests**
Write unit tests for ACTUS `PAM` (Principal at Maturity) and `CLM` (Credit Line) state transitions, verifying nominal balance, accrued interest, rate resets, and payoff calculations with `decimal.Decimal` precision.

**Step 2: Run test to verify it fails**
Run: `.venv/bin/pytest tests/test_finance_actus.py -v`  
Expected: FAIL (`ModuleNotFoundError: No module named 'symphony_svts.finance'`)

**Step 3: Write minimal implementation**
Implement `ActusContractState`, `ActusPAM`, and `ActusCLM` models in `src/symphony_svts/finance/actus.py` implementing exact State Transition Functions (STF) and Payoff Functions (POF).

**Step 4: Run test to verify it passes**
Run: `.venv/bin/pytest tests/test_finance_actus.py -v`  
Expected: PASS

**Step 5: Commit**
`git add src/symphony_svts/finance/actus.py tests/test_finance_actus.py && git commit -m "feat(finance): add ACTUS PAM and CLM contract state engine"`

---

### Task 2: FINOS CDM Collateral & Haircut Valuation Engine (`symphony_svts.finance.cdm`)

**Files:**
- Create: `src/symphony_svts/finance/cdm.py`
- Create: `tests/test_finance_cdm.py`

**Step 1: Write the failing tests**
Write unit tests for CDM collateral eligibility schedules, rating-based haircut matrices (sovereign, corporate bond, equities, cash), mark-to-market valuation adjustments, and margin deficit calculations.

**Step 2: Run test to verify it fails**
Run: `.venv/bin/pytest tests/test_finance_cdm.py -v`  
Expected: FAIL (`ModuleNotFoundError: No module named 'symphony_svts.finance.cdm'`)

**Step 3: Write minimal implementation**
Implement `CollateralAsset`, `EligibleCollateralSchedule`, and `CdmCollateralEvaluator` in `src/symphony_svts/finance/cdm.py` providing deterministic valuation and haircut formulas.

**Step 4: Run test to verify it passes**
Run: `.venv/bin/pytest tests/test_finance_cdm.py -v`  
Expected: PASS

**Step 5: Commit**
`git add src/symphony_svts/finance/cdm.py tests/test_finance_cdm.py && git commit -m "feat(finance): add FINOS CDM collateral and haircut evaluator"`

---

### Task 3: BIAN OpenAPI Schema & Scenario Parser (`symphony_svts.finance.bian`)

**Files:**
- Create: `src/symphony_svts/finance/bian.py`
- Create: `tests/test_finance_bian.py`

**Step 1: Write the failing tests**
Write unit tests verifying parsing of BIAN Service Domains (`CollateralAssetAdministration`, `CollateralAllocationManagement`, `CorporateLoan`), Action Terms (`Initiate`, `Evaluate`, `Execute`), and mapping into SYMPHONY-SVTS `DomainSpec` nodes and edges.

**Step 2: Run test to verify it fails**
Run: `.venv/bin/pytest tests/test_finance_bian.py -v`  
Expected: FAIL (`ModuleNotFoundError: No module named 'symphony_svts.finance.bian'`)

**Step 3: Write minimal implementation**
Implement `BianServiceDomain`, `BianActionTerm`, and `BianScenarioBuilder` in `src/symphony_svts/finance/bian.py` translating BIAN OAS3 structures into SYMPHONY-SVTS graph nodes and edges.

**Step 4: Run test to verify it passes**
Run: `.venv/bin/pytest tests/test_finance_bian.py -v`  
Expected: PASS

**Step 5: Commit**
`git add src/symphony_svts/finance/bian.py tests/test_finance_bian.py && git commit -m "feat(finance): add BIAN OpenAPI and scenario topology parser"`

---

### Task 4: Standard Dispatcher & Multi-Standard Invariant Composer (`symphony_svts.finance.dispatcher`)

**Files:**
- Create: `src/symphony_svts/finance/dispatcher.py`
- Modify: `src/symphony_svts/finance/__init__.py`
- Create: `tests/test_finance_dispatcher.py`

**Step 1: Write the failing tests**
Write unit tests for the Standard Dispatcher routing nodes to BIAN, ACTUS, and CDM, and composing the $2i$ convergence gate ($LTV \le LTV_{\text{covenant}}$) comparing ACTUS loan exposure against CDM net collateral.

**Step 2: Run test to verify it fails**
Run: `.venv/bin/pytest tests/test_finance_dispatcher.py -v`  
Expected: FAIL (`ModuleNotFoundError: No module named 'symphony_svts.finance.dispatcher'`)

**Step 3: Write minimal implementation**
Implement `FinancialStandardDispatcher` and `FinancialInvariantComposer` in `src/symphony_svts/finance/dispatcher.py` and expose clean public exports in `__init__.py`.

**Step 4: Run test to verify it passes**
Run: `.venv/bin/pytest tests/test_finance_dispatcher.py -v`  
Expected: PASS

**Step 5: Commit**
`git add src/symphony_svts/finance/dispatcher.py src/symphony_svts/finance/__init__.py tests/test_finance_dispatcher.py && git commit -m "feat(finance): add standard dispatcher and 2i invariant composer"`

---

### Task 5: End-to-End Commercial Lending Collateral Management Verification

**Files:**
- Create: `examples/commercial_lending_collateral_spec.yaml`
- Create: `tests/test_e2e_commercial_lending.py`

**Step 1: Write the failing tests**
Define an end-to-end commercial lending collateral scenario in YAML and write a test synthesizing the 6 EoG motifs, edge set-cover minimization, and executing the generated test suite.

**Step 2: Run test to verify it fails**
Run: `.venv/bin/pytest tests/test_e2e_commercial_lending.py -v`  
Expected: FAIL

**Step 3: Write minimal implementation**
Provide the sample scenario YAML and test runner wiring connecting BIAN endpoints, ACTUS loan calculations, and CDM haircut invariants.

**Step 4: Run test to verify it passes**
Run: `.venv/bin/pytest tests/test_e2e_commercial_lending.py -v`  
Expected: PASS (All generated financial test paths execute deterministically in `<3.0s`)

**Step 5: Commit**
`git add examples/commercial_lending_collateral_spec.yaml tests/test_e2e_commercial_lending.py && git commit -m "feat(finance): add end-to-end commercial lending collateral verification suite"`
