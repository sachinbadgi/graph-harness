# Lal Kitab Domain Layer Extension Design (`src/symphony_svts/lal_kitab/`)

**Date:** 2026-12-24
**Status:** Approved
**Target Repository:** `/Users/sachinbadgi/code/graph-harness`
**Consumer Application:** `/Users/sachinbadgi/code/lal-kitab-v4`

## 1. Objective

Model **Lal Kitab astrology** as an isolated, deterministic domain extension layer in `graph-harness`—mirroring `src/symphony_svts/finance/`—so **Lal Kitab v4** acts as the software application compiled and verified against a reusable, citation-grounded domain layer (`symphony_svts.domains` entry point) without modifying core `symphony_svts` L1/L2/L3 modules.

## 2. Architectural Invariants

1. **Zero Core Edits:** No changes to `src/symphony_svts/*.py`, `tooling/`, `reverse/`, `temporal/`, or `finance/`. Only one entry-point line is added to `pyproject.toml`.
2. **Mutual Adapter Isolation:** The 5 modules under `src/symphony_svts/lal_kitab/` must never cross-import one another (enforced via `pytest-archon` in `tests/test_lal_kitab_architecture.py`).
3. **Zero LLM / Zero Network / Zero Hardcoded Paths:** 100% deterministic. External corpus paths (`enriched_rules.db`, `model_defaults.json`, `lalkitab_service_domains.yaml`) are resolved solely via explicit function arguments or environment variables (`LAL_KITAB_RULES_DB_PATH`, `LAL_KITAB_DEFAULTS_PATH`).
4. **Strict Hook Scoping:** Because `symphony_svts.domains` entry points load globally across all specs (`shopping_app`, `lending_app`, `finance`), all `TypeRegistry` hooks registered by `register_lal_kitab_plugin` must be no-ops unless the spec/node explicitly targets `lal_kitab` / `standard: LAL_KITAB`.
5. **Authentic Provenance Gate (`APPROVED`-Only):** `goswami_corpus.py` filters SQLite queries to `audit_status = 'APPROVED'` and rejects `FLAGGED`, orphan, missing-page, and `duplicate_of` rule references.

## 3. Module Boundaries

| Module | Owns (Disjoint Capabilities) | Forbidden Concerns |
|---|---|---|
| `goswami_corpus.py` | `enriched_rules_sqlite_index`, `citation_span_lookup`, `approved_only_filter`, `duplicate_suppression`, `rule_ref_validation` | `varshphal_rotation`, `remedy_guardrails`, `http_endpoints` |
| `lalkitab_domains.py` | `service_domain_catalog`, `domain_scenario_graph`, `lk_sd_node_mapping` | `sqlite_rule_queries`, `pakka_aayu_math`, `upaya_vetoes` |
| `varshphal_clock.py` | `pakka_aayu_maturity`, `cycle_35yr_ruler`, `maheena_din_rotation`, `g_when_epoch_slices` | `sqlite_rule_queries`, `remedy_exclusivity`, `openapi_routes` |
| `remedy_guardrails.py` | `rashi_graha_phal_gate`, `dharmi_teva_protection`, `forty_three_day_window`, `badha_veto_check` | `sqlite_rule_queries`, `varshphal_rotation`, `domain_catalog` |
| `canonical_3tier_gate.py` | `standard_registry_dispatch`, `tier1_natal_promise_gate`, `tier2_epoch_awakening_gate`, `tier3_lamp_trigger_gate` | `direct_adapter_cross_imports`, `http_endpoints` |
| `__init__.py` | Public API exports & strictly scoped `register_lal_kitab_plugin(behavior_reg, type_reg)` | Business math or unscoped mutations |

## 4. Verification Plan

- `tests/test_lal_kitab_architecture.py` verifying:
  - Mutual adapter isolation via `pytest-archon`.
  - Core L1/L2/L3 isolation (Core never imports `lal_kitab`; `goswami_corpus` never imports Core L2/L3).
  - Disjoint ownership boundary matrix.
  - `APPROVED`-only & non-duplicate SQLite enforcement using temporary SQLite fixture DBs.
  - `varshphal_clock`, `remedy_guardrails`, `lalkitab_domains`, and `canonical_3tier_gate` deterministic contracts.
  - Hook non-interference on non-Lal-Kitab specs (`finance`, `shopping_app`).
- Full `svts-layer-change-guardrails` test suite green with LOC budget check.
