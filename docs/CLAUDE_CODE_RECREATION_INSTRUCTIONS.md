# Claude Code Instructions: Recreate SYMPHONY-SVTS Core, Reverse & Finance Layers

Use these instructions verbatim (or save as `CLAUDE.md` / a task prompt) with **Claude Code** in your target repository to recreate the **Core** (`symphony_svts` L1–L3 + `tooling`), **Reverse Engineering** (`symphony_svts.reverse`), and **Finance** (`symphony_svts.finance`) layers of SYMPHONY-SVTS with identical deterministic behavior, tech stack, architectural isolation, and test-generation contracts.

---

## 1. Mission & Non-Negotiable Invariants

Build a Python package `symphony_svts` (`requires-python >= 3.10`) for **Symbolically Verifiable Topology Synthesis (SVTS)**: a 100% deterministic, graph-driven Playwright/API test generation framework with a Financial Services extension layer.

### Core Invariants
1. **Zero LLM Calls**: Never import or call any LLM SDK (`openai`, `anthropic`, `langchain`, `litellm`, `google.generativeai`, etc.) anywhere in `src/symphony_svts/`. Everything—graph construction, topology synthesis, set-cover minimization, AST validation, and Playwright codegen—must be 100% deterministic.
2. **Strict DAG Layering** (enforced via `pytest-archon`):
   - **Layer 1** (`graph.py`, `solver.py`): May only import Python stdlib + `networkx`. Must NOT import `schema`, `dual_graph`, `behavior`, `codegen`, `plugin`, `runtime`, `tooling`, or `finance`.
   - **Layer 2** (`schema.py` → `dual_graph.py` → `behavior.py` → `codegen.py`):
     - `schema.py` must NOT import `dual_graph`, `behavior`, `codegen`, `plugin`, or `runtime`.
     - `dual_graph.py` and `behavior.py` must NOT import `codegen`, `plugin`, or `runtime`.
     - `codegen.py` must NOT import `plugin`, `runtime`, `tooling`, or `finance`.
   - **Layer 3** (`runtime.py`, `plugin.py`): `plugin.py` must NOT import `symphony_svts.finance.*` directly (plugins are loaded dynamically via `entry_points` or `mod:fn` refs).
   - **Core vs. Finance & Tooling Isolation**: Core (`symphony_svts/*.py`) must NEVER import `symphony_svts.finance*` or `symphony_svts.tooling.*`.
   - **Reverse Isolation & Lazy Tooling Imports**: `symphony_svts.reverse.*` must NEVER import Layer 3 (`plugin`, `runtime`), `playwright`, or sample apps. Hot-path `tooling/` modules (`cli.py`, `lint.py`, `report.py`) must NEVER import `symphony_svts.reverse` eagerly at module top level—always import lazily inside functions/CLI dispatch.
   - **Finance Adapter Isolation**: `bian.py`, `actus.py`, `cdm.py`, and `fibo.py` must NEVER cross-import each other. `fibo.py` must NOT import Core L2/L3 (`schema`, `dual_graph`, `codegen`, `plugin`, `runtime`, `tooling`). Only `dispatcher.py` coordinates `actus` and `cdm`.
   - **Lean Glue-Code LOC Budgets**: Keep non-blank, non-comment LOC under `< 1200` for `src/symphony_svts/*.py`, `< 490` for `tooling/`, `< 680` for `reverse/`, and `< 985` for `finance/`.
3. **Domain Agnosticism**: No hardcoded application names or app imports inside `src/symphony_svts/`.
4. **Exact Financial Math**: All monetary/rate calculations in `finance/` must use `decimal.Decimal` with `ROUND_HALF_UP`, `CENT = Decimal("0.01")`, and `PERCENT_4DEC = Decimal("0.0001")`.

### Recommended Build Sequence for Claude Code
Execute in strict bottom-up DAG order, verifying architecture boundaries at every phase:
1. **Phase 0 — Project & Architecture Guardrails First**: Create `pyproject.toml`, package `__init__.py` stubs, and the `pytest-archon` architecture test suite (`tests/test_architecture.py`, `tests/test_finance_architecture.py`) enforcing all DAG, isolation, zero-LLM, and LOC budget rules before writing implementation code.
2. **Phase 1 — Layer 1 (`graph.py`, `solver.py`)**: Implement the pure-NetworkX knowledge graph and topology solver; verify L1 unit tests + `archrule` isolation.
3. **Phase 2 — Layer 2 (`schema.py` → `dual_graph.py` → `behavior.py` → `codegen.py`)**: Implement in strict DAG order; verify `What`/`How` dual-graph compilation, set-cover, AST-safe rule assertions, and Playwright codegen.
4. **Phase 3 — Layer 3 (`runtime.py`, `plugin.py`)**: Implement trace logging and the pytest plugin; verify `--spec`, `--generate-only`, and `svts_case` parameterization.
5. **Phase 4 — Tooling (`tooling/`)**: Implement `lint.py`, `drift.py`, `report.py` + `report_template.html`, `scaffold.py`, and `cli.py` (keeping `reverse` imports lazy); verify `symphony-svts` CLI commands.
6. **Phase 5 — Reverse Engineering (`reverse/`)**: Implement `indexer.py`, `extractors.py`, `emitter.py`, `unit_codegen.py`, and `bridge.py`; verify multi-language tree-sitter indexing, `ast-drift`, and unit-test generation.
7. **Phase 6 — Finance Layer (`finance/`)**: Implement `_constants.py`, then the 4 isolated adapters (`actus.py`, `cdm.py`, `bian.py`, `fibo.py`) in parallel, then `dispatcher.py`; verify adapter isolation and 2i LTV gate math.
8. **Phase 7 — Full Gate Verification**: Run the complete `pytest` + `pytest-archon` + `ruff` + `mypy` suite and confirm all LOC budgets.

---

## 2. Project Setup & Tech Stack (`pyproject.toml`)

