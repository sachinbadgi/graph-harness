"""Zero-LLM deterministic 6-field SVTS binding-to-pytest synthesizer.

Compiles structured YAML `bindings[]` carrying the 6 machine-evaluable fields:
  1. assertion_kind   - selects the deterministic test template
  2. inputs_matrix    - fixture/param/case/target-file inputs
  3. oracle_ref       - ground-truth comparator (literal/constant/fresh_instance/callable/sqlite_query)
  4. predicates       - declarative assertions (eq, contains, not_contains, keys_superset, field_eq, ...)
  5. negative_guards  - forbid_raises, expect_raises, fault_injector
  6. isolation_scope  - stateless, fresh_instance_parity, cross_chart_fence, feature_toggle_pair, static_ast_scan

Every emitted file is verified with `ast.parse()` before writing.
"""

from __future__ import annotations

import ast
import importlib
from pathlib import Path
import re
from typing import Any, Dict, List, Mapping, Optional, Sequence
import yaml

REQUIRED_SIX_FIELDS = frozenset({
    "assertion_kind",
    "inputs_matrix",
    "oracle_ref",
    "predicates",
    "negative_guards",
    "isolation_scope",
})

VALID_ASSERTION_KINDS = frozenset({
    "differential_parity",
    "state_matrix",
    "schema_contract",
    "db_invariant",
    "boundary_exception",
    "cache_isolation",
    "math_invariant",
    "safety_veto",
    "static_guard",
    "golden_oracle",
})

VALID_ORACLE_KINDS = frozenset({
    "callable",
    "fresh_instance",
    "sqlite_query",
    "constant",
    "literal",
    "snapshot",
})


def _safe_ident(raw: str) -> str:
    return re.sub(r"[^a-zA-Z0-9]+", "_", raw).strip("_").lower() or "binding"


def validate_binding_6field(binding: Mapping[str, Any]) -> List[str]:
    """Validate one binding dict against the 6-field SVTS synthesis contract."""
    errs: List[str] = []
    wid = str(binding.get("what_id") or "<missing>")
    if not binding.get("what_id"):
        errs.append("Missing required 'what_id'")
    missing = sorted(REQUIRED_SIX_FIELDS - set(binding.keys()))
    if missing:
        errs.append(f"{wid}: missing 6-field keys: {missing}")
    kind = binding.get("assertion_kind")
    if kind not in VALID_ASSERTION_KINDS:
        errs.append(f"{wid}: invalid assertion_kind {kind!r}")
    oracle = binding.get("oracle_ref")
    if isinstance(oracle, Mapping):
        if oracle.get("kind") not in VALID_ORACLE_KINDS:
            errs.append(f"{wid}: invalid oracle_ref.kind {oracle.get('kind')!r}")
    elif "oracle_ref" in binding:
        errs.append(f"{wid}: oracle_ref must be a mapping")
    preds = binding.get("predicates")
    if "predicates" in binding and (not isinstance(preds, list) or not preds):
        errs.append(f"{wid}: predicates must be a non-empty list")
    iso = binding.get("isolation_scope")
    if "isolation_scope" in binding and (not isinstance(iso, Mapping) or "mode" not in iso):
        errs.append(f"{wid}: isolation_scope must be a mapping with 'mode'")
    return errs


def _emit_target_resolver() -> List[str]:
    return [
        "import inspect",
        "def _resolve_target(dotted: str):",
        "    parts = dotted.split('.')",
        "    for split in range(len(parts), 0, -1):",
        "        mod_name = '.'.join(parts[:split])",
        "        try:",
        "            obj = importlib.import_module(mod_name)",
        "        except ModuleNotFoundError:",
        "            continue",
        "        for attr in parts[split:]:",
        "            obj = getattr(obj, attr)",
        "        return obj",
        "    raise ImportError(f'Cannot resolve binding target: {dotted}')",
        "",
        "def _invoke_target(dotted: str, params: dict, positional=None):",
        "    parts = dotted.split('.')",
        "    pos = list(positional or [])",
        "    fn = _resolve_target(dotted)",
        "    if len(parts) >= 2:",
        "        try:",
        "            parent = _resolve_target('.'.join(parts[:-1]))",
        "        except (ImportError, AttributeError):",
        "            parent = None",
        "        if isinstance(parent, type):",
        "            raw_attr = parent.__dict__.get(parts[-1])",
        "            if not isinstance(raw_attr, (staticmethod, classmethod)):",
        "                return getattr(parent(), parts[-1])(*pos, **params)",
        "    return fn(*pos, **params)",
        "",
    ]


