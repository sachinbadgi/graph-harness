# Core & Finance Architecture Gaps Remediation Plan

> **For Antigravity:** REQUIRED SUB-SKILL: Load executing-plans to implement this plan task-by-task.

**Goal:** Close the 9 identified architectural and design-pattern gaps across `src/symphony_svts/` (core) and `src/symphony_svts/finance/` while preserving all `pytest-archon` layer boundaries and staying strictly under `test_lean_glue_code_budget` (`< 1130` core LOC, `< 985` finance LOC).

**Architecture:** Refactor incrementally using TDD and zero-duplication helpers so net LOC stays flat or decreases (current headroom: 22 LOC in core, 11 LOC in finance). Preserve backward-compatible module-level entry points (`NODE_HANDLERS`, `to_symphony_spec`, `compile_spec`) while introducing typed contexts, instantiable registries, bounded path enumeration, uniform protocols, and explicit FX/CDM/FIBO semantics.

**Tech Stack:** Python 3.11+, Pydantic v2, NetworkX, Jinja2, pytest, pytest-archon.

---

### Task 1: Instantiable `BehaviorRegistry` & Typed `RenderContext`

**Files:**
- Modify: `src/symphony_svts/behavior.py:7-67,265-277`
- Modify: `src/symphony_svts/codegen.py:140-175`
- Test: `tests/test_behavior_codegen.py`

**Step 1: Write the failing test**

Add to `tests/test_behavior_codegen.py`:
```python
def test_behavior_registry_isolation_and_typed_context():
    from symphony_svts.behavior import BehaviorRegistry, RenderContext

    reg1 = BehaviorRegistry.default().fork()
    reg2 = BehaviorRegistry.default().fork()
    reg1.register_node("CustomState")(lambda n, c: "pass  # reg1")

    assert "CustomState" in reg1.node_handlers
    assert "CustomState" not in reg2.node_handlers

    ctx = RenderContext(roles={"ADMIN": {"id": "ADMIN"}})
    assert ctx.actor == "page"
    assert ctx.pop_edge_actor() is None
```

**Step 2: Run test to verify it fails**

Run: `.venv/bin/pytest tests/test_behavior_codegen.py::test_behavior_registry_isolation_and_typed_context -v`
Expected: FAIL with `ImportError: cannot import name 'BehaviorRegistry' from 'symphony_svts.behavior'`

**Step 3: Write minimal implementation**

In `src/symphony_svts/behavior.py`, add `RenderContext` and `BehaviorRegistry` while aliasing `NODE_HANDLERS` / `RELATION_HANDLERS` to `_DEFAULT_REGISTRY` maps so existing decorators and `snapshot_handlers`/`restore_handlers` remain compatible:
```python
@dataclass
class RenderContext:
    """Typed per-skeleton rendering state passed across behavior handlers."""
    skeleton: Any = None
    actor: str = "page"
    current_role: Optional[str] = None
    edge_actor: Optional[str] = None
    routes: Dict[str, Optional[str]] = field(default_factory=dict)
    pages: set = field(default_factory=set)
    multi_role: bool = False
    roles: Dict[str, Any] = field(default_factory=dict)
    request_client: Optional[str] = None
    case_vars: Dict[str, Any] = field(default_factory=dict)

    def pop_edge_actor(self) -> Optional[str]:
        val, self.edge_actor = self.edge_actor, None
        return val


class BehaviorRegistry:
    """Instantiable registry of node and relation code-emission handlers."""
    def __init__(self, node_handlers=None, relation_handlers=None):
        self.node_handlers: Dict[str, BehaviorHandler] = dict(node_handlers or {})
        self.relation_handlers: Dict[str, BehaviorHandler] = dict(relation_handlers or {})

    @classmethod
    def default(cls) -> "BehaviorRegistry":
        return cls(NODE_HANDLERS, RELATION_HANDLERS)

    def fork(self) -> "BehaviorRegistry":
        return BehaviorRegistry(self.node_handlers, self.relation_handlers)

    def register_node(self, node_type: str):
        def decorator(fn: BehaviorHandler):
            self.node_handlers[node_type] = fn
            return fn
        return decorator
```
Update `get_node_behavior` and `get_relation_behavior` to accept either `RenderContext` or `Dict[str, Any]` (or an explicit `registry: Optional[BehaviorRegistry] = None`), and update `render_skeleton_test` in `src/symphony_svts/codegen.py` to construct `RenderContext`.

**Step 4: Run tests to verify pass**

Run: `.venv/bin/pytest tests/test_behavior_codegen.py tests/test_architecture.py -q`
Expected: PASS (including `test_lean_glue_code_budget`).