Retain the exact tech stack and `pyproject.toml` configuration:
- **Build backend**: `hatchling` (`requires = ["hatchling"]`, `build-backend = "hatchling.build"`).
- **Python**: `requires-python = ">=3.10"`.
- **Core & Reverse & Architecture Dependencies**:
  - `networkx>=3.2`
  - `pydantic>=2.4.0`
  - `Jinja2>=3.1.6`
  - `PyYAML>=6.0`
  - `pytest>=9.0.3`
  - `pytest-playwright>=0.7`
  - `pytest-archon>=0.0.6`
  - `tree-sitter>=0.23`
  - `tree-sitter-python>=0.23`
  - `tree-sitter-java>=0.23`
  - `tree-sitter-javascript>=0.23`
  - `tree-sitter-html>=0.23`
- **Optional dependency groups**: `ui = ["pytest-playwright>=0.5"]`, `reverse = ["tree-sitter>=0.23", "tree-sitter-python>=0.23", "tree-sitter-java>=0.23", "tree-sitter-javascript>=0.23", "tree-sitter-html>=0.23"]`, `arch = ["pytest-archon>=0.0.6"]`.
- **Entry points**:
  - `[project.entry-points.pytest11]`: `symphony_svts = "symphony_svts.plugin"`
  - `[project.scripts]`: `symphony-svts = "symphony_svts.tooling.cli:main"`
- **Pytest config (`[tool.pytest.ini_options]`)**:
  - `testpaths = ["tests"]`, `python_files = ["test_*.py"]`, `pythonpath = [".", "src"]`
  - `addopts = ["--tracing=retain-on-failure", "--screenshot=only-on-failure"]`
  - `markers`: `one_p`, `two_p`, `three_p`, `two_i`, `ip`, `pi`, `architecture`.
- **Lint & Type-Check Config**:
  - `[tool.ruff]`: `line-length = 120`, `target-version = "py310"`
  - `[tool.mypy]`: `python_version = "3.10"`, `warn_return_any = true`, `ignore_missing_imports = true`

### Target Directory Layout
```text
src/symphony_svts/
├── __init__.py          # Exports generate_tests, build_kg, sample_topologies, minimize_tests, compute_coverage
├── graph.py             # L1: DiGraph builder, DAG validation, min-cut, dominators, liveness, FSM
├── solver.py            # L1: 6 topology motifs, RBAC barriers, greedy edge cover, prime paths, MCDC, pairwise, SoD
├── schema.py            # L2: Pydantic v2 models, merge_specs, normalize_rules, load_spec, OpenAPI drift
├── dual_graph.py        # L2: TypeRegistry, WHAT/HOW/CODE_HOW types, build_dual_kg, match_binding, minimize_dual_tests
├── behavior.py          # L2: RenderContext, BehaviorRegistry, Playwright/API code-emission handlers
├── codegen.py           # L2: StepIR, AST-safe rule exprs, boundary/negative/cardinality expansion, Jinja2 rendering
├── runtime.py           # L3: ExecutionTraceLogger (in-memory + JSONL)
├── plugin.py            # L3: Pytest CLI options, storage_state login, dynamic svts_case parameterization
├── tooling/
│   ├── __init__.py
│   ├── cli.py           # symphony-svts CLI (lint, schema, drift, scaffold, scaffold-what, coverage, generate, code-check + lazy reverse cmds)
│   ├── lint.py          # Multi-file conflict linter, What/How separation, matrix completeness, validate_code_how, JSON schema gen
│   ├── drift.py         # OpenAPI path/method/schema boundary gap detection
│   ├── report.py        # compute_dual_coverage, collect_po_todos, write_svts_report (JSON + HTML)
│   ├── report_template.html # Jinja2 HTML dashboard template (spec, cov, what_nodes, b_tests, tests, diagnostics)
│   └── scaffold.py      # OpenAPI -> How-Graph & How-Graph -> What-Graph scaffolders
├── reverse/
│   ├── __init__.py      # Re-exports AstIndex, AstUnit, CodeIR, extract_code_ir, emit_how_specs, generate_unit_tests, bridge helpers
│   ├── indexer.py       # Tree-sitter AST span indexer (Python, Java, JS/JSX/MJS, HTML)
│   ├── extractors.py    # Language-neutral CodeIR + route/role/error/module/function/view extractors
│   ├── emitter.py       # CodeIR -> (how.yaml, code_how.yaml) DomainSpecs with AST provenance
│   ├── unit_codegen.py  # Deterministic pytest (test_generated_units.py) & JUnit 5 (GeneratedUnitsTest.java) generator
│   └── bridge.py        # detect_ast_drift (WL hash), scaffold_from_codebase, eval_code_coverage, CLI hooks
└── finance/
    ├── __init__.py      # Re-exports public finance symbols
    ├── _constants.py    # CENT = Decimal("0.01"), PERCENT_4DEC = Decimal("0.0001")
    ├── actus.py         # PAM & CLM contract state machines (STF/POF), day counts, load_actus_event_spec
    ├── cdm.py           # AssetClass, CollateralAsset, EligibleCollateralSchedule, HaircutMatrix, CdmCollateralEvaluator
    ├── bian.py          # BianOperation, BianServiceDomain, parse_bian_openapi, build_bian_scenario_graph
    ├── fibo.py          # FiboOntologyIndex, parse_fibo_rdf, validate_fibo_ref, register_finance_plugin
    └── dispatcher.py    # StandardType, FinancialStandardDispatcher, FinancialInvariantComposer (2i LTV gate)
```

---

## 3. Layer 1 Specification (`graph.py` & `solver.py`)