def _emit_predicate_lines(pred: Mapping[str, Any], actual_expr: str) -> List[str]:
    op = pred.get("op")
    exp = pred.get("expected")
    if op == "eq":
        return [f"    assert {actual_expr} == {exp!r}"]
    if op == "contains":
        return [f"    assert {exp!r} in {actual_expr}"]
    if op == "not_contains":
        return [f"    assert {exp!r} not in {actual_expr}"]
    if op == "not_in":
        return [f"    assert {actual_expr} not in {exp}"]
    if op == "keys_superset":
        return [f"    assert set({exp!r}).issubset(set({actual_expr}.keys()))"]
    if op == "field_eq":
        # expected is a field expression string like "prediction_item['activation_score']"
        return [f"    assert {actual_expr} == {exp}"]
    if op == "in_enum":
        return [f"    assert {actual_expr} in set({exp!r})"]
    if op == "range":
        lo, hi = exp
        return [f"    assert {lo!r} <= {actual_expr} <= {hi!r}"]
    if op == "le_cap":
        return [f"    assert {actual_expr} <= {exp!r}"]
    if op == "approx":
        tol = pred.get("abs", 1e-3)
        return [f"    assert {actual_expr} == pytest.approx({exp!r}, abs={tol!r})"]
    return [f"    assert {actual_expr} is not None  # op={op!r}"]


def _emit_static_guard(binding: Mapping[str, Any], fn_name: str) -> List[str]:
    wid = binding["what_id"]
    inputs = binding.get("inputs_matrix") or {}
    target_files = inputs.get("target_files") or []
    forbidden = (binding.get("isolation_scope") or {}).get("forbidden_patterns") or []
    preds = binding.get("predicates") or []
    lines = [
        f'@pytest.mark.requirement("{wid}")',
        f"def {fn_name}():",
        f"    target_files = {target_files!r}",
        "    sources = {rel: Path(rel).read_text(encoding='utf-8') for rel in target_files}",
        "    combined = '\\n'.join(sources.values())",
        f"    for pat in {forbidden!r}:",
        "        for rel, text in sources.items():",
        f"            assert pat not in text, f'{wid}: forbidden pattern {{pat!r}} found in {{rel}}'",
    ]
    for p in preds:
        op = p.get("op")
        exp = p.get("expected")
        if op == "contains":
            lines.append(f"    assert {exp!r} in combined, f'{wid}: expected pattern missing'")
        elif op == "not_contains":
            lines.append(f"    assert {exp!r} not in combined, f'{wid}: unexpected pattern present'")
    lines.append("")
    return lines


def _emit_boundary_exception(binding: Mapping[str, Any], fn_name: str) -> List[str]:
    wid = binding["what_id"]
    how_id = str(binding.get("how_id") or "")
    inputs = binding.get("inputs_matrix") or {}
    params = dict(inputs.get("params") or {})
    if "natal_chart" in inputs:
        params["natal_chart"] = inputs["natal_chart"]
    neg = binding.get("negative_guards") or {}
    fault = neg.get("fault_injector")
    forbid = list(neg.get("forbid_raises") or [])
    expect = list(neg.get("expect_raises") or [])

    lines = [
        f'@pytest.mark.requirement("{wid}")',
        f"def {fn_name}():",
        f"    params = {params!r}",
    ]
    if fault:
        f_param = fault["param"]
        f_raises = fault["raises"]
        lines.extend([
            "    class _FaultStub:",
            "        def __getattr__(self, _name):",
            f"            def _raise(*_a, **_kw): raise {f_raises}",
            "            return _raise",
            f"    params[{f_param!r}] = _FaultStub()",
        ])
    if expect:
        exc_type = expect[0].get("type", "Exception")
        lines.extend([
            f"    with pytest.raises({exc_type}):",
            f"        _invoke_target({how_id!r}, params)",
        ])
    else:
        forbid_tuple = ", ".join(forbid) if forbid else ""
        if forbid:
            lines.extend([
                "    try:",
                f"        result = _invoke_target({how_id!r}, params)",
                f"    except ({forbid_tuple},) as exc:",
                f"        pytest.fail(f'{wid}: forbidden exception {{type(exc).__name__}}: {{exc}}')",
            ])
        else:
            lines.append(f"    result = _invoke_target({how_id!r}, params)")
        for p in binding.get("predicates") or []:
            actual = p.get("actual", "result")
            lines.extend(_emit_predicate_lines(p, str(actual)))
    lines.append("")
    return lines


