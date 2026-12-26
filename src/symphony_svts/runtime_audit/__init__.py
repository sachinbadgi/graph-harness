"""Zero-LLM deterministic AST runtime-contract auditors for SYMPHONY-SVTS.

Catches five runtime failure classes that pure interface/linkage checks miss:
1. swallowed_exception: broad except blocks returning static fallbacks or passing without log/raise
2. undefined_logger: logger.<method>(...) called in a module where 'logger' is never bound/imported
3. dead_db_enum_literal: comparisons against string literals absent from known DB enum sets
4. dict_contract_mismatch: consumer .get('key') calls missing from producer return dict literals
5. unknown_kwarg: caller keyword args silently swallowed by a callee's **kwargs signature
"""

from __future__ import annotations

import ast
from pathlib import Path
from typing import Any, Dict, Iterable, List, Mapping, Set

_LOG_METHODS = {"debug", "info", "warning", "warn", "error", "exception", "critical", "log"}


def _handler_logs_or_raises(handler: ast.ExceptHandler) -> bool:
    for node in ast.walk(ast.Module(body=handler.body, type_ignores=[])):
        if isinstance(node, ast.Raise):
            return True
        if isinstance(node, ast.Call) and isinstance(node.func, ast.Attribute):
            if node.func.attr in _LOG_METHODS:
                return True
    return False


def _module_binds_name(tree: ast.Module, target: str) -> bool:
    for node in ast.walk(tree):
        if isinstance(node, ast.Name) and node.id == target and isinstance(node.ctx, ast.Store):
            return True
        if isinstance(node, (ast.Import, ast.ImportFrom)):
            for alias in node.names:
                if (alias.asname or alias.name.split(".")[0]) == target:
                    return True
        if isinstance(node, ast.arg) and node.arg == target:
            return True
    return False


def audit_python_runtime_hygiene(paths: Iterable[Path | str]) -> List[Dict[str, Any]]:
    """Scan Python files for swallowed broad exceptions and undefined logger calls."""
    findings: List[Dict[str, Any]] = []
    for raw in paths:
        p = Path(raw)
        src = p.read_text(encoding="utf-8")
        tree = ast.parse(src, filename=str(p))
        has_logger = _module_binds_name(tree, "logger")

        for node in ast.walk(tree):
            if isinstance(node, ast.ExceptHandler):
                is_broad = node.type is None or (isinstance(node.type, ast.Name) and node.type.id == "Exception")
                if is_broad and not _handler_logs_or_raises(node):
                    only_noop = all(isinstance(s, (ast.Pass, ast.Continue)) for s in node.body)
                    static_ret = any(
                        isinstance(s, ast.Return) and isinstance(s.value, (ast.Dict, ast.List, ast.Constant, type(None)))
                        for s in node.body
                    )
                    static_assign = any(
                        isinstance(s, ast.Assign) and isinstance(s.value, (ast.Dict, ast.List, ast.Constant, type(None)))
                        for s in node.body
                    )
                    if only_noop or static_ret or static_assign:
                        findings.append({"file": str(p), "lineno": node.lineno, "kind": "swallowed_exception"})
            elif not has_logger and isinstance(node, ast.Call) and isinstance(node.func, ast.Attribute):
                if isinstance(node.func.value, ast.Name) and node.func.value.id == "logger" and node.func.attr in _LOG_METHODS:
                    findings.append({"file": str(p), "lineno": node.lineno, "kind": "undefined_logger"})
    return findings


