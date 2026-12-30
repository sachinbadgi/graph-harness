"""Tests for default Code-How profiles, service module graphs, frontend layers, and CLI alias."""

from pathlib import Path
import pytest

from symphony_svts.profiles import (
    load_code_how_profiles,
    validate_frontend_layer_graph,
    validate_service_module,
    validate_service_module_graph,
)
from symphony_svts.tooling.cli import main as cli_main


def test_load_default_code_how_profiles_catalog():
    catalog = load_code_how_profiles()
    for name in (
        "python_clean_domain_service",
        "python_transport_guard",
        "spring_financial_service",
        "spring_immutable_audit_service",
    ):
        assert name in catalog


def test_spring_financial_service_money_guard(tmp_path: Path):
    svc = tmp_path / "svc"
    svc.mkdir()
    bad = svc / "LoanCalc.java"
    bad.write_text(
        "public class LoanCalc {\n"
        "    private double amount;\n"
        "    private float rate;\n"
        "}\n",
        encoding="utf-8",
    )
    node = {"id": "Svc_LoanCalc", "type": "ServiceModule", "profile": "spring_financial_service", "root": "svc"}
    errs = validate_service_module(node, tmp_path)
    assert any("ARCH-MONEY-001" in e and "amount" in e for e in errs)
    assert any("ARCH-MONEY-001" in e and "rate" in e for e in errs)

    bad.write_text(
        "import java.math.BigDecimal;\n"
        "public class LoanCalc {\n"
        "    private BigDecimal amount;\n"
        "    private BigDecimal rate;\n"
        "}\n",
        encoding="utf-8",
    )
    assert validate_service_module(node, tmp_path) == []


def test_spring_immutable_audit_service_forbids_mutating_calls(tmp_path: Path):
    svc = tmp_path / "audit"
    svc.mkdir()
    (svc / "AuditService.java").write_text(
        "public class AuditService {\n"
        "    void purge(String id) { auditRepo.delete(id); }\n"
        "    void record(Object e) { auditRepo.save(e); }\n"
        "}\n",
        encoding="utf-8",
    )
    node = {"id": "Svc_Audit", "type": "ServiceModule", "profile": "spring_immutable_audit_service", "root": "audit"}
    errs = validate_service_module(node, tmp_path)
    assert any("delete(" in e for e in errs)
    assert not any("save(" in e for e in errs)


def test_python_clean_domain_service_forbids_transport_imports(tmp_path: Path):
    svc = tmp_path / "domain"
    svc.mkdir()
    (svc / "pricing.py").write_text("import fastapi\nfrom sqlalchemy.orm import Session\n", encoding="utf-8")
    node = {"id": "Svc_Pricing", "type": "ServiceModule", "profile": "python_clean_domain_service", "root": "domain"}
    errs = validate_service_module(node, tmp_path)
    assert any("fastapi" in e for e in errs)
    assert any("sqlalchemy" in e for e in errs)

    (svc / "pricing.py").write_text("from decimal import Decimal\n", encoding="utf-8")
    assert validate_service_module(node, tmp_path) == []


def test_python_transport_guard_forbids_direct_db_imports(tmp_path: Path):
    svc = tmp_path / "web"
    svc.mkdir()
    (svc / "handler.py").write_text("import sqlite3\n", encoding="utf-8")
    node = {"id": "Svc_Web", "type": "ServiceModule", "profile": "python_transport_guard", "root": "web"}
    errs = validate_service_module(node, tmp_path)
    assert any("sqlite3" in e for e in errs)


def test_unknown_code_how_profile_raises(tmp_path: Path):
    node = {"id": "Svc_Bad", "type": "ServiceModule", "profile": "nonexistent_profile", "root": "."}
    with pytest.raises(ValueError, match="nonexistent_profile"):
        validate_service_module(node, tmp_path)


def test_validate_service_module_graph_cycles_schemas_contracts_and_outbound():
    nodes = [
        {"id": "Svc_A", "type": "ServiceModule", "owns_schemas": ["ledger"], "outbound_to": ["Svc_B"], "forbid_outbound_to": ["Svc_C"]},
        {"id": "Svc_B", "type": "ServiceModule", "owned_tables": ["ledger"]},
        {"id": "Svc_C", "type": "ServiceModule", "published_contracts": ["v1"]},
    ]
    edges = [
        {"source": "Svc_A", "target": "Svc_B", "relation": "DEPENDS_ON"},
        {"source": "Svc_B", "target": "Svc_A", "relation": "DEPENDS_ON"},
        {"source": "Svc_A", "target": "Svc_C", "relation": "OUTBOUND_TO"},
    ]
    errs = validate_service_module_graph(nodes, edges)
    assert any("cycle" in e.lower() for e in errs)
    assert any("ledger" in e for e in errs)
    assert any("published_contracts" in e and "Svc_B" in e for e in errs)
    assert any("Svc_C" in e and "outbound" in e.lower() for e in errs)


def test_validate_frontend_layer_graph_rules(tmp_path: Path):
    fe = tmp_path / "frontend"
    for rel in ("api", "components", "pages", "features/a", "features/b"):
        (fe / rel).mkdir(parents=True)
    (fe / "api" / "client.ts").write_text(
        "import { HomePage } from '../pages/HomePage';\nexport const load = () => fetch('/api');\n",
        encoding="utf-8",
    )
    (fe / "pages" / "HomePage.tsx").write_text(
        "export const HomePage = () => fetch('/api/items');\n",
        encoding="utf-8",
    )
    (fe / "features" / "a" / "view.tsx").write_text(
        "import { widget } from '../b/widget';\nexport const a = widget;\n",
        encoding="utf-8",
    )
    (fe / "features" / "b" / "widget.tsx").write_text("export const widget = 1;\n", encoding="utf-8")

    node = {
        "id": "FE_App",
        "type": "FrontendLayerGraph",
        "root": "frontend",
        "layers": ["api", "components", "pages"],
        "forbid_raw_fetch_in": ["pages", "components"],
        "isolate_features": True,
    }
    errs = validate_frontend_layer_graph(node, tmp_path)
    assert any("fetch" in e and "HomePage.tsx" in e for e in errs)
    assert not any("fetch" in e and "client.ts" in e for e in errs)
    assert any("layer" in e.lower() and "client.ts" in e for e in errs)
    assert any("feature" in e.lower() and "view.tsx" in e for e in errs)


def test_cli_accepts_generate_arch_tests_alias(tmp_path: Path):
    spec_file = tmp_path / "code_how.yaml"
    spec_file.write_text(
        "domain: CliAlias\nnodes:\n  - id: Mod_A\n    type: ArchModule\n    module: demo\nedges: []\n",
        encoding="utf-8",
    )
    out_dir = tmp_path / "arch_out"
    rc = cli_main(["generate-arch-tests", str(spec_file), "--root", str(tmp_path), "--out", str(out_dir)])
    assert rc == 0
    assert (out_dir / "test_code_how_architecture.py").exists()