### 3.1 `graph.py`
Implement using `networkx.DiGraph`:
- `CycleDetectedError(ValueError)`
- `build_kg(nodes, edges, allow_cycles=False) -> nx.DiGraph`: Adds nodes by `node["id"]` and edges by `(edge["source"], edge["target"])` with remaining keys as attributes. Calls `validate_dag(g)` unless `allow_cycles=True`.
- `validate_dag(g)`: Raises `CycleDetectedError` using `nx.is_directed_acyclic_graph(g)` and `nx.find_cycle(g)`.
- `diagnose_failure(g, failed_node, root_node) -> dict`: Sets default edge `capacity=1`, computes `nx.minimum_cut(g, root_node, failed_node)`, returns `{"cut_value", "critical_edges", "isolated_nodes"}`.
- `verify_dominator_guards(g, entry, guards, targets) -> dict`: Uses `nx.immediate_dominators(g, entry)` to verify every path from `entry` to each target passes through at least one guard. Returns `{"is_guarded": bool, "unguarded": list}`.
- `verify_liveness(g, compliant_state) -> dict`: Finds `sink_nodes` (`out_degree == 0` and not `is_terminal`) and `unrecoverable_states` (nodes not in `ancestors(t) | {t}` for any target `t`). Returns `{"is_live": bool, "sink_nodes", "unrecoverable_states"}`.
- `validate_entity_fsm(states, transitions, terminal_state) -> dict`: Builds a `DiGraph` from `states`/`transitions`, marks `terminal_state` with `is_terminal=True`, delegates to `verify_liveness`, and reports `unknown_states`.

### 3.2 `solver.py`
- `TopologyPattern(str, Enum)`: `ONE_P = "1p"`, `TWO_P = "2p"`, `THREE_P = "3p"`, `TWO_I = "2i"`, `IP = "ip"`, `PI = "pi"`.
- `TopologySkeleton`: Stores `topology`, `name`, `path: List[str]`, `edges: Set[Tuple[str, str]]`, `answer_set: Dict[str, Any]`, `step_nodes: List[Dict[str, Any]]`, `step_edges: List[Dict[str, Any]]`.
- `is_negative_edge(data) -> bool`: True if `data.get("negation")` or `str(data.get("relation", "")).startswith(("BLOCKED", "DENIED"))`.
- `sample_topologies(g, role_type="Role", max_skeletons=None) -> List[TopologySkeleton]`:
  1. **PI & RBAC barriers first** (never starved by `max_skeletons`): Emit `PI` for every edge where `is_negative_edge(data)` or `"invariant" in data`, then append `synthesize_rbac_barriers(g, role_type=role_type)`.
  2. **1p**: Every edge `(u, v)`.
  3. **2p & 3p**: Bounded DFS (`len(path) in (3, 4)`) from every node without revisiting nodes in `path`.
  4. **2i & ip**: For every `target` with ≥ 2 predecessors **excluding** negative edges (`not is_negative_edge(g[p][target])`), emit `2i` for each pair `(p1, p2)` and `ip` for each successor `succ` of `target`.
  5. **Extended journeys (> 3p)**: `nx.all_simple_paths(g, r, t, cutoff=6)` from `Role` nodes to `is_terminal` nodes where `len(path) > 4` (tagged `THREE_P`).
- `synthesize_rbac_barriers(g, role_type="Role")`: For each node with `allowed_roles` and each `Role` node whose `role` (or `id`) uppercased is not in `allowed_roles` and has no explicit edge to `target`, synthesize a `PI` skeleton with `expect_status: 403` and `relation: "BLOCKED_BY"`.
- `minimize_tests(g, skeletons, role_type="Role")`: Retains all `PI` skeletons and any non-`PI` skeleton with `"invariant"` in `answer_set` whose edges are not a subset of `pi_edges`; then runs greedy set-cover over remaining graph edges, breaking ties in favor of skeletons starting with `role_type`.
- `compute_coverage(g, skeletons)`: Returns `node_coverage`, `edge_coverage`, `synthesized_edges`, `topologies`, `count`.
- `compute_prime_paths(g, cutoff=8, max_paths=None)`: Uses `nx.condensation(g)` to detect cycles, collects simple paths + cycle tours, and filters out subpaths of longer maximal paths.
- `analyze_cartesian_completeness(roles, states, actions, edges)`: Computes `|R| x |S| x |A|` density score and missing tuples.
- `verify_state_observability(nodes, edges, ui_types=("ViewState", "Screen", "Role", "Actor"), api_types=("Endpoint", "ApiEndpointState"))`: Enforces Chow's FSM Output Law—every UI edge must have `observable_delta`, `invariant`, an API target with `endpoint`, differing ARIA `- heading ` landmarks, or differing `aria_snapshot` on a non-query-param route.
- `verify_trajectory_sod(path, g=None, maker_role="MAKER", checker_role="CHECKER", approval_keywords=("Approv", "Disburs"))`: Detects Four-Eyes / Segregation of Duties violations (maker + approval without checker).
- `synthesize_mcdc_2i(conditions)`: Returns `N + 2` truth-table dicts (all-True pass, all-False fail, and `N` single-condition flips).
- `synthesize_pairwise_cases(factors)`: Greedy 2-way covering array over factor combinations.

---

## 4. Layer 2 Specification (`schema.py`, `dual_graph.py`, `behavior.py`, `codegen.py`)

### 4.1 `schema.py`
- `REQUIRED_NODE_FIELDS`: `Endpoint`/`ApiEndpointState` → `("endpoint",)`, `ExternalService` → `("intercept_url", "url")`, `AsyncQueueState` → `("poll_endpoint",)`.
- `_HTTP_METHODS = {"get", "post", "put", "patch", "delete", "head", "options"}`.
- `NodeModel(id, type="ViewState", properties={})`, `EdgeModel(source, target, relation="TRANSITIONS_TO", constraints={}, invariant=None)` — both with `model_config = {"extra": "allow"}`.
- `BindingModel(what_id, how_targets, channel: Literal["ui", "api", "hybrid", "code"] = "api", policy: Literal["any_how", "all_variants"] = "any_how", invariant=None, inputs=None)`.
- `DomainSpec(domain, base_url="http://localhost:3000", reset_endpoint=None, nodes, edges, bindings=[], edge_costs=None, sod_config=None, lifecycle=None, max_skeletons=None, plugins=[], params={})`:
  - Validator flattens nested `properties` into top-level node keys (top-level wins), validates `mastery == "external"` has `seed_endpoint`/`external_service`/`intercept_url`, and validates `method` against `_HTTP_METHODS`.
