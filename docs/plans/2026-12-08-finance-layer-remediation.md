# Finance Layer Remediation & Standards Alignment Implementation Plan (Unrestricted Quality-First)

> **For Antigravity:** REQUIRED SUB-SKILL: Load `executing-plans` to implement this plan task-by-task.

**Goal:** Deliver a clean, idiomatic, industry-aligned remediation of `src/symphony_svts/finance/` and its integration with `dual_graph.py` and `tooling/lint.py` without compromising design quality for artificial LOC caps—while quantifying exact LOC and config impact against `test_lean_glue_code_budget`.

**Architecture:** Preserve strict mutual isolation between standard adapters (`actus.py`, `cdm.py`, `bian.py`, `fibo.py`) and zero-LLM determinism. Introduce a shared `ActusContract` protocol/base for uniform contract simulation, data-driven CDM/Basel III haircut & concentration evaluation, domain-scoped BIAN `ControlRecord`s with semantic action verbs, hierarchy-aware FIBO validation, and clean dual-graph + linter integration.

**Tech Stack:** Python 3.11+, `decimal.Decimal`, `typing.Protocol`, `pydantic`, `networkx`, `pytest`, `pytest_archon`.

---

## Impact of Change: Line-of-Code (LOC) & Config Lines Budget

Measured against `test_lean_glue_code_budget` in `tests/test_architecture.py` (counts non-empty, non-`#`-comment lines):

| Module / Scope | Baseline LOC | Current Cap (`<`) | Estimated New LOC | Net Delta | Projected Total | Budget Impact |
| :--- | ---: | ---: | ---: | ---: | ---: | :--- |
| `src/symphony_svts/*.py` (Core) | 1105 | `< 1105` | `+4` (`dual_graph.py`) | **+4** | **1109** | Exceeds cap by 5 (raise cap to `< 1125`) |
| `src/symphony_svts/finance/actus.py` | 207 | — | `+65` | **+65** | **272** | — |
| `src/symphony_svts/finance/cdm.py` | 181 | — | `+58` | **+58** | **239** | — |
| `src/symphony_svts/finance/bian.py` | 120 | — | `+22` | **+22** | **142** | — |
| `src/symphony_svts/finance/fibo.py` | 57 | — | `+28` | **+28** | **85** | — |
| `src/symphony_svts/finance/dispatcher.py` | 85 | — | `+18` | **+18** | **103** | — |
| **Total `src/symphony_svts/finance/*.py`** | **713** | `< 725` | **+191** | **+191** | **904** | Exceeds cap by 180 (raise cap to `< 950`) |
| `src/symphony_svts/tooling/*.py` | 407 | `< 415` | `+16` (`lint.py`) | **+16** | **423** | Exceeds cap by 9 (raise cap to `< 440`) |
| **Config / YAML / JSON (`examples/`, `standards/`)** | Existing | Uncapped | **+12 lines** (optional FX/schedule test fixture) | **+12** | — | Zero breaking changes to existing specs |
| **Test Suite (`tests/test_finance_*.py`, `test_architecture.py`)** | Existing | Uncapped | **+140 lines** | **+140** | — | Covers all new behaviors + updated budget caps |

---

### Task 1: Polymorphic ACTUS Contract Interface, Day-Count Conventions & Settlement Guards

**Impact:** `src/symphony_svts/finance/actus.py`: `+65 LOC` (`207 -> 272`). Config: `0` lines.

**Files:**
- Modify: `src/symphony_svts/finance/actus.py`
- Test: `tests/test_finance_actus.py`

**Step 1: Write the failing tests**
Add tests to `tests/test_finance_actus.py` for:
1. `ActusPAM` supporting `30E360`, `ACT/360`, `ACT/365` (and raising `ValueError` on unknown conventions instead of silently defaulting).
2. `ActusPAM.apply_event` supporting `PR` (partial principal redemption) and `FP` (fee payment), and rejecting events in `ContractPerformance.DEFAULT`.
3. `ActusCLM` implementing `apply_event` (`IED`, `IP`, `FP`, `PR`, `MD`) for uniform contract dispatch, settling `accrued_drawn_interest` and `accrued_commitment_fee`, and raising `ValueError` on `repay()` when `amount > state.drawn_balance`.

**Step 2: Run tests to verify they fail**
Run: `.venv/bin/pytest tests/test_finance_actus.py -v`
Expected: FAIL on new assertions.

