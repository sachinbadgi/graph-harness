#!/usr/bin/env python3
"""App-agnostic EoG Code-Layer AST Mutator (Weak-Oracle Hunter for channel='code').

Copies --repo-root to a temp directory, runs baseline generate_unit_tests() + pytest,
injects targeted Python AST mutations (flip_compare, flip_bool_return,
zero_or_none_return, drop_raise) per target function, identifies escaped mutants
(weak unit-test oracles like bare expect_true), and prompts local Ollama
(qwen4:35b-a3b-q4_K_M) to strengthen the channel='code' invariants.
"""

from __future__ import annotations

import argparse
import ast
import copy
import json
import os
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple

import yaml

sys.path.insert(0, str(Path(__file__).resolve().parent))
from eog_proposer import DEFAULT_MODEL, DEFAULT_OLLAMA_URL, _call_ollama  # noqa: E402
from symphony_svts.reverse.extractors import extract_code_ir  # noqa: E402
from symphony_svts.reverse.unit_codegen import generate_unit_tests  # noqa: E402
from symphony_svts.schema import BindingModel, DomainSpec  # noqa: E402


class _AstMutator(ast.NodeTransformer):
    def __init__(self, target_fn: str, mode: str) -> None:
        self.target_fn = target_fn
        self.mode = mode
        self.in_target = False
        self.mutated = False

    def visit_FunctionDef(self, node: ast.FunctionDef) -> ast.AST:
        prev = self.in_target
        if node.name == self.target_fn:
            self.in_target = True
        self.generic_visit(node)
        self.in_target = prev
        return node

    def visit_Compare(self, node: ast.Compare) -> ast.AST:
        self.generic_visit(node)
        if not self.in_target or self.mutated or self.mode != "flip_compare" or not node.ops:
            return node
        op_map = {ast.Lt: ast.LtE, ast.LtE: ast.Lt, ast.Gt: ast.GtE, ast.GtE: ast.Gt, ast.Eq: ast.NotEq, ast.NotEq: ast.Eq}
        new_op = op_map.get(type(node.ops[0]))
        if new_op:
            node.ops[0] = new_op()
            self.mutated = True
        return node

    def visit_Return(self, node: ast.Return) -> ast.AST:
        if not self.in_target or self.mutated:
            return node
        if self.mode == "flip_bool_return" and isinstance(node.value, ast.Constant) and isinstance(node.value.value, bool):
            node.value = ast.Constant(value=not node.value.value)
            self.mutated = True
        elif self.mode == "zero_or_none_return" and node.value is not None:
            is_num = isinstance(node.value, ast.Constant) and isinstance(node.value.value, (int, float)) and not isinstance(node.value.value, bool)
            node.value = ast.Constant(value=0 if is_num else None)
            self.mutated = True
        return node

    def visit_Raise(self, node: ast.Raise) -> ast.AST:
        if self.in_target and not self.mutated and self.mode == "drop_raise":
            self.mutated = True
            return ast.Pass()
        return node


def _run_unit_pytest(test_file: Path, py_exe: str, pythonpath_root: Path) -> subprocess.CompletedProcess[str]:
    env = {**os.environ, "PYTHONPATH": f"{pythonpath_root}{os.pathsep}{os.environ.get('PYTHONPATH', '')}".rstrip(os.pathsep)}
    return subprocess.run(
        [py_exe, "-m", "pytest", str(test_file), "-k", "test_functional_code_bindings", "-q"],
        text=True,
        capture_output=True,
        check=False,
        cwd=str(pythonpath_root),
        env=env,
    )


def _load_code_spec(spec_path: Path) -> DomainSpec:
    raw = yaml.safe_load(spec_path.read_text(encoding="utf-8")) or {}
    return DomainSpec(
        domain=raw.get("domain", spec_path.stem),
        nodes=raw.get("nodes") or [],
        edges=raw.get("edges") or [],
        bindings=[BindingModel(**b) for b in (raw.get("bindings") or [])],
    )


