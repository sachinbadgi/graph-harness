"""Tests for the multi-language AST span indexer in symphony_svts.reverse."""

from pathlib import Path

from symphony_svts.reverse.indexer import AstIndex, AstUnit, index_repository


def test_index_repository_python_and_java(tmp_path: Path) -> None:
    """Indexes both Python and Java files into deterministic AstUnits with parent links and ignored spans."""
    py_file = tmp_path / "app" / "routes.py"
    py_file.parent.mkdir(parents=True)
    py_file.write_text(
        "# route module\n"
        "import os\n\n"
        "class LoanService:\n"
        "    def approve(self, amount):\n"
        "        if amount <= 0:\n"
        "            raise ValueError('bad')\n"
        "        return self.save(amount)\n",
        encoding="utf-8",
    )

    java_file = tmp_path / "src" / "LoanController.java"
    java_file.parent.mkdir(parents=True)
    java_file.write_text(
        "package com.example;\n"
        "import java.util.List;\n\n"
        "public class LoanController {\n"
        "    public String getLoan(int id) {\n"
        "        if (id < 0) {\n"
        "            throw new IllegalArgumentException();\n"
        "        }\n"
        "        return service.find(id);\n"
        "    }\n"
        "}\n",
        encoding="utf-8",
    )

    idx = index_repository(tmp_path)
    assert isinstance(idx, AstIndex)
    assert idx.files == ["app/routes.py", "src/LoanController.java"]

    py_units = [u for u in idx.units if u.file == "app/routes.py"]
    java_units = [u for u in idx.units if u.file == "src/LoanController.java"]

    assert any(u.kind == "ignored" and u.ignored_reason == "comment" for u in py_units)
    assert any(u.kind == "ignored" and u.ignored_reason == "import" for u in py_units)
    assert any(u.kind == "class" and u.name == "LoanService" for u in py_units)
    fn_py = next(u for u in py_units if u.kind == "function" and u.name == "approve")
    assert fn_py.parent_id is not None
    assert any(u.kind == "branch" and u.parent_id == fn_py.ast_id for u in py_units)
    assert any(u.kind == "call" and u.parent_id == fn_py.ast_id for u in py_units)

    assert any(u.kind == "ignored" and u.ignored_reason == "package" for u in java_units)
    assert any(u.kind == "ignored" and u.ignored_reason == "import" for u in java_units)
    assert any(u.kind == "class" and u.name == "LoanController" for u in java_units)
    fn_java = next(u for u in java_units if u.kind == "function" and u.name == "getLoan")
    assert fn_java.language == "java"
    assert any(u.kind == "branch" and u.parent_id == fn_java.ast_id for u in java_units)
    assert any(u.kind == "call" and u.parent_id == fn_java.ast_id for u in java_units)


def test_ast_index_accounting_and_skips(tmp_path: Path) -> None:
    """Skips .venv/.git/build directories and computes uncovered semantic units and coverage ratio."""
    (tmp_path / ".venv" / "lib").mkdir(parents=True)
    (tmp_path / ".venv" / "lib" / "ignored.py").write_text("def skip(): pass\n", encoding="utf-8")
    (tmp_path / "main.py").write_text("def hello():\n    return 1\n", encoding="utf-8")

    idx = index_repository(tmp_path)
    assert idx.files == ["main.py"]
    sem = idx.semantic_units()
    assert len(sem) >= 2  # module + function
    assert idx.coverage_ratio(set()) == 0.0

    half_covered = {sem[0].ast_id}
    uncovered = idx.uncovered_units(half_covered)
    assert len(uncovered) == len(sem) - 1
    assert idx.coverage_ratio({u.ast_id for u in sem}) == 1.0