**Step 3: Implement in `src/symphony_svts/finance/actus.py`**
- Define `DAY_COUNT_DIVISORS: Dict[str, Decimal] = {"30E360": Decimal(360), "ACT/360": Decimal(360), "ACT/365": Decimal(365)}` and validate `day_count_convention` in `__init__`.
- Define a `ContractEngine(Protocol)` (`initial_state`, `apply_event`) implemented by both `ActusPAM` and `ActusCLM`.
- Implement `PR` and `FP` in `ActusPAM.apply_event` and add `ContractPerformance.DEFAULT` guard.
- Add `apply_event` and interest/fee settlement (`IP`/`FP`) to `ActusCLM`, and guard `repay()` against `amt > state.drawn_balance`.

**Step 4: Run tests to verify pass**
Run: `.venv/bin/pytest tests/test_finance_actus.py -v`
Expected: PASS.

**Step 5: Commit**
```bash
git add src/symphony_svts/finance/actus.py tests/test_finance_actus.py
git commit -m "feat(finance): unify ACTUS contract protocol, day-count conventions, and CLM guards"
```

---

### Task 2: Data-Driven CDM Haircut Engine, Equity FX Add-On, Rating Modifiers & Basel III Alignment

**Impact:** `src/symphony_svts/finance/cdm.py`: `+58 LOC` (`181 -> 239`). Config: `0` lines.

**Files:**
- Modify: `src/symphony_svts/finance/cdm.py`
- Test: `tests/test_finance_cdm.py`

**Step 1: Write the failing tests**
Add tests in `tests/test_finance_cdm.py` for:
1. `HaircutMatrix.get_haircut` applying the `+0.08` FX haircut add-on to `AssetClass.EQUITY` when `asset.currency != base_currency`.
2. `_rating_rank()` supporting S&P/Fitch `+`/`-` modifiers (`AA+`, `BBB-`) and Moody's equivalents (`Aa1`, `Baa2`).
3. `EligibleCollateralSchedule.from_cdm_json()` extracting `IssuerAgencyRating` and `valuationTreatment.marginPercentage` directly from CDM JSON, plus `CdmCollateralEvaluator` accepting an optional `fx_rates: Dict[str, Decimal]` map for non-base-currency valuation and `concentration_limits` enforcement.
4. `HaircutMatrix.from_basel_yaml("standards/basel/basel3_collateral_types.yaml")` loading regulatory haircuts from the versioned Basel III artifact.

**Step 2: Run tests to verify they fail**
Run: `.venv/bin/pytest tests/test_finance_cdm.py -v`
Expected: FAIL on new assertions.

**Step 3: Implement in `src/symphony_svts/finance/cdm.py`**
- Add `_rating_rank()` with `+`/`-` and Moody's mapping.
- Add FX add-on to `AssetClass.EQUITY` in `HaircutMatrix.get_haircut`.
- Add `fx_rates: Optional[Dict[str, Decimal]]` support to `CdmCollateralEvaluator.evaluate_portfolio()` (defaulting to `1.0` if omitted for backward compatibility).
- Add `HaircutMatrix.from_basel_yaml()` and `valuationTreatment.marginPercentage` / `IssuerAgencyRating` extraction in `EligibleCollateralSchedule.from_cdm_json()`.

**Step 4: Run tests to verify pass**
Run: `.venv/bin/pytest tests/test_finance_cdm.py -v`
Expected: PASS.

**Step 5: Commit**
```bash
git add src/symphony_svts/finance/cdm.py tests/test_finance_cdm.py
git commit -m "feat(finance): add data-driven CDM/Basel haircuts, FX rates, and rating modifiers"
```

---

### Task 3: BIAN Scoped ControlRecords, Semantic Actions & Hierarchy-Aware FIBO Validation

**Impact:** `src/symphony_svts/finance/bian.py`: `+22 LOC` (`120 -> 142`). `src/symphony_svts/finance/fibo.py`: `+28 LOC` (`57 -> 85`). Config: `0` lines.

**Files:**
- Modify: `src/symphony_svts/finance/bian.py`
- Modify: `src/symphony_svts/finance/fibo.py`
- Test: `tests/test_finance_bian.py`, `tests/test_finance_standards_artifacts.py`

**Step 1: Write the failing tests**
1. `tests/test_finance_bian.py`: verify `ControlRecord` IDs are scoped as `f"{sid}_CR_{cr_name}"`, and `BianOperation` extracts `action_term` (`Initiate`, `Execute`, `Update`, `Retrieve`, `Control`, `Evaluate`) and documented error status codes (`400`, `403`, `404`, `409`).
2. `tests/test_finance_standards_artifacts.py`: verify `validate_fibo_ref("Loans.rdf#hasGuarantor", idx)` returns `False` (file-scoped) while `"Guaranty.rdf#hasGuarantor"` returns `True`, and `FiboOntologyIndex.is_subclass_of(child, parent)` traverses `rdfs:subClassOf`.