def audit_enum_literals(source: str, db_enums: Mapping[str, Set[str]]) -> List[Dict[str, Any]]:
    """Flag comparisons of known field names against literals absent from db_enums."""
    tree = ast.parse(source)
    findings: List[Dict[str, Any]] = []
    for node in ast.walk(tree):
        if not isinstance(node, ast.Compare) or len(node.ops) != 1:
            continue
        field = None
        if isinstance(node.left, ast.Attribute) and node.left.attr in db_enums:
            field = node.left.attr
        elif isinstance(node.left, ast.Call) and isinstance(node.left.func, ast.Attribute) and node.left.func.attr == "get":
            if node.left.args and isinstance(node.left.args[0], ast.Constant) and node.left.args[0].value in db_enums:
                field = str(node.left.args[0].value)
        if not field:
            continue
        valid = db_enums[field]
        rhs = node.comparators[0]
        lits: List[str] = []
        if isinstance(node.ops[0], (ast.Eq, ast.NotEq)) and isinstance(rhs, ast.Constant) and isinstance(rhs.value, str):
            lits.append(rhs.value)
        elif isinstance(node.ops[0], (ast.In, ast.NotIn)) and isinstance(rhs, (ast.Tuple, ast.List, ast.Set)):
            lits.extend(el.value for el in rhs.elts if isinstance(el, ast.Constant) and isinstance(el.value, str))
        for lit in lits:
            if lit not in valid:
                findings.append({"lineno": node.lineno, "field": field, "literal": lit, "kind": "dead_db_enum_literal"})
    return findings


def audit_dict_contract(
    producer_source: str,
    producer_func: str,
    consumer_source: str,
    consumer_func: str,
    *,
    param_name: str,
) -> Dict[str, Any]:
    """Compare string keys emitted by producer_func dict returns vs consumer_func .get('k') reads."""
    p_tree = ast.parse(producer_source)
    c_tree = ast.parse(consumer_source)
    emitted: Set[str] = set()
    read_keys: Set[str] = set()

    for node in ast.walk(p_tree):
        if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)) and node.name == producer_func:
            for sub in ast.walk(node):
                if isinstance(sub, ast.Return) and isinstance(sub.value, ast.Dict):
                    emitted.update(k.value for k in sub.value.keys if isinstance(k, ast.Constant) and isinstance(k.value, str))

    for node in ast.walk(c_tree):
        if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)) and node.name == consumer_func:
            for sub in ast.walk(node):
                if isinstance(sub, ast.Call) and isinstance(sub.func, ast.Attribute) and sub.func.attr == "get":
                    if isinstance(sub.func.value, ast.Name) and sub.func.value.id == param_name:
                        if sub.args and isinstance(sub.args[0], ast.Constant) and isinstance(sub.args[0].value, str):
                            read_keys.add(sub.args[0].value)

    return {
        "emitted": sorted(emitted),
        "read": sorted(read_keys),
        "missing_from_producer": sorted(read_keys - emitted),
    }


def audit_kwarg_calls(callee_source: str, callee_func: str, caller_source: str) -> List[Dict[str, Any]]:
    """Detect keyword arguments passed to callee_func that are not explicit parameters (swallowed by **kwargs)."""
    ce_tree = ast.parse(callee_source)
    cr_tree = ast.parse(caller_source)
    accepted: Set[str] = set()
    has_var_kw = False
    for node in ast.walk(ce_tree):
        if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)) and node.name == callee_func:
            accepted.update(a.arg for a in node.args.args + node.args.posonlyargs + node.args.kwonlyargs)
            has_var_kw = node.args.kwarg is not None
            break
    if not accepted and not has_var_kw:
        return []
    findings: List[Dict[str, Any]] = []
    for node in ast.walk(cr_tree):
        if isinstance(node, ast.Call):
            fn = node.func.id if isinstance(node.func, ast.Name) else (node.func.attr if isinstance(node.func, ast.Attribute) else None)
            if fn != callee_func:
                continue
            for kw in node.keywords:
                if kw.arg is not None and kw.arg not in accepted:
                    findings.append({"lineno": node.lineno, "callee": callee_func, "unknown_kwarg": kw.arg, "kind": "unknown_kwarg"})
    return findings


__all__ = ["audit_dict_contract", "audit_enum_literals", "audit_kwarg_calls", "audit_python_runtime_hygiene"]
