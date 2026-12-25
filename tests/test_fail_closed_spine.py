"""Fail-closed spine invariants for SYMPHONY-SVTS lint, coverage CLI, and mutation CLI."""

from pathlib import Path

from symphony_svts.tooling.cli import main as cli_main
from symphony_svts.tooling.lint import lint_spec_directory


def test_strict_completeness_rejects_empty_and_role_only_specs(tmp_path: Path) -> None:
    (tmp_path / "how.yaml").write_text(
        "domain: EmptyHow\n"
        "nodes:\n"
        "  - id: Role_Reader\n"
        "    type: Role\n"
        "    role: READER\n"
        "edges: []\n"
        "lifecycle:\n"
        "  states: [STAGED, VERIFIED]\n"
        "  transitions: {}\n",
        encoding="utf-8",
    )
    (tmp_path / "what.yaml").write_text(
        "domain: EmptyWhat\nnodes: []\nedges: []\nbindings: []\n",
        encoding="utf-8",
    )
    errs = lint_spec_directory(str(tmp_path), strict_completeness=True)
    assert any("Empty spec gap" in e for e in errs)
    assert cli_main(["lint", str(tmp_path), "--strict-completeness"]) == 1


def test_coverage_cli_fail_on_gap_rejects_empty_spec(tmp_path: Path) -> None:
    (tmp_path / "how.yaml").write_text(
        "domain: EmptyHow\nnodes:\n  - id: Role_Reader\n    type: Role\n    role: READER\nedges: []\n",
        encoding="utf-8",
    )
    (tmp_path / "what.yaml").write_text(
        "domain: EmptyWhat\nnodes: []\nedges: []\nbindings: []\n",
        encoding="utf-8",
    )
    # Default backward-compatible exit remains 0
    assert cli_main(["coverage", str(tmp_path)]) == 0
    # Fail-closed mode rejects vacuous empty spec
    assert cli_main(["coverage", str(tmp_path), "--fail-on-gap"]) == 1


def test_coverage_cli_fail_on_gap_passes_complete_spec(tmp_path: Path) -> None:
    (tmp_path / "how.yaml").write_text(
        "domain: CompleteHow\n"
        "nodes:\n"
        "  - {id: Role_User, type: Role, role: USER}\n"
        "  - {id: How_Ping, type: ApiEndpointState, endpoint: /ping, method: get}\n"
        "edges:\n"
        "  - {source: Role_User, target: How_Ping, relation: CALLS_API}\n",
        encoding="utf-8",
    )
    (tmp_path / "what.yaml").write_text(
        "domain: CompleteWhat\n"
        "nodes:\n"
        "  - {id: Req_Ping, type: Requirement}\n"
        "edges: []\n"
        "bindings:\n"
        "  - {what_id: Req_Ping, how_targets: [How_Ping], channel: api, policy: any_how, invariant: {expect_status: 200}}\n",
        encoding="utf-8",
    )
    assert cli_main(["coverage", str(tmp_path), "--fail-on-gap"]) == 0


def test_mutate_cli_enforces_min_score(tmp_path: Path) -> None:
    (tmp_path / "pkg.py").write_text(
        "def is_positive(x: int) -> bool:\n    return x > 0\n",
        encoding="utf-8",
    )
    (tmp_path / "test_pkg.py").write_text(
        "from pkg import is_positive\n"
        "def test_pos():\n"
        "    assert is_positive(1) is True\n"
        "    assert is_positive(0) is False\n",
        encoding="utf-8",
    )
    rc = cli_main(
        [
            "mutate",
            str(tmp_path),
            "--target",
            "pkg.py",
            "--test",
            "test_pkg.py",
            "--min-score",
            "1.0",
            "--max-mutants",
            "5",
        ]
    )
    assert rc == 0