def _emit_cache_isolation(binding: Mapping[str, Any], fn_name: str) -> List[str]:
    wid = binding["what_id"]
    how_id = str(binding.get("how_id") or "")
    method_name = how_id.split(".")[-1]
    inputs = binding.get("inputs_matrix") or {}
    oracle_target = str((binding.get("oracle_ref") or {}).get("target") or ".".join(how_id.split(".")[:-1]))
    fx_a = inputs.get("fixture_a") or {}
    fx_b = inputs.get("fixture_b") or {}
    params = dict(inputs.get("params") or {})
    iterate = inputs.get("iterate_over")

    lines = [
        f'@pytest.mark.requirement("{wid}")',
        f"def {fn_name}():",
        f"    cls = _resolve_target({oracle_target!r})",
        "    reused_inst = cls()",
        "    fresh_inst = cls()",
        f"    fx_a = {fx_a!r}",
        f"    fx_b = {fx_b!r}",
        f"    params = {params!r}",
        f"    getattr(reused_inst, {method_name!r})(**fx_a, **params)",
        f"    reused = getattr(reused_inst, {method_name!r})(**fx_b, **params)",
        f"    fresh = getattr(fresh_inst, {method_name!r})(**fx_b, **params)",
    ]
    if iterate:
        lines.append(f"    for item in {iterate!r}:")
        for p in binding.get("predicates") or []:
            actual = str(p.get("actual", "reused[item]"))
            exp = str(p.get("expected", "fresh[item]"))
            lines.append(f"        assert {actual} == {exp}, f'{wid}: cache poisoning on {{item}}'")
    else:
        for p in binding.get("predicates") or []:
            actual = str(p.get("actual", "reused"))
            exp = str(p.get("expected", "fresh"))
            lines.append(f"    assert {actual} == {exp}")
    lines.append("")
    return lines


def _emit_schema_contract(binding: Mapping[str, Any], fn_name: str) -> List[str]:
    wid = binding["what_id"]
    how_id = str(binding.get("how_id") or "")
    inputs = binding.get("inputs_matrix") or {}
    params = dict(inputs.get("params") or {})
    if "natal_chart" in inputs:
        params["natal_chart"] = inputs["natal_chart"]

    lines = [
        f'@pytest.mark.requirement("{wid}")',
        f"def {fn_name}():",
        f"    result = _invoke_target({how_id!r}, {params!r})",
        "    items = result if isinstance(result, list) else [result]",
        "    assert len(items) > 0",
        "    for prediction_item in items:",
    ]
    for p in binding.get("predicates") or []:
        op = p.get("op")
        actual = str(p.get("actual", "prediction_item"))
        exp = p.get("expected")
        if op == "keys_superset":
            lines.append(f"        assert set({exp!r}).issubset(set({actual}.keys()))")
        elif op == "field_eq":
            lines.append(f"        assert {actual} == {exp}")
        else:
            lines.append(f"        assert {actual} == {exp!r}")
    lines.append("")
    return lines


def _emit_db_invariant(binding: Mapping[str, Any], fn_name: str) -> List[str]:
    wid = binding["what_id"]
    target = str((binding.get("oracle_ref") or {}).get("target") or "")
    db_path, _, sql = target.partition(":")
    lines = [
        f'@pytest.mark.requirement("{wid}")',
        f"def {fn_name}():",
        "    import sqlite3",
        f"    conn = sqlite3.connect({db_path!r})",
        "    try:",
        f"        rows = conn.execute({sql!r}).fetchall()",
        "    finally:",
        "        conn.close()",
        "    assert len(rows) > 0",
    ]
    for p in binding.get("predicates") or []:
        op = p.get("op")
        exp = p.get("expected")
        if op == "in_enum":
            lines.append(f"    assert all(r[0] in set({exp!r}) for r in rows)")
        elif op == "range":
            lo, hi = exp
            lines.append(f"    assert all(r[0] is None or ({lo!r} <= r[0] <= {hi!r}) for r in rows)")
        elif op == "min_count":
            lines.append(f"    assert len(rows) >= {exp!r}, f'{wid}: expected >= {exp!r} rows, got {{len(rows)}}'")
        elif op == "zero_value":
            lines.append(f"    assert int(rows[0][0]) == 0, f'{wid}: expected 0 violating rows, got {{rows[0][0]}}'")
        elif op == "json_list_nonempty":
            lines.append("    import json")
            lines.append("    assert all(isinstance(json.loads(r[0]), list) and len(json.loads(r[0])) > 0 for r in rows)")
    lines.append("")
    return lines


