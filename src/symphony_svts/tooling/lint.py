"""Developer tooling: Multi-story conflict linter and IDE JSON Schema generator."""

import json
from pathlib import Path
from typing import Any, Dict, List
import yaml

from symphony_svts.dual_graph import HOW_TYPES, WHAT_TYPES
from symphony_svts.schema import DomainSpec, _CONFLICT_KEYS


def lint_spec_directory(directory: str, pattern: str = "**/*.yaml") -> List[str]:
    """Detects conflicting node definitions across modular story YAML files."""
    seen: Dict[str, Dict[str, Any]] = {}
    sources: Dict[str, Path] = {}
    edges, bindings, errors = [], [], []
    for path in sorted(Path(directory).glob(pattern)):
        raw = yaml.safe_load(path.read_text(encoding="utf-8")) or {}
        spec = DomainSpec(domain=raw.get("domain", path.stem), **{k: v for k, v in raw.items() if k != "domain"})
        edges.extend((path, e) for e in spec.edges)
        bindings.extend((path, b) for b in spec.bindings)
        for n in spec.nodes:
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
            if path.stem.startswith("how") and ntype in WHAT_TYPES:
                errors.append(f"{path}: What node '{nid}' ({ntype}) in how spec")
            elif path.stem.startswith("what") and ntype in HOW_TYPES:
                errors.append(f"{path}: How node '{nid}' ({ntype}) in what spec")
            if path.stem.startswith("how") and any(k in n for k in ("assert_payload", "expect_text", "expect_alert")):
                errors.append(f"{path}: How node '{nid}' embeds What assertion key")
    errors.extend(f"{p}: Dangling edge {e.get('source')} -> {e.get('target')}" for p, e in edges if e.get("source") not in seen or e.get("target") not in seen)
    errors.extend(f"{p}: Dangling binding {b.what_id} -> {b.how_targets}" for p, b in bindings if b.what_id not in seen or any(t not in seen for t in b.how_targets))
    return errors


def generate_json_schema(spec: DomainSpec, out_path: str = "build/spec-schema.json", include_node_enums: bool = True) -> Path:
    """Emits full Pydantic v2 DomainSpec JSON Schema with What/How node types, node IDs, and relation enums."""
    node_ids = sorted({n["id"] for n in spec.nodes})
    how_ids = sorted({n["id"] for n in spec.nodes if n.get("type", "ViewState") in HOW_TYPES})
    what_ids = sorted({n["id"] for n in spec.nodes if n.get("type") in WHAT_TYPES})
    relations = sorted({e.get("relation", "TRANSITIONS_TO") for e in spec.edges} | {"TRANSITIONS_TO", "BLOCKED_BY", "CALLS_API", "REQUIRES", "ENFORCES"})
    schema = DomainSpec.model_json_schema()
    schema["properties"]["nodes"]["items"] = {"type": "object", "required": ["id", "type"], "properties": {"id": {"type": "string"}, "type": {"type": "string", "enum": sorted(WHAT_TYPES | HOW_TYPES)}}}
    edge_props: Dict[str, Any] = {"source": {"type": "string"}, "target": {"type": "string"}, "relation": {"type": "string", "enum": relations}}
    if include_node_enums and node_ids:
        edge_props["source"]["enum"] = node_ids
        edge_props["target"]["enum"] = node_ids
    schema["properties"]["edges"]["items"] = {"type": "object", "required": ["source", "target"], "properties": edge_props}
    if include_node_enums and "$defs" in schema and "BindingModel" in schema["$defs"]:
        bm = schema["$defs"]["BindingModel"]["properties"]
        if what_ids:
            bm["what_id"] = {"type": "string", "enum": what_ids}
        if how_ids:
            bm["how_targets"] = {"type": "array", "items": {"type": "string", "enum": how_ids}}
    target = Path(out_path)
    target.parent.mkdir(parents=True, exist_ok=True)
    target.write_text(json.dumps(schema, indent=2), encoding="utf-8")
    return target
