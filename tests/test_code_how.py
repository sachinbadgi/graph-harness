"""Tests for static code_how validation and requirement-to-code traceability."""

from pathlib import Path
from symphony_svts.dual_graph import CODE_HOW_TYPES
from symphony_svts.schema import DomainSpec
from symphony_svts.tooling.cli import main as cli_main
from symphony_svts.tooling.lint import validate_code_how
from symphony_svts.tooling.report import compute_dual_coverage


def test_code_how_channel_and_traceability(tmp_path: Path):
    pkg = tmp_path / "sample_pkg"
    pkg.mkdir()
    (pkg / "__init__.py").write_text("", encoding="utf-8")
    (pkg / "service.py").write_text(
        "# @req: Req_OrderTotal\nclass OrderService:\n    pass\n",
        encoding="utf-8",
    )

    spec = DomainSpec(
        domain="CodeHowTest",
        nodes=[
            {"id": "Req_OrderTotal", "type": "Requirement"},
            {
                "id": "Code_OrderService",
                "type": "DesignPatternCheck",
                "file": "sample_pkg/service.py",
                "required_classes": ["OrderService"],
                "enforce_what_refs": True,
            },
            {
                "id": "Code_ZeroLLM",
                "type": "TechStackGuard",
                "module": "sample_pkg.service",
                "root_package": "sample_pkg",
                "should_not_import": ["openai"],
            },
            {"id": "Code_Budget", "type": "StructuralBudget", "glob": "sample_pkg/*.py", "max_loc": 50},
        ],
        edges=[],
        bindings=[{"what_id": "Req_OrderTotal", "how_targets": ["Code_OrderService"], "channel": "code"}],
    )

    assert "DesignPatternCheck" in CODE_HOW_TYPES
    assert validate_code_how(spec, repo_root=str(tmp_path)) == []

    # Removing the requirement reference from source must fail traceability check
    (pkg / "service.py").write_text("class OrderService:\n    pass\n", encoding="utf-8")
    errs = validate_code_how(spec, repo_root=str(tmp_path))
    assert len(errs) == 1 and "ref Req_OrderTotal" in errs[0]

    # Runtime dual coverage ignores channel="code" bindings
    cov = compute_dual_coverage(spec, skeletons=[])
    assert cov["binding_satisfaction"] == 1.0


def _shopping_wiring_adapter(node, root: Path, spec: DomainSpec):
    """App-specific AST adapter verifying closure-based loose coupling in shopping_app."""
    import ast

    tree = ast.parse((root / node["file"]).read_text(encoding="utf-8"))
    factory = next(
        (fn for fn in ast.walk(tree) if isinstance(fn, ast.FunctionDef) and fn.name == node["factory"]),
        None,
    )
    if not factory:
        return [f"{node['id']}: missing factory {node['factory']}"]
    calls = {
        c.func.attr if isinstance(c.func, ast.Attribute) else getattr(c.func, "id", "")
        for c in ast.walk(factory)
        if isinstance(c, ast.Call)
    }
    missing = [c for c in node.get("wired_calls", []) if c not in calls]
    return [f"{node['id']}: missing wired call {c}" for c in missing]


def test_cli_code_check_on_shopping_app(tmp_path: Path, monkeypatch):
    repo_root = Path(__file__).resolve().parents[1]
    monkeypatch.syspath_prepend(str(Path(__file__).resolve().parent))
    spec_file = tmp_path / "shopping_code_how.yaml"
    spec_file.write_text(
        "domain: ShoppingCodeHow\n"
        "nodes:\n"
        "  - id: Code_Shopping_ZeroDeps\n"
        "    type: TechStackGuard\n"
        "    module: shopping_app.app\n"
        "    root_package: shopping_app\n"
        "    should_not_import: [symphony_svts.*, pytest, playwright.*, openai]\n"
        "  - id: Code_Shopping_Pattern\n"
        "    type: DesignPatternCheck\n"
        "    file: shopping_app/app.py\n"
        "    required_classes: [ShoppingAppModel]\n"
        "    required_base_classes: [BaseHTTPRequestHandler]\n"
        "    required_calls: [place_order, cart_summary, add_to_cart, remove_from_cart, ThreadingHTTPServer]\n"
        "  - id: Code_Shopping_ClosureWiring\n"
        "    type: AdapterCheck\n"
        "    adapter: test_code_how:_shopping_wiring_adapter\n"
        "    file: shopping_app/app.py\n"
        "    factory: create_shopping_server\n"
        "    wired_calls: [ShoppingAppModel, ThreadingHTTPServer, place_order, cart_summary]\n"
        "edges: []\n",
        encoding="utf-8",
    )
    assert cli_main(["code-check", str(spec_file), "--root", str(repo_root), "--allow-untrusted-adapters"]) == 0