**Step 5: Commit**

```bash
git add src/symphony_svts/behavior.py src/symphony_svts/codegen.py tests/test_behavior_codegen.py
git commit -m "refactor(core): add BehaviorRegistry and typed RenderContext"
```

---

### Task 2: Parameterize Layer 1/2 Domain Defaults & Decouple Finance `WHAT_TYPES`

**Files:**
- Modify: `src/symphony_svts/solver.py:102-115,217-273`
- Modify: `src/symphony_svts/dual_graph.py:10-32`
- Test: `tests/test_dual_graph_optimization.py`

**Step 1: Write the failing test**

Add to `tests/test_dual_graph_optimization.py`:
```python
def test_build_dual_kg_supports_custom_what_types():
    from symphony_svts.dual_graph import build_dual_kg
    from symphony_svts.schema import DomainSpec

    spec = DomainSpec(
        domain="custom",
        nodes=[{"id": "W1", "type": "CustomObligation"}, {"id": "H1", "type": "Endpoint", "endpoint": "/x"}],
        edges=[],
    )
    g_what, g_how = build_dual_kg(spec, extra_what_types={"CustomObligation"})
    assert "W1" in g_what.nodes
    assert "H1" in g_how.nodes
```

**Step 2: Run test to verify it fails**

Run: `.venv/bin/pytest tests/test_dual_graph_optimization.py::test_build_dual_kg_supports_custom_what_types -v`
Expected: FAIL with `TypeError: build_dual_kg() got an unexpected keyword argument 'extra_what_types'`

**Step 3: Write minimal implementation**

In `src/symphony_svts/dual_graph.py`:
```python
CORE_WHAT_TYPES: Set[str] = {"Requirement", "Rule", "BusinessEntity", "ConvergenceGate", "AlertBarrier"}
WHAT_TYPES: Set[str] = CORE_WHAT_TYPES | {
    "ServiceDomain", "ContractState", "ControlRecord", "ContractEvent", "ReferenceData", "EligibilityRule",
}

def build_dual_kg(spec: DomainSpec, extra_what_types: Optional[Set[str]] = None) -> Tuple[nx.DiGraph, nx.DiGraph]:
    what_types = WHAT_TYPES | (extra_what_types or set())
    ...
    return (
        nx.subgraph_view(g, filter_node=lambda n: g.nodes[n].get("type") in what_types),
        nx.subgraph_view(g, filter_node=lambda n: g.nodes[n].get("type") in HOW_TYPES),
    )
```
In `src/symphony_svts/solver.py`, parameterize `role_type: str = "Role"` on `sample_topologies` / `synthesize_rbac_barriers` and `ui_types` / `api_types` on `verify_state_observability` with default tuples so domain-agnostic callers can override them without changing core.

**Step 4: Run tests to verify pass**

Run: `.venv/bin/pytest tests/test_dual_graph_optimization.py tests/test_finance_architecture.py tests/test_architecture.py -q`
Expected: PASS

**Step 5: Commit**

```bash
git add src/symphony_svts/dual_graph.py src/symphony_svts/solver.py tests/test_dual_graph_optimization.py
git commit -m "refactor(core): parameterize solver types and extensible WHAT_TYPES"
```

---

### Task 3: Remove Silent `ViewState` Default & Bound Path Enumeration

**Files:**
- Modify: `src/symphony_svts/dual_graph.py:30`
- Modify: `src/symphony_svts/solver.py:33-110,173-187`
- Test: `tests/test_dual_graph_optimization.py`

**Step 1: Write the failing test**

Add to `tests/test_dual_graph_optimization.py`:
```python
def test_untyped_node_not_silently_in_how_and_skeletons_bounded():
    import networkx as nx
    from symphony_svts.dual_graph import build_dual_kg
    from symphony_svts.schema import DomainSpec
    from symphony_svts.solver import sample_topologies

    spec = DomainSpec(domain="t", nodes=[{"id": "R1", "type": "Requirement"}], edges=[])
    g = nx.DiGraph()
    g.add_node("UNTYPED")
    assert "UNTYPED" not in build_dual_kg(spec)[1].nodes

    dense = nx.complete_graph(6, create_using=nx.DiGraph)
    skels = sample_topologies(dense, max_skeletons=10)
    assert len(skels) <= 10
```

**Step 2: Run test to verify it fails**

Run: `.venv/bin/pytest tests/test_dual_graph_optimization.py::test_untyped_node_not_silently_in_how_and_skeletons_bounded -v`
Expected: FAIL with `TypeError: sample_topologies() got an unexpected keyword argument 'max_skeletons'`