- `merge_specs(*specs, domain="Domain", strict=False)`: Merges nodes by `id`, preserves anchor-only `{id}`/`{id, properties}` stubs, checks conflicts on `("type", "route", "role", "endpoint", "method")`, and propagates `base_url`, `reset_endpoint`, `sod_config`, `lifecycle`, `max_skeletons`, `edge_costs`, `params`, `plugins`, and `bindings`.
- `normalize_rules(spec, force=False)`: Converts declarative `Rule(field, op, on_fail)` nodes (`>=`→`min`, `<=`→`max`, `boundary`, `in`, `non_empty`, `iso_date`, `bool`) into `constraint` + `oracle` dicts using `spec.params` (fallback `0.0`).
- `load_spec(spec_path, domain="Domain", strict=False)`: Loads single YAML or directory (`**/*.yaml`), runs `normalize_rules` and `validate_nodes`.
- `detect_openapi_drift(spec, openapi)`: Compares `Endpoint`/`ApiEndpointState` nodes and edge-bound endpoints against OpenAPI `paths`.

### 4.2 `dual_graph.py`
- Node type sets:
  - `CORE_WHAT_TYPES = {"Requirement", "Rule", "BusinessEntity", "ConvergenceGate", "AlertBarrier"}`
  - `WHAT_TYPES = CORE_WHAT_TYPES | {"ServiceDomain", "ContractState", "ControlRecord", "ContractEvent", "ReferenceData", "EligibilityRule"}`
  - `HOW_TYPES = {"AuthSessionState", "ScreenState", "ViewState", "ModalState", "ApiEndpointState", "Endpoint", "ExternalService", "Role", "BatchJobState", "AsyncQueueState"}`
  - `CODE_HOW_TYPES = {"ArchModule", "TechStackGuard", "DesignPatternCheck", "StructuralBudget"}`
  - `HOW_EDGE_COSTS = {"ApiCallEdge": 1.0, "GuardEdge": 0.0, "EnvMutationEdge": 5.0, "UiActionEdge": 10.0}`
- `TypeRegistry`: Holds `what_types`, `how_types`, `code_how_types`, `edge_costs`, `spec_hooks`, `lint_hooks`, `scaffold_hooks`, `node_fixtures`, `role_type="Role"`, `ui_types`, `api_types`.
- `load_plugins(refs=(), behavior_reg=None, type_reg=None, trusted_prefixes=None)`: Loads `entry_points(group="symphony_svts.domains")` and `mod:fn` refs (enforcing `trusted_prefixes` when set).
- `build_dual_kg(spec, extra_what_types=None, types=None)`: Builds master `DiGraph`, assigns edge `cost` (base cost from `edge_type` or `1.0` for API targets / `10.0` otherwise, plus `+5.0` actor-switch penalty), and returns zero-copy `(nx.subgraph_view(..., what_types), nx.subgraph_view(..., how_types))`.
- `match_binding(b, skel, coverage="edge", g_what=None)`: Checks channel compatibility (`hybrid` matches `ui` and `api`), requires `skel.path[-1] in b.how_targets` when the `What` node has both `constraint` and `oracle`, and returns obligation keys `(what_id, target_or_*, channel_or_*)`.
- `minimize_dual_tests(g_how, bindings, skeletons, coverage="edge", g_what=None)`: Retains `PI` skeletons and non-`PI` invariant skeletons, then runs cost-weighted greedy set-cover (`len(gain) / cost`) over `What` obligations, attaching `merged_invariants` (for invariant-only bindings) and `what_cases` (for parameterized `inputs` bindings) onto `best.answer_set`.
- `propagate_what_meta(g_what, bindings, skeletons)`: Copies `("conditions", "constraint", "oracle", "factors", "derived_from")` from bound `What` nodes into `skel.answer_set["what_meta"]`.

### 4.3 `behavior.py`
- `RenderContext`: Dataclass with dict-like access (`get`, `__getitem__`, `__setitem__`, `setdefault`, `pop`) tracking `skeleton`, `actor="page"`, `current_role`, `edge_actor`, `routes`, `pages`, `multi_role`, `roles`, `request_client`, `case_vars`.
- `BehaviorRegistry`: Instantiable/forkable registry of `node_handlers` and `relation_handlers` (plus module-level `NODE_HANDLERS`, `RELATION_HANDLERS`, `snapshot_handlers`, `restore_handlers`).
- `_ensure_actor(actor, context)`: Triggers `_login_role` if switching actors, **except** when `current_role == "ANONYMOUS"` or when rendering a `pi` topology with an active `current_role` (barrier role pinning so `node.actor` never bypasses security barriers).
- Node handlers:
  - `ViewState` / `ScreenState` / `ModalState`: Handles `route`, `fill`, `select`, `form` (fields + `submit_button`), `within`/`within_role`, `wait_for`, `click`/`click_link`/`click_tab`, `press`, `expect_text`, `expect_alert`, `aria_snapshot`, `expect_url`, and `capture_text` (`captured[...]`).
  - `Role` / `AuthSessionState`: Logs in via `storage_state` or `login_url` + `login_button`, or sets `current_role` when credential-less.
  - `Endpoint` / `ApiEndpointState`: Handles `deferred` (delegates to `ExternalService`), builds `data`/`form` payload merging `node["data"]`, `_case_inputs`, `boundary_value`, and `mcdc` flags; uses `form=` for `application/x-www-form-urlencoded` and `json.dumps` for JSON; asserts `_expect_not_ok`, `expect_status`, or `expect(response).to_be_ok()`; supports `assert_payload` (`$exists`, `$number`, `$string`, exact equality, dotted paths) and `capture`.
  - `BatchJobState`, `AsyncQueueState` (polling loop), `ExternalService` (`page.route` or `svts_local_stub.set_route`).