def test_code_how_imports_edges_and_plugin_registry(tmp_path: Path, monkeypatch):
    """emit_how_specs emits IMPORTS edges, validate_code_how checks them, and plugins extend TypeRegistry."""
    from symphony_svts.dual_graph import TypeRegistry, build_dual_kg, load_plugins
    from symphony_svts.reverse import emit_how_specs, extract_code_ir

    pkg = tmp_path / "demo_pkg"
    pkg.mkdir()
    (pkg / "__init__.py").write_text("", encoding="utf-8")
    (pkg / "db.py").write_text("def query():\n    return 1\n", encoding="utf-8")
    (pkg / "ui.py").write_text("from demo_pkg import db\n", encoding="utf-8")

    ir = extract_code_ir(pkg)
    _, code_how = emit_how_specs(ir, domain="Demo", out_dir=tmp_path / "specs")
    assert any(e.get("relation") == "IMPORTS" for e in code_how.edges)

    # Inject forbidden import rule on Arch_ui -> db
    for n in code_how.nodes:
        if n["id"] == "Arch_ui":
            n["should_not_import"] = ["db"]
    errs = validate_code_how(code_how, repo_root=str(tmp_path))
    assert any("forbidden IMPORTS edge" in e for e in errs)

    # Plugin hook extends TypeRegistry dynamically
    plugin_mod = tmp_path / "custom_plug.py"
    plugin_mod.write_text(
        "def register(breg, treg):\n"
        "    treg.what_types.add('CustomGoal')\n"
        "    treg.how_types.add('CustomWidget')\n",
        encoding="utf-8",
    )
    monkeypatch.syspath_prepend(str(tmp_path))
    _, treg = load_plugins(["custom_plug:register"])
    assert "CustomGoal" in treg.what_types and "CustomWidget" in treg.how_types
    spec = DomainSpec(
        domain="PlugTest",
        nodes=[{"id": "G1", "type": "CustomGoal"}, {"id": "W1", "type": "CustomWidget"}],
        edges=[],
    )
    g_what, g_how = build_dual_kg(spec, types=treg)
    assert "G1" in g_what and "W1" in g_how

    # Untrusted plugin/adapter allowlist enforcement
    import pytest
    from symphony_svts.codegen import compile_spec
    with pytest.raises(ValueError, match="Untrusted plugin"):
        load_plugins(["evil_mod:pwn"], trusted_prefixes=("symphony_svts.",))
    evil_yaml = tmp_path / "evil.yaml"
    evil_yaml.write_text("domain: Evil\nnodes:\n  - id: N1\n    type: ViewState\n    route: /\nedges: []\n", encoding="utf-8")
    with pytest.raises(ValueError, match="Untrusted plugin"):
        compile_spec(str(evil_yaml), extra_plugins=("custom_plug:register",))
    bad_spec = DomainSpec(domain="Bad", nodes=[{"id": "A1", "type": "AdapterCheck", "adapter": "os:system"}], edges=[])
    with pytest.raises(ValueError, match="Untrusted adapter"):
        validate_code_how(bad_spec, repo_root=str(tmp_path))
    ext_spec = DomainSpec(domain="Ext", nodes=[{"id": "A1", "type": "AdapterCheck", "adapter": "custom_plug:register"}], edges=[])
    with pytest.raises(ValueError, match="Untrusted adapter"):
        validate_code_how(ext_spec, repo_root=str(tmp_path))

    # What-bound CodeHow rule: pure structural CodeHow node + rule in What binding invariant
    pure_spec = DomainSpec(
        domain="PureCodeHow",
        nodes=[
            {"id": "Rule_NoDbFromUi", "type": "Rule"},
            {"id": "Arch_ui", "type": "ArchModule", "module": "ui", "file": "ui.py"},
            {"id": "Arch_db", "type": "ArchModule", "module": "db", "file": "db.py"},
        ],
        edges=[{"source": "Arch_ui", "target": "Arch_db", "relation": "IMPORTS"}],
        bindings=[{"what_id": "Rule_NoDbFromUi", "how_targets": ["Arch_ui"], "channel": "code", "invariant": {"should_not_import": ["db"]}}],
    )
    assert any("forbidden IMPORTS edge" in e for e in validate_code_how(pure_spec, repo_root=str(tmp_path)))