**Step 3: Write minimal implementation**

- In `src/symphony_svts/dual_graph.py:30`, change `g.nodes[n].get("type", "ViewState") in HOW_TYPES` to `g.nodes[n].get("type") in HOW_TYPES`.
- In `src/symphony_svts/solver.py`, add `max_skeletons: Optional[int] = None` to `sample_topologies` and `max_paths: Optional[int] = None` to `compute_prime_paths`, slicing with `itertools.islice` when provided.

**Step 4: Run tests to verify pass**

Run: `.venv/bin/pytest tests/test_dual_graph_optimization.py tests/test_architecture.py -q`
Expected: PASS

**Step 5: Commit**

```bash
git add src/symphony_svts/dual_graph.py src/symphony_svts/solver.py tests/test_dual_graph_optimization.py
git commit -m "fix(core): require explicit type for G_how and bound skeleton sampling"
```

---

### Task 4: Structured `StepIR` Intermediate Representation in Codegen

**Files:**
- Modify: `src/symphony_svts/codegen.py:140-175`
- Test: `tests/test_behavior_codegen.py`

**Step 1: Write the failing test**

Add to `tests/test_behavior_codegen.py`:
```python
def test_build_step_ir_returns_typed_steps():
    from symphony_svts.codegen import StepIR, build_step_ir
    from symphony_svts.solver import TopologyPattern, TopologySkeleton

    skel = TopologySkeleton(
        TopologyPattern.ONE_P, "s", ["A", "B"], {("A", "B")}, {"target": "B"},
        step_nodes=[{"id": "A", "type": "Role", "role": "USER"}, {"id": "B", "type": "Endpoint", "endpoint": "/items", "method": "get"}],
        step_edges=[{"source": "A", "target": "B"}],
    )
    ir = build_step_ir(skel)
    assert all(isinstance(s, StepIR) for s in ir)
    assert ir[-1].node_id == "B"
```

**Step 2: Run test to verify it fails**

Run: `.venv/bin/pytest tests/test_behavior_codegen.py::test_build_step_ir_returns_typed_steps -v`
Expected: FAIL with `ImportError: cannot import name 'StepIR' from 'symphony_svts.codegen'`

**Step 3: Write minimal implementation**

Add `@dataclass(frozen=True) class StepIR` (`node_id: str`, `node_type: str`, `code: str`) and `build_step_ir(...) -> List[StepIR]` in `src/symphony_svts/codegen.py`, then have `render_skeleton_test` delegate step emission to `build_step_ir` before rendering `_TEST_TEMPLATE`.

**Step 4: Run tests to verify pass**

Run: `.venv/bin/pytest tests/test_behavior_codegen.py tests/test_architecture.py -q`
Expected: PASS

**Step 5: Commit**

```bash
git add src/symphony_svts/codegen.py tests/test_behavior_codegen.py
git commit -m "refactor(codegen): introduce StepIR intermediate representation"
```

---

### Task 5: Unify `ContractEngine` Protocol Signature in ACTUS

**Files:**
- Modify: `src/symphony_svts/finance/actus.py:27-41,122-130,249-255`
- Test: `tests/test_finance_actus.py`

**Step 1: Write the failing test**

Add to `tests/test_finance_actus.py`:
```python
def test_contract_engine_polymorphic_apply_event():
    from decimal import Decimal
    from symphony_svts.finance.actus import ActusCLM, ActusEventType, ActusPAM, ContractEngine

    engines: list[ContractEngine] = [
        ActusPAM("P1", Decimal("1000"), Decimal("0.05")),
        ActusCLM("C1", Decimal("1000"), Decimal("0.05"), Decimal("0.01")),
    ]
    for eng in engines:
        st = eng.initial_state()
        new_st, cf = eng.apply_event(st, ActusEventType.IED, days_elapsed=0, amount=Decimal("100"))
        assert new_st is not None and isinstance(cf, Decimal)
```

**Step 2: Run test to verify it fails**

Run: `.venv/bin/pytest tests/test_finance_actus.py::test_contract_engine_polymorphic_apply_event -v`
Expected: FAIL with `TypeError: ActusPAM.apply_event() got an unexpected keyword argument 'amount'`

**Step 3: Write minimal implementation**

Update `ContractEngine.apply_event` in `src/symphony_svts/finance/actus.py` to `(self, state: Any, event: ActusEventType, days_elapsed: int = 0, **kwargs: Any) -> Tuple[Any, Decimal]`, and accept `**kwargs: Any` in both `ActusPAM.apply_event` and `ActusCLM.apply_event` (e.g., `ActusPAM` ignores unused `amount` or maps `principal_amount`).

