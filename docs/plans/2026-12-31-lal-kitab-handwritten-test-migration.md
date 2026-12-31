# Lal Kitab v4 Handwritten Tests → Framework-Generated Migration Plan

> **For Antigravity:** REQUIRED SUB-SKILL: Load executing-plans to implement this plan task-by-task.

**Goal:** Systematically absorb `lal-kitab-v4`'s `100` handwritten test files (`565` tests) into `graph-harness` / `specs/trigraph_svts/` generated suites **without bloating `what.yaml`** (keeping `what.yaml` concise and business-readable for POs/BAs) and **with zero mutation-score regression**.

**Architecture:** Push operational details, multi-vector inputs, edge assertions, and module isolation checks down into `how.yaml`, `when.yaml`, `code_how.yaml`, and 6-field `specs/trigraph_svts/` bindings — never create one `what.yaml` node per helper or test case. Delete each handwritten file strictly after its generated replacement passes both pytest and `verify_codebase_mutation_gate.py` against `requirements/traceability/mutation_baseline.json`.

**Tech Stack:** `symphony-svts` (`cli generate`, `cli generate-arch-tests`, `verify/depth.py`, `binding_synth`), `lal_kitab_plugin` (52-sheet design-time `.xlsx`), `lal-kitab-v4` mutation gate (`scripts/verify_codebase_mutation_gate.py`).

---

## `karaka-kg` & `graph-harness` Governance Gates

- `karaka_check_dharma_gate`: check before deleting any handwritten test file (must prove parity via mutation baseline, zero unapproved weakening).
- `karaka_reconcile_samanvaya`: harmonize `lean_what_graph` (keep PO/BA readable) with `mutation_gate_parity` (zero dropped assertions).
- `karaka_verify_witness`: run raw-disk `spec_lint` audit on `examples/lal_kitab` after every wave.
- `graph-harness` gates after every wave:
  - `.venv/bin/python -m symphony_svts.tooling.cli lint examples/lal_kitab --strict-completeness`
  - `.venv/bin/python -m symphony_svts.tooling.cli coverage examples/lal_kitab`
  - `.venv/bin/python -m symphony_svts.tooling.cli depth-check examples/lal_kitab --depth L3`
- `lal-kitab-v4` gate before deleting ANY handwritten file:
  - `PYTHONPATH=. /opt/homebrew/opt/python@3.11/bin/python3.11 scripts/verify_codebase_mutation_gate.py --baseline requirements/traceability/mutation_baseline.json` (score >= baseline per module).

---

## Baseline Audit (`lal-kitab-v4/tests/` on `2026-12-31`)

- **Total:** `135` `test_*.py` files (`35` SVTS-generated / `552` tests, **`100` handwritten / `565` tests**).
- **Source modules:** `93` total (`23` referenced in `examples/lal_kitab/code_how.yaml`, **`70` uncovered**).
- **Mutation baseline:** `20` tracked modules in `requirements/traceability/mutation_baseline.json`.
- **Current `examples/lal_kitab/what.yaml` bloat to avoid expanding:** `134` nodes (`70` `Requirement`, `48` `ReferenceData`, `13` `Rule`, `3` domain nodes), `154` bindings.

---

## Zero-Bloat Graph Placement Rule

| Test Type | Belongs In | NEVER Add To |
| :--- | :--- | :--- |
| User journey / HTTP / UI / rollback / invariance | `how.yaml` (`profile:`, `readback:`, `aria_snapshot`, `click`) | `what.yaml` (bind to existing `Req_*`) |
| Architecture / imports / anti-dummy / governance | `code_how.yaml` (`ArchModule`, `ServiceModule`, `DesignPatternCheck`) | `what.yaml` |
| Temporal cycle / maturity window / Pakka Aayu | `when.yaml` (`temporal:`, `Epoch`, `EffectiveWindow`) | `what.yaml` |
| Benchmark / fuzzer multi-vector verification | `code_how.yaml` (`verification_kind: benchmark \| fuzzer`) | `what.yaml` |
| Internal engine math / AST / boundary vectors | `specs/trigraph_svts/` 6-field `bindings[]` (grouped under existing `Req_*`) | New 1-to-1 `what.yaml` nodes |
| Canonical lookup / table parity | `examples/lal_kitab_plugin/` (52-sheet `.xlsx` design-time check) | `what.yaml` (`ReferenceData` bloat) |

---

## Migration Waves (Strictly One-Wave-at-a-Time + Mutation Gate)

