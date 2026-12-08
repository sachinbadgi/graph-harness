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
    assert cli_main(["code-check", str(spec_file), "--root", str(repo_root)]) == 0
