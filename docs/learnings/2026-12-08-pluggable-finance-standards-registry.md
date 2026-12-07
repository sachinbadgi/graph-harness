# Learning: Pluggable Standards Registry at the Finance Domain Layer

**Date:** 2026-12-08  
**Scope:** Core Framework Finance Layer (`src/symphony_svts/finance/`)

## Observation
- `src/symphony_svts/finance/dispatcher.py` currently hardcodes `StandardType(str, Enum)` (`BIAN`, `ACTUS`, `FINOS_CDM`, `FIBO`) and `FinancialStandardDispatcher.route_node()` branches.
- `src/symphony_svts/finance/*.py` already stands at **713 non-comment LOC** (864 total lines across 7 files), exceeding the `< 650` LOC budget in `AGENTS.md`.
- Adding additional industry standards (`MISMO`, `ISO_20022`, `BASEL_III`, `OMG_IFML`) directly inside `src/symphony_svts/finance/` does not scale.

## Actionable TO-DO
- [ ] Refactor `src/symphony_svts/finance/dispatcher.py` to use a ~10–15 LOC `STANDARD_REGISTRY` + `register_standard(name, handler)` hook (mirroring `@register_node_handler` in `src/symphony_svts/behavior.py`), pre-registering `BIAN`, `ACTUS`, `FINOS_CDM`, and `FIBO` so external `standards/` packs and app adapters can plug in new standards without modifying `src/symphony_svts/finance/`.