def test_extract_python_and_java_routes_and_emit_specs(tmp_path: Path) -> None:
    """Extracts FastAPI and Spring routes, roles, error branches, and emits how.yaml + code_how.yaml."""
    from symphony_svts.reverse import emit_how_specs, extract_code_ir

    py_file = tmp_path / "app" / "api.py"
    py_file.parent.mkdir(parents=True)
    py_file.write_text(
        "@app.get('/loans/{loan_id}', dependencies=[Depends(require_role('ANALYST'))])\n"
        "def get_loan(loan_id: int):\n"
        "    if loan_id <= 0:\n"
        "        raise HTTPException(status_code=400, detail='invalid')\n"
        "    return {'id': loan_id}\n",
        encoding="utf-8",
    )

    java_file = tmp_path / "src" / "LoanController.java"
    java_file.parent.mkdir(parents=True)
    java_file.write_text(
        "@RestController\n"
        "@RequestMapping(\"/api/loans\")\n"
        "public class LoanController {\n"
        "    @PostMapping(\"/approve\")\n"
        "    @PreAuthorize(\"hasRole('ADMIN')\")\n"
        "    public String approveLoan() {\n"
        "        if (alreadyApproved()) {\n"
        "            throw new ResponseStatusException(HttpStatus.CONFLICT);\n"
        "        }\n"
        "        return \"ok\";\n"
        "    }\n"
        "}\n",
        encoding="utf-8",
    )

    ir = extract_code_ir(tmp_path)
    assert len(ir.routes) == 2

    py_route = next(r for r in ir.routes if r.file == "app/api.py")
    assert py_route.method == "get"
    assert py_route.endpoint == "/loans/{loan_id}"
    assert "ANALYST" in py_route.allowed_roles
    assert 400 in py_route.error_statuses
    assert py_route.source_ref.startswith("app/api.py:")

    java_route = next(r for r in ir.routes if r.file == "src/LoanController.java")
    assert java_route.method == "post"
    assert java_route.endpoint == "/api/loans/approve"
    assert "ADMIN" in java_route.allowed_roles
    assert 409 in java_route.error_statuses

    # All semantic AST units in both files should be accounted for
    assert ir.index.coverage_ratio(ir.covered_ast_ids()) == 1.0

    out_dir = tmp_path / "specs"
    how_spec, code_how_spec = emit_how_specs(ir, domain="TestDomain", out_dir=out_dir)
    assert (out_dir / "how.yaml").exists()
    assert (out_dir / "code_how.yaml").exists()

    ep_nodes = [n for n in how_spec.nodes if n.get("type") == "ApiEndpointState"]
    assert {n["endpoint"] for n in ep_nodes} == {"/loans/{loan_id}", "/api/loans/approve"}
    assert all(n.get("source_ref") and n.get("ast_id") for n in ep_nodes)

    role_nodes = {n.get("role") for n in how_spec.nodes if n.get("type") == "Role"}
    assert {"ANALYST", "ADMIN"}.issubset(role_nodes)

    arch_nodes = [n for n in code_how_spec.nodes if n.get("type") == "ArchModule"]
    dp_nodes = [n for n in code_how_spec.nodes if n.get("type") == "DesignPatternCheck"]
    assert len(arch_nodes) == 2
    assert any("LoanController" in n.get("required_classes", []) for n in dp_nodes)


def test_scaffold_from_codebase_ast_drift_coverage_and_cli(tmp_path: Path) -> None:
    """Tests end-to-end scaffold-code, AST drift detection, code_how coverage, and CLI subcommands."""
    from symphony_svts.codegen import compile_spec
    from symphony_svts.reverse import detect_ast_drift, scaffold_from_codebase
    from symphony_svts.tooling import cli
    from symphony_svts.tooling.report import compute_dual_coverage

    repo = tmp_path / "repo"
    (repo / "app").mkdir(parents=True)
    api_py = repo / "app" / "service.py"
    api_py.write_text(
        "@app.get('/items')\n"
        "def list_items():\n"
        "    return []\n",
        encoding="utf-8",
    )

    spec_dir = tmp_path / "specs"
    specs = scaffold_from_codebase(repo, out_dir=spec_dir, domain="Items")
    assert set(specs) == {"how", "code_how", "what"}
    assert (spec_dir / "how.yaml").exists()
    assert (spec_dir / "code_how.yaml").exists()
    assert (spec_dir / "what.yaml").exists()

    spec, skels, _ = compile_spec(spec_dir)
    drift_ok = detect_ast_drift(spec, repo)
    assert drift_ok["has_ast_drift"] is False
    assert drift_ok["ast_node_coverage"] == 1.0

    cov = compute_dual_coverage(spec, skels, spec_dir=str(spec_dir), repo_root=str(repo))
    assert cov["unbound_whats"] == []
    assert cov["unbound_hows"] == []
    assert cov["code_how_coverage"] == 1.0
    assert cov["ast_node_coverage"] == 1.0

    # Mutate repo to introduce an unmodeled function -> AST drift must catch it
    api_py.write_text(
        "@app.get('/items')\n"
        "def list_items():\n"
        "    return []\n\n"
        "@app.post('/items')\n"
        "def create_item():\n"
        "    return {'ok': True}\n",
        encoding="utf-8",
    )
    drift_bad = detect_ast_drift(spec, repo)
    assert drift_bad["has_ast_drift"] is True
    assert drift_bad["ast_node_coverage"] < 1.0
    assert any("create_item" in u["ast_id"] for u in drift_bad["uncovered_ast_units"])

    # CLI subcommands
    cli_out = tmp_path / "cli_specs"
    assert cli.main(["scaffold-code", str(repo), "--out", str(cli_out)]) == 0
    assert cli.main(["ast-drift", str(cli_out), str(repo)]) == 0
    assert cli.main(["ast-drift", str(spec_dir), str(repo)]) == 1