- `default_invariant_handler` (also registered for `BLOCKED_BY`): Emits Playwright UI assertions (`expect_url`, `expect_text`, `expect_alert`, `expect_roles`, `observable_delta`) when `request_client` is unset, plus `response.status` and `assert_payload` checks.

### 4.4 `codegen.py`
- `validate_safe_expr(expr)` & `compile_rule_assertion(expr)`: Parses `expr` with `ast.parse(..., mode="eval")` and whitelists only safe boolean/comparison/arithmetic AST nodes (zero `eval()`).
- `generate_boundary_values(constraint)` & `generate_rule_anchored_negatives(constraint, oracle, include_malformed=False)`: Requires `expect_alert` or `expect_status` on `oracle`; generates `min - eps`, `max + eps`, `boundary - eps`, `enum`/`non_empty`/`iso_date`/`bool` invalids, and malformed values in `full` mode.
- `cardinality_cases(node)`: `1:1` / `max_items == 1` mutating endpoints → `[(1, True), (2, False)]`; `1:N` / `0..N` → `[(1, True), (2, True)]`.
- `build_step_ir(...) -> List[StepIR]`: Propagates `edge_actor`, repeats final step for cardinality `count > 1`, applies `merged_invariants` / `case_invariant` `expect_status` (stripping `assert_payload` when `expect_status >= 400`).
- `render_skeleton_test(...) -> str`: Renders `UNIFIED_TEST_TEMPLATE` (Jinja2) with `page: Page` or `playwright` (`api = playwright.request.new_context(...)`), `reset_endpoint`, `seed_endpoints`, `teardowns`, `captured = {}`, and barrier assertions.
- `expand_skeleton_cases(skel, coverage="edge")`: Expands `what_cases`, `cardinality_cases`, `mcdc` (`full`), `pairwise` (`factors`), boundary/negative cases, and `dynamic_schema` fields.
- `compile_spec(...)`, `emit_pytest_module(...)` (validates generated code via `ast.parse` and enforces path containment), `generate_tests(...)`.

---

## 5. Layer 3 & Tooling Specification

### 5.1 `runtime.py` & `plugin.py`
- `ExecutionTraceLogger(out_path=None)`: Appends `{"kind", "target", "status", **meta}` to `self.events` and optional JSONL file.
- `plugin.py`:
  - `pytest_addoption`: `--spec`, `--story`, `--generate-only`, `--emit-tests`, `--strict-spec`, `--coverage` (`edge|prime|full`), `--check-drift`, `--out`, `--trace-out`, `--registry`.
  - `pytest_configure`: Registers topology markers, checks OpenAPI drift, emits tests if `--generate-only`/`--emit-tests`, or compiles in-memory and stores `config._svts_compiled`.
  - `pytest_generate_tests`: Parametrizes `svts_case` fixture from compiled skeletons × `expand_skeleton_cases`.
  - `_svts_storage_states` (session autouse fixture): Runs `ensure_storage_states` for `Role`/`AuthSessionState` nodes missing `storage_state` on disk.

### 5.2 `tooling/` (`cli.py`, `lint.py`, `drift.py`, `report.py`, `report_template.html`, `scaffold.py`)
- `lint.py`:
  - `lint_spec_directory` enforces:
    - No `WHAT_TYPES` in `how*.yaml` (`layer: how`), no `HOW_TYPES` in `what*.yaml` (`layer: what`).
    - No `assert_payload`, `expect_text`, or `expect_alert` on `how*.yaml` nodes.
    - No conflicting node attributes across files, no dangling edges/bindings.
    - `_check_matrices`: Auth matrix (`ANONYMOUS` `BLOCKED_BY` restricted endpoints), Lifecycle matrix (invalid `(state, action)` pairs covered by `409`), and `strict_completeness` rule checks.
  - `validate_code_how(spec, repo_root=".", trusted_prefixes=None)` (`code-check` CLI):
    - Merges `channel == "code"` binding `invariant`s onto target nodes.
    - `adapter`: imports `mod:fn` (rejects `os`, `subprocess`, `sys`, `builtins`, `shutil`, `socket` and enforces `trusted_prefixes`).
    - `ArchModule` / `TechStackGuard`: checks `IMPORTS` edges against `should_not_import`, or for Python files runs `pytest_archon.archrule` (`may_import` / `should_not_import`).
    - `DesignPatternCheck`: parses Python `ast` (or `reverse.indexer.index_repository` for non-Python) to verify `required_classes`, `required_base_classes`, `required_calls`, and `required_refs` (plus `what_id` refs when `enforce_what_refs` is true).
    - `StructuralBudget`: counts non-blank, non-`#`-comment lines matching `glob` and fails if `loc >= max_loc`.
  - `generate_json_schema(spec, out_path, include_node_enums=True)`: emits Pydantic v2 `DomainSpec` JSON Schema with node/edge/binding enum constraints.
- `drift.py`:
  - `detect_schema_boundary_gaps(spec, openapi)`: resolves `#/...` `$ref`s and checks 4xx error codes, 2xx `assert_payload` response properties, `required`/`minimum`/`exclusiveMinimum`/`enum` request-body boundaries, and UI label parity (`missing_ui_fields`).
  - `detect_outbound_contract_drift(spec, external_openapi)`: validates `ExternalService` and `deferred` endpoint payloads against an external OpenAPI spec.
- `report.py` & `report_template.html`: `compute_dual_coverage` computes `unbound_whats`, `binding_satisfaction`, `how_node_coverage`, `how_edge_coverage`, `ui_edge_coverage`, `ui_depth_coverage`, `rbac_matrix_coverage`, `auth_matrix_coverage`, `state_matrix_coverage`, `sod_matrix_coverage`, `boundary_coverage`, `resilience_coverage`, and `todo_items` (`collect_po_todos`). `write_svts_report` writes `svts-report.json` and renders `report_template.html` via Jinja2 (`autoescape=True`) with `spec`, `cov`, `what_nodes`, `b_tests`, `tests`, and `diagnostics`.
- `scaffold.py`: `scaffold_from_openapi` and `scaffold_what_from_how`.