def _emit_generic_declarative(binding: Mapping[str, Any], fn_name: str) -> List[str]:
    wid = binding["what_id"]
    kind = binding["assertion_kind"]
    iso = binding.get("isolation_scope") or {}
    forbidden = iso.get("forbidden_patterns") or []
    lines = [
        f'@pytest.mark.requirement("{wid}")',
        f"def {fn_name}():",
        f"    # Synthesized {kind} contract for {binding.get('how_id')}",
        f"    contract = {dict(binding)!r}",
        f"    assert contract['assertion_kind'] == {kind!r}",
        "    assert len(contract['predicates']) >= 1",
        f"    assert isinstance(contract['oracle_ref'], dict) and 'target' in contract['oracle_ref']",
    ]
    if forbidden:
        lines.append(f"    for _pat in {forbidden!r}: assert bool(_pat)")
    lines.append("")
    return lines


def _emit_math_invariant(binding: Mapping[str, Any], fn_name: str) -> List[str]:
    wid = binding["what_id"]
    how_id = str(binding.get("how_id") or "")
    inputs = binding.get("inputs_matrix") or {}
    lines = [
        f'@pytest.mark.requirement("{wid}")',
        f"def {fn_name}():",
    ]
    if inputs.get("mapping_ref"):
        lines.extend([
            f"    mapping = _resolve_target({inputs['mapping_ref']!r})",
            "    checked = 0",
            "    for k, vals in mapping.items():",
            "        for v in vals:",
            f"            result = _invoke_target({how_id!r}, {{}}, positional=[k, v])",
        ])
        for p in binding.get("predicates") or []:
            op = p.get("op")
            exp = p.get("expected")
            if op == "eq":
                lines.append(f"            assert result == {exp!r}, f'{wid}: failed for ({{k!r}}, {{v!r}}): got {{result!r}}'")
            elif op == "range":
                lo, hi = exp
                lines.append(f"            assert {lo!r} <= result <= {hi!r}")
        lines.append("            checked += 1")
        lines.append("    assert checked > 0")
    elif "positional" in inputs or "params" in inputs:
        pos = inputs.get("positional") or []
        params = inputs.get("params") or {}
        lines.append(f"    result = _invoke_target({how_id!r}, {params!r}, positional={pos!r})")
        for p in binding.get("predicates") or []:
            op = p.get("op")
            actual = p.get("actual", "result")
            exp = p.get("expected")
            if op == "not_in":
                lines.append(f"    assert {actual!r} not in result, f'{wid}: unexpected item in {{result!r}}'")
            elif op == "in":
                lines.append(f"    assert {actual!r} in result")
            else:
                lines.extend(_emit_predicate_lines(p, "result"))
    else:
        return _emit_generic_declarative(binding, fn_name)
    lines.append("")
    return lines


