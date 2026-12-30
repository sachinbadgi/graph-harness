"""Greenfield 4-graph skeleton initializer from OpenAPI + repository scan."""
from __future__ import annotations
import os, re, yaml
from pathlib import Path
from typing import Any

_READ, _WRITE = {"get", "head", "options"}, {"post", "put", "patch", "delete"}
_SKIP = {".git", ".venv", "venv", "node_modules", "__pycache__", "outputs", ".pytest_cache"}


def _has_ext(root: Path, ext: str) -> bool:
    for _, dirs, files in os.walk(root):
        dirs[:] = [d for d in dirs if d not in _SKIP]
        if any(f.endswith(ext) for f in files): return True
    return False


def init_app(openapi_path: str | Path, repo_root: str | Path, out_dir: str | Path, domain: str = "App") -> list[str]:
    """Emit starter what.yaml, how.yaml, when.yaml, and code_how.yaml for an application."""
    api = yaml.safe_load(Path(openapi_path).read_text(encoding="utf-8")) or {}
    root, out = Path(repo_root), Path(out_dir); out.mkdir(parents=True, exist_ok=True)
    how_nodes: list[dict[str, Any]] = [{"id": "Role_User", "type": "Role", "role": "USER"}, {"id": "Role_Anonymous", "type": "Role", "role": "ANONYMOUS"}]
    how_edges, what_nodes, bindings, code_nodes = [], [], [], []
    for path, ops in sorted((api.get("paths") or {}).items()):
        for method in sorted(ops or {}):
            m = method.lower()
            if m not in _READ | _WRITE: continue
            nid = f"Api_{m.upper()}_{re.sub(r'[^a-zA-Z0-9]+', '_', path).strip('_') or 'root'}"
            prof = "readonly_query_api" if m in _READ else "mutating_ledger_api"
            how_nodes.append({"id": nid, "type": "ApiEndpointState", "endpoint": path, "method": m, "profile": prof})
            how_edges.extend([{"source": "Role_User", "target": nid, "relation": "TRANSITIONS_TO"}, {"source": "Role_Anonymous", "target": nid, "relation": "BLOCKED_BY"}])
            what_nodes.append({"id": f"Req_{nid}", "type": "Requirement"})
            bindings.append({"what_id": f"Req_{nid}", "how_targets": [nid], "channel": "api", "policy": "any_how"})
    if (root / "frontend").is_dir() or (root / "src" / "pages").is_dir():
        code_nodes.append({"id": "FrontendLayers", "type": "FrontendLayerGraph", "root": "frontend" if (root / "frontend").is_dir() else "src", "forbid_raw_fetch_in": ["pages", "components"], "layers": ["api", "components", "pages"]})
    if _has_ext(root, ".py"): code_nodes.append({"id": "PythonService", "type": "ServiceModule", "profile": "python_clean_domain_service"})
    if _has_ext(root, ".java"): code_nodes.append({"id": "JavaService", "type": "ServiceModule", "profile": "spring_financial_service"})
    files = {
        "what.yaml": {"domain": domain, "layer": "what", "nodes": what_nodes, "edges": [], "bindings": bindings},
        "how.yaml": {"domain": domain, "layer": "how", "nodes": how_nodes, "edges": how_edges},
        "when.yaml": {"domain": domain, "layer": "when", "nodes": [], "edges": [], "temporal": {"default_epoch": "E1", "as_of_header": "X-As-Of-Date", "epochs": {"E1": {}}}, "lifecycle": {"uses": "four_eyes_maker_checker"}},
        "code_how.yaml": {"domain": domain, "layer": "code_how", "nodes": code_nodes, "edges": []},
    }
    for name, payload in files.items(): (out / name).write_text(yaml.safe_dump(payload, sort_keys=False), encoding="utf-8")
    return list(files.keys())