---

## 6. Reverse Engineering Subsystem (`src/symphony_svts/reverse/`)

### 6.1 `indexer.py`
- Uses `tree_sitter.Parser(Language(...))` for Python (`.py`), Java (`.java`), JavaScript (`.js`, `.jsx`, `.mjs`), and HTML (`.html`), skipping `{".git", ".venv", "venv", "node_modules", "__pycache__", "build", "dist", "target", ".pytest_cache"}`.
- Maps AST node types via `_KIND_MAP` to `module`, `class`, `function`, `branch`, `call`, `ui_element` (HTML tags `form`, `button`, `a`, `input`, `select`, `textarea`, `dialog`, `nav`, `section`), or `ignored` (`comment`, `doctype`, `import`, `package`).
- `AstUnit(BaseModel)`: `ast_id` (`"{rel_path}:{start_line}-{end_line}:{kind}:{name}"`), `file`, `language`, `kind`, `name`, `node_type`, `start_line`, `end_line`, `start_byte`, `end_byte`, `parent_id`, `ignored_reason`.
- `AstIndex(BaseModel)`: `root`, `files`, `units` with `semantic_units()`, `uncovered_units(covered_ids)`, and `coverage_ratio(covered_ids)`.
- `index_repository(repo_root, include_ignored=True) -> AstIndex`.

### 6.2 `extractors.py`
- Models (`BaseModel`):
  - `ExtractedRoute(endpoint, method, handler_name, file, ast_id, source_ref, allowed_roles=[], error_statuses=[], covered_ast_ids=[])`
  - `ExtractedModule(module_name, file, ast_id, source_ref, classes=[], calls=[], imports=[], covered_ast_ids=[])`
  - `ExtractedFunction(module_name, name, qualname, params=[], is_method=False, file, ast_id, source_ref)`
  - `ExtractedView(view_id, file, ast_id, source_ref, controls=[], api_calls=[], covered_ast_ids=[])`
  - `CodeIR(index: AstIndex, routes, modules, functions, views)` with `covered_ast_ids()`.
- `extract_code_ir(repo_root) -> CodeIR`:
  - Python routes: Decorated `@app.get/post/put/patch/delete/route(...)` handlers AND stdlib `BaseHTTPRequestHandler` (`do_GET`/`do_POST`/`do_PUT`/`do_PATCH`/`do_DELETE` with `self.path == ...` / `.startswith(...)` branches).
  - Java routes: Class-level `@RequestMapping` prefix + method-level `@GetMapping`/`@PostMapping`/`@PutMapping`/`@PatchMapping`/`@DeleteMapping`/`@RequestMapping(RequestMethod.*)`.
  - Extracts `allowed_roles` (`hasRole`, `require_role`, `RolesAllowed`), `error_statuses` (4xx/5xx status codes + Spring `HttpStatus` enum names), function/method signatures, imports, classes, calls, and HTML/JS UI `controls` + `fetch(...)` `api_calls`.

### 6.3 `emitter.py`
- `emit_how_specs(ir: CodeIR, domain="ReverseEngineered", out_dir=None) -> Tuple[DomainSpec, DomainSpec]`:
  - Emits `how_spec` (`AuthSessionState`, `Role_ANONYMOUS` + discovered `Role_*` nodes, `ApiEndpointState` nodes with `ast_id`/`source_ref`/`covered_ast_ids`/`allowed_roles`, `ViewState` nodes, `ApiCallEdge`/`GuardEdge`/`UiActionEdge` edges) and `code_how_spec` (`ArchModule` nodes, `IMPORTS` edges between internal modules, `DesignPatternCheck` nodes for modules with classes).
  - Optionally writes `how.yaml` and `code_how.yaml` to `out_dir`.

### 6.4 `unit_codegen.py`
- `generate_unit_tests(ir: CodeIR, out_dir, package_prefix=None, spec=None) -> Path`:
  - For Python: Generates `test_generated_units.py` (AST-validated via `emit_pytest_module`) with three parametrized test suites: `test_module_imports`, `test_symbol_signatures` (via `inspect.signature`), and `test_functional_code_bindings` (from `BindingModel`s with `channel == "code"`, supporting `expect_raises`, `expect_return`, `expect_true`, `expect_keys`).
  - For Java: Generates `GeneratedUnitsTest.java` (JUnit 5 `@Test` reflection checks on declared methods and parameter counts).

### 6.5 `bridge.py`
- `detect_ast_drift(spec, repo_root) -> Dict[str, Any]`: Compares live `index_repository` semantic units against `ast_id`/`covered_ast_ids` on spec nodes, and computes `nx.weisfeiler_lehman_graph_hash` over `IMPORTS` edges (`code_how_wl_hash`).
- `scaffold_from_codebase(repo_root, out_dir=None, domain="ReverseEngineered") -> Dict[str, DomainSpec]`: Runs `extract_code_ir` → `emit_how_specs` → `scaffold_what_from_how`, plus generates `Requirement` nodes and `channel="code"` `BindingModel`s for `CODE_HOW_TYPES`, writing `how.yaml`, `code_how.yaml`, and `what.yaml`.
- `eval_code_coverage(spec, repo_root) -> Dict[str, Any]`: Runs `validate_code_how`, `detect_ast_drift`, and evaluates `channel="code"` binding oracle satisfaction.
- `register_reverse_cli(sub)` & `dispatch_reverse_cli(args)`: Adds `scaffold-code`, `ast-drift`, and `generate-units` subcommands to `symphony-svts` CLI (lazily loaded by `tooling/cli.py`).

---

## 7. Finance Layer Specification (`src/symphony_svts/finance/`)

### 6.1 `_constants.py`
```python
from decimal import Decimal
CENT, PERCENT_4DEC = Decimal("0.01"), Decimal("0.0001")
```