**Step 2: Run tests to verify they fail**
Run: `.venv/bin/pytest tests/test_finance_bian.py tests/test_finance_standards_artifacts.py -v`
Expected: FAIL.

**Step 3: Implement**
- In `bian.py`: scope `cr_id = f"{sid}_CR_{cr_name}"`, add `action_term: Optional[str] = None` and `error_statuses: Tuple[int, ...] = ()` to `BianOperation`, and extract them in `parse_bian_openapi()`.
- In `fibo.py`: track `by_file: Dict[str, frozenset[str]]` and `subclass_of: Dict[str, frozenset[str]]` (`rdfs:subClassOf` triples) in `FiboOntologyIndex`, and enforce file-prefix matching in `validate_fibo_ref()`.

**Step 4: Run tests to verify pass**
Run: `.venv/bin/pytest tests/test_finance_bian.py tests/test_finance_standards_artifacts.py -v`
Expected: PASS.

**Step 5: Commit**
```bash
git add src/symphony_svts/finance/bian.py src/symphony_svts/finance/fibo.py tests/test_finance_bian.py tests/test_finance_standards_artifacts.py
git commit -m "feat(finance): scope BIAN ControlRecords/actions and FIBO file/subclass resolution"
```

---

### Task 4: Unify `FinancialStandardDispatcher`, Dual-Graph Types & `tooling/lint.py`

**Impact:** `src/symphony_svts/finance/dispatcher.py`: `+18 LOC` (`85 -> 103`). `src/symphony_svts/dual_graph.py`: `+4 LOC` (`1105 -> 1109` core). `src/symphony_svts/tooling/lint.py`: `+16 LOC` (`407 -> 423`). `tests/test_architecture.py`: update `test_lean_glue_code_budget` thresholds to `< 1125` (core), `< 950` (finance), `< 440` (tooling). Config: `+12` lines (test fixture YAML).

**Files:**
- Modify: `src/symphony_svts/finance/dispatcher.py`
- Modify: `src/symphony_svts/dual_graph.py`
- Modify: `src/symphony_svts/tooling/lint.py`
- Modify: `tests/test_architecture.py:336-357`
- Test: `tests/test_finance_dispatcher.py`, `tests/test_finance_architecture.py`, `tests/test_finance_standards_artifacts.py`

**Step 1: Write the failing tests**
1. `tests/test_finance_architecture.py`: assert `build_dual_kg` preserves `ControlRecord`, `ContractEvent`, `ReferenceData`, and `EligibilityRule` in `G_what`.
2. `tests/test_finance_dispatcher.py`: assert `FinancialStandardDispatcher.route_node` prioritizes explicit `standard` / `standard_ref` before falling back to typed node sets, and `FinancialInvariantComposer` accepts any `ContractEngine` (`ActusPAM` or `ActusCLM`).
3. `tests/test_finance_standards_artifacts.py`: assert `lint_spec_directory` flags invalid `standard_ref` values against `standards/fibo/`.

**Step 2: Run tests to verify they fail**
Run: `.venv/bin/pytest tests/test_finance_*.py -v`
Expected: FAIL on new assertions.

**Step 3: Implement**
- Update `WHAT_TYPES` in `src/symphony_svts/dual_graph.py` to include `ControlRecord`, `ContractEvent`, `ReferenceData`, `EligibilityRule`.
- Refactor `FinancialStandardDispatcher.route_node` to use explicit standard/node-type tables and extend `FinancialInvariantComposer` to accept `ActusContractState | ClmState`.
- Add FIBO `standard_ref` and BIAN/CDM structural checks in `src/symphony_svts/tooling/lint.py`.
- Update `test_lean_glue_code_budget` in `tests/test_architecture.py` to the new verified baselines (`< 1125` core, `< 950` finance, `< 440` tooling).

**Step 4: Run full verification suite**
Run: `.venv/bin/pytest tests/test_finance_*.py tests/test_architecture.py -q`
Expected: PASS.

**Step 5: Commit**
```bash
git add src/symphony_svts/finance/dispatcher.py src/symphony_svts/dual_graph.py src/symphony_svts/tooling/lint.py tests/test_architecture.py tests/test_finance_*.py
git commit -m "feat(finance): integrate dual-graph types, dispatcher polymorphism, and FIBO linting"
```