def test_extract_stdlib_http_server_routes(tmp_path: Path) -> None:
    """Extracts do_GET/do_POST path branches from stdlib BaseHTTPRequestHandler classes."""
    from symphony_svts.reverse import extract_code_ir

    srv = tmp_path / "server.py"
    srv.write_text(
        "class Handler:\n"
        "    def do_GET(self):\n"
        "        if self.path == '/health':\n"
        "            return self.send_response(200)\n"
        "    def do_POST(self):\n"
        "        if self.path == '/orders':\n"
        "            return self._send_json(403, {'error': 'forbidden'})\n",
        encoding="utf-8",
    )
    ir = extract_code_ir(tmp_path)
    assert {(r.method, r.endpoint) for r in ir.routes} == {("get", "/health"), ("post", "/orders")}
    post_r = next(r for r in ir.routes if r.method == "post")
    assert 403 in post_r.error_statuses


def test_generate_unit_tests_on_reverse_package(tmp_path: Path) -> None:
    """Generates runnable pytest unit tests for a Python package and executes them."""
    import subprocess
    import sys
    from symphony_svts.reverse import extract_code_ir, generate_unit_tests

    pkg = tmp_path / "mypkg"
    pkg.mkdir()
    (pkg / "__init__.py").write_text("", encoding="utf-8")
    (pkg / "calc.py").write_text("def add(a: int, b: int) -> int:\n    return a + b\n", encoding="utf-8")

    ir = extract_code_ir(pkg)
    out_file = generate_unit_tests(ir, out_dir=tmp_path / "gen_tests")
    assert out_file.exists()
    res = subprocess.run(
        [sys.executable, "-m", "pytest", str(out_file), "-q"],
        env={"PYTHONPATH": str(tmp_path), "PATH": ""},
        capture_output=True, text=True, check=False,
    )
    assert res.returncode == 0, res.stdout + res.stderr


def test_functional_code_bindings_codegen_and_satisfaction(tmp_path: Path) -> None:
    """Enriching channel=code bindings with inputs/invariant generates functional pytest assertions and scores 1.0."""
    import subprocess
    import sys
    from symphony_svts.reverse import eval_code_coverage, extract_code_ir, generate_unit_tests
    from symphony_svts.schema import BindingModel, DomainSpec

    pkg = tmp_path / "mathpkg"
    pkg.mkdir()
    (pkg / "__init__.py").write_text("", encoding="utf-8")
    (pkg / "ops.py").write_text(
        "def divide(a: int, b: int) -> float:\n"
        "    if b == 0:\n"
        "        raise ValueError('zero')\n"
        "    return a / b\n",
        encoding="utf-8",
    )

    ir = extract_code_ir(pkg)
    spec = DomainSpec(
        domain="Math",
        nodes=[
            {"id": "Arch_ops", "type": "ArchModule", "module": "ops", "file": "ops.py"},
            {"id": "Req_Divide_Ok", "type": "Requirement"},
            {"id": "Req_Divide_Zero", "type": "Requirement"},
        ],
        edges=[],
        bindings=[
            BindingModel(
                what_id="Req_Divide_Ok", how_targets=["Arch_ops"], channel="code",
                inputs={"symbol": "divide", "args": [10, 2]}, invariant={"expect_return": 5.0},
            ),
            BindingModel(
                what_id="Req_Divide_Zero", how_targets=["Arch_ops"], channel="code",
                inputs={"symbol": "divide", "args": [10, 0]}, invariant={"expect_raises": "ValueError"},
            ),
        ],
    )

    cov = eval_code_coverage(spec, pkg)
    assert cov["code_binding_satisfaction"] == 1.0
    assert cov["unverified_code_bindings"] == []

    out_file = generate_unit_tests(ir, out_dir=tmp_path / "gen_func", spec=spec)
    res = subprocess.run(
        [sys.executable, "-m", "pytest", str(out_file), "-q"],
        env={"PYTHONPATH": str(tmp_path), "PATH": ""},
        capture_output=True, text=True, check=False,
    )
    assert res.returncode == 0, res.stdout + res.stderr


