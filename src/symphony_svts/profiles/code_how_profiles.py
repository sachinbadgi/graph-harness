"""Default Code-How starter profiles, service-module graph checks, and frontend layer guards."""

from __future__ import annotations

import ast
from pathlib import Path
import re
from typing import Any, Dict, List, Optional

import networkx as nx

from symphony_svts.schema import read_yaml

DEFAULT_CODE_HOW_PROFILES_PATH = Path(__file__).resolve().parents[3] / "standards" / "profiles" / "code_how.yaml"
_MONEY_RE = re.compile(r"\b(?:float|double)\s+([A-Za-z_]\w*)(?:\s*([;=,)]))?", re.IGNORECASE)
_MONEY_TERM_RE = re.compile(r"amount|price|balance|rate|fee|principal|limit|margin|ltv|value|total|cost|tax", re.IGNORECASE)
_JS_COMMENT_RE = re.compile(r"//[^\n]*|/\*.*?\*/", re.DOTALL)
_JS_IMPORT_RE = re.compile(r"""(?:from|require\s*\()\s*['"](\.[^'"]+)['"]""")
_FE_EXTS = {".js", ".jsx", ".ts", ".tsx", ".mjs", ".mts"}


def load_code_how_profiles(path: Optional[Path] = None) -> Dict[str, Dict[str, Any]]:
    raw = read_yaml(path or DEFAULT_CODE_HOW_PROFILES_PATH)
    return dict(raw.get("profiles") or {})


def _iter_source_files(node: Dict[str, Any], repo_root: Path, exts: set[str]) -> List[Path]:
    root = Path(repo_root).resolve()
    if node.get("file"):
        f = root / str(node["file"])
        return [f] if f.is_file() else []
    if node.get("glob"):
        return [f for f in sorted(root.glob(str(node["glob"]))) if f.is_file() and f.suffix in exts]
    base = root / str(node.get("root") or node.get("path") or ".")
    if not base.exists():
        return []
    return sorted(f for f in base.rglob("*") if f.is_file() and f.suffix in exts and "__pycache__" not in f.parts)


def validate_service_module(node: Dict[str, Any], repo_root: Path) -> List[str]:
    """Validates Python imports, Java ARCH-MONEY-001 float/double money guards, and forbidden calls."""
    merged = dict(node)
    if pname := node.get("profile"):
        catalog = load_code_how_profiles()
        if pname not in catalog:
            raise ValueError(f"Node {node.get('id')!r} references unknown Code-How profile {pname!r}")
        merged = {**catalog[pname], **node}
    nid = str(merged.get("id", "ServiceModule"))
    root = Path(repo_root).resolve()
    forbid_imports = set(merged.get("forbid_imports") or ())
    forbid_calls = list(merged.get("forbid_calls") or ())
    forbid_money = bool(merged.get("forbid_float_money"))
    errs: List[str] = []
    for path in _iter_source_files(merged, root, {".py", ".java"}):
        rel = path.relative_to(root).as_posix()
        src = path.read_text(encoding="utf-8")
        if path.suffix == ".py" and forbid_imports:
            tree = ast.parse(src, filename=rel)
            imported: set[str] = set()
            for item in ast.walk(tree):
                if isinstance(item, ast.Import):
                    imported.update(a.name for a in item.names)
                elif isinstance(item, ast.ImportFrom) and item.module:
                    imported.add(item.module)
            for mod in sorted(imported):
                if any(mod == f or mod.startswith(f + ".") or mod.split(".")[0] == f for f in forbid_imports):
                    errs.append(f"{nid}: forbidden import '{mod}' in {rel}")
        clean = _JS_COMMENT_RE.sub("", src) if path.suffix == ".java" else "\n".join(l.split("#", 1)[0] for l in src.splitlines())
        if path.suffix == ".java" and forbid_money:
            for match in _MONEY_RE.finditer(clean):
                ident, delim = match.group(1), match.group(2)
                if _MONEY_TERM_RE.search(ident) or delim:
                    errs.append(f"{nid}: ARCH-MONEY-001 float/double declaration '{ident}' in {rel} (use BigDecimal)")
        for call in forbid_calls:
            token = call if call.endswith("(") else f"{call}("
            if re.search(r"\b" + re.escape(token), clean):
                errs.append(f"{nid}: forbidden call '{token}' in {rel}")
    return errs


