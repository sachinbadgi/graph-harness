# Composable Starter Graphs, Decoupled Plugins & Fast Core Upgrades Implementation Plan

> **For Antigravity:** REQUIRED SUB-SKILL: Load executing-plans to implement this plan task-by-task.

**Goal:** Ship default composable starter graphs (`how`, `when`, `code_how` profiles + `init-app`), decouple industry and app-specific knowledge into opt-in design-time advisors vs. runtime plugins (moving `lal_kitab` out of core and removing unconditional entry-point auto-loading), and deliver three fast core upgrades (structured HTTP `BatchJobState`, fail-closed `verify --fail-on-unverified`, and progressive `--depth L1 | L2 | L3`) — **validated continuously against `lal-kitab-v4` (`/Users/sachinbadgi/code/lal-kitab-v4` + `examples/lal_kitab/`) as the live sample application.**

**Architecture:** All new mechanics live in lean, isolated subpackages (`src/symphony_svts/profiles/`, `src/symphony_svts/advisors/`, `src/symphony_svts/verify/`, `src/symphony_svts/fixtures/`) backed by declarative YAML profiles in `standards/profiles/`, keeping existing Core (`< 1380`), Tooling (`< 560`), Reverse (`< 680`), Finance (`< 985`), and Temporal (`< 220`) LOC caps intact. Domain and app knowledge splits strictly along two axes: zero-runtime-coupling **design-time advisors** (`symphony_svts.design` entry points for `design-guide`/`design-check`) and **opt-in runtime plugins** (`plugins:` per spec across `domains`, `context`, `fixtures`, and `pytest11`).

**Tech Stack:** Python 3.10+, Pydantic v2, NetworkX, PyYAML, Jinja2, pytest, pytest-playwright, pytest-archon, tree-sitter, SQLite/JSONL (stdlib only — zero new third-party dependencies, zero LLMs in `src/symphony_svts/`).

---

## Baseline Audit (Verified on `feat/lal-kitab-domain-layer` @ `357dbe2`)

| Metric | Current Value | Budget / Target |
| :--- | :--- | :--- |
| `src/symphony_svts/*.py` (core) | `1351` LOC | `< 1380` LOC (29 LOC headroom) |
| `src/symphony_svts/tooling/*.py` | `558` LOC | `< 560` LOC (2 LOC headroom) |
| `src/symphony_svts/reverse/*.py` | `676` LOC | `< 680` LOC (4 LOC headroom) |
| `src/symphony_svts/finance/*.py` | `982` LOC | `< 985` LOC (3 LOC headroom) |
| `src/symphony_svts/temporal/*.py` | `126` LOC | `< 220` LOC (94 LOC headroom) |
| `src/symphony_svts/lal_kitab/*.py` | `496` LOC | `0` LOC in core (move to `examples/lal_kitab_plugin/`) |
| `examples/lal_kitab/how.yaml` | `659` lines (`How_Api*422`, `How_ApiRulesLimitBlocked`, 10 `/app/` screens) | **Primary live testbed:** deduplicated via profiles + parameterized inputs + `readback:` |
| `examples/lal_kitab/when.yaml` | `58` lines (monotonic `epoch_cycle_1..3` + `cutover_dharmi_reset_75`) | **Primary live testbed:** validated with monotonic `temporal:` DAG checker |
| `examples/lal_kitab/code_how.yaml` | `216` lines (checks `/Users/sachinbadgi/code/lal-kitab-v4/lalkitab/`) | **Primary live testbed:** upgraded with `python_clean_domain_service` & `ServiceModule` |
| `examples/lal_kitab/what.yaml` | `1925` lines (`plugins: [symphony_svts.lal_kitab:register_lal_kitab_plugin]`) | **Primary live testbed:** migrated to decoupled `examples/lal_kitab_plugin/` + `design-check` |
| `/Users/sachinbadgi/code/lal-kitab-v4` | Live FastAPI app (`lalkitab/api/server.py`, `data/rules.db`, `specs/trigraph_svts/`) | Live target for `init-app`, `generate-arch-tests`, `verify --fail-on-unverified`, `--depth L1|L2|L3` |
| `examples/commercial_lending/how.yaml` | `1629` lines (`56` `BLOCKED_BY`, `3` shell `BatchJobState`) | Deduplicated via profiles + parameterized bindings |
| `examples/commercial_lending/when.yaml` | `246` lines (contains `Rule` nodes + `bindings`) | Strictly monotonic `temporal:` + `lifecycle:` only |
| `examples/property_search/code_how.yaml` | Missing | Present using `FrontendLayerGraph` + `python_clean_domain_service` |
| `dual_graph.py:39` `load_plugins()` | Unconditionally loads all `symphony_svts.domains` entry points | Opt-in per spec via `spec.plugins` |
| `dual_graph.py:15` `WHAT_TYPES` | Hardcodes `ServiceDomain`, `ContractState`, `ControlRecord`, `ContractEvent`, `ReferenceData`, `EligibilityRule` | Core `CORE_WHAT_TYPES` only; finance/domain types registered by plugins |

---

## `karaka-kg` & `graph-harness` Governance Gates

All tasks in this plan are governed by both `karaka-kg` and `graph-harness` deterministic checks:

- **Pre-Implementation Gates (Verified on 2026-12-31):**
  - `karaka_ledger_status` (`karaka-kg` MCP integration): `blocks=10271`, `chain_valid=true`.
  - `karaka_check_dharma_gate` (`base_scope="SVADHARMA"`, `base_polarity="POSITIVE"`, `override_scope="SVADHARMA"`, `intentional=true`, `mahavrata_violated=false`): `allowed=true`, `reason="ALLOWED"`, `danda.tier="DHIGDANDA"` (quarantine and re-witness opt-in plugin behavior change).
  - `karaka_reconcile_samanvaya` (`core_isolation` [INHIBITORY], `starter_profiles` [POSITIVE], `backward_compat` [POSITIVE]): `status="HARMONIZED"`, `conflict_scopes=[]`.
