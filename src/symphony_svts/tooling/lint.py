"""Developer tooling: Multi-story conflict linter and IDE JSON Schema generator."""

import json
from pathlib import Path
from typing import Any, Dict, List
import yaml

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
    """Emits full Pydantic v2 DomainSpec JSON Schema with dynamic node ID & relation enums."""
    node_ids = sorted({n["id"] for n in spec.nodes})
    relations = sorted({e.get("relation", "TRANSITIONS_TO") for e in spec.edges} | {"TRANSITIONS_TO", "BLOCKED_BY"})
    schema = DomainSpec.model_json_schema()
    schema["properties"]["edges"]["items"] = {
        "type": "object",
        "required": ["source", "target"],
        "properties": {
            "source": {"type": "string", "enum": node_ids},
            "target": {"type": "string", "enum": node_ids},
            "relation": {"type": "string", "enum": relations},
        },
    }
    target = Path(out_path)
    target.parent.mkdir(parents=True, exist_ok=True)
    target.write_text(json.dumps(schema, indent=2), encoding="utf-8")
    return target
