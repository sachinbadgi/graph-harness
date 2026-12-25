"""Developer tooling: Multi-story conflict linter and IDE JSON Schema generator."""

import ast, importlib, json, re, sys, yaml
from pathlib import Path
from typing import Any, Dict, List
from pytest_archon import archrule

from symphony_svts.dual_graph import API_TYPES, CODE_HOW_TYPES, HOW_TYPES, WHAT_TYPES, TypeRegistry, load_plugins
from symphony_svts.schema import DomainSpec, read_yaml, _CONFLICT_KEYS


def _check_matrices(seen: Dict[str, Dict[str, Any]], edges: List[Any], bindings: List[Any], lifecycles: List[Dict[str, Any]], strict_completeness: bool = False) -> List[str]:
    errs: List[str] = []
    anon_ids = [nid for nid, n in seen.items() if n.get("type") == "Role" and str(n.get("role", "")).upper() == "ANONYMOUS"]
    blocked = {(e.get("source"), e.get("target")) for _, e in edges if e.get("relation") == "BLOCKED_BY"}
    restricted = [nid for nid, n in seen.items() if n.get("type") in API_TYPES and n.get("allowed_roles")]
    if strict_completeness and restricted and not anon_ids:
        errs.append("Auth matrix gap: allowed_roles used without ANONYMOUS Role")
    if anon_ids:
        for nid in restricted:
            if not any((aid, nid) in blocked for aid in anon_ids):
                errs.append(f"Auth matrix gap: anonymous role missing BLOCKED_BY -> '{nid}'")
    tagged_409 = {(n.get("state_precondition"), n.get("action_target") or nid) for nid, n in seen.items() if n.get("expect_status") == 409 and n.get("state_precondition")}
    tagged_409 |= {((e.get("invariant") or {}).get("state_precondition") or e.get("state_precondition"), e.get("target")) for _, e in edges if (e.get("invariant") or {}).get("expect_status") == 409}
    tagged_409 |= {((b.invariant or {}).get("state_precondition"), t) for _, b in bindings if (b.invariant or {}).get("expect_status") == 409 for t in b.how_targets}
    any_409 = {t for _, b in bindings if (b.invariant or {}).get("expect_status") == 409 for t in b.how_targets} | {e.get("target") for _, e in edges if (e.get("invariant") or {}).get("expect_status") == 409}
    if strict_completeness and not lifecycles:
        errs.append("Lifecycle matrix gap: missing lifecycle declaration")
    for lc in lifecycles:
        states, trans = lc.get("states", []), lc.get("transitions", {})
        for act, spec_t in trans.items():
            invalid = [st for st in states if st != spec_t.get("from")]
            for st in invalid:
                has_pair = (st, act) in tagged_409 or f"{act}_{st}_Blocked" in seen or (len(invalid) == 1 and (act in any_409 or f"{act}Premature" in seen))
                if not has_pair:
                    errs.append(f"Lifecycle matrix gap: invalid ({st}, {act}) missing 409 Rule/BLOCKED_BY")
    if strict_completeness:
        re_ids = {e.get(k) for _, e in edges if e.get("relation") in ("CONTRASTS_WITH", "BLOCKED_BY") for k in ("source", "target")}
        fail_bs = {b.what_id for _, b in bindings if int((b.invariant or {}).get("expect_status", 200)) >= 400 or (b.invariant or {}).get("expect_alert")}
        errs.extend(f"Rule completeness gap: '{nid}' lacks field+op/conditions or 4xx binding" for nid, n in seen.items() if n.get("type") == "Rule" and not any(n.get(k) for k in ("constraint", "constraints", "conditions", "field")) and nid not in re_ids and nid not in fail_bs)
        errs.extend(f"Dual-path Rule gap: '{nid}' uses legacy constraint or redundant manual 4xx binding" for nid, n in seen.items() if n.get("type") == "Rule" and (((n.get("constraint") or n.get("constraints")) and not (n.get("field") and n.get("op"))) or (n.get("field") and n.get("op") and nid in fail_bs)))
    return errs