- **Per-Task & Pre-Close Gates (Mandatory):**
  - Re-run `karaka_check_dharma_gate` before removing unconditional plugin auto-loading (Task 8) and before deprecating inline shell `BatchJobState.command` (Task 13).
  - Run `karaka_verify_witness` (raw-disk `spec_lint` audit) on every modified spec directory (`examples/lal_kitab`, `examples/commercial_lending`, `examples/property_search`, and `/Users/sachinbadgi/code/lal-kitab-v4/specs/trigraph_svts` if touched) after Phases 1, 2, and 3.
  - **Live Sample App Rule (`lal-kitab-v4`):** Every phase ends with a concrete **Lal Kitab v4 Live Checkpoint** running the new feature against `examples/lal_kitab/` and `/Users/sachinbadgi/code/lal-kitab-v4` (read-only against `lalkitab/` unless fixing a real gap surfaced by the new gate; never violate `lal-kitab-v4`'s `AGENTS.md` invariants — `PYTHONPATH=.`, no hardcoded `/Users/...` paths in `lalkitab/`, and zero dummy fallbacks).
  - Run `graph-harness` gates after every phase:
    - `.venv/bin/python -m symphony_svts.tooling.cli lint <spec_dir> --strict-completeness`
    - `.venv/bin/python -m symphony_svts.tooling.cli coverage <spec_dir> --report-dir build/reports --fail-on-gap`
    - `.venv/bin/pytest tests/test_architecture.py tests/test_finance_architecture.py tests/test_dual_graph_optimization.py tests/test_framework_refinements.py -q`
  - **Specification-First & Red-Green-Refactor:** For every behavior change affecting sample apps (`lending_app`, `property_search_app`, `shopping_app`), update specs first, verify RED on generated tests, then implement minimal code to GREEN. No manual `tests/test_*.py` files importing sample apps (`test_no_manual_sample_app_tests`).

---

## Phase 0: Architecture Guardrails & Subpackage Budgets

### Task 1: Add ArchUnit Rules & LOC Budgets for New Subpackages

**Files:**
- Modify: `tests/test_architecture.py` (near `test_temporal_subpackage_isolation` and `test_lean_glue_code_budget`)
- Test: `tests/test_architecture.py`

**Step 1: Write the failing ArchUnit & budget tests**

Append to `tests/test_architecture.py`:

```python
def test_new_subpackages_layer_isolation():
    """profiles/, advisors/, verify/, and fixtures/ stay isolated from sample apps, LLMs, and each other's forbidden layers."""
    (
        archrule("profiles_isolation")
        .match("symphony_svts.profiles", "symphony_svts.profiles.*")
        .should_not_import("symphony_svts.plugin", "symphony_svts.runtime", "symphony_svts.finance*", "playwright.*", "pytest.*", "lending_app.*", "shopping_app.*")
        .check("symphony_svts")
    )
    (
        archrule("advisors_zero_runtime_coupling")
        .match("symphony_svts.advisors", "symphony_svts.advisors.*")
        .should_not_import("symphony_svts.behavior", "symphony_svts.codegen", "symphony_svts.plugin", "symphony_svts.runtime", "playwright.*", "pytest.*")
        .check("symphony_svts")
    )
    (
        archrule("verify_isolation")
        .match("symphony_svts.verify", "symphony_svts.verify.*")
        .should_not_import("symphony_svts.plugin", "symphony_svts.finance*", "playwright.*", "lending_app.*", "shopping_app.*")
        .check("symphony_svts")
    )
    (
        archrule("fixtures_isolation")
        .match("symphony_svts.fixtures", "symphony_svts.fixtures.*")
        .should_not_import("symphony_svts.finance*", "symphony_svts.tooling.*", "lending_app.*", "shopping_app.*")
        .check("symphony_svts")
    )
```

In `test_lean_glue_code_budget()`, extend the subpackage cap loop:

```python
    for sub, cap in (("ayurveda", 2100), ("reverse", 680), ("temporal", 220), ("profiles", 420), ("advisors", 320), ("verify", 300), ("fixtures", 220)):
```

**Step 2: Run test to verify it fails / establishes baseline**

Run: `.venv/bin/pytest tests/test_architecture.py -k "new_subpackages_layer_isolation or lean_glue_code_budget" -v`
Expected: PASS (vacuously for not-yet-created packages) or confirms current baseline LOC caps pass.

**Step 3: Commit**

```bash
git add tests/test_architecture.py
git commit -m "test(arch): reserve isolation rules and LOC budgets for profiles, advisors, verify, fixtures"
```

---

## Phase 1: Default, Composable Starter Graphs (`How`, `When`, `Code-How` Profiles)

### Task 2: Ship Default `How` Starter Profiles (`standards/profiles/how.yaml` + `profiles/how_profiles.py`)

**Files:**
- Create: `standards/profiles/how.yaml`
- Create: `src/symphony_svts/profiles/__init__.py`
- Create: `src/symphony_svts/profiles/how_profiles.py`
- Test: `tests/test_profiles_how.py`

**Step 1: Write the failing test**

```python
# tests/test_profiles_how.py
from symphony_svts.profiles.how_profiles import expand_how_profiles, expand_parameterized_inputs
from symphony_svts.schema import DomainSpec

def test_how_profile_applies_nfr_traits_without_clobbering_explicit_fields():
    spec = DomainSpec(
        domain="TestHow",
        nodes=[
            {"id": "Api_LedgerPost", "type": "ApiEndpointState", "profile": "mutating_ledger_api", "endpoint": "/api/drawdown", "method": "post", "expect_status": 201},
            {"id": "Api_Audit", "type": "ApiEndpointState", "profile": "paginated_audit_api", "endpoint": "/api/audit", "method": "get"},
            {"id": "Ui_Worklist", "type": "ScreenState", "profile": "ifml_worklist_screen", "route": "/worklist"},
        ],
        edges=[],
    )
    out = expand_how_profiles(spec)
    by_id = {n["id"]: n for n in out.nodes}
    assert by_id["Api_LedgerPost"]["expect_status"] == 201  # explicit wins
    assert by_id["Api_LedgerPost"]["nfr"]["atomicity"] is True
    assert by_id["Api_LedgerPost"]["nfr"]["audit_immutable"] is True
    assert by_id["Api_Audit"]["nfr"]["pagination_max_limit"] == 100
    assert by_id["Ui_Worklist"]["nfr"]["aria_landmark"] == "main"

def test_parameterized_binding_inputs_support_json_query_and_path():
    node = {"id": "Api_Item", "type": "ApiEndpointState", "endpoint": "/api/items/{item_id}", "method": "post", "data": {"meta": {"currency": "USD"}, "amount": 100}}
    resolved = expand_parameterized_inputs(node, {"{item_id}": "ITM-42", "?dry_run": "true", "$.meta.currency": "EUR", "$.amount": 500})
    assert resolved["endpoint"] == "/api/items/ITM-42?dry_run=true"
    assert resolved["data"] == {"meta": {"currency": "EUR"}, "amount": 500}
```

**Step 2: Run test to verify it fails**

Run: `.venv/bin/pytest tests/test_profiles_how.py -v`
Expected: FAIL with `ModuleNotFoundError: No module named 'symphony_svts.profiles'`

**Step 3: Create `standards/profiles/how.yaml` and minimal `profiles/how_profiles.py`**

`standards/profiles/how.yaml`:

```yaml
version: "1.0"
profiles:
  readonly_query_api:
    type: ApiEndpointState
    method: get
    expect_status: 200
    nfr:
      idempotent: true
      latency_sla_ms: 300
  mutating_ledger_api:
    type: ApiEndpointState
    method: post
    expect_status: 200
    nfr:
      atomicity: true
      audit_immutable: true
      latency_sla_ms: 800
    readback:
      rollback_on_4xx: true
  idempotent_command_api:
    type: ApiEndpointState
    method: post
    expect_status: 200
    nfr:
      idempotent: true
      idempotency_key_header: "Idempotency-Key"
      atomicity: true
      latency_sla_ms: 800
    readback:
      rollback_on_4xx: true
  paginated_audit_api:
    type: ApiEndpointState
    method: get
    expect_status: 200
    nfr:
      idempotent: true
      audit_immutable: true
      pagination_max_limit: 100
      latency_sla_ms: 500
  ifml_worklist_screen:
    type: ScreenState
    nfr:
      aria_landmark: "main"
      wcag_level: "AA"
      latency_sla_ms: 1500
  ifml_detail_tabs_screen:
    type: ScreenState
    nfr:
      aria_landmark: "main"
      aria_tablist: true
      wcag_level: "AA"
      latency_sla_ms: 1500
```

`src/symphony_svts/profiles/how_profiles.py`:

```python
"""Default composable How-graph profiles, parameterized inputs, and readback specs."""

from __future__ import annotations

import copy
from pathlib import Path
from typing import Any, Dict, Mapping, Optional
from urllib.parse import urlencode

from symphony_svts.schema import DomainSpec, read_yaml

DEFAULT_HOW_PROFILES_PATH = Path(__file__).resolve().parents[3] / "standards" / "profiles" / "how.yaml"


def load_how_profiles(path: Optional[Path] = None) -> Dict[str, Dict[str, Any]]:
    raw = read_yaml(path or DEFAULT_HOW_PROFILES_PATH)
    return dict(raw.get("profiles") or {})


def _set_json_path(obj: Dict[str, Any], dotted: str, value: Any) -> None:
    parts = [p for p in dotted.split(".") if p]
    cur = obj
    for key in parts[:-1]:
        nxt = cur.get(key)
        if not isinstance(nxt, dict):
            nxt = {}
            cur[key] = nxt
        cur = nxt
    if parts:
        cur[parts[-1]] = value


def expand_parameterized_inputs(node: Dict[str, Any], inputs: Mapping[str, Any]) -> Dict[str, Any]:
    """Applies {pathParam}, ?query, and $.json.path overrides without mutating the source node."""
    out = copy.deepcopy(node)
    endpoint = str(out.get("endpoint") or "")
    query: Dict[str, Any] = {}
    data = copy.deepcopy(out.get("data")) if isinstance(out.get("data"), dict) else {}
    has_json = False
    for key, val in inputs.items():
        if key.startswith("{") and key.endswith("}"):
            endpoint = endpoint.replace(key, str(val))
        elif key.startswith("?"):
            query[key[1:]] = val
        elif key.startswith("$."):
            _set_json_path(data, key[2:], val)
            has_json = True
        else:
            data[key] = val
            has_json = True
    if query:
        sep = "&" if "?" in endpoint else "?"
        endpoint = f"{endpoint}{sep}{urlencode(query)}"
    if out.get("endpoint") is not None:
        out["endpoint"] = endpoint
    if has_json:
        out["data"] = data
    return out


def expand_how_profiles(spec: DomainSpec, profiles: Optional[Dict[str, Dict[str, Any]]] = None) -> DomainSpec:
    """Expands node.profile templates from standards/profiles/how.yaml; explicit node fields always win."""
    catalog = profiles if profiles is not None else load_how_profiles()
    new_nodes = []
    for raw in spec.nodes:
        pname = raw.get("profile")
        if not pname:
            new_nodes.append(raw)
            continue
        if pname not in catalog:
            raise ValueError(f"Node {raw.get('id')!r} references unknown How profile {pname!r}")
        tpl = copy.deepcopy(catalog[pname])
        merged = {**tpl, **raw}
        if isinstance(tpl.get("nfr"), dict) or isinstance(raw.get("nfr"), dict):
            merged["nfr"] = {**(tpl.get("nfr") or {}), **(raw.get("nfr") or {})}
        if isinstance(tpl.get("readback"), dict) or isinstance(raw.get("readback"), dict):
            merged["readback"] = {**(tpl.get("readback") or {}), **(raw.get("readback") or {})}
        new_nodes.append(merged)
    return spec.model_copy(update={"nodes": new_nodes})
```

**Step 4: Run test to verify it passes**

Run: `.venv/bin/pytest tests/test_profiles_how.py -v`
Expected: PASS

**Step 5: Commit**

```bash
git add standards/profiles/how.yaml src/symphony_svts/profiles/ tests/test_profiles_how.py
git commit -m "feat(profiles): add default How starter profiles and parameterized input resolver"
```

---

### Task 3: Emit `readback:` (`${sent.*}` 2xx Round-Trip & Automatic 4xx `before == after` Rollback)

**Files:**
- Modify: `src/symphony_svts/profiles/how_profiles.py` (add `render_readback_lines`)
- Modify: `src/symphony_svts/behavior.py` (1–2 line delegation in `default_endpoint_handler` — stays `< 1380` core LOC)
- Test: `tests/test_profiles_how.py`

**Step 1: Write the failing test**

```python
def test_readback_emits_2xx_roundtrip_and_4xx_rollback_assertions():
    from symphony_svts.behavior import get_node_behavior
    node_ok = {
        "id": "Api_Draw",
        "type": "ApiEndpointState",
        "endpoint": "/api/drawdowns",
        "method": "post",
        "data": {"amount": 500},
        "expect_status": 201,
        "readback": {"endpoint": "/api/state", "assert": {"last_amount": "${sent.amount}"}, "rollback_on_4xx": True},
    }
    code_ok = get_node_behavior(node_ok)
    assert "page.request.get('/api/state')" in code_ok or 'page.request.get("/api/state")' in code_ok
    assert "500" in code_ok and "last_amount" in code_ok

    node_err = {**node_ok, "expect_status": 422}
    code_err = get_node_behavior(node_err)
    assert "_svts_before" in code_err and "_svts_after" in code_err
    assert "assert _svts_after == _svts_before" in code_err
```

**Step 2: Run test to verify it fails**

Run: `.venv/bin/pytest tests/test_profiles_how.py::test_readback_emits_2xx_roundtrip_and_4xx_rollback_assertions -v`
Expected: FAIL (no `_svts_before` or readback GET emitted).

**Step 3: Add `render_readback_lines` to `profiles/how_profiles.py` and hook into `behavior.py`**

In `src/symphony_svts/profiles/how_profiles.py`:

```python
def render_readback_lines(node: Dict[str, Any], req: str, data_val: Any, exp_status: Optional[int]) -> tuple[list[str], list[str]]:
    """Returns (pre_lines, post_lines) for 2xx ${sent.*} GET round-trips and 4xx before==after rollback."""
    rb = node.get("readback") or {}
    ep = rb.get("endpoint")
    if not ep:
        return [], []
    is_4xx = exp_status is not None and int(exp_status) >= 400
    if is_4xx and rb.get("rollback_on_4xx"):
        return [f"_svts_before = {req}.get({ep!r}).json()"], [
            f"_svts_after = {req}.get({ep!r}).json()",
            "assert _svts_after == _svts_before, 'State mutated on 4xx response'",
        ]
    post: list[str] = []
    if not is_4xx and isinstance(rb.get("assert"), dict):
        post.append(f"_svts_rb = {req}.get({ep!r}).json()")
        for field, expr in rb["assert"].items():
            if isinstance(expr, str) and expr.startswith("${sent.") and expr.endswith("}") and isinstance(data_val, dict):
                sent_key = expr[7:-1]
                expected = repr(data_val.get(sent_key))
            else:
                expected = repr(expr)
            post.append(f"assert _svts_rb.get({field!r}) == {expected}")
    return [], post
```

In `src/symphony_svts/behavior.py` inside `default_endpoint_handler`, call `expand_parameterized_inputs` when `node_inp` has `{...}`, `?`, or `$.` keys, and prepend/append `render_readback_lines` when `node.get("readback")` is present. Keep diff under ~10 lines so core LOC remains `< 1380`.

**Step 4: Run test to verify it passes**

Run: `.venv/bin/pytest tests/test_profiles_how.py tests/test_architecture.py -q`
Expected: PASS

**Step 5: Commit**

```bash
git add src/symphony_svts/profiles/how_profiles.py src/symphony_svts/behavior.py tests/test_profiles_how.py
git commit -m "feat(profiles): support readback 2xx round-trip and automatic 4xx rollback checks"
```

---

### Task 4: Ship Default `When` Starter Profiles (`standards/profiles/when.yaml` + `profiles/when_profiles.py`)

**Files:**
- Create: `standards/profiles/when.yaml`
- Create: `src/symphony_svts/profiles/when_profiles.py`
- Modify: `src/symphony_svts/schema.py` (invoke `expand_how_profiles` / `expand_when_profiles` in `load_spec` with minimal 3-line hook — check core LOC budget `< 1380`!)
- Test: `tests/test_profiles_when.py`

**Step 1: Write the failing test**

```python
# tests/test_profiles_when.py
import pytest
from symphony_svts.profiles.when_profiles import expand_when_lifecycle, validate_temporal_dag
from symphony_svts.schema import DomainSpec

def test_four_eyes_maker_checker_autocompletes_cells_and_self_approval_guard():
    spec = DomainSpec(
        domain="TestWhen",
        lifecycle={"uses": "four_eyes_maker_checker", "actions": {"approve": "Api_Approve"}},
        nodes=[
            {"id": "Role_Maker", "type": "Role", "role": "MAKER"},
            {"id": "Role_Checker", "type": "Role", "role": "CHECKER"},
            {"id": "Api_Approve", "type": "ApiEndpointState", "endpoint": "/approve", "method": "post"},
        ],
        edges=[],
    )
    out = expand_when_lifecycle(spec)
    assert out.lifecycle["states"] == ["DRAFT", "PENDING_APPROVAL", "APPROVED", "REJECTED"]
    assert out.sod_config["self_approval_forbidden"] is True
    # Auto-generated denied matrix edges cover invalid state x action and maker self-approve
    blocked = {(e["source"], e["target"], e.get("state_precondition")) for e in out.edges if e.get("relation") == "BLOCKED_BY"}
    assert any(t == "Api_Approve" and st == "DRAFT" for _, t, st in blocked)
    assert any(s == "Role_Maker" and t == "Api_Approve" for s, t, _ in blocked)

def test_monotonic_temporal_dag_rejects_cycles_and_missing_default_epoch():
    bad = {
        "default_epoch": "E1",
        "epochs": {"E1": {"after": "E2"}, "E2": {"after": "E1"}},
    }
    with pytest.raises(ValueError, match="cycle|monotonic"):
        validate_temporal_dag(bad)
```

**Step 2: Run test to verify it fails**

Run: `.venv/bin/pytest tests/test_profiles_when.py -v`
Expected: FAIL with `ModuleNotFoundError: No module named 'symphony_svts.profiles.when_profiles'`

**Step 3: Create `standards/profiles/when.yaml` and `src/symphony_svts/profiles/when_profiles.py`**

`standards/profiles/when.yaml`:

```yaml
version: "1.0"
lifecycles:
  four_eyes_maker_checker:
    states: ["DRAFT", "PENDING_APPROVAL", "APPROVED", "REJECTED"]
    maker_roles: ["MAKER"]
    checker_roles: ["CHECKER"]
    self_approval_forbidden: true
    transitions:
      submit: {from: "DRAFT", to: "PENDING_APPROVAL", allowed_roles: ["MAKER"]}
      approve: {from: "PENDING_APPROVAL", to: "APPROVED", allowed_roles: ["CHECKER"]}
      reject: {from: "PENDING_APPROVAL", to: "REJECTED", allowed_roles: ["CHECKER"]}
  four_eyes_settlement:
    states: ["PROPOSED", "AUTHORIZED", "SETTLED", "CANCELLED"]
    maker_roles: ["MAKER", "TREASURY_OPS"]
    checker_roles: ["CHECKER", "SETTLEMENT_OFFICER"]
    self_approval_forbidden: true
    transitions:
      authorize: {from: "PROPOSED", to: "AUTHORIZED", allowed_roles: ["CHECKER", "SETTLEMENT_OFFICER"]}
      settle: {from: "AUTHORIZED", to: "SETTLED", allowed_roles: ["SETTLEMENT_OFFICER"]}
      cancel: {from: "PROPOSED", to: "CANCELLED", allowed_roles: ["MAKER", "CHECKER"]}
  diligence_signoff_gate:
    states: ["SEARCHED", "SHORTLISTED", "DILIGENCE_CLEARED", "DEED_REGISTERED"]
    maker_roles: ["PRIMARY_BUYER"]
    checker_roles: ["LEGAL_ADVOCATE"]
    self_approval_forbidden: true
    transitions:
      shortlist: {from: "SEARCHED", to: "SHORTLISTED", allowed_roles: ["PRIMARY_BUYER"]}
      signoff: {from: "SHORTLISTED", to: "DILIGENCE_CLEARED", allowed_roles: ["LEGAL_ADVOCATE"]}
      register: {from: "DILIGENCE_CLEARED", to: "DEED_REGISTERED", allowed_roles: ["PRIMARY_BUYER", "LEGAL_ADVOCATE"]}
```

`src/symphony_svts/profiles/when_profiles.py` expands `lifecycle.uses` in memory: maps action names to concrete `actions:` node IDs, emits allowed `TRANSITIONS_TO` / invalid-state `409` `BLOCKED_BY` / denied-role `403` `BLOCKED_BY` edges, sets `sod_config.self_approval_forbidden = True`, and validates `temporal:` epoch DAG monotonicity (`default_epoch`, `after:`, `as_of_header`) via `symphony_svts.graph.build_kg(..., allow_cycles=False)` (converting `CycleDetectedError` to `ValueError("Temporal epoch DAG cycle (must be monotonic)")`).

**Step 4: Run test to verify it passes**

Run: `.venv/bin/pytest tests/test_profiles_when.py -v`
Expected: PASS

**Step 5: Commit**

```bash
git add standards/profiles/when.yaml src/symphony_svts/profiles/when_profiles.py src/symphony_svts/schema.py tests/test_profiles_when.py
git commit -m "feat(profiles): add reusable When FSM lifecycle profiles and monotonic temporal DAG checks"
```

---

### Task 5: Clean Layer Separation in `examples/commercial_lending/` (`when.yaml` & `how.yaml`)

**Files:**
- Modify: `examples/commercial_lending/when.yaml` (remove all `Rule`/`Requirement` nodes and `bindings[]`; keep strictly `temporal:` epoch DAG with `default_epoch`, `after:`, `as_of_header`, and `lifecycle: {uses: four_eyes_maker_checker, ...}`)
- Modify: `examples/commercial_lending/what.yaml` (receive the moved `Rule`/`Requirement` nodes and `bindings[]` verbatim so zero obligations are lost)
- Modify: `examples/commercial_lending/how.yaml` (replace cloned 409/404/freeze endpoint variants and repeated `BLOCKED_BY` edges with `profile:` + parameterized bindings; shrink line count substantially from `1629` lines)

**Step 1: Move Rules/bindings from `when.yaml` → `what.yaml` and replace cloned endpoints in `how.yaml`**

Verify no `Rule`, `Requirement`, or `bindings:` remain in `examples/commercial_lending/when.yaml`, and every `when_id` still resolves to an epoch in `temporal:`.

**Step 2: Run SVTS lint, coverage, and `karaka_verify_witness`**

Run:
- `.venv/bin/python -m symphony_svts.tooling.cli lint examples/commercial_lending --strict-completeness`
- `.venv/bin/python -m symphony_svts.tooling.cli coverage examples/commercial_lending --report-dir build/reports --fail-on-gap`
- Call `karaka_verify_witness(spec_dir="/Users/sachinbadgi/code/graph-harness/examples/commercial_lending")`

Expected: `OK`, `1.0` across all coverage gates, `0` violations from `karaka_verify_witness`.

**Step 3: Commit**

```bash
git add examples/commercial_lending/when.yaml examples/commercial_lending/what.yaml examples/commercial_lending/how.yaml
git commit -m "refactor(lending): separate Rules into what.yaml and deduplicate how.yaml via profiles"
```

---

### Task 6: Ship Default `Code-How` Starter Profiles + `ServiceModule` & `FrontendLayerGraph`

**Files:**
- Create: `standards/profiles/code_how.yaml`
- Create: `src/symphony_svts/profiles/code_how_profiles.py`
- Create: `examples/property_search/code_how.yaml`
- Modify: `src/symphony_svts/tooling/cli.py` (add `generate-arch-tests` alias alongside `generate-arch` — 1 line)
- Test: `tests/test_profiles_code_how.py`

**Step 1: Write the failing test**

```python
# tests/test_profiles_code_how.py
from pathlib import Path
from symphony_svts.profiles.code_how_profiles import validate_service_module, validate_frontend_layer_graph

def test_spring_financial_service_profile_enforces_arch_money_001(tmp_path: Path):
    bad_java = tmp_path / "LoanCalc.java"
    bad_java.write_text("class LoanCalc { double amount = 10.5; float rate = 0.1f; }", encoding="utf-8")
    errs = validate_service_module(
        {"id": "Svc_Loan", "type": "ServiceModule", "profile": "spring_financial_service", "glob": "*.java"},
        tmp_path,
    )
    assert any("ARCH-MONEY-001" in e for e in errs)

def test_frontend_layer_graph_blocks_raw_fetch_and_cross_feature_imports(tmp_path: Path):
    (tmp_path / "pages").mkdir()
    (tmp_path / "pages" / "BadPage.tsx").write_text("import { x } from '../components/A';\nexport const p = () => fetch('/api/x');", encoding="utf-8")
    errs = validate_frontend_layer_graph(
        {"id": "Fe_App", "type": "FrontendLayerGraph", "root": ".", "forbid_raw_fetch_in": ["pages"], "layers": ["api", "components", "pages"]},
        tmp_path,
    )
    assert any("fetch(" in e for e in errs)
```

**Step 2: Run test to verify it fails**

Run: `.venv/bin/pytest tests/test_profiles_code_how.py -v`
Expected: FAIL with `ModuleNotFoundError: No module named 'symphony_svts.profiles.code_how_profiles'`

**Step 3: Author `standards/profiles/code_how.yaml`, `profiles/code_how_profiles.py`, and `examples/property_search/code_how.yaml`**

Starter profiles in `standards/profiles/code_how.yaml`:
- `python_clean_domain_service` (forbids transport/UI/ORM imports)
- `python_transport_guard` (forbids direct DB/domain-internal bypasses)
- `spring_financial_service` (enforces `BigDecimal`/`Decimal` — flags `float`/`double` monetary fields as `ARCH-MONEY-001`)
- `spring_immutable_audit_service` (requires immutable append-only audit contract; forbids `delete`/`update` repository calls)

`ServiceModule` validator checks: cross-service dependency DAG (cycle-free via `networkx`), published contracts, DB schema ownership (no two services write the same table/schema), and outbound client direction.
`FrontendLayerGraph` validator checks: React/TS layer DAG (`api` → `components` → `pages`), cross-feature isolation, and raw `fetch()` guards outside `api/`.
Wire `examples/property_search/code_how.yaml` to scan `property_search_app/frontend/` (`api/`, `components/`, `pages/`) and `property_search_app/backend/`.

**Step 4: Run tests & `generate-arch-tests` on `property_search`**

Run:
- `.venv/bin/pytest tests/test_profiles_code_how.py -v`
- `.venv/bin/python -m symphony_svts.tooling.cli generate-arch-tests examples/property_search/code_how.yaml --root . --out build/generated_arch_property`
- `.venv/bin/pytest build/generated_arch_property -q`

Expected: PASS (or surfaces real raw `fetch()` / layer violations in `property_search_app/frontend/` to fix cleanly).

**Step 5: Commit**

```bash
git add standards/profiles/code_how.yaml src/symphony_svts/profiles/code_how_profiles.py examples/property_search/code_how.yaml tests/test_profiles_code_how.py
git commit -m "feat(profiles): add Code-How starter profiles, ServiceModule, and FrontendLayerGraph"
```

---

### Task 7: One-Command Onboarding Scaffold (`cli init-app` / `scaffold`)

**Files:**
- Create: `src/symphony_svts/profiles/init_app.py`
- Modify: `src/symphony_svts/tooling/cli.py` (register `init-app` subcommand; keep `tooling/` `< 560` LOC by delegating straight into `profiles.init_app.init_app`)
- Test: `tests/test_init_app.py`

**Step 1: Write the failing test**

```python
# tests/test_init_app.py
import json
from pathlib import Path
from symphony_svts.profiles.init_app import init_app
from symphony_svts.tooling.lint import lint_spec_directory

def test_init_app_generates_valid_4_graph_skeleton(tmp_path: Path):
    repo = tmp_path / "sample_repo"
    (repo / "frontend" / "pages").mkdir(parents=True)
    (repo / "frontend" / "api").mkdir(parents=True)
    (repo / "domain").mkdir(parents=True)
    (repo / "domain" / "service.py").write_text("def run(): return 1\n", encoding="utf-8")
    openapi = tmp_path / "openapi.json"
    openapi.write_text(json.dumps({"paths": {"/api/items": {"get": {"responses": {"200": {}}}, "post": {"responses": {"201": {}}}}}}), encoding="utf-8")
    out_dir = tmp_path / "specs"
    files = init_app(openapi_path=openapi, repo_root=repo, out_dir=out_dir, domain="SampleApp")
    assert set(files) == {"what.yaml", "how.yaml", "when.yaml", "code_how.yaml"}
    errs = lint_spec_directory(str(out_dir), strict_completeness=False)
    assert errs == [], errs
```

**Step 2: Run test to verify it fails**

Run: `.venv/bin/pytest tests/test_init_app.py -v`
Expected: FAIL with `ModuleNotFoundError: No module named 'symphony_svts.profiles.init_app'`

**Step 3: Implement `src/symphony_svts/profiles/init_app.py` and wire `cli init-app`**

Generate `what.yaml`, `how.yaml` (assigning `readonly_query_api` for GET, `mutating_ledger_api` for POST/PUT/PATCH/DELETE), `when.yaml` (default monotonic `temporal:` epoch + `lifecycle: {uses: four_eyes_maker_checker}`), and `code_how.yaml` (assigning `python_clean_domain_service` and/or `FrontendLayerGraph` from directory scan).

**Step 4: Run test to verify it passes**

Run: `.venv/bin/pytest tests/test_init_app.py -v`
Expected: PASS

**Step 5: Commit**

```bash
git add src/symphony_svts/profiles/init_app.py src/symphony_svts/tooling/cli.py tests/test_init_app.py
git commit -m "feat(cli): add init-app 4-graph onboarding scaffold using default profiles"
```

### Live Checkpoint 1 (`lal-kitab-v4` Sample App Verification for Phase 1)

Test every Phase 1 capability directly against `examples/lal_kitab/` and `/Users/sachinbadgi/code/lal-kitab-v4`:

1. **`How` profiles + parameterized inputs + `readback:`** on `examples/lal_kitab/how.yaml`:
   - Collapse cloned error variants (`How_ApiLoginBad`/`How_ApiLogin422`, `How_ApiSearchLocationGet`/`422`, `How_ApiSearchLocationPost`/`422`, `How_ApiGenerateChart`/`422`, `How_ApiDomainTrajectories`/`422`, `How_ApiBirthChartDelete`/`422`, `How_ApiRulesCatalog`/`How_ApiRulesLimitBlocked`) onto parameterized endpoints using `{chart_id}`, `?limit=`, `?include_flagged=`, and `$.lat`/`$.lon`.
   - Attach `profile: paginated_audit_api` to `How_ApiRulesCatalog`, `profile: mutating_ledger_api` + `readback:` to `How_ApiGenerateChart` (with `GET /lal-kitab/birth-charts/{chart_id}` round-trip and `rollback_on_4xx: true`), and `profile: ifml_worklist_screen` / `ifml_detail_tabs_screen` to the `/app/` screens.
2. **`When` monotonic DAG check** on `examples/lal_kitab/when.yaml`:
   - Validate `epoch_cycle_1 -> epoch_cycle_2 -> epoch_cycle_3 -> cutover_dharmi_reset_75` and Cycle-1 ruler windows pass `validate_temporal_dag()`.
3. **`Code-How` profiles + `generate-arch-tests`** on `/Users/sachinbadgi/code/lal-kitab-v4`:
   - Run `.venv/bin/python -m symphony_svts.tooling.cli generate-arch-tests examples/lal_kitab/code_how.yaml --root /Users/sachinbadgi/code/lal-kitab-v4 --out build/generated_arch_lalkitab`
   - Run `PYTHONPATH=/Users/sachinbadgi/code/lal-kitab-v4 .venv/bin/pytest build/generated_arch_lalkitab -q`
   - Confirm 0 unexpected regressions (and record any real architectural issues surfaced).
4. **`cli init-app` dry-run** on `examples/lal_kitab/openapi.json` + `/Users/sachinbadgi/code/lal-kitab-v4` into a temp directory (`build/init_app_lalkitab_smoke`):
   - `.venv/bin/python -m symphony_svts.tooling.cli init-app examples/lal_kitab/openapi.json --repo-root /Users/sachinbadgi/code/lal-kitab-v4 --out build/init_app_lalkitab_smoke --domain LalKitabSmoke`
   - `.venv/bin/python -m symphony_svts.tooling.cli lint build/init_app_lalkitab_smoke` → Expected: `OK`.
5. **Witness & Coverage:**
   - `.venv/bin/python -m symphony_svts.tooling.cli lint examples/lal_kitab --strict-completeness`
   - `.venv/bin/python -m symphony_svts.tooling.cli coverage examples/lal_kitab --report-dir build/reports/lal_kitab --fail-on-gap`
   - Call `karaka_verify_witness(spec_dir="/Users/sachinbadgi/code/graph-harness/examples/lal_kitab")`.

---

## Phase 2: Refactor Industry & App-Specific Knowledge Into Clean, Decoupled Plugins

### Task 8: Opt-In Runtime Plugin Loading & Core `WHAT_TYPES` Cleanup

> **Governance Gate:** Run `karaka_check_dharma_gate` (`base_scope="SVADHARMA"`, `base_polarity="POSITIVE"`, `override_scope="SVADHARMA"`, `intentional=true`) before changing default `load_plugins` behavior.

**Files:**
- Modify: `src/symphony_svts/dual_graph.py` (lines 14–15 and 39–52)
- Modify: `src/symphony_svts/finance/fibo.py` (register finance `what_types` in `register_finance_plugin`)
- Modify: `src/symphony_svts/codegen.py` (update `custom_types` check to compare against `CORE_WHAT_TYPES`)
- Modify: `src/symphony_svts/tooling/lint.py` (pass `spec.plugins` into `load_plugins`, never unconditional auto-load)
- Test: `tests/test_plugin_opt_in.py`

**Step 1: Write the failing test**

```python
# tests/test_plugin_opt_in.py
from symphony_svts.dual_graph import CORE_WHAT_TYPES, WHAT_TYPES, TypeRegistry, load_plugins

def test_core_what_types_excludes_finance_domain_types():
    for t in ("ServiceDomain", "ContractState", "ControlRecord", "ContractEvent", "ReferenceData", "EligibilityRule"):
        assert t not in CORE_WHAT_TYPES
        assert t not in WHAT_TYPES

def test_load_plugins_is_strictly_opt_in_by_default():
    treg = TypeRegistry()
    load_plugins((), type_reg=treg, trusted_prefixes=("symphony_svts.",))
    assert treg.spec_hooks == []
    assert treg.lint_hooks == []
    assert treg.scaffold_hooks == []
```

**Step 2: Run test to verify it fails**

Run: `.venv/bin/pytest tests/test_plugin_opt_in.py -v`
Expected: FAIL (currently `WHAT_TYPES` contains finance types and `load_plugins` loads all `symphony_svts.domains` entry points unconditionally).

**Step 3: Refactor `dual_graph.py`, `finance/fibo.py`, and specs declaring `plugins:`**

- In `src/symphony_svts/dual_graph.py`:
  - Set `WHAT_TYPES = set(CORE_WHAT_TYPES)`.
  - In `load_plugins(refs=(), ...)`, only load an entry point from `symphony_svts.domains` if its `ep.name` is explicitly listed in `refs` (or a `"mod:fn"` ref is passed). Never auto-load all installed entry points when `refs` is empty.
- In `src/symphony_svts/finance/fibo.py:register_finance_plugin`:
  - Add `type_reg.what_types.update({"ServiceDomain", "ContractState", "ControlRecord", "ContractEvent", "ReferenceData", "EligibilityRule"})`.
- Add `plugins: [finance]` to `examples/commercial_lending/what.yaml` (and `plugins: [lal_kitab]` to `examples/lal_kitab/what.yaml`).

**Step 4: Run tests to verify it passes**

Run: `.venv/bin/pytest tests/test_plugin_opt_in.py tests/test_architecture.py tests/test_finance_architecture.py -q`
Expected: PASS

**Step 5: Commit**

```bash
git add src/symphony_svts/dual_graph.py src/symphony_svts/finance/fibo.py src/symphony_svts/codegen.py src/symphony_svts/tooling/lint.py examples/commercial_lending/what.yaml tests/test_plugin_opt_in.py
git commit -m "refactor(plugins): make domain plugins opt-in and move finance types out of core WHAT_TYPES"
```

---

### Task 9: Split Design-Time Advisors (`symphony_svts.design`) from Opt-In Runtime Groups (`context`, `fixtures`, `domains`, `pytest11`)

**Files:**
- Create: `src/symphony_svts/advisors/__init__.py`
- Create: `src/symphony_svts/fixtures/__init__.py`
- Modify: `src/symphony_svts/tooling/cli.py` (add `design-guide` & `design-check` subcommands delegating to `symphony_svts.advisors`)
- Test: `tests/test_advisors_and_fixtures.py`

**Step 1: Write the failing test**

```python
# tests/test_advisors_and_fixtures.py
from symphony_svts.advisors import resolve_plugin_bindings
from symphony_svts.fixtures import FixtureManager
from symphony_svts.schema import DomainSpec

def test_design_advisor_resolves_nested_payload_bindings_without_toy_flat_names():
    spec = DomainSpec(
        domain="NestedLending",
        params={"design": {"finance_bindings": {"ltv": "facility.covenants.maxLtv", "amount": "request.principal.value"}}},
        nodes=[],
        edges=[],
    )
    assert resolve_plugin_bindings(spec, "finance") == {"ltv": "facility.covenants.maxLtv", "amount": "request.principal.value"}

def test_fixture_manager_runs_dependency_ordered_setup_and_lifo_teardown():
    log = []
    fm = FixtureManager()
    fm.register("facility", setup=lambda: log.append("setup:facility"), teardown=lambda: log.append("teardown:facility"))
    fm.register("collateral", depends_on=("facility",), setup=lambda: log.append("setup:collateral"), teardown=lambda: log.append("teardown:collateral"))
    with fm.scope(["collateral"]):
        log.append("test")
    assert log == ["setup:facility", "setup:collateral", "test", "teardown:collateral", "teardown:facility"]
```

**Step 2: Run test to verify it fails**

Run: `.venv/bin/pytest tests/test_advisors_and_fixtures.py -v`
Expected: FAIL with `ModuleNotFoundError`

**Step 3: Implement `advisors/__init__.py` and `fixtures/__init__.py`**

- `src/symphony_svts/advisors/__init__.py`: defines `DesignAdvisor` protocol (`guide(spec)` / `check(spec, root)`), `resolve_plugin_bindings(spec, plugin_name)` reading `spec.params["design"][f"{plugin_name}_bindings"]`, and `load_design_advisors(names)` reading `entry_points(group="symphony_svts.design")` with graceful offline fallback.
- `src/symphony_svts/fixtures/__init__.py`: defines `FixtureManager` with topological dependency setup (`networkx`) and LIFO teardown stack replacing global `/reset`. Also defines entry-point loader stubs for `symphony_svts.context` (dynamic IDs/tokens) and `symphony_svts.fixtures`, plus `LocalStubServer` outbound-contract recording hook (`assert_outbound`) for `pytest11`.

**Step 4: Run test to verify it passes**

Run: `.venv/bin/pytest tests/test_advisors_and_fixtures.py tests/test_architecture.py -q`
Expected: PASS

**Step 5: Commit**

```bash
git add src/symphony_svts/advisors/__init__.py src/symphony_svts/fixtures/__init__.py src/symphony_svts/tooling/cli.py tests/test_advisors_and_fixtures.py
git commit -m "feat(plugins): split design-time advisors from opt-in context/fixtures runtime plugins"
```

---

### Task 10: Move `src/symphony_svts/lal_kitab/` Out of Core Into `examples/lal_kitab_plugin/`

**Files:**
- Create: `examples/lal_kitab_plugin/pyproject.toml`
- Move: `src/symphony_svts/lal_kitab/*.py` → `examples/lal_kitab_plugin/src/lal_kitab_plugin/*.py`
- Modify: `pyproject.toml` (remove `lal_kitab` from `[project.entry-points."symphony_svts.domains"]`)
- Modify: `tests/test_lal_kitab_architecture.py` (import from `lal_kitab_plugin` or add `examples/lal_kitab_plugin/src` to `sys.path` in test)
- Modify: `src/symphony_svts/advisors/__init__.py` (support `Rule.tightens` monotonicity check: Standard ≤ Global ≤ Jurisdiction)
- Test: `tests/test_lal_kitab_architecture.py`

**Step 1: Verify Two-Consumer Rule cleanup**

Remove `src/symphony_svts/lal_kitab/` and move it to `examples/lal_kitab_plugin/` as an independently installable plugin package declaring:
- `[project.entry-points."symphony_svts.design"]`: `lal_kitab = "lal_kitab_plugin:register_lal_kitab_advisor"`
- Optional runtime wrapper only if requested explicitly via `plugins:`.
- Authoring/PR-lint-time corpus validation with graceful offline fallback (when `enriched_rules.db` is absent, emit warning, materialize concrete Rules & Decimal invariants into `examples/lal_kitab/what.yaml` so runtime test generation has zero dependency on corpora or `.xlsx`/RDF files).

**Step 2: Run tests & verify core purity**

Run:
- `.venv/bin/pytest tests/test_lal_kitab_architecture.py tests/test_architecture.py -q`
- `grep -rn "lal_kitab" src/ pyproject.toml` → Expected: empty (0 matches).

**Step 3: Commit**

```bash
git add examples/lal_kitab_plugin/ pyproject.toml tests/test_lal_kitab_architecture.py
git rm -r src/symphony_svts/lal_kitab/
git commit -m "refactor(lal_kitab): extract app-specific Lal Kitab plugin out of core package"
```

---

### Task 11: Build `examples/property_search_plugin/` (Maharashtra MLRC/MTAL/7-12 Advisor)

**Files:**
- Create: `examples/property_search_plugin/pyproject.toml`
- Create: `examples/property_search_plugin/src/property_search_plugin/__init__.py`
- Modify: `examples/property_search/what.yaml` (materialize concrete `Rule.tightens` and Decimal invariants)
- Test: `examples/property_search_plugin/tests/test_advisor.py`

**Step 1: Write the failing test**

```python
from property_search_plugin import check_property_spec
from symphony_svts.schema import DomainSpec

def test_mlrc_monotonicity_rejects_relaxed_jurisdiction_rule():
    spec = DomainSpec(
        domain="PropertySearch",
        nodes=[
            {"id": "Rule_StdMinGuntha", "type": "Rule", "field": "rural_area_gunthas", "op": ">=", "min": 10.0},
            {"id": "Rule_LocalOverride", "type": "Rule", "tightens": "Rule_StdMinGuntha", "field": "rural_area_gunthas", "op": ">=", "min": 5.0},
        ],
        edges=[],
    )
    errs = check_property_spec(spec)
    assert any("monotonic" in e.lower() or "tightens" in e.lower() for e in errs)
```

**Step 2: Implement `property_search_plugin` with offline fallback**

Validate Maharashtra MLRC/MTAL/7-12 title rules and `Rule.tightens` monotonicity strictly at authoring/PR-lint time (`design-check`), with zero runtime dependency on external corpora/spreadsheets.

**Step 3: Run advisor tests & SVTS lint**

Run:
- `PYTHONPATH=examples/property_search_plugin/src .venv/bin/pytest examples/property_search_plugin/tests/test_advisor.py -v`
- `.venv/bin/python -m symphony_svts.tooling.cli lint examples/property_search --strict-completeness`

**Step 4: Commit**

```bash
git add examples/property_search_plugin/ examples/property_search/what.yaml
git commit -m "feat(property_search): add decoupled MLRC/MTAL/7-12 design-time advisor plugin"
```

---

### Task 12: Add `ux_ifml` Design-Time Advisor & Nested-Binding `finance` Advisor

**Files:**
- Create: `src/symphony_svts/advisors/ux_ifml.py`
- Modify: `src/symphony_svts/advisors/__init__.py` (export `check_rule_tightens`)
- Modify: `pyproject.toml` (register `symphony_svts.design` entry points for `finance` and `ux_ifml`)
- Test: `tests/test_advisors_and_fixtures.py`

**Step 1: Write tests for `ux_ifml` OMG IFML/W3C ARIA design-check and `finance` nested-binding advisor**

Verify both advisors read `params.design.ux_ifml_bindings` / `params.design.finance_bindings`, never require flat toy field names, and fail gracefully when optional RDF/YAML tables are absent offline.

**Step 2: Implement and register in `pyproject.toml`**

```toml
[project.entry-points."symphony_svts.design"]
finance = "symphony_svts.finance.fibo:register_finance_advisor"
ux_ifml = "symphony_svts.advisors.ux_ifml:register_ux_ifml_advisor"
```

**Step 3: Run tests**

Run: `.venv/bin/pytest tests/test_advisors_and_fixtures.py tests/test_architecture.py tests/test_finance_architecture.py -q`
Expected: PASS

**Step 4: Commit**

```bash
git add src/symphony_svts/advisors/ux_ifml.py src/symphony_svts/finance/fibo.py pyproject.toml tests/test_advisors_and_fixtures.py
git commit -m "feat(advisors): register schema-agnostic finance and ux_ifml design-time advisors"
```

### Live Checkpoint 2 (`lal-kitab-v4` Sample App Verification for Phase 2)

Prove the decoupled plugin split end-to-end against `lal-kitab-v4`:

1. Update `examples/lal_kitab/what.yaml` to replace `symphony_svts.lal_kitab:register_lal_kitab_plugin` with the extracted `examples/lal_kitab_plugin/` plugin reference and run with zero corpus DB path (offline fallback check):
   - Confirm `PYTHONPATH=examples/lal_kitab_plugin/src .venv/bin/python -m symphony_svts.tooling.cli design-check examples/lal_kitab --advisor lal_kitab` passes (and warns gracefully when `enriched_rules.db` is absent offline).
   - Confirm `design-check examples/lal_kitab --advisor ux_ifml` runs using `params.design.ux_ifml_bindings` (no hardcoded flat field names).
2. Confirm `examples/lal_kitab/` test generation (`cli generate examples/lal_kitab --out build/gen_lal_kitab`) succeeds with **zero** runtime import of `enriched_rules.db`, `symphony_svts.lal_kitab`, or `symphony_svts.finance`.
3. Confirm `load_plugins(())` loads **zero** plugins by default (neither `finance` nor `lal_kitab` fires on `examples/property_search`).
4. Run `karaka_verify_witness(spec_dir="/Users/sachinbadgi/code/graph-harness/examples/lal_kitab")`.
5. Run `lal-kitab-v4` traceability check if any `lal-kitab-v4` files changed: `cd /Users/sachinbadgi/code/lal-kitab-v4 && PYTHONPATH=. python3 scripts/verify_code_traceability_ci.py`.

---

## Phase 3: Three Fast Core Upgrades

### Task 13: Replace Inline Shell `BatchJobState.command` Strings With Structured HTTP Execution

> **Governance Gate:** Run `karaka_check_dharma_gate` (`base_scope="SADHARANA"`, `base_polarity="INHIBITORY"`, `override_scope="SVADHARMA"`, `intentional=true`) before tightening the `BatchJobState` security constraint.

**Files:**
- Modify: `src/symphony_svts/behavior.py` (`default_batch_handler` — emit structured HTTP POST + optional `execution.before_snapshot` / `execution.poll` / `execution.after_snapshot` + `svts_local_stub.assert_outbound(...)` when `local_stub: true`)
- Modify: `examples/commercial_lending/how.yaml` (lines 483–487, 800–810 — replace the 3 inline `python3 -c` `command:` strings with structured HTTP `execution:` blocks)
- Modify: `src/symphony_svts/profiles/how_profiles.py` (reject raw `command:` containing shell interpreters unless explicitly marked `legacy_shell: true`)
- Test: `tests/test_batch_http_execution.py`

**Step 1: Write the failing test**

```python
# tests/test_batch_http_execution.py
from symphony_svts.behavior import get_node_behavior

def test_batch_job_emits_structured_http_with_poll_and_assert_outbound():
    node = {
        "id": "How_BatchSweep",
        "type": "BatchJobState",
        "endpoint": "/batch/covenant-sweep",
        "method": "post",
        "local_stub": True,
        "execution": {
            "before_snapshot": "/api/state",
            "poll": {"endpoint": "/batch/status", "expect_text": "completed", "timeout_ms": 2000},
            "after_snapshot": "/api/state",
            "assert_outbound": [{"method": "POST", "path": "/ext/ledger", "min_calls": 1}],
        },
    }
    code = get_node_behavior(node)
    assert "subprocess.run" not in code
    assert "/batch/covenant-sweep" in code
    assert "/batch/status" in code
    assert "svts_local_stub.assert_outbound" in code
```

**Step 2: Run test to verify it fails**

Run: `.venv/bin/pytest tests/test_batch_http_execution.py -v`
Expected: FAIL (`subprocess.run` emitted).

**Step 3: Implement structured HTTP `BatchJobState` handler & update `examples/commercial_lending/how.yaml`**

**Step 4: Verify**

Run:
- `.venv/bin/pytest tests/test_batch_http_execution.py tests/test_architecture.py -q`
- `grep -n "python3" examples/commercial_lending/how.yaml` → Expected: 0 matches.

**Step 5: Commit**

```bash
git add src/symphony_svts/behavior.py examples/commercial_lending/how.yaml tests/test_batch_http_execution.py
git commit -m "feat(batch): replace inline shell BatchJobState commands with structured HTTP + assert_outbound"
```

---

### Task 14: Fail-Closed Executed-Evidence Verification (`cli verify --fail-on-unverified`)

**Files:**
- Create: `src/symphony_svts/verify/__init__.py`
- Modify: `src/symphony_svts/tooling/cli.py` (add `verify` subcommand with `--evidence` and `--fail-on-unverified`)
- Test: `tests/test_verify_evidence.py`

**Step 1: Write the failing test**

```python
# tests/test_verify_evidence.py
import json
from pathlib import Path
from symphony_svts.verify import verify_executed_evidence
from symphony_svts.schema import DomainSpec

def test_verify_fails_closed_when_bound_assertion_or_outbound_stub_did_not_execute(tmp_path: Path):
    spec = DomainSpec(
        domain="VerifyTest",
        nodes=[
            {"id": "Req_A", "type": "Requirement"},
            {"id": "Api_A", "type": "ApiEndpointState", "endpoint": "/a", "method": "post"},
            {"id": "Ext_B", "type": "ExternalService", "local_stub": True, "intercept_url": "/ext/b"},
        ],
        edges=[],
        bindings=[{"what_id": "Req_A", "how_targets": ["Api_A"], "channel": "api", "invariant": {"expect_status": 200}}],
    )
    ev = tmp_path / "trace.jsonl"
    ev.write_text(json.dumps({"kind": "assertion", "target": "Api_A", "status": "ok"}) + "\n", encoding="utf-8")
    res = verify_executed_evidence(spec, ev, fail_on_unverified=True)
    assert res["verified"] is False
    assert "Ext_B" in res["unverified_stubs"]
```

**Step 2: Run test to verify it fails**

Run: `.venv/bin/pytest tests/test_verify_evidence.py -v`
Expected: FAIL with `ModuleNotFoundError: No module named 'symphony_svts.verify'`

**Step 3: Implement `src/symphony_svts/verify/__init__.py` and wire `cli verify --fail-on-unverified`**

Parse JSONL execution trace produced by `ExecutionTraceLogger` (`--trace-out`), cross-check every bound `what_id` / `how_target` assertion AND every `local_stub: true` `ExternalService` outbound contract against recorded `status == "ok"` events. Return exit code `1` whenever `--fail-on-unverified` is set and any obligation/stub is missing, skipped, or failed — even if pytest returned exit code `0`.

**Step 4: Run test to verify it passes**

Run: `.venv/bin/pytest tests/test_verify_evidence.py tests/test_architecture.py -q`
Expected: PASS

**Step 5: Commit**

```bash
git add src/symphony_svts/verify/__init__.py src/symphony_svts/tooling/cli.py tests/test_verify_evidence.py
git commit -m "feat(verify): add fail-closed executed-evidence verification (--fail-on-unverified)"
```

---

### Task 15: Progressive SDLC Depth (`--depth L1 | L2 | L3`)

**Files:**
- Create: `src/symphony_svts/verify/depth.py`
- Modify: `src/symphony_svts/tooling/cli.py` (add `--depth` flag with choices `["L1", "L2", "L3"]` default `"L1"` on `lint` and `coverage`)
- Test: `tests/test_verify_depth.py`

**Step 1: Write the failing test**

```python
# tests/test_verify_depth.py
from symphony_svts.verify.depth import audit_depth
from symphony_svts.schema import DomainSpec

def test_progressive_depth_flags_l2_and_l3_gaps_cleanly():
    spec = DomainSpec(
        domain="DepthTest",
        nodes=[
            {"id": "Req_Get", "type": "Requirement"},
            {"id": "Api_Get", "type": "ApiEndpointState", "endpoint": "/items", "method": "get"},
            {"id": "Req_Mut", "type": "Requirement"},
            {"id": "Api_Mut", "type": "ApiEndpointState", "endpoint": "/items", "method": "post"},
            {"id": "Rule_Calc", "type": "Rule", "field": "ltv", "op": "<=", "max": 0.8},
        ],
        edges=[],
        bindings=[
            {"what_id": "Req_Get", "how_targets": ["Api_Get"], "channel": "api", "invariant": {"expect_status": 200}},
            {"what_id": "Req_Mut", "how_targets": ["Api_Mut"], "channel": "api", "invariant": {"expect_status": 200}},
            {"what_id": "Rule_Calc", "how_targets": ["Api_Mut"], "channel": "api", "inputs": {"ltv": 0.7}},
        ],
    )
    assert audit_depth(spec, "L1") == []
    l2 = audit_depth(spec, "L2")
    assert any("readback" in g for g in l2)
    assert any("structural-only GET" in g for g in l2)
    l3 = audit_depth(spec, "L3")
    assert any("single-vector" in g for g in l3)
```

**Step 2: Run test to verify it fails**

Run: `.venv/bin/pytest tests/test_verify_depth.py -v`
Expected: FAIL with `ModuleNotFoundError: No module named 'symphony_svts.verify.depth'`

**Step 3: Implement `src/symphony_svts/verify/depth.py` and wire `--depth` into CLI**

- **L1:** Default starter-graph onboarding baseline (zero extra strictness beyond structural lint).
- **L2:** Flags mutating APIs (`POST`/`PUT`/`PATCH`/`DELETE`) missing `readback:` and `GET` bindings with status-only oracles (missing `assert_payload`/`expect_keys`).
- **L3:** Includes L2 plus flags `Rule` / domain-calculation nodes bound to fewer than 2 distinct input vectors (`single-vector` check).

**Step 4: Run test to verify it passes**

Run: `.venv/bin/pytest tests/test_verify_depth.py tests/test_architecture.py -q`
Expected: PASS

**Step 5: Commit**

```bash
git add src/symphony_svts/verify/depth.py src/symphony_svts/tooling/cli.py tests/test_verify_depth.py
git commit -m "feat(verify): add progressive SDLC depth checks (--depth L1 | L2 | L3)"
```

### Live Checkpoint 3 (`lal-kitab-v4` Sample App Verification for Phase 3)

Run the three core upgrades against live `lal-kitab-v4` (`http://127.0.0.1:8000`):

1. **Structured HTTP & `assert_outbound`:** Confirm `grep -n "subprocess\|command:" examples/lal_kitab/how.yaml` is clean (0 shell commands) and exercise any `local_stub: true` external dependency route through `LocalStubServer.assert_outbound`.
2. **Fail-closed executed-evidence verification (`cli verify --fail-on-unverified`):**
   - Generate tests from `examples/lal_kitab` and run pytest with `--trace-out build/reports/lal_kitab_trace.jsonl` against the live `lal-kitab-v4` FastAPI server (`PYTHONPATH=. uvicorn lalkitab.api.server:app --port 8000` in `/Users/sachinbadgi/code/lal-kitab-v4`).
   - Run `.venv/bin/python -m symphony_svts.tooling.cli verify examples/lal_kitab --evidence build/reports/lal_kitab_trace.jsonl --fail-on-unverified` → Expected: exit `0` when every bound assertion & stub executed and passed; verify negative case exits `1` when one trace line is deleted.
3. **Progressive SDLC depth (`--depth L1 | L2 | L3`):**
   - Run `cli lint examples/lal_kitab --depth L1` → Expected: `OK`.
   - Run `cli coverage examples/lal_kitab --depth L2` → Expected: flags any mutating endpoint missing `readback:` or status-only `GET` oracle.
   - Run `cli coverage examples/lal_kitab --depth L3` → Expected: flags any single-vector `Rule` / domain calculation in `examples/lal_kitab/what.yaml`.

---

## Phase 4: End-to-End Verification & Governance Closure

### Task 16: Full Regression, Live Playwright E2E, Witness Audit & Docs Sync

**Files:**
- Modify: `AGENTS.md` (document new subpackages, profiles, opt-in plugins, `init-app`, `design-guide`/`design-check`, `verify --fail-on-unverified`, `--depth L1|L2|L3`)
- Modify: `.github/workflows/ci.yml` (add `verify --fail-on-unverified` and `--depth L2` advisory step)

**Verification Commands (ALL must pass):**

```bash
# 1. Core + domain + architecture + budget suites
.venv/bin/pytest tests/test_architecture.py tests/test_finance_architecture.py tests/test_lal_kitab_architecture.py tests/test_dual_graph_optimization.py tests/test_framework_refinements.py tests/test_all_10_gaps.py tests/test_code_how.py tests/test_reverse_engineer.py -q

# 2. Spec lint & 1.0 coverage across examples (starting with lal_kitab live sample app)
.venv/bin/python -m symphony_svts.tooling.cli lint examples/lal_kitab --strict-completeness
.venv/bin/python -m symphony_svts.tooling.cli coverage examples/lal_kitab --report-dir build/reports/lal_kitab --fail-on-gap
.venv/bin/python -m symphony_svts.tooling.cli lint examples/commercial_lending --strict-completeness
.venv/bin/python -m symphony_svts.tooling.cli coverage examples/commercial_lending --report-dir build/reports --fail-on-gap
.venv/bin/python -m symphony_svts.tooling.cli lint examples/property_search --strict-completeness

# 3. Executed-evidence verification (fail-closed)
.venv/bin/python -m symphony_svts.tooling.cli verify examples/lal_kitab --evidence build/reports/lal_kitab_trace.jsonl --fail-on-unverified
.venv/bin/python -m symphony_svts.tooling.cli verify examples/commercial_lending --evidence build/reports/trace.jsonl --fail-on-unverified

# 4. LOC budget snapshot check
.venv/bin/python -c "from pathlib import Path; s=Path('src/symphony_svts'); c=lambda g: sum(1 for p in g for l in p.read_text().splitlines() if l.strip() and not l.strip().startswith('#')); print({'core': c(s.glob('*.py')), **{d: c((s/d).rglob('*.py')) for d in ['tooling', 'reverse', 'finance', 'temporal', 'profiles', 'advisors', 'verify', 'fixtures'] if (s/d).exists()}})"
```

**Final `karaka-kg` MCP Gates:**
- Call `karaka_verify_witness` on `examples/commercial_lending`, `examples/property_search`, and `examples/lal_kitab`.
- Call `karaka_ledger_status` to confirm `chain_valid: true`.
- Commit docs & CI updates:

```bash
git add AGENTS.md .github/workflows/ci.yml
git commit -m "docs(ci): document starter profiles, opt-in plugins, verify, and depth gates"
```
