"""Tests for unified CLI extensions (init-app, design-guide/check, verify, depth)."""

from __future__ import annotations

import json
from pathlib import Path
import yaml

from symphony_svts.tooling import cli


def test_init_app_emits_four_valid_yaml_files(tmp_path: Path, capsys) -> None:
    openapi = tmp_path / "openapi.json"
    openapi.write_text(
        json.dumps({
            "openapi": "3.0.0",
            "paths": {
                "/items": {"get": {"summary": "List"}, "post": {"summary": "Create"}},
            },
        }),
        encoding="utf-8",
    )
    repo = tmp_path / "repo"
    repo.mkdir()
    (repo / "app.py").write_text("x = 1\n", encoding="utf-8")
    out = tmp_path / "specs"

    rc = cli.main(["init-app", str(openapi), "--repo-root", str(repo), "--out", str(out), "--domain", "Demo"])
    assert rc == 0
    payload = json.loads(capsys.readouterr().out)
    assert set(payload["files"]) == {"what.yaml", "how.yaml", "when.yaml", "code_how.yaml"}

    for fname in ("what.yaml", "how.yaml", "when.yaml", "code_how.yaml"):
        data = yaml.safe_load((out / fname).read_text(encoding="utf-8"))
        assert isinstance(data, dict)
        assert data["domain"] == "Demo"


def test_design_guide_and_design_check_ux_ifml(capsys) -> None:
    rc_guide = cli.main(["design-guide", "examples/property_search", "--advisor", "ux_ifml"])
    assert rc_guide == 0
    assert "ux_ifml:" in capsys.readouterr().out

    rc_check = cli.main(["design-check", "examples/property_search", "--advisor", "ux_ifml"])
    assert rc_check == 0
    assert "OK" in capsys.readouterr().out


def test_verify_fail_on_unverified_pass_and_fail(tmp_path: Path, capsys) -> None:
    spec_file = tmp_path / "spec.yaml"
    spec_file.write_text(
        yaml.safe_dump({
            "domain": "VerifyCli",
            "nodes": [
                {"id": "Req_A", "type": "Requirement"},
                {"id": "Api_A", "type": "ApiEndpointState", "endpoint": "/a", "method": "get"},
                {"id": "Stub_X", "type": "ExternalService", "url": "http://localhost:9999/stub", "local_stub": True},
            ],
            "edges": [],
            "bindings": [
                {"what_id": "Req_A", "how_targets": ["Api_A"], "channel": "api", "policy": "any_how"},
            ],
        }),
        encoding="utf-8",
    )

    missing = tmp_path / "missing.jsonl"
    assert cli.main(["verify", str(spec_file), "--evidence", str(missing), "--fail-on-unverified"]) == 1
    assert json.loads(capsys.readouterr().out)["verified"] is False

    partial = tmp_path / "partial.jsonl"
    partial.write_text(json.dumps({"target": "Api_A", "status": "ok"}) + "\n", encoding="utf-8")
    assert cli.main(["verify", str(spec_file), "--evidence", str(partial), "--fail-on-unverified"]) == 1
    res_partial = json.loads(capsys.readouterr().out)
    assert res_partial["verified"] is False
    assert res_partial["unverified_stubs"] == ["Stub_X"]

    complete = tmp_path / "complete.jsonl"
    complete.write_text(
        "\n".join([
            json.dumps({"target": "Api_A", "status": "ok"}),
            json.dumps({"target": "Stub_X", "status": "ok"}),
        ]) + "\n",
        encoding="utf-8",
    )
    assert cli.main(["verify", str(spec_file), "--evidence", str(complete), "--fail-on-unverified"]) == 0
    assert json.loads(capsys.readouterr().out)["verified"] is True


def test_lint_and_depth_check_l1_and_l2(capsys) -> None:
    assert cli.main(["lint", "examples/lal_kitab", "--depth", "L1"]) == 0
    assert "OK" in capsys.readouterr().out

    assert cli.main(["lint", "examples/lal_kitab", "--depth", "L2"]) == 1
    out = capsys.readouterr().out
    assert "L2:" in out

    assert cli.main(["depth-check", "examples/lal_kitab", "--depth", "L2"]) == 1
    assert "L2:" in capsys.readouterr().out

    assert cli.main(["lint", "examples/lal_kitab", "--depth=L2"]) == 1
    assert "L2:" in capsys.readouterr().out


def test_coverage_depth_and_help(capsys) -> None:
    rc = cli.main(["coverage", "examples/lal_kitab", "--depth", "L2"])
    assert rc == 0
    cov = json.loads(capsys.readouterr().out)
    assert cov["depth"] == "L2"
    assert len(cov["depth_findings"]) > 0

    try:
        cli.main(["--help"])
    except SystemExit as exc:
        assert exc.code == 0
    help_text = capsys.readouterr().out
    for cmd in ("init-app", "design-guide", "design-check", "verify", "depth-check", "scaffold-code", "ast-drift", "generate-units"):
        assert cmd in help_text