def test_extract_html_and_js_views_into_viewstate(tmp_path: Path) -> None:
    """Indexes HTML and JS files into ViewState nodes with controls, fetch calls, and 1.0 AST coverage."""
    from symphony_svts.reverse import detect_ast_drift, emit_how_specs, extract_code_ir

    web = tmp_path / "web"
    web.mkdir()
    (web / "index.html").write_text(
        "<!DOCTYPE html><html><body><form id='chart-form'><button id='submit-btn'>Go</button></form></body></html>",
        encoding="utf-8",
    )
    (web / "app.js").write_text(
        "const loadChart = () => fetch('/api/chart');\n"
        "function submitForm() { if (true) { return loadChart(); } }\n",
        encoding="utf-8",
    )

    ir = extract_code_ir(tmp_path)
    assert len(ir.views) == 2
    html_v = next(v for v in ir.views if v.file == "web/index.html")
    js_v = next(v for v in ir.views if v.file == "web/app.js")
    assert set(html_v.controls) == {"chart-form", "submit-btn"}
    assert js_v.api_calls == ["/api/chart"]

    how_spec, _ = emit_how_specs(ir, domain="WebTest")
    view_nodes = [n for n in how_spec.nodes if n.get("type") == "ViewState"]
    assert len(view_nodes) == 2
    assert detect_ast_drift(how_spec, tmp_path)["ast_node_coverage"] == 1.0


def test_spring_boot_extended_mappings_and_junit_generation(tmp_path: Path) -> None:
    """Supports path=/RequestMethod/HttpStatus 422/503 and generates JUnit 5 tests for Java methods."""
    from symphony_svts.reverse import extract_code_ir, generate_unit_tests

    java_file = tmp_path / "src" / "OrderController.java"
    java_file.parent.mkdir(parents=True)
    java_file.write_text(
        "@RestController\n"
        "@RequestMapping(path = \"/api/orders\")\n"
        "public class OrderController {\n"
        "    @RequestMapping(value = \"/submit\", method = RequestMethod.POST)\n"
        "    public String submitOrder(String orderId, int qty) {\n"
        "        if (qty <= 0) { throw new ResponseStatusException(HttpStatus.UNPROCESSABLE_ENTITY); }\n"
        "        if (orderId == null) { throw new ResponseStatusException(HttpStatus.SERVICE_UNAVAILABLE); }\n"
        "        return \"ok\";\n"
        "    }\n"
        "}\n",
        encoding="utf-8",
    )

    ir = extract_code_ir(tmp_path)
    assert len(ir.routes) == 1
    route = ir.routes[0]
    assert route.endpoint == "/api/orders/submit"
    assert route.method == "post"
    assert {422, 503}.issubset(set(route.error_statuses))

    java_fn = next(f for f in ir.functions if f.name == "submitOrder")
    assert java_fn.qualname == "OrderController.submitOrder"
    assert java_fn.params == ["orderId", "qty"]

    out_dir = tmp_path / "units"
    out_file = generate_unit_tests(ir, out_dir=out_dir)
    assert out_file.name == "GeneratedUnitsTest.java"
    junit_src = out_file.read_text(encoding="utf-8")
    assert "import org.junit.jupiter.api.Test;" in junit_src
    assert "@Test" in junit_src
    assert "OrderController" in junit_src
    assert "submitOrder" in junit_src

