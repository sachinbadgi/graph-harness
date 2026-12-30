"""Tests for greenfield 4-graph skeleton initializer."""

from pathlib import Path
import yaml

from symphony_svts.profiles.init_app import init_app
from symphony_svts.tooling.lint import lint_spec_directory


def _sample_openapi() -> dict:
    return {
        "openapi": "3.0.3",
        "info": {"title": "Sample", "version": "1.0.0"},
        "paths": {
            "/items": {
                "get": {"responses": {"200": {"description": "ok"}}},
                "head": {"responses": {"200": {"description": "ok"}}},
                "options": {"responses": {"200": {"description": "ok"}}},
                "post": {"responses": {"201": {"description": "created"}}},
                "parameters": [],
            },
            "/items/{id}": {
                "put": {"responses": {"200": {"description": "ok"}}},
                "patch": {"responses": {"200": {"description": "ok"}}},
                "delete": {"responses": {"204": {"description": "deleted"}}},
            },
        },
    }


def test_init_app_generates_valid_four_graph_skeleton(tmp_path: Path) -> None:
    repo = tmp_path / "repo"
    (repo / "frontend" / "pages").mkdir(parents=True)
    (repo / "backend").mkdir(parents=True)
    (repo / "backend" / "service.py").write_text("x = 1\n", encoding="utf-8")
    openapi_file = tmp_path / "openapi.yaml"
    openapi_file.write_text(yaml.safe_dump(_sample_openapi()), encoding="utf-8")
    out_dir = tmp_path / "specs"

    emitted = init_app(openapi_file, repo, out_dir, domain="Demo")
    assert emitted == ["what.yaml", "how.yaml", "when.yaml", "code_how.yaml"]
    for name in emitted:
        assert (out_dir / name).is_file()

    how = yaml.safe_load((out_dir / "how.yaml").read_text(encoding="utf-8"))
    what = yaml.safe_load((out_dir / "what.yaml").read_text(encoding="utf-8"))
    when = yaml.safe_load((out_dir / "when.yaml").read_text(encoding="utf-8"))
    code_how = yaml.safe_load((out_dir / "code_how.yaml").read_text(encoding="utf-8"))

    roles = {n["id"]: n["role"] for n in how["nodes"] if n["type"] == "Role"}
    assert roles == {"Role_User": "USER", "Role_Anonymous": "ANONYMOUS"}

    apis = {n["method"]: n for n in how["nodes"] if n["type"] == "ApiEndpointState"}
    assert len(apis) == 7
    for m in ("get", "head", "options"):
        assert apis[m]["profile"] == "readonly_query_api"
    for m in ("post", "put", "patch", "delete"):
        assert apis[m]["profile"] == "mutating_ledger_api"

    assert len(how["edges"]) == 14
    assert len(what["nodes"]) == 7
    assert all(n["type"] == "Requirement" for n in what["nodes"])
    assert len(what["bindings"]) == 7
    assert when["temporal"] == {
        "default_epoch": "E1",
        "as_of_header": "X-As-Of-Date",
        "epochs": {"E1": {}},
    }
    assert when["lifecycle"] == {"uses": "four_eyes_maker_checker"}

    by_type = {n["type"]: n for n in code_how["nodes"]}
    assert by_type["FrontendLayerGraph"]["forbid_raw_fetch_in"] == ["pages", "components"]
    assert by_type["FrontendLayerGraph"]["layers"] == ["api", "components", "pages"]
    assert by_type["ServiceModule"]["profile"] == "python_clean_domain_service"

    errs = lint_spec_directory(str(out_dir), strict_completeness=False)
    assert errs == [], f"Unexpected lint errors: {errs}"


def test_init_app_detects_java_and_src_pages(tmp_path: Path) -> None:
    repo = tmp_path / "java_repo"
    (repo / "src" / "pages").mkdir(parents=True)
    (repo / "src" / "main" / "java" / "com" / "acme").mkdir(parents=True)
    (repo / "src" / "main" / "java" / "com" / "acme" / "Ledger.java").write_text(
        "class Ledger {}\n", encoding="utf-8"
    )
    openapi_file = tmp_path / "openapi.json"
    openapi_file.write_text('{"paths": {"/health": {"get": {}}}}', encoding="utf-8")
    out_dir = tmp_path / "out"

    init_app(openapi_file, repo, out_dir, domain="JavaDemo")
    code_how = yaml.safe_load((out_dir / "code_how.yaml").read_text(encoding="utf-8"))
    by_type = {n["type"]: n for n in code_how["nodes"]}
    assert "FrontendLayerGraph" in by_type
    assert by_type["FrontendLayerGraph"]["root"] == "src"
    assert by_type["ServiceModule"]["profile"] == "spring_financial_service"
    assert lint_spec_directory(str(out_dir), strict_completeness=False) == []


def test_init_app_smoke_lal_kitab(tmp_path: Path) -> None:
    openapi_path = Path("/Users/sachinbadgi/code/graph-harness/examples/lal_kitab/openapi.json")
    repo_root = Path("/Users/sachinbadgi/code/lal-kitab-v4")
    out_dir = tmp_path / "lal_kitab_init"

    emitted = init_app(openapi_path, repo_root, out_dir, domain="LalKitab")
    assert emitted == ["what.yaml", "how.yaml", "when.yaml", "code_how.yaml"]
    assert lint_spec_directory(str(out_dir), strict_completeness=False) == []

    how = yaml.safe_load((out_dir / "how.yaml").read_text(encoding="utf-8"))
    what = yaml.safe_load((out_dir / "what.yaml").read_text(encoding="utf-8"))
    code_how = yaml.safe_load((out_dir / "code_how.yaml").read_text(encoding="utf-8"))
    api_nodes = [n for n in how["nodes"] if n["type"] == "ApiEndpointState"]
    assert len(api_nodes) > 0
    assert len(what["bindings"]) == len(api_nodes)
    assert any(
        n.get("type") == "ServiceModule" and n.get("profile") == "python_clean_domain_service"
        for n in code_how["nodes"]
    )