def lint_spec_directory(directory: str, pattern: str = "**/*.yaml", strict_completeness: bool = False) -> List[str]:
    """Detects conflicting node definitions and matrix completeness gaps across modular story YAML files."""
    seen, sources, edges, bindings, lifecycles, errors, when_ids, has_what_file = {}, {}, [], [], [], [], set(), False
    treg, loaded_plugins = TypeRegistry(), set()
    load_plugins((), type_reg=treg, trusted_prefixes=("symphony_svts.",))
    for path in sorted(Path(directory).glob(pattern)):
        raw = read_yaml(path)
        has_what_file = has_what_file or str(raw.get("layer") or "").lower() == "what" or path.stem.startswith("what")
        spec = DomainSpec(domain=raw.get("domain", path.stem), **{k: v for k, v in raw.items() if k != "domain"})
        new_p = [p for p in spec.plugins if p not in loaded_plugins]
        if new_p:
            load_plugins(new_p, type_reg=treg, trusted_prefixes=("symphony_svts.",))
            loaded_plugins.update(new_p)
        edges.extend((path, e) for e in spec.edges)
        bindings.extend((path, b) for b in spec.bindings)
        if raw.get("lifecycle"):
            lifecycles.append(raw["lifecycle"])
        if spec.temporal_baselines:
            when_ids.update(spec.temporal_baselines.keys())
        for n in spec.nodes:
            if n.get("type") in {"Epoch", "Baseline", "Cutover", "EffectiveWindow"}:
                when_ids.add(n["id"])
            nid = n["id"]
            if nid not in seen:
                seen[nid] = dict(n)
                sources[nid] = path
            elif not (set(n.keys()) <= {"id", "properties"}):
                for k in _CONFLICT_KEYS:
                    if k in seen[nid] and k in n and seen[nid][k] != n[k]:
                        errors.append(f"{path}: Node '{nid}' conflicts on '{k}' ({seen[nid][k]!r} in {sources[nid]} vs {n[k]!r})")
                seen[nid] = {**seen[nid], **n}
            ntype = n.get("type")
            layer = str(raw.get("layer") or "").lower()
            is_how = layer == "how" or (not layer and path.stem.startswith("how"))
            is_what = layer == "what" or (not layer and path.stem.startswith("what"))
            if is_how and ntype in treg.what_types:
                errors.append(f"{path}: What node '{nid}' ({ntype}) in how spec")
            elif is_what and ntype in treg.how_types:
                errors.append(f"{path}: How node '{nid}' ({ntype}) in what spec")
            if is_how and any(k in n for k in ("assert_payload", "expect_text", "expect_alert")):
                errors.append(f"{path}: How node '{nid}' embeds What assertion key")
            errors.extend(err for hook in treg.lint_hooks if (err := hook(n, path)))
    errors.extend(f"{p}: Dangling edge {e.get('source')} -> {e.get('target')}" for p, e in edges if e.get("source") not in seen or e.get("target") not in seen)
    errors.extend(f"{p}: Dangling binding {b.what_id} -> {b.how_targets}" for p, b in bindings if b.what_id not in seen or any(t not in seen for t in b.how_targets))
    errors.extend(f"{sources[nid]}: Unknown when_id '{n['when_id']}' on '{nid}'" for nid, n in seen.items() if n.get("when_id") and n["when_id"] not in when_ids)
    errors.extend(f"{p}: Unknown when_id '{b.when_id}' on binding '{b.what_id}'" for p, b in bindings if b.when_id and b.when_id not in when_ids)
    if strict_completeness and (not any(n.get("type") in treg.how_types and n.get("type") != "Role" for n in seen.values()) or (has_what_file and (not any(n.get("type") in treg.what_types for n in seen.values()) or not bindings))): errors.append("Empty spec gap: non-empty How (non-Role) and What+bindings required")
    errors.extend(_check_matrices(seen, edges, bindings, lifecycles, strict_completeness=strict_completeness))
    return errors


