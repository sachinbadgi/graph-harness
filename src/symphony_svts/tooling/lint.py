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
    errors: List[str] = []
    for path in sorted(Path(directory).glob(pattern)):
        raw = yaml.safe_load(path.read_text(encoding="utf-8")) or {}
        spec = DomainSpec(domain=raw.get("domain", path.stem), **{k: v for k, v in raw.items() if k != "domain"})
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
    return errors


def generate_json_schema(spec: DomainSpec, out_path: str = "build/spec-schema.json") -> Path:
    """Emits full Pydantic v2 DomainSpec JSON Schema with What/How node types, node IDs, and relation enums."""
    node_ids = sorted({n["id"] for n in spec.nodes})
    how_ids = sorted({n["id"] for n in spec.nodes if n.get("type", "ViewState") in HOW_TYPES})
    what_ids = sorted({n["id"] for n in spec.nodes if n.get("type") in WHAT_TYPES})
    relations = sorted({e.get("relation", "TRANSITIONS_TO") for e in spec.edges} | {"TRANSITIONS_TO", "BLOCKED_BY", "CALLS_API", "REQUIRES", "ENFORCES"})
    schema = DomainSpec.model_json_schema()
    schema["properties"]["nodes"]["items"] = {"type": "object", "required": ["id", "type"], "properties": {"id": {"type": "string"}, "type": {"type": "string", "enum": sorted(WHAT_TYPES | HOW_TYPES)}}}
    schema["properties"]["edges"]["items"] = {"type": "object", "required": ["source", "target"], "properties": {"source": {"type": "string", "enum": node_ids}, "target": {"type": "string", "enum": node_ids}, "relation": {"type": "string", "enum": relations}}}
    if "$defs" in schema and "BindingModel" in schema["$defs"]:
        bm = schema["$defs"]["BindingModel"]["properties"]
        if what_ids:
            bm["what_id"] = {"type": "string", "enum": what_ids}
        if how_ids:
            bm["how_targets"] = {"type": "array", "items": {"type": "string", "enum": how_ids}}
    target = Path(out_path)
    target.parent.mkdir(parents=True, exist_ok=True)
    target.write_text(json.dumps(schema, indent=2), encoding="utf-8")
    return target
