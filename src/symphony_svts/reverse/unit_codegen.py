"""Deterministic Python library unit-test generator from CodeIR and What bindings."""

from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple

from symphony_svts.codegen import emit_pytest_module
from symphony_svts.reverse.extractors import CodeIR
from symphony_svts.schema import DomainSpec


def _import_name(mod_name: str, package_prefix: str) -> str:
    if mod_name == "__init__":
        return package_prefix
    clean = mod_name[:-9] if mod_name.endswith(".__init__") else mod_name
    return f"{package_prefix}.{clean}" if package_prefix else clean


def _functional_cases(spec: Optional[DomainSpec], prefix: str) -> List[Tuple[str, str, str, List[Any], Dict[str, Any], Dict[str, Any]]]:
    if spec is None: return []
    nmap = {n["id"]: n for n in spec.nodes}
    cases: List[Tuple[str, str, str, List[Any], Dict[str, Any], Dict[str, Any]]] = []
    for b in spec.bindings:
        if b.channel != "code" or not b.inputs or not b.invariant: continue
        target = b.inputs.get("target")
        if target and ":" in target: mod, qual = target.split(":", 1)
        else:
            hn = nmap.get(b.how_targets[0], {}) if b.how_targets else {}
            mod, qual = _import_name(hn.get("module", ""), prefix), b.inputs.get("symbol") or hn.get("qualname") or ""
        if mod and qual:
            cases.append((b.what_id, mod, qual, list(b.inputs.get("args") or []), dict(b.inputs.get("kwargs") or {}), dict(b.invariant)))
    return cases


def generate_unit_tests(
    ir: CodeIR, out_dir: str | Path, package_prefix: Optional[str] = None, spec: Optional[DomainSpec] = None
) -> Path:
    """Generates deterministic pytest module-import, signature-contract, and functional What-oracle tests."""
    root = Path(ir.index.root)
    prefix = package_prefix if package_prefix is not None else (root.name if (root / "__init__.py").exists() else "")
    modules = sorted({_import_name(m.module_name, prefix) for m in ir.modules if m.file.endswith(".py")})
    symbols: List[Tuple[str, str, List[str]]] = [(_import_name(f.module_name, prefix), f.qualname, f.params) for f in ir.functions if f.file.endswith(".py")]
    java_fns = [f for f in ir.functions if f.file.endswith(".java")]
    junit_out: Optional[Path] = None
    if java_fns:
        tests = "\n".join(f'    @Test void test_{f.qualname.replace(".", "_")}_{i}() {{ assertTrue(Arrays.stream({f.qualname.split(".")[0]}.class.getDeclaredMethods()).anyMatch(m -> m.getName().equals("{f.name}") && m.getParameterCount() == {len(f.params)})); }}' for i, f in enumerate(java_fns))
        (Path(out_dir)).mkdir(parents=True, exist_ok=True)
        junit_out = Path(out_dir) / "GeneratedUnitsTest.java"
        junit_out.write_text(f"import org.junit.jupiter.api.Test;\nimport java.util.Arrays;\nimport static org.junit.jupiter.api.Assertions.assertTrue;\npublic class GeneratedUnitsTest {{\n{tests}\n}}\n", encoding="utf-8")
        if not modules and not symbols and not spec: return junit_out
    func_cases = _functional_cases(spec, prefix)
    code = (
        '"""Auto-generated deterministic library unit tests from CodeIR and What bindings."""\n\n'
        "import builtins\nimport importlib\nimport inspect\nimport pytest\n\n"
        f"MODULES = {modules!r}\n\n"
        f"SYMBOLS = {symbols!r}\n\n"
        f"FUNCTIONAL_CASES = {func_cases!r}\n\n\n"
        "@pytest.mark.parametrize('mod_name', MODULES)\n"
        "def test_module_imports(mod_name: str) -> None:\n"
        "    assert importlib.import_module(mod_name) is not None\n\n\n"
        "@pytest.mark.parametrize('mod_name,qualname,expected_params', SYMBOLS)\n"
        "def test_symbol_signatures(mod_name: str, qualname: str, expected_params: list[str]) -> None:\n"
        "    obj = importlib.import_module(mod_name)\n"
        "    for part in qualname.split('.'):\n"
        "        obj = getattr(obj, part)\n"
        "    sig = inspect.signature(obj)\n"
        "    actual = list(sig.parameters)\n"
        "    expected = [p for p in expected_params if not (p == 'cls' and inspect.ismethod(obj))]\n"
        "    for p in expected:\n"
        "        assert p in actual or any(k.kind in (inspect.Parameter.VAR_POSITIONAL, inspect.Parameter.VAR_KEYWORD) for k in sig.parameters.values())\n\n\n"
        "@pytest.mark.parametrize('what_id,mod_name,qualname,args,kwargs,invariant', FUNCTIONAL_CASES)\n"
        "def test_functional_code_bindings(what_id: str, mod_name: str, qualname: str, args: list, kwargs: dict, invariant: dict) -> None:\n"
        "    obj = importlib.import_module(mod_name)\n"
        "    for part in qualname.split('.'):\n"
        "        obj = getattr(obj, part)\n"
        "    if 'expect_raises' in invariant:\n"
        "        exc_name = invariant['expect_raises']\n"
        "        exc_cls = getattr(builtins, exc_name) if '.' not in exc_name else getattr(importlib.import_module(exc_name.rsplit('.', 1)[0]), exc_name.rsplit('.', 1)[1])\n"
        "        with pytest.raises(exc_cls):\n"
        "            obj(*args, **kwargs)\n"
        "        return\n"
        "    res = obj(*args, **kwargs)\n"
        "    if 'expect_return' in invariant:\n"
        "        assert res == invariant['expect_return']\n"
        "    if 'expect_true' in invariant:\n"
        "        assert bool(res) is bool(invariant['expect_true'])\n"
        "    for key in invariant.get('expect_keys', []):\n"
        "        assert key in res\n"
    )
    return emit_pytest_module(out_dir, "test_generated_units.py", code)