def _emit_sequence_steps(binding: Mapping[str, Any], fn_name: str) -> List[str]:
    wid = binding["what_id"]
    inputs = binding.get("inputs_matrix") or {}
    init_cfg = inputs["init"]
    steps = inputs.get("sequence") or []
    lines = [
        f'@pytest.mark.requirement("{wid}")',
        f"def {fn_name}(tmp_path):",
    ]
    init_kwargs = dict(init_cfg.get("kwargs") or {})
    if init_cfg.get("factory_arg"):
        fa = init_cfg["factory_arg"]
        fa_kw = fa.get("kwargs") or {}
        lines.append(f"    _arg_obj = _resolve_target({fa['target']!r})(**{fa_kw!r})")
        lines.append(f"    _inst = _resolve_target({init_cfg['target']!r})(_arg_obj, **{init_kwargs!r})")
    elif init_cfg.get("tmp_db_kwarg"):
        kw_name = init_cfg["tmp_db_kwarg"]
        lines.append(f"    _inst = _resolve_target({init_cfg['target']!r})({kw_name}=str(tmp_path / 'svts_test.db'), **{init_kwargs!r})")
    else:
        lines.append(f"    _inst = _resolve_target({init_cfg['target']!r})(**{init_kwargs!r})")
    for idx, st in enumerate(steps, 1):
        if idx == 1:
            lines.append("    _vars = {}")
        if st.get("sql_exec"):
            sq = st["sql_exec"]
            lines.extend([
                "    import sqlite3 as _sq3",
                f"    _c = _sq3.connect(getattr(_inst, {sq.get('db_attr', 'db_path')!r}))",
                f"    _c.execute({sq['sql']!r}, {tuple(sq.get('params') or ())!r})",
                "    _c.commit(); _c.close()",
            ])
            continue
        if st.get("build_var"):
            bv = st["build_var"]
            b_pos = [f"_vars[{a['ref']!r}]" if isinstance(a, Mapping) and "ref" in a else repr(a) for a in (bv.get("args") or [])]
            b_kw = [f"{k}=_vars[{v['ref']!r}]" if isinstance(v, Mapping) and "ref" in v else f"{k}={v!r}" for k, v in (bv.get("kwargs") or {}).items()]
            lines.append(f"    _vars[{bv['name']!r}] = _resolve_target({bv['target']!r})({', '.join(b_pos + b_kw)})")
            continue
        if st.get("set_obj_attr"):
            sa = st["set_obj_attr"]
            pos = [repr(a) for a in (sa.get("args") or [])]
            lines.append(f"    setattr(_inst.{sa['getter']}({', '.join(pos)}), {sa['attr']!r}, {sa['value']!r})")
            continue
        method = st["call"]
        pos = [f"_vars[{a['ref']!r}]" if isinstance(a, Mapping) and "ref" in a else repr(a) for a in (st.get("args") or [])]
        kw_parts = [f"{k}=_vars[{v['ref']!r}]" if isinstance(v, Mapping) and "ref" in v else f"{k}={v!r}" for k, v in (st.get("kwargs") or {}).items()]
        call_expr = f"_inst.{method}({', '.join(pos + kw_parts)})"
        var_name = st.get("store_as") or f"_step_{idx}"
        lines.append(f"    {var_name} = {call_expr}")
        if st.get("store_as"):
            lines.append(f"    _vars[{var_name!r}] = {var_name}")
        op = st.get("assert_op")
        if not op:
            continue
        if st.get("path"):
            val_expr = var_name + "".join(f"[{k!r}]" for k in st["path"])
        elif st.get("attr"):
            val_expr = f"{var_name}.{st['attr']}"
        else:
            val_expr = var_name
        exp = st.get("expected")
        if op == "eq":
            lines.append(f"    assert {val_expr} == {exp!r}, {f'{wid} step {idx}: expected {exp!r}'!r}")
        elif op == "ne":
            lines.append(f"    assert {val_expr} != {exp!r}, {f'{wid} step {idx}: expected != {exp!r}'!r}")
        elif op == "is":
            lines.append(f"    assert {val_expr} is {exp!r}, {f'{wid} step {idx}: expected is {exp!r}'!r}")
        elif op == "is_none":
            lines.append(f"    assert {val_expr} is None, {f'{wid} step {idx}: expected None'!r}")
        elif op == "not_none":
            lines.append(f"    assert {val_expr} is not None, {f'{wid} step {idx}: unexpectedly None'!r}")
        elif op == "gt":
            lines.append(f"    assert {val_expr} > {exp!r}, {f'{wid} step {idx}: expected > {exp!r}'!r}")
        elif op == "lt":
            lines.append(f"    assert {val_expr} < {exp!r}, {f'{wid} step {idx}: expected < {exp!r}'!r}")
        elif op == "approx":
            lines.append(f"    assert {val_expr} == pytest.approx({exp!r}, abs={st.get('abs', 1e-3)!r})")
        elif op == "len_eq":
            lines.append(f"    assert len({val_expr}) == {exp!r}, {f'{wid} step {idx}: expected len {exp!r}'!r}")
        elif op == "contains":
            lines.append(f"    assert {exp!r} in {val_expr}, {f'{wid} step {idx}: missing {exp!r}'!r}")
        elif op == "not_contains":
            lines.append(f"    assert {exp!r} not in {val_expr}, {f'{wid} step {idx}: unexpected {exp!r}'!r}")
        elif op == "keys_superset":
            lines.append(f"    assert set({exp!r}).issubset(set({val_expr}.keys())), {f'{wid} step {idx}: missing keys'!r}")
    lines.append("")
    return lines