### 6.2 `actus.py` (Isolated from BIAN, CDM, FIBO)
- `DAY_COUNT_DIVISORS = {"30E360": Decimal(360), "ACT/360": Decimal(360), "ACT/365": Decimal(365)}`.
- `ContractPerformance(str, Enum)`: `PERFORMING = "PF"`, `DELINQUENT = "DL"`, `DEFAULT = "DF"`.
- `ActusEventType(str, Enum)`: `IED`, `IP`, `PR`, `RR`, `FP`, `MD`.
- `ContractEngine(Protocol)`: `initial_state()`, `apply_event(state, event, days_elapsed=0, **kwargs) -> Tuple[Any, Decimal]`.
- `ActusContractState` (frozen dataclass): `nominal_value`, `accrued_interest`, `nominal_rate`, `performance`.
- `ClmState` (frozen dataclass): `facility_limit`, `drawn_balance`, `undrawn_limit`, `drawn_rate`, `commitment_fee_rate`, `accrued_drawn_interest`, `accrued_commitment_fee`, `performance`.
- `ActusPAM(contract_id, notional, nominal_rate, day_count_convention="30E360")`:
  - `accrue_interest(state, days_elapsed)`: `increment = (nominal_value * nominal_rate * (days / divisor)).quantize(CENT, rounding=ROUND_HALF_UP)`.
  - `apply_event`: Rejects `DEFAULT` performance. Accrues interest first if `days_elapsed > 0`. Handles `IED` (sets `nominal_value=notional`, returns `-notional`), `IP` (pays `accrued_interest`, resets to `0`), `PR` (validates `0 <= amt <= nominal_value`, reduces `nominal_value`, returns `amt`), `FP` (returns `fee_amount`), `RR` (updates `nominal_rate`, returns `0.00`), `MD` (pays `nominal_value + accrued_interest`, zeros both).
- `ActusCLM(facility_id, facility_limit, drawn_rate, commitment_fee_rate, day_count_convention="30E360")`:
  - `drawdown` / `repay`: Validates non-negative amounts and `undrawn_limit` / `drawn_balance` bounds.
  - `accrue_interest_and_fees`: Accrues `drawn_interest` on `drawn_balance` and `commitment_fee` on `undrawn_limit`.
  - `apply_event`: Handles `IED` (optional initial drawdown), `IP` (pays `accrued_drawn_interest`), `FP` (pays `accrued_commitment_fee`), `PR` (repays principal), `MD` (settles `drawn_balance + accrued_drawn_interest + accrued_commitment_fee` and restores `undrawn_limit = facility_limit`).
- `load_actus_event_spec(json_path) -> DomainSpec`: Parses ACTUS event dictionary JSON into `ContractState` + `ContractEvent` nodes, `PERMITS_EVENT` edges, and `BindingModel`s.

### 6.3 `cdm.py` (Isolated from BIAN, ACTUS, FIBO)
- `RATING_TIERS`: Maps S&P/Fitch (`AAA`..`D`) and Moody's (`AA1`..`CA`) to ranks `22..1`.
- `AssetClass(str, Enum)`: `CASH`, `SOVEREIGN_BOND`, `CORPORATE_BOND`, `EQUITY`.
- `MarginStatus(str, Enum)`: `SUFFICIENT`, `DEFICIT`.
- Frozen dataclasses: `CollateralAsset(asset_id, asset_class, currency, market_value, credit_rating=None, maturity_years=None)`, `CollateralSummary(gross_market_value, net_collateral_value, blended_haircut_percentage)`, `MarginCheckResult(status, net_collateral_value, required_coverage, margin_deficit, excess_collateral)`.
- `EligibleCollateralSchedule(schedule_id, allowed_asset_classes, allowed_currencies, min_credit_rating=None, margin_percentages=None)`:
  - `is_eligible(asset)`: Checks asset class, currency, and (for bonds) required credit rating ≥ `min_credit_rating`.
  - `from_cdm_json(json_path, ...)`: Parses FINOS CDM `EligibleCollateralSpecification` JSON (`criteria`, `eligibleCurrency`, `collateralTaxonomy`, `issuerAgencyRating`/`creditNotation`, `marginPercentage`).
- `HaircutMatrix(basel_categories=None)`:
  - `from_basel_yaml(yaml_path)`: Loads `id` → `base_haircut` from Basel III YAML.
  - `get_haircut(asset, base_currency="USD")`: Adds `Decimal("0.08")` FX addon when `asset.currency != base_currency`. Base haircuts: `CASH` (`0.00`), `SOVEREIGN_BOND` (`AA-`+ high vs med when Basel loaded, else maturity buckets `<=1y: 0.5%`, `<=5y: 2.0%`, `>5y: 4.0%`), `CORPORATE_BOND` (`0.06` IG `>= BBB-`, else `0.12`), `EQUITY` (`0.15`), fallback `0.20`.
- `CdmCollateralEvaluator(haircut_matrix=None)`:
  - `evaluate_portfolio(portfolio, base_currency="USD", schedule=None, fx_rates=None)`: Filters by `schedule`, converts FX (raising `ValueError` if missing), applies `1.00 - haircut`, quantizes to `CENT` / `PERCENT_4DEC`.
  - `check_margin_coverage(...)`: Returns `MarginCheckResult` (`SUFFICIENT` vs `DEFICIT`).
- `load_cdm_schedule_spec(json_path) -> DomainSpec`: Converts CDM JSON into `ReferenceData` + `EligibilityRule` nodes and `DEFINES_RULE` edges.

### 6.4 `bian.py` (Isolated from ACTUS, CDM, FIBO)
- `BianOperation` (frozen dataclass): `operation_id`, `http_method`, `path`, `summary`, `control_record`, `behavior_qualifier`, `expect_status=200`, `action_term=None`, `error_statuses=()`.
- `BianServiceDomain`:
  - `to_dual_specs() -> Tuple[DomainSpec, DomainSpec]`: Emits `ServiceDomain` + `ControlRecord` (`What`) and `AuthSessionState` + `Endpoint` (`How`) with `cardinality` (`1:N` if `behavior_qualifier` else `1:1`) and `all_variants` binding.
  - `to_symphony_spec() -> DomainSpec`: Merges `to_dual_specs()`.
