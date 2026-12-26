"""Tests for zero-LLM deterministic 6-field SVTS binding test synthesizer."""

import ast
from pathlib import Path
import subprocess
import sys

import pytest

from symphony_svts.binding_synth import (
    REQUIRED_SIX_FIELDS,
    VALID_ASSERTION_KINDS,
    synthesize_bindings_yaml,
    validate_binding_6field,
)


def test_validate_binding_6field_rejects_missing_keys_and_bad_kind():
    ok_errs = validate_binding_6field({
        "what_id": "REQ-1",
        "how_id": "pkg.mod.fn",
        "assertion_kind": "boundary_exception",
        "inputs_matrix": {"params": {"x": 1}},
        "oracle_ref": {"kind": "literal", "target": 2},
        "predicates": [{"op": "eq", "actual": "result", "expected": 2}],
        "negative_guards": {"forbid_raises": ["ValueError"], "expect_raises": [], "fault_injector": None},
        "isolation_scope": {"mode": "stateless", "forbidden_patterns": []},
    })
    assert ok_errs == []

    bad_errs = validate_binding_6field({"what_id": "REQ-2", "assertion_kind": "magic_kind"})
    assert any("missing" in e.lower() for e in bad_errs)
    assert any("assertion_kind" in e for e in bad_errs)
    assert len(REQUIRED_SIX_FIELDS) == 6
    assert "cache_isolation" in VALID_ASSERTION_KINDS


def test_synthesize_emits_runnable_pytest_for_static_db_boundary_and_cache(tmp_path: Path):
    # Create a tiny target package + sqlite DB inside tmp_path
    mod = tmp_path / "mini_app.py"
    mod.write_text(
        "class Box:\n"
        "    def __init__(self):\n"
        "        self._cache = {}\n"
        "    def lookup(self, key, val):\n"
        "        self._cache[(key, val)] = val * 2\n"
        "        return self._cache[(key, val)]\n"
        "def add_one(x, helper=None):\n"
        "    if helper is not None:\n"
        "        try:\n"
        "            helper.boom()\n"
        "        except RuntimeError:\n"
        "            pass\n"
        "    return {'domain': 'ok', 'value': x + 1}\n",
        encoding="utf-8",
    )
    spec = tmp_path / "what.yaml"
    spec.write_text(
        "domain: mini\n"
        "nodes:\n"
        "- {id: R1, type: Requirement}\n"
        "- {id: R2, type: Requirement}\n"
        "- {id: R3, type: Requirement}\n"
        "- {id: R4, type: Requirement}\n"
        "bindings:\n"
        "- what_id: R1\n"
        "  how_id: mini_app.add_one\n"
        "  assertion_kind: boundary_exception\n"
        "  inputs_matrix:\n"
        "    params: {x: 4}\n"
        "  oracle_ref: {kind: literal, target: ok}\n"
        "  predicates:\n"
        "  - {op: eq, actual: \"result['domain']\", expected: ok}\n"
        "  negative_guards:\n"
        "    forbid_raises: [NameError]\n"
        "    expect_raises: []\n"
        "    fault_injector: {param: helper, raises: \"RuntimeError('kaboom')\"}\n"
        "  isolation_scope: {mode: stateless, forbidden_patterns: []}\n"
        "- what_id: R2\n"
        "  how_id: mini_app.add_one\n"
        "  assertion_kind: static_guard\n"
        "  inputs_matrix:\n"
        "    target_files: [mini_app.py]\n"
        "  oracle_ref: {kind: literal, target: add_one}\n"
        "  predicates:\n"
        "  - {op: contains, actual: source, expected: 'def add_one'}\n"
        "  isolation_scope:\n"
        "    mode: static_ast_scan\n"
        "    forbidden_patterns: ['eval(']\n"
        "  negative_guards: {forbid_raises: [], expect_raises: [], fault_injector: null}\n"
        "- what_id: R3\n"
        "  how_id: mini_app.Box.lookup\n"
        "  assertion_kind: cache_isolation\n"
        "  inputs_matrix:\n"
        "    fixture_a: {key: a, val: 1}\n"
        "    fixture_b: {key: b, val: 5}\n"
        "    params: {}\n"
        "  oracle_ref: {kind: fresh_instance, target: mini_app.Box}\n"
        "  predicates:\n"
        "  - {op: eq, actual: reused, expected: fresh}\n"
        "  negative_guards: {forbid_raises: [], expect_raises: [], fault_injector: null}\n"
        "  isolation_scope: {mode: fresh_instance_parity, forbidden_patterns: []}\n"
        "- what_id: R4\n"
        "  how_id: mini_app.add_one\n"
        "  assertion_kind: schema_contract\n"
        "  inputs_matrix:\n"
        "    params: {x: 2}\n"
        "  oracle_ref: {kind: constant, target: consumer}\n"
        "  predicates:\n"
        "  - {op: keys_superset, actual: result, expected: [domain, value]}\n"
        "  negative_guards: {forbid_raises: [], expect_raises: [], fault_injector: null}\n"
        "  isolation_scope: {mode: stateless, forbidden_patterns: []}\n",
        encoding="utf-8",
    )

    out_py = tmp_path / "test_generated_mini.py"
    code = synthesize_bindings_yaml(spec, out_py)
    ast.parse(code)
    assert out_py.is_file()

    proc = subprocess.run(
        [sys.executable, "-m", "pytest", str(out_py), "-q"],
        cwd=str(tmp_path),
        env={"PYTHONPATH": str(tmp_path), "PATH": "/opt/homebrew/bin:/usr/bin:/bin"},
        capture_output=True,
        text=True,
    )
    assert proc.returncode == 0, f"Generated pytest failed:\n{proc.stdout}\n{proc.stderr}\nCode:\n{code}"
    assert "4 passed" in proc.stdout


def test_synthesize_rejects_unknown_assertion_kind(tmp_path: Path):
    bad = tmp_path / "bad.yaml"
    bad.write_text(
        "domain: bad\nnodes: []\nedges: []\nbindings:\n"
        "- what_id: X1\n  how_id: m.f\n  assertion_kind: bogus\n"
        "  inputs_matrix: {}\n  oracle_ref: {kind: literal, target: 1}\n"
        "  predicates: [{op: eq, actual: a, expected: 1}]\n"
        "  negative_guards: {}\n  isolation_scope: {mode: stateless}\n",
        encoding="utf-8",
    )
    with pytest.raises(ValueError, match="assertion_kind"):
        synthesize_bindings_yaml(bad, tmp_path / "out.py")