### Wave 0: Trim Existing `what.yaml` Bloat First
- Move operational metadata of the `48` `ReferenceData` entries out of `examples/lal_kitab/what.yaml` to `examples/lal_kitab_plugin/` / `code_how.yaml` references, keeping only high-level PO/BA `Requirement`, `Rule`, and domain nodes in `what.yaml`.
- Verify `cli lint examples/lal_kitab --strict-completeness` + `coverage` + `karaka_verify_witness`.

### Wave 1: `api_ui_e2e_overlap` (`11` files / `62` tests)
- Candidates: `test_api_server_systematic_boundaries.py`, `test_bipolar_lifeline_and_dynamic_height.py`, `test_dashboard_generator.py`, `test_domain_trajectories_ui_invariants.py`, `test_public_api_helpers.py`, `test_public_figures_ui_overlay.py`, `test_ui_authentic_remedies.py`, `test_ui_generator_and_web_app.py`, `test_ui_lifespan_prognostics.py`, `test_masnui_awakening.py`, `test_masnui_rule_evaluation.py`.
- Action: Diff assertions against the `143` live Playwright tests (`build/gen_lal_kitab_l3`). Promote missing UI/API assertions into `how.yaml` / existing `what.yaml` bindings, run live suite + mutation gate, delete only verified-redundant files.

### Wave 2: `arch_governance_ci` (`16` files / `104` tests)
- Candidates: `test_architecture_archunit.py`, `test_doctrine_isolation.py`, `test_system_architecture_baseline.py`, `test_backend_modules_contract_coverage.py`, `test_ui_traceability.py`, `test_anti_defaulting_and_empty_contract_gates.py`, `test_deterministic_baseline_and_ast_integrity.py`, `test_truthfulness_and_anti_cheating.py`, `test_c12_auth_and_task_registry.py`, etc.
- Action: Express import/isolation/contract guards as `ArchModule` / `ServiceModule` / `DesignPatternCheck` nodes in `examples/lal_kitab/code_how.yaml`. Regenerate `test_code_how_architecture.py` (`generate-arch-tests`), run pytest, retire replaced files.

### Wave 3: `benchmark_fuzzer_ref` (`6` files / `31` tests)
- Candidates: `test_combinatorial_rarity.py`, `test_ephemeris_benchmark_invariants.py`, `test_honest_benchmark_scorecard.py`, `test_proportional_rarity_matching.py`, `test_public_figures_actual_vs_predicted.py`, `test_public_figures_timing_split.py`.
- Action: Bind assertions to `Pat_BenchmarkCohortRunner`, `Pat_BenchmarkExactVarshphalAge`, and the 3 fuzzer nodes in `code_how.yaml` + `lal_kitab_plugin` (52-sheet `.xlsx`). Verify via `depth-check --depth L3` + mutation gate, retire replaced files.

### Wave 4: `rules_engines_unit` (`30` files / `199` tests) — Prioritized by `mutation_baseline.json`
- Migrate the `20` mutation-baseline modules first (`chart_enricher`, `chart_transformer`, `contextual_assembler`, `prediction_runner`, `state_ledger`, `synthesis_reporter`, `calibration_module`, `classical_structural_grammar`, `domain_event_synthesizer`, `empirical_benchmark_engine`, etc.).
- Add multi-vector 6-field bindings in `specs/trigraph_svts/` mapped to **existing** `Requirement` IDs (zero `what.yaml` sprawl).
- Gate every deletion on `verify_codebase_mutation_gate.py` score >= baseline.

### Wave 5: `other` (`35` files / `165` tests) + `exegesis_critic_batch` (`2` files / `4` tests)
- Audit remaining `37` files:
  - Retire truly dead/superseded ones (only with `karaka_check_dharma_gate` + mutation gate).
  - Keep true meta-tests (e.g., `test_compiler_gate.py`, `test_agent_governance_and_hooks.py`, `test_change_impact_and_diff_scoped_mutation.py`) explicitly as framework/CI meta-tests rather than forcing them into `what.yaml`.

---

## Success Criteria
- `examples/lal_kitab/what.yaml` node count **shrinks or stays flat** (no 1-to-1 bloat per test case).
- Uncovered `lalkitab/` modules in `code_how.yaml` drop from `70` → `0` (excluding intentional pure-meta scripts).
- Handwritten domain/API/UI tests migrate to generated suites with **0 mutation-score regression** across all `20` modules in `mutation_baseline.json`.
- `cli lint --strict-completeness`, `cli coverage` (`1.0`), `cli depth-check --depth L3`, and `karaka_verify_witness` pass after every wave.