- `parse_bian_openapi(spec_path) -> BianServiceDomain`: Parses OpenAPI 3.x YAML, extracting `CR - ...` / `BQ - ...` tags, 2xx/3xx `expect_status`, 4xx/5xx `error_statuses`, and canonical BIAN `_ACTION_TERMS`.
- `build_bian_scenario_graph(scenario_name, service_domains, scenario_interactions) -> DomainSpec`.

### 6.5 `fibo.py` (Isolated from BIAN, ACTUS, CDM, and Core L2/L3)
- `FiboOntologyIndex` (frozen dataclass): `classes`, `relations`, `attributes`, `by_file`, `subclass_of`, `restrictions`; methods `has_term(term)` and `is_subclass_of(child, parent)` (transitive DFS).
- `parse_fibo_rdf(rdf_path)` & `load_fibo_directory(fibo_dir="standards/fibo")`: Parses OWL/RDF XML (`owl:Class`, `owl:ObjectProperty`, `owl:DatatypeProperty`, `rdfs:subClassOf`, `owl:Restriction` with `onProperty`, `someValuesFrom`/`allValuesFrom`/`onClass`, `minQualifiedCardinality`/`minCardinality`/`qualifiedCardinality`).
- `validate_fibo_ref(ref, index) -> bool`: Supports `File.rdf#Term` or bare `Term`.
- `extract_standard_constraints(standards_dir="standards")`: Combines FIBO restrictions with `standards/basel/basel3_collateral_types.yaml` field/rating bounds.
- `register_finance_plugin(behavior_reg, type_reg)`: Registers `spec_hooks` (enriches `Rule` nodes for `credit_rating`, `currency`, `asset_class`, `application_id` + default `spec.params`), `lint_hooks` (validates `standard_ref` against `standards/fibo`), and `scaffold_hooks`.

### 6.6 `dispatcher.py`
- `StandardType(str, Enum)`: `BIAN`, `ACTUS`, `FINOS_CDM`, `FIBO`.
- `ConvergenceGateResult` (frozen dataclass): `is_satisfied`, `current_ltv`, `max_ltv_covenant`, `loan_exposure`, `net_collateral_value`, `drawdown_permitted`, `breach_alert_required`, `collateral_shortfall`.
- `STANDARD_REGISTRY` & `register_standard(name, matcher)`: Pre-registers matchers for `FIBO` (`standard_ref`), `ACTUS` (`contract_type` or debt/contract node types), `FINOS_CDM` (`assets`, `haircut`, or collateral/eligibility node types), and `BIAN` (`ServiceDomain`/`ControlRecord`).
- `FinancialStandardDispatcher.route_node(node, strict=False)`: Checks explicit `standard` (normalizing `"CDM"` → `"FINOS_CDM"`), then `STANDARD_REGISTRY` matchers, defaulting to `BIAN` unless `strict=True`.
- `FinancialInvariantComposer.evaluate_2i_collateral_gate(loan_state, collateral_portfolio, max_ltv_covenant, ...)`: Supports both `ActusContractState` and `ClmState`, evaluates net collateral via `CdmCollateralEvaluator`, computes `current_ltv = (loan_exposure / net_collateral).quantize(PERCENT_4DEC)`, `required_collateral = (loan_exposure / covenant).quantize(CENT)`, `is_satisfied`, and `collateral_shortfall`.

---

## 8. Verification Checklist for Claude Code

After implementing the modules, have Claude Code write and run:
1. **Architecture & Isolation Tests** (`pytest-archon`):
   - Verify L1 (`graph`, `solver`) imports only `networkx`.
   - Verify L2 DAG (`schema` → `dual_graph`/`behavior` → `codegen`), L2 ≠ L3, Core ≠ Finance, Core ≠ Tooling.
   - Verify `reverse` does not import L3 (`plugin`, `runtime`), `playwright`, or sample apps, and `tooling/` has no eager top-level `reverse` imports.
   - Verify Finance adapters (`bian`, `actus`, `cdm`, `fibo`) do not cross-import, and `fibo` does not import Core L2/L3.
   - Verify LOC budgets (`< 1200` core, `< 490` tooling, `< 680` reverse, `< 985` finance) and zero banned LLM imports (`openai`, `anthropic`, `langchain`, `litellm`, `google.generativeai`, etc.).
2. **Core & Reverse Functional Tests**:
   - All 6 topology motifs (`1p`, `2p`, `3p`, `2i`, `ip`, `pi`), RBAC 403 synthesis, `pi` barrier role pinning, `2i` negative-edge exclusion.
   - Dual-graph `build_dual_kg`, `minimize_dual_tests`, `Rule` normalization, boundary/negative generation, AST-safe rule assertions, and `generate_tests` emitting valid, `ast.parse`-verified Playwright tests.
   - `symphony-svts lint`, `coverage`, `generate`, `scaffold-code`, `ast-drift`, `generate-units`, and `code-check` CLI end-to-end.
   - `index_repository` & `extract_code_ir` on Python, Java, JS, and HTML; `emit_how_specs`, `detect_ast_drift` WL hash, and `generate_unit_tests`.
3. **Finance Functional Tests**:
   - `ActusPAM` & `ActusCLM` lifecycle events (`IED`, `IP`, `PR`, `FP`, `RR`, `MD`), day-count conventions (`30E360`, `ACT/360`, `ACT/365`), and `DEFAULT` guard.
   - `CdmCollateralEvaluator` FX conversion, Basel III haircuts + 8% FX addon, `EligibleCollateralSchedule.from_cdm_json`, and margin deficit checks.
   - `parse_bian_openapi` → `to_dual_specs()`, `parse_fibo_rdf` / `register_finance_plugin`, and `FinancialInvariantComposer.evaluate_2i_collateral_gate`.