def main() -> int:
    parser = argparse.ArgumentParser(description="App-agnostic EoG Code-Layer AST Mutator.")
    parser.add_argument("--repo-root", required=True)
    parser.add_argument("--spec-file", required=True, help="YAML file containing channel='code' bindings")
    parser.add_argument("--package-prefix", default=None)
    parser.add_argument("--python", default=sys.executable, help="Python executable for running pytest")
    parser.add_argument("--model", default=DEFAULT_MODEL)
    parser.add_argument("--ollama-url", default=DEFAULT_OLLAMA_URL)
    parser.add_argument("--max-mutants", type=int, default=12)
    parser.add_argument("--out-yaml", default=None)
    args = parser.parse_args()

    src_repo = Path(args.repo_root).resolve()
    spec_file = Path(args.spec_file).resolve()
    prefix = args.package_prefix if args.package_prefix is not None else src_repo.name
    spec = _load_code_spec(spec_file)
    code_bindings = [b for b in spec.bindings if b.channel == "code" and b.inputs and b.invariant]
    if not code_bindings:
        print(json.dumps({"status": "no_code_bindings_to_mutate"}, indent=2))
        return 0

    modes = ["flip_compare", "flip_bool_return", "zero_or_none_return", "drop_raise"]

    with tempfile.TemporaryDirectory(prefix="eog_ast_mut_") as tmp:
        tmp_path = Path(tmp)
        parts = [p for p in prefix.split(".") if p] if prefix else [src_repo.name]
        import_root = tmp_path / "pkg_root"
        top_src = src_repo.parents[max(0, len(parts) - 2)]
        shutil.copytree(top_src, import_root / top_src.name, ignore=shutil.ignore_patterns("__pycache__", ".git"))
        for sib in top_src.parent.iterdir():
            dst = import_root / sib.name
            if not dst.exists() and sib.name not in (".git", "__pycache__", ".venv"):
                dst.symlink_to(sib)
        mut_repo = import_root / Path(*parts)

        ir = extract_code_ir(mut_repo)
        test_file = generate_unit_tests(ir, tmp_path / "tests_base", package_prefix=prefix, spec=spec)
        base_res = _run_unit_pytest(test_file, args.python, import_root)
        if base_res.returncode != 0:
            print(json.dumps({"status": "baseline_failed", "output": (base_res.stdout + base_res.stderr)[-1200:]}, indent=2))
            return 1

        # Map target functions from code bindings
        targets: List[Tuple[BindingModel, Path, str, str]] = []
        for b in code_bindings:
            target = str(b.inputs.get("target") or "")
            if ":" not in target:
                continue
            mod_part, fn_part = target.split(":", 1)
            rel_mod = mod_part[len(prefix) + 1 :] if prefix and mod_part.startswith(f"{prefix}.") else mod_part
            py_file = mut_repo / (rel_mod.replace(".", "/") + ".py")
            if not py_file.exists():
                py_file = mut_repo / rel_mod.replace(".", "/") / "__init__.py"
            if py_file.exists():
                targets.append((b, py_file, fn_part.split(".")[-1], target))

        escaped: List[Dict[str, Any]] = []
        caught: List[Dict[str, str]] = []
        mutant_count = 0

        for b, py_file, fn_name, full_target in targets:
            orig_src = py_file.read_text(encoding="utf-8")
            orig_tree = ast.parse(orig_src)
            for mode in modes:
                if mutant_count >= args.max_mutants:
                    break
                mutator = _AstMutator(fn_name, mode)
                mut_tree = mutator.visit(copy.deepcopy(orig_tree))
                if not mutator.mutated:
                    continue
                mutant_count += 1
                ast.fix_missing_locations(mut_tree)
                py_file.write_text(ast.unparse(mut_tree), encoding="utf-8")
                try:
                    res = _run_unit_pytest(test_file, args.python, import_root)
                    if res.returncode == 0:
                        fn_src = next((ast.unparse(n) for n in ast.walk(orig_tree) if isinstance(n, ast.FunctionDef) and n.name == fn_name), "")
                        escaped.append({
                            "what_id": b.what_id,
                            "target": full_target,
                            "mutant": mode,
                            "current_inputs": b.inputs,
                            "current_invariant": b.invariant,
                            "function_source": fn_src[:1200],
                        })
                    else:
                        caught.append({"what_id": b.what_id, "target": full_target, "mutant": mode})
                finally:
                    py_file.write_text(orig_src, encoding="utf-8")

        if not escaped:
            print(json.dumps({"status": "no_weak_code_oracles_found", "mutants_tested": mutant_count, "caught": caught}, indent=2))
            return 0

        # Prompt Ollama to strengthen escaped bindings
        prompt = (
            "These AST mutations ESCAPED the current channel='code' unit-test oracles (pytest still passed!).\n"
            f"Escaped mutants:\n{json.dumps(escaped, indent=2)}\n\n"
            "Propose hardened `bindings` (with stronger `invariant`: exact `expect_return`, `expect_keys`, or `expect_raises`, "
            "replacing weak `expect_true: true`) for the same `target` functions so these mutants are caught.\n"
            'Return JSON: {"bindings": [{"what_id": "Req_Code_Hardened_<name>", "how_targets": ["..."], "channel": "code", "policy": "any_how", "inputs": {...}, "invariant": {...}}]}'
        )
        raw = _call_ollama(args.ollama_url, args.model, [
            {"role": "system", "content": "Respond ONLY with valid JSON. No markdown fences."},
            {"role": "user", "content": prompt},
        ])

        accepted: List[Dict[str, Any]] = []
        for idx, nb in enumerate(raw.get("bindings") or []):
            wid = nb.get("what_id")
            if not wid or not nb.get("inputs") or not nb.get("invariant"):
                continue
            try:
                bm = BindingModel(
                    what_id=wid,
                    how_targets=nb.get("how_targets") or ["Arch_root"],
                    channel="code",
                    policy="any_how",
                    inputs=nb["inputs"],
                    invariant=nb["invariant"],
                )
            except Exception:
                continue
            h_spec = DomainSpec(
                domain=f"{spec.domain}Hardened",
                nodes=spec.nodes + [{"id": wid, "type": "Requirement"}],
                edges=spec.edges,
                bindings=[bm],
            )
            h_test = generate_unit_tests(ir, tmp_path / f"h_{idx}", package_prefix=prefix, spec=h_spec)
            if _run_unit_pytest(h_test, args.python, import_root).returncode != 0:
                continue  # must pass unmutated!

            # Verify it catches at least one escaped mutant
            target_str = str(bm.inputs.get("target") or "")
            matched = [e for e in escaped if e["target"] == target_str]
            caught_any = False
            for e in matched:
                rel_mod = target_str.split(":", 1)[0]
                rel_mod = rel_mod[len(prefix) + 1 :] if prefix and rel_mod.startswith(f"{prefix}.") else rel_mod
                py_file = mut_repo / (rel_mod.replace(".", "/") + ".py")
                if not py_file.exists():
                    continue
                orig_src = py_file.read_text(encoding="utf-8")
                mutator = _AstMutator(target_str.split(":", 1)[1].split(".")[-1], e["mutant"])
                mut_tree = mutator.visit(ast.parse(orig_src))
                ast.fix_missing_locations(mut_tree)
                py_file.write_text(ast.unparse(mut_tree), encoding="utf-8")
                try:
                    if _run_unit_pytest(h_test, args.python, import_root).returncode != 0:
                        caught_any = True
                finally:
                    py_file.write_text(orig_src, encoding="utf-8")
            if caught_any:
                accepted.append(nb)

        out_path = Path(args.out_yaml) if args.out_yaml else Path("build/eog_code_how") / src_repo.name / "code_how_eog_hardened.yaml"
        out_path.parent.mkdir(parents=True, exist_ok=True)
        out_doc = {
            "domain": f"{src_repo.name}CodeHowHardened",
            "nodes": [{"id": b["what_id"], "type": "Requirement"} for b in accepted],
            "edges": [],
            "bindings": accepted,
        }
        out_path.write_text(yaml.safe_dump(out_doc, sort_keys=False), encoding="utf-8")

        print(json.dumps({
            "status": "hardened" if accepted else "no_effective_hardening",
            "mutants_tested": mutant_count,
            "caught_before": caught,
            "escaped_before": [{"what_id": e["what_id"], "target": e["target"], "mutant": e["mutant"]} for e in escaped],
            "accepted_hardened_bindings": len(accepted),
            "hardened_path": str(out_path),
        }, indent=2))
        return 0


if __name__ == "__main__":
    raise SystemExit(main())