def validate_code_how(spec: DomainSpec, repo_root: str = ".", trusted_prefixes: Optional[Tuple[str, ...]] = ("symphony_svts.",), allow_untrusted_adapters: bool = False) -> List[str]:
    """Validates ArchModule, TechStackGuard, DesignPatternCheck, StructuralBudget, and custom adapters."""
    root, errs = Path(repo_root).resolve(), []
    prefixes = None if allow_untrusted_adapters else trusted_prefixes
    bound = {t: b.invariant for b in spec.bindings if b.channel == "code" and b.invariant for t in b.how_targets}
    for raw_n in spec.nodes:
        n = {**raw_n, **bound.get(raw_n["id"], {})}; nid, nt = n["id"], n.get("type")
        if n.get("adapter"):
            mod, fn = n["adapter"].split(":", 1)
            if mod.split(".")[0] in {"os", "subprocess", "sys", "builtins", "shutil", "socket"} or (prefixes and not mod.startswith(prefixes)): raise ValueError(f"Untrusted adapter module {mod!r}")
            added = str(root) not in sys.path
            if added: sys.path.insert(0, str(root))
            try: errs.extend(getattr(importlib.import_module(mod), fn)(n, root, spec))
            finally:
                if added and str(root) in sys.path: sys.path.remove(str(root))
        elif nt in ("ArchModule", "TechStackGuard") and (n.get("may_import") or n.get("should_not_import")):
            imp_edges = [e["target"] for e in spec.edges if e.get("source") == nid and "IMPORTS" in (e.get("relation"), e.get("edge_type"))]
            if imp_edges:
                nmap = {x["id"]: x.get("module", x["id"]) for x in spec.nodes}
                errs.extend(f"{nid}: forbidden IMPORTS edge to {nmap.get(t, t)}" for t in imp_edges if any(nmap.get(t, t) == p.rstrip(".*") or nmap.get(t, t).startswith(p.rstrip("*")) for p in n.get("should_not_import", [])))
            elif not n.get("file", "").endswith((".java", ".js", ".jsx", ".mjs", ".ts", ".tsx")):
                r = archrule(nid).match(n["module"])
                r = r.may_import(*n["may_import"]) if n.get("may_import") else r
                r = r.should_not_import(*n["should_not_import"]) if n.get("should_not_import") else r
                try:
                    added = str(root) not in sys.path
                    if added: sys.path.insert(0, str(root))
                    try: r.check(n.get("root_package") or n["module"].split(".")[0])
                    finally:
                        if added and str(root) in sys.path: sys.path.remove(str(root))
                except AssertionError as exc: errs.append(f"{nid}: {exc}")
        elif nt == "DesignPatternCheck":
            files = sorted(root.glob(n["file"])) if "*" in n["file"] else [root / n["file"]]
            files = [f for f in files if f.exists()]
            if not files:
                errs.append(f"{nid}: missing file {n['file']}"); continue
            src = "\n".join(f.read_text(encoding="utf-8") for f in files)
            refs = list(n.get("required_refs", [])) + ([b.what_id for b in spec.bindings if b.channel == "code" and nid in b.how_targets] if n.get("enforce_what_refs") else [])
            if all(f.suffix == ".py" for f in files):
                tree = ast.parse(src); cls = [c for c in ast.walk(tree) if isinstance(c, ast.ClassDef)]
                cnames = {x.name for x in cls}; bnames = {x.id if isinstance(x, ast.Name) else getattr(x, "attr", "") for c in cls for x in c.bases}
                calls = {c.func.attr if isinstance(c.func, ast.Attribute) else getattr(c.func, "id", "") for c in ast.walk(tree) if isinstance(c, ast.Call)}
            else:
                from symphony_svts.reverse.indexer import index_repository
                rel_files = {str(f.relative_to(root)) for f in files}
                units = [u for u in index_repository(root).units if u.file in rel_files]
                cnames = {u.name for u in units if u.kind == "class"} | set(re.findall(r"\bclass\s+([A-Za-z_]\w*)", src))
                bnames = set(re.findall(r"\bextends\s+([A-Za-z_]\w*)", src))
                calls = {u.name for u in units if u.kind == "function"} | set(re.findall(r"\b([A-Za-z_]\w*)\s*\(", src))
            miss = [f"class {c}" for c in n.get("required_classes", []) if c not in cnames] + [f"base {b}" for b in n.get("required_base_classes", []) if b not in bnames] + [f"call {k}" for k in n.get("required_calls", []) if k not in calls and k.split(".")[-1] not in calls] + [f"ref {r}" for r in refs if r not in src]
            if miss: errs.append(f"{nid}: missing {', '.join(miss)}")
        elif nt == "StructuralBudget":
            loc = sum(1 for f in root.glob(n["glob"]) for l in f.read_text(encoding="utf-8").splitlines() if l.strip() and not l.strip().startswith("#"))
            if loc >= int(n["max_loc"]): errs.append(f"{nid}: {loc} >= {n['max_loc']} LOC")
    return errs


