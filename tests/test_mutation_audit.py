"""Tests for deterministic, non-destructive AST mutation audit engine."""

from pathlib import Path
import sys

from symphony_svts.mutation import generate_ast_mutants, run_mutation_audit


def test_generate_ast_mutants_is_deterministic():
    src = "def check(a, b):\n    if a >= b and a != 0:\n        return True\n    return False\n"
    m1 = generate_ast_mutants(src)
    m2 = generate_ast_mutants(src)
    assert [(m.mutant_id, m.lineno, m.kind, m.mutated_source) for m in m1] == [
        (m.mutant_id, m.lineno, m.kind, m.mutated_source) for m in m2
    ]
    kinds = {m.kind for m in m1}
    assert {"cmp:GtE", "cmp:NotEq", "bool:And", "const:True", "const:False"} <= kinds


def test_run_mutation_audit_distinguishes_killed_vs_survived_without_mutating_repo(tmp_path: Path):
    pkg = tmp_path / "demo.py"
    original = "def is_valid(x):\n    return x >= 10\n\ndef unused_flag():\n    return True\n"
    pkg.write_text(original, encoding="utf-8")

    test_file = tmp_path / "test_demo.py"
    test_file.write_text(
        "from demo import is_valid\ndef test_boundary():\n    assert is_valid(10) is True\n    assert is_valid(9) is False\n",
        encoding="utf-8",
    )

    report = run_mutation_audit(
        repo_root=tmp_path,
        target_rel_paths=["demo.py"],
        test_paths=["test_demo.py"],
        python_exe=sys.executable,
    )
    assert report["killed"] >= 1
    assert report["survived"] >= 1
    assert pkg.read_text(encoding="utf-8") == original