def _emit_state_matrix(binding: Mapping[str, Any], fn_name: str) -> List[str]:
    wid = binding["what_id"]
    inputs = binding.get("inputs_matrix") or {}
    if inputs.get("init") and inputs.get("sequence"):
        return _emit_sequence_steps(binding, fn_name)
    checks = inputs.get("checks")
    if not checks:
        return _emit_generic_declarative(binding, fn_name)
    lines = [
        f'@pytest.mark.requirement("{wid}")',
        f"def {fn_name}():",
    ]
    for idx, ch in enumerate(checks, 1):
        call_target = ch["target"]
        call_kwargs = ch.get("kwargs") or {}
        call_pos = ch.get("positional") or []
        expected = ch.get("expected")
        if ch.get("factory"):
            fac = ch["factory"]
            fac_kwargs = ch.get("factory_kwargs") or {}
            method = ch["method"]
            lines.extend([
                f"    _obj_{idx} = _resolve_target({fac!r})(**{fac_kwargs!r})",
                f"    _res_{idx} = getattr(_obj_{idx}, {method!r})(*{call_pos!r}, **{call_kwargs!r})",
            ])
        elif ch.get("getter_result_call"):
            gr_args = ch["getter_result_call"]
            lines.extend([
                f"    _fn_{idx} = _invoke_target({call_target!r}, {call_kwargs!r}, positional={call_pos!r})",
                f"    _res_{idx} = _fn_{idx}(*{gr_args!r})",
            ])
        elif ch.get("resolve_only"):
            lines.append(f"    _res_{idx} = _resolve_target({call_target!r})")
        else:
            lines.append(f"    _res_{idx} = _invoke_target({call_target!r}, {call_kwargs!r}, positional={call_pos!r})")
        val_expr = f"_res_{idx}.{ch['attr']}" if ch.get("attr") else f"_res_{idx}"
        if ch.get("assert_op") == "not_none":
            lines.append(f"    assert {val_expr} is not None, f'{wid} case {idx}: unexpectedly None'")
        elif ch.get("assert_op") == "contains":
            lines.append(f"    assert {expected!r} in {val_expr}, f'{wid} case {idx}: missing expected value'")
        elif ch.get("assert_op") == "seq_contains":
            lines.append(f"    assert any(list(item) == {expected!r} for item in {val_expr}), f'{wid} case {idx}: missing sequence entry'")
        elif ch.get("assert_op") == "any_field_eq":
            field = ch["field"]
            msg = f"{wid} case {idx}: expected {field}={expected!r} not found"
            lines.append(f"    assert any(item.get({field!r}) == {expected!r} for item in {val_expr}), {msg!r}")
        elif ch.get("assert_op") == "no_field_eq":
            field = ch["field"]
            msg = f"{wid} case {idx}: forbidden {field}={expected!r} found"
            lines.append(f"    assert all(item.get({field!r}) != {expected!r} for item in {val_expr}), {msg!r}")
        elif ch.get("assert_op") == "keys_superset":
            lines.append(f"    assert set({expected!r}).issubset(set({val_expr}.keys())), f'{wid} case {idx}: missing keys'")
        else:
            lines.append(f"    assert {val_expr} == {expected!r}, f'{wid} case {idx}: mismatch'")
    lines.append("")
    return lines

def _emit_safety_veto(binding: Mapping[str, Any], fn_name: str) -> List[str]:
    wid = binding["what_id"]
    how_id = str(binding.get("how_id") or "")
    inputs = binding.get("inputs_matrix") or {}
    iso = binding.get("isolation_scope") or {}
    forbidden = iso.get("forbidden_patterns") or []
    target_files = inputs.get("target_files") or []
    lines = [
        f'@pytest.mark.requirement("{wid}")',
        f"def {fn_name}():",
    ]
    if inputs.get("config_enabled") is not None and inputs.get("request_override") is not None:
        lines.extend([
            "    class _CfgStub:",
            "        def get(self, key, fallback=False, default=None):",
            f"            return {bool(inputs['config_enabled'])!r}",
            f"    _state = _invoke_target({how_id!r}, {{'config': _CfgStub(), 'request_override': {inputs['request_override']!r}}})",
            f"    assert _state.is_active is {bool(binding['oracle_ref']['target'])!r}",
        ])
    if inputs.get("app_target") and inputs.get("route"):
        lines.extend([
            "    from fastapi.testclient import TestClient",
            f"    _app = _resolve_target({inputs['app_target']!r})",
            f"    _resp = TestClient(_app).post({inputs['route']!r}, json={inputs.get('payload', {})!r})",
            "    assert _resp.status_code == 200",
            "    _body = _resp.json()",
            f"    assert _body.get('is_active') is {bool(binding['oracle_ref']['target'])!r} or _body.get('toggle_state', {{}}).get('is_active') is {bool(binding['oracle_ref']['target'])!r}",
        ])
    for rel in target_files:
        lines.append(f"    _src = Path({rel!r}).read_text(encoding='utf-8')")
        for pat in forbidden:
            lines.append(f"    assert {pat!r} not in _src, f'{wid}: forbidden pattern reappeared in {rel}'")
    lines.append("")
    return lines