def generate_json_schema(spec: DomainSpec, out_path: str = "build/spec-schema.json", include_node_enums: bool = True) -> Path:
    """Emits full Pydantic v2 DomainSpec JSON Schema with What/How node types, node IDs, and relation enums."""
    node_ids = sorted({n["id"] for n in spec.nodes})
    how_ids = sorted({n["id"] for n in spec.nodes if n.get("type", "ViewState") in HOW_TYPES})
    what_ids = sorted({n["id"] for n in spec.nodes if n.get("type") in WHAT_TYPES})
    relations = sorted({e.get("relation", "TRANSITIONS_TO") for e in spec.edges} | {"TRANSITIONS_TO", "BLOCKED_BY", "CALLS_API", "REQUIRES", "ENFORCES"})
    schema = DomainSpec.model_json_schema()
    schema["properties"]["nodes"]["items"] = {"type": "object", "required": ["id", "type"], "properties": {"id": {"type": "string"}, "type": {"type": "string", "enum": sorted(WHAT_TYPES | HOW_TYPES | CODE_HOW_TYPES)}}}
    edge_props: Dict[str, Any] = {"source": {"type": "string"}, "target": {"type": "string"}, "relation": {"type": "string", "enum": relations}}
    if include_node_enums and node_ids: edge_props["source"]["enum"], edge_props["target"]["enum"] = node_ids, node_ids
    schema["properties"]["edges"]["items"] = {"type": "object", "required": ["source", "target"], "properties": edge_props}
    if include_node_enums and "$defs" in schema and "BindingModel" in schema["$defs"]:
        bm = schema["$defs"]["BindingModel"]["properties"]
        if what_ids: bm["what_id"] = {"type": "string", "enum": what_ids}
        if how_ids: bm["how_targets"] = {"type": "array", "items": {"type": "string", "enum": how_ids}}
    target = Path(out_path); target.parent.mkdir(parents=True, exist_ok=True); target.write_text(json.dumps(schema, indent=2), encoding="utf-8"); return target


def generate_arch_tests(spec_path: str | Path, repo_root: str | Path = ".", out_dir: str | Path = "build/generated_arch") -> Path:
    """Emits a standalone pytest module enforcing CodeHow guards and patterns via validate_code_how."""
    from symphony_svts.schema import load_spec
    spec = load_spec(spec_path); ids = [n["id"] for n in spec.nodes if n.get("type") in CODE_HOW_TYPES]
    out = Path(out_dir); out.mkdir(parents=True, exist_ok=True); target = out / "test_code_how_architecture.py"
    lines = ['"""Auto-generated CodeHow architectural & design-pattern TDD suite."""', "from pathlib import Path", "import pytest", "from symphony_svts.schema import load_spec", "from symphony_svts.tooling.lint import validate_code_how", f"SPEC = load_spec({str(Path(spec_path).resolve())!r})", f"REPO_ROOT = Path({str(Path(repo_root).resolve())!r})", f"CHECK_IDS = {ids!r}", "@pytest.mark.parametrize('node_id', CHECK_IDS)", "def test_code_how_node(node_id: str) -> None:", "    sub = SPEC.model_copy(update={'nodes': [n for n in SPEC.nodes if n['id'] == node_id]})", "    errs = validate_code_how(sub, repo_root=REPO_ROOT)", "    assert not errs, '; '.join(errs)"]
    target.write_text("\n".join(lines) + "\n", encoding="utf-8"); return target