**Step 4: Run tests to verify pass**

Run: `.venv/bin/pytest tests/test_finance_actus.py tests/test_finance_architecture.py -q`
Expected: PASS

**Step 5: Commit**

```bash
git add src/symphony_svts/finance/actus.py tests/test_finance_actus.py
git commit -m "fix(finance): align ContractEngine protocol across ActusPAM and ActusCLM"
```

---

### Task 6: Remove Silent 1:1 FX Fallback in `CdmCollateralEvaluator`

**Files:**
- Modify: `src/symphony_svts/finance/cdm.py:278-287`
- Test: `tests/test_finance_cdm.py`

**Step 1: Write the failing test**

Add to `tests/test_finance_cdm.py`:
```python
def test_cross_currency_without_fx_rates_raises():
    import pytest
    from decimal import Decimal
    from symphony_svts.finance.cdm import AssetClass, CdmCollateralEvaluator, CollateralAsset

    ev = CdmCollateralEvaluator()
    eur_asset = CollateralAsset("A1", AssetClass.CASH, "EUR", Decimal("100.00"))
    with pytest.raises(ValueError, match="Missing FX rate"):
        ev.evaluate_portfolio([eur_asset], base_currency="USD", fx_rates=None)
```

**Step 2: Run test to verify it fails**

Run: `.venv/bin/pytest tests/test_finance_cdm.py::test_cross_currency_without_fx_rates_raises -v`
Expected: FAIL (did not raise `ValueError`)

**Step 3: Write minimal implementation**

In `src/symphony_svts/finance/cdm.py:279-286`, replace the `elif fx_rates is not None:` / `else: fx_rate = Decimal("1.0")` branch with:
```python
if asset_ccy == base_ccy:
    fx_rate = Decimal("1.0")
elif asset_ccy in normalized_rates:
    fx_rate = normalized_rates[asset_ccy]
else:
    raise ValueError(f"Missing FX rate for {asset_ccy} -> {base_ccy}")
```

**Step 4: Run tests to verify pass**

Run: `.venv/bin/pytest tests/test_finance_cdm.py tests/test_finance_dispatcher.py -q`
Expected: PASS (update any existing test that relied on implicit 1:1 cross-currency valuation to pass `fx_rates={"EUR": Decimal("1.0")}` explicitly).

**Step 5: Commit**

```bash
git add src/symphony_svts/finance/cdm.py tests/test_finance_cdm.py
git commit -m "fix(cdm): require explicit fx_rates for cross-currency collateral"
```

---

### Task 7: Unify CDM JSON Unwrapping Across Loaders

**Files:**
- Modify: `src/symphony_svts/finance/cdm.py:166-168,341-343`
- Test: `tests/test_finance_cdm.py`

**Step 1: Write the failing test**

Add to `tests/test_finance_cdm.py`:
```python
def test_load_cdm_schedule_spec_unwraps_envelope(tmp_path):
    import json
    from symphony_svts.finance.cdm import load_cdm_schedule_spec

    p = tmp_path / "wrapped_cdm.json"
    p.write_text(json.dumps({"eligibleCollateralSpecification": {"criteria": [{"treatment": {"valuationTreatment": {"marginPercentage": 0.98}}}]}}))
    spec = load_cdm_schedule_spec(str(p))
    assert len(spec.edges) == 1
```

**Step 2: Run test to verify it fails**

Run: `.venv/bin/pytest tests/test_finance_cdm.py::test_load_cdm_schedule_spec_unwraps_envelope -v`
Expected: FAIL (`AssertionError: assert 0 == 1`)

**Step 3: Write minimal implementation**

Extract `_unwrap_cdm_spec(raw: Dict[str, Any]) -> Dict[str, Any]` returning `raw.get("eligibleCollateralSpecification", raw)` and call it in both `EligibleCollateralSchedule.from_cdm_json` and `load_cdm_schedule_spec`.

**Step 4: Run tests to verify pass**

Run: `.venv/bin/pytest tests/test_finance_cdm.py tests/test_finance_standards_artifacts.py -q`
Expected: PASS

**Step 5: Commit**

```bash
git add src/symphony_svts/finance/cdm.py tests/test_finance_cdm.py
git commit -m "fix(cdm): share eligibleCollateralSpecification unwrapping across loaders"
```

---

### Task 8: Decoupled `What`/`How` Spec Export in `BianServiceDomain`

**Files:**
- Modify: `src/symphony_svts/finance/bian.py:72-98`
- Test: `tests/test_finance_bian.py`