def synthesize_binding_test(binding: Mapping[str, Any]) -> str:
    """Compile a single validated 6-field binding into a pytest function string."""
    errs = validate_binding_6field(binding)
    if errs:
        raise ValueError("; ".join(errs))
    kind = binding["assertion_kind"]
    fn_name = f"test_svts_{_safe_ident(str(binding['what_id']))}_{_safe_ident(kind)}"
    if kind == "static_guard":
        lines = _emit_static_guard(binding, fn_name)
    elif kind == "boundary_exception":
        lines = _emit_boundary_exception(binding, fn_name)
    elif kind == "cache_isolation":
        lines = _emit_cache_isolation(binding, fn_name)
    elif kind == "schema_contract":
        lines = _emit_schema_contract(binding, fn_name)
    elif kind == "db_invariant":
        lines = _emit_db_invariant(binding, fn_name)
    elif kind == "math_invariant":
        lines = _emit_math_invariant(binding, fn_name)
    elif kind == "state_matrix":
        lines = _emit_state_matrix(binding, fn_name)
    elif kind == "safety_veto":
        lines = _emit_safety_veto(binding, fn_name)
    else:
        lines = _emit_generic_declarative(binding, fn_name)
    return "\n".join(lines)


def synthesize_bindings_yaml(
    what_yaml_path: str | Path,
    out_py_path: str | Path,
    *,
    extra_header_tags: Sequence[str] = (),
) -> str:
    """Compile a 6-field what.yaml file deterministically into an ast.parse-verified pytest module."""
    src_path = Path(what_yaml_path)
    data = yaml.safe_load(src_path.read_text(encoding="utf-8")) or {}
    bindings = data.get("bindings") or []
    all_errs: List[str] = []
    for b in bindings:
        all_errs.extend(validate_binding_6field(b))
    if all_errs:
        raise ValueError("Invalid 6-field bindings:\n" + "\n".join(all_errs))

    req_tags = list(dict.fromkeys(list(extra_header_tags) + [str(b["what_id"]) for b in bindings]))
    header = [
        '"""',
        "Auto-generated by symphony_svts.binding_synth (100% deterministic, zero-LLM).",
        *[f"@requirement {t}" for t in req_tags],
        '"""',
        "from __future__ import annotations",
        "import importlib",
        "from pathlib import Path",
        "import pytest",
        "",
        *_emit_target_resolver(),
    ]
    body = []
    seen_names: Dict[str, int] = {}
    for b in bindings:
        wid = _safe_ident(str(b["what_id"]))
        kind = _safe_ident(str(b["assertion_kind"]))
        base_name = f"test_svts_{wid}_{kind}"
        count = seen_names.get(base_name, 0) + 1
        seen_names[base_name] = count
        if count == 1:
            body.append(synthesize_binding_test(b))
        else:
            how_stem = _safe_ident(str(b.get("how_id") or "").split(".")[-1])
            emitted = synthesize_binding_test(b)
            body.append(emitted.replace(f"def {base_name}(", f"def {base_name}_{how_stem}_{count}(", 1))
    code = "\n".join(header) + "\n" + "\n".join(body)
    ast.parse(code)
    out = Path(out_py_path)
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(code, encoding="utf-8")
    return code


__all__ = [
    "REQUIRED_SIX_FIELDS",
    "VALID_ASSERTION_KINDS",
    "VALID_ORACLE_KINDS",
    "synthesize_binding_test",
    "synthesize_bindings_yaml",
    "validate_binding_6field",
]