def validate_service_module_graph(nodes: List[Dict[str, Any]], edges: List[Dict[str, Any]]) -> List[str]:
    """Checks ServiceModule DAG acyclicity, unique schema ownership, published contracts, and outbound guards."""
    svcs = [n for n in nodes if n.get("type") == "ServiceModule"] or list(nodes)
    svc_map = {n["id"]: n for n in svcs}
    errs: List[str] = []
    g = nx.DiGraph()
    g.add_nodes_from(svc_map)
    for e in edges:
        src, dst = e.get("source"), e.get("target")
        if src in svc_map and dst in svc_map and e.get("relation") != "BLOCKED_BY":
            g.add_edge(src, dst)
    for cyc in sorted(nx.simple_cycles(g)):
        errs.append(f"Service dependency cycle detected: {' -> '.join(cyc + [cyc[0]])}")
    owners: Dict[str, str] = {}
    for nid, n in svc_map.items():
        for schema in list(n.get("owns_schemas") or ()) + list(n.get("owned_tables") or ()):
            if schema in owners and owners[schema] != nid:
                errs.append(f"DB schema ownership conflict on '{schema}': {owners[schema]} vs {nid}")
            owners[schema] = nid
    for nid, n in svc_map.items():
        forbid = set(n.get("forbid_outbound_to") or ())
        targets = set(n.get("outbound_to") or ())
        for dst in sorted(targets):
            if dst in svc_map and not svc_map[dst].get("published_contracts"):
                errs.append(f"{nid}: outbound_to '{dst}' lacks published_contracts")
        for dst in sorted(targets | {e["target"] for e in edges if e.get("source") == nid and e.get("relation") != "BLOCKED_BY"}):
            if dst in forbid:
                errs.append(f"{nid}: forbidden outbound dependency to '{dst}'")
    return errs


def _feature_name(parts: tuple[str, ...]) -> Optional[str]:
    if "features" in parts:
        idx = parts.index("features")
        if idx + 1 < len(parts):
            return parts[idx + 1]
    return None


def validate_frontend_layer_graph(node: Dict[str, Any], repo_root: Path) -> List[str]:
    """Enforces frontend raw-fetch prohibitions, layer import direction, and cross-feature isolation."""
    nid = str(node.get("id", "FrontendLayerGraph"))
    base = (Path(repo_root).resolve() / str(node.get("root") or ".")).resolve()
    if not base.exists():
        return []
    layers = list(node.get("layers") or ())
    rank = {name: i for i, name in enumerate(layers)}
    forbid_fetch = set(node.get("forbid_raw_fetch_in") or ())
    isolate = bool(node.get("isolate_features"))
    errs: List[str] = []
    for path in sorted(p for p in base.rglob("*") if p.is_file() and p.suffix in _FE_EXTS):
        rel = path.relative_to(base)
        rel_str = rel.as_posix()
        clean = _JS_COMMENT_RE.sub("", path.read_text(encoding="utf-8"))
        if forbid_fetch and any(part in forbid_fetch for part in rel.parts) and re.search(r"\bfetch\s*\(", clean):
            errs.append(f"{nid}: forbidden raw fetch() in {rel_str}")
        src_rank = next((rank[p] for p in rel.parts if p in rank), None)
        src_feat = _feature_name(rel.parts) if isolate else None
        for match in _JS_IMPORT_RE.finditer(clean):
            resolved = (path.parent / match.group(1)).resolve()
            try:
                t_rel = resolved.relative_to(base)
            except ValueError:
                continue
            dst_rank = next((rank[p] for p in t_rel.parts if p in rank), None)
            if src_rank is not None and dst_rank is not None and src_rank < dst_rank:
                errs.append(f"{nid}: upward layer import in {rel_str} -> '{match.group(1)}'")
            if src_feat and (dst_feat := _feature_name(t_rel.parts)) and dst_feat != src_feat:
                errs.append(f"{nid}: cross-feature import in {rel_str} ('{src_feat}' -> '{dst_feat}')")
    return errs
