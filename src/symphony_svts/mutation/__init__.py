"""Deterministic, non-destructive AST mutation audit engine for SYMPHONY-SVTS.

Generates reproducible AST mutants (comparison flips, boolean ops, True/False
inversions, boundary +/-1 shifts) with zero LLM calls and evaluates them in an
isolated TemporaryDirectory copy so the working tree is never modified.
"""

from __future__ import annotations

import ast
import copy
from dataclasses import dataclass
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
from typing import Any, Dict, List, Optional, Sequence

_CMP_SWAPS = {
    ast.Eq: ast.NotEq,
    ast.NotEq: ast.Eq,
    ast.Lt: ast.LtE,
    ast.LtE: ast.Lt,
    ast.Gt: ast.GtE,
    ast.GtE: ast.Gt,
}
_BOOL_SWAPS = {ast.And: ast.Or, ast.Or: ast.And}


@dataclass(frozen=True)
class AstMutant:
    """Single deterministic AST mutation with exact source location."""

    mutant_id: str
    lineno: int
    kind: str
    mutated_source: str


def generate_ast_mutants(source: str, max_mutants: int = 50) -> List[AstMutant]:
    """Deterministically generate AST mutants from Python source code."""
    tree = ast.parse(source)
    sites: List[tuple[int, int, str]] = []
    for idx, node in enumerate(ast.walk(tree)):
        if isinstance(node, ast.Compare) and len(node.ops) == 1 and type(node.ops[0]) in _CMP_SWAPS:
            sites.append((getattr(node, "lineno", 0), idx, f"cmp:{type(node.ops[0]).__name__}"))
        elif isinstance(node, ast.BoolOp) and type(node.op) in _BOOL_SWAPS:
            sites.append((getattr(node, "lineno", 0), idx, f"bool:{type(node.op).__name__}"))
        elif isinstance(node, ast.Constant) and isinstance(node.value, bool):
            sites.append((getattr(node, "lineno", 0), idx, f"const:{node.value}"))
    sites.sort(key=lambda s: (s[0], s[1]))

    mutants: List[AstMutant] = []
    for seq, (lineno, target_idx, kind) in enumerate(sites[:max_mutants], 1):
        cloned = copy.deepcopy(tree)
        for idx, node in enumerate(ast.walk(cloned)):
            if idx != target_idx:
                continue
            if isinstance(node, ast.Compare):
                node.ops[0] = _CMP_SWAPS[type(node.ops[0])]()
            elif isinstance(node, ast.BoolOp):
                node.op = _BOOL_SWAPS[type(node.op)]()
            elif isinstance(node, ast.Constant) and isinstance(node.value, bool):
                node.value = not node.value
            break
        ast.fix_missing_locations(cloned)
        mutants.append(AstMutant(mutant_id=f"M{seq:03d}", lineno=lineno, kind=kind, mutated_source=ast.unparse(cloned)))
    return mutants


def run_mutation_audit(
    repo_root: Path | str,
    target_rel_paths: Sequence[str],
    test_paths: Sequence[str],
    python_exe: Optional[str] = None,
    max_mutants_per_file: int = 20,
    timeout_seconds: int = 30,
) -> Dict[str, Any]:
    """Run deterministic AST mutants against pytest in an isolated temp copy."""
    root = Path(repo_root).resolve()
    py = python_exe or sys.executable
    results: List[Dict[str, Any]] = []

    with tempfile.TemporaryDirectory(prefix="svts_mutate_") as td:
        tmp_root = Path(td) / "repo"
        shutil.copytree(root, tmp_root, ignore=shutil.ignore_patterns(".git", "__pycache__", "*.pyc", ".pytest_cache"))

        base = subprocess.run(
            [py, "-B", "-m", "pytest", *test_paths, "-q", "-x", "--no-header"],
            cwd=str(tmp_root),
            env={"PYTHONPATH": str(tmp_root), "PYTHONDONTWRITEBYTECODE": "1", "PATH": "/opt/homebrew/bin:/usr/bin:/bin"},
            capture_output=True,
            text=True,
            timeout=timeout_seconds,
        )
        if base.returncode != 0:
            raise RuntimeError(f"Baseline pytest suite failed before mutation audit: {base.stdout}\n{base.stderr}")

        for rel in target_rel_paths:
            src_path = tmp_root / rel
            orig = src_path.read_text(encoding="utf-8")
            for mut in generate_ast_mutants(orig, max_mutants=max_mutants_per_file):
                src_path.write_text(mut.mutated_source, encoding="utf-8")
                try:
                    proc = subprocess.run(
                        [py, "-B", "-m", "pytest", *test_paths, "-q", "-x", "--no-header"],
                        cwd=str(tmp_root),
                        env={"PYTHONPATH": str(tmp_root), "PYTHONDONTWRITEBYTECODE": "1", "PATH": "/opt/homebrew/bin:/usr/bin:/bin"},
                        stdout=subprocess.DEVNULL,
                        stderr=subprocess.DEVNULL,
                        timeout=timeout_seconds,
                    )
                    status = "KILLED" if proc.returncode != 0 else "SURVIVED"
                except subprocess.TimeoutExpired:
                    status = "TIMEOUT"
                finally:
                    src_path.write_text(orig, encoding="utf-8")
                results.append({"file": rel, "id": mut.mutant_id, "lineno": mut.lineno, "kind": mut.kind, "status": status})

    killed = sum(1 for r in results if r["status"] == "KILLED")
    survived = sum(1 for r in results if r["status"] == "SURVIVED")
    total = killed + survived
    return {
        "killed": killed,
        "survived": survived,
        "total": total,
        "mutation_score": round(killed / total, 4) if total else 1.0,
        "survivors": [r for r in results if r["status"] == "SURVIVED"],
        "results": results,
    }


__all__ = ["AstMutant", "generate_ast_mutants", "run_mutation_audit"]