**Step 1: Write the failing test**

Add to `tests/test_finance_bian.py`:
```python
def test_bian_to_dual_specs_separates_what_and_how():
    from symphony_svts.dual_graph import HOW_TYPES, WHAT_TYPES
    from symphony_svts.finance.bian import BianOperation, BianServiceDomain

    dom = BianServiceDomain("Loans", "desc", "1.0", [BianOperation("InitiateLoan", "POST", "/loans", "Initiate")])
    what_spec, how_spec = dom.to_dual_specs()
    assert all(n["type"] in WHAT_TYPES for n in what_spec.nodes)
    assert all(n["type"] in HOW_TYPES for n in how_spec.nodes)
    assert len(what_spec.bindings) == 1
```

**Step 2: Run test to verify it fails**

Run: `.venv/bin/pytest tests/test_finance_bian.py::test_bian_to_dual_specs_separates_what_and_how -v`
Expected: FAIL with `AttributeError: 'BianServiceDomain' object has no attribute 'to_dual_specs'`

**Step 3: Write minimal implementation**

Implement `to_dual_specs(self) -> Tuple[DomainSpec, DomainSpec]` on `BianServiceDomain` and rewrite `to_symphony_spec(self)` as `merge_specs(*self.to_dual_specs(), domain=self.name)` to avoid duplicating node/edge construction.

**Step 4: Run tests to verify pass**

Run: `.venv/bin/pytest tests/test_finance_bian.py tests/test_finance_architecture.py -q`
Expected: PASS

**Step 5: Commit**

```bash
git add src/symphony_svts/finance/bian.py tests/test_finance_bian.py
git commit -m "feat(bian): add to_dual_specs for decoupled What/How export"
```

---

### Task 9: Strict Dispatcher Routing & Nested FIBO OWL Support

**Files:**
- Modify: `src/symphony_svts/finance/dispatcher.py:52-80`
- Modify: `src/symphony_svts/finance/fibo.py:55-72`
- Test: `tests/test_finance_dispatcher.py`

**Step 1: Write the failing test**

Add to `tests/test_finance_dispatcher.py`:
```python
def test_dispatcher_contract_state_strict_and_nested_fibo(tmp_path):
    import pytest
    from symphony_svts.finance.dispatcher import FinancialStandardDispatcher, StandardType
    from symphony_svts.finance.fibo import parse_fibo_rdf

    d = FinancialStandardDispatcher()
    assert d.route_node({"type": "ContractState"}) == StandardType.ACTUS
    with pytest.raises(ValueError):
        d.route_node({"type": "UnknownNode"}, strict=True)

    rdf = tmp_path / "nested.rdf"
    rdf.write_text(
        '<rdf:RDF xmlns:rdf="http://www.w3.org/1999/02/22-rdf-syntax-ns#" '
        'xmlns:owl="http://www.w3.org/2002/07/owl#" xmlns:rdfs="http://www.w3.org/2000/01/rdf-schema#">'
        '<rdf:Description><owl:Class rdf:about="http://x#NestedLoan"/></rdf:Description></rdf:RDF>'
    )
    assert parse_fibo_rdf(rdf).has_term("NestedLoan")
```

**Step 2: Run test to verify it fails**

Run: `.venv/bin/pytest tests/test_finance_dispatcher.py::test_dispatcher_contract_state_strict_and_nested_fibo -v`
Expected: FAIL (`AssertionError: StandardType.BIAN != StandardType.ACTUS`)

**Step 3: Write minimal implementation**

- In `src/symphony_svts/finance/dispatcher.py`, add `"contractstate": StandardType.ACTUS` to `_NODE_TYPE_STANDARDS` and add `strict: bool = False` to `route_node` (raising `ValueError` when no explicit/type/structural rule matches and `strict=True`).
- In `src/symphony_svts/finance/fibo.py:55`, change `for el in root:` to `for el in root.iter():`.

**Step 4: Run full verification suite**

Run: `.venv/bin/pytest tests/test_architecture.py tests/test_finance_architecture.py tests/test_dual_graph_optimization.py tests/test_finance_actus.py tests/test_finance_cdm.py tests/test_finance_bian.py tests/test_finance_dispatcher.py -q`
Expected: All tests PASS, including `test_lean_glue_code_budget`.

**Step 5: Commit**

```bash
git add src/symphony_svts/finance/dispatcher.py src/symphony_svts/finance/fibo.py tests/test_finance_dispatcher.py
git commit -m "fix(finance): add strict dispatcher routing and nested FIBO RDF parsing"
```
