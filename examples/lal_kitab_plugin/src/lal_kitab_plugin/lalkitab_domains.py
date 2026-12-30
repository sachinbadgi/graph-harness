"""Lal Kitab BIAN-aligned service domain catalog & scenario graph builder."""

from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Dict, Iterable, List, Union
import yaml


@dataclass(frozen=True)
class LalKitabServiceDomain:
    """Service domain descriptor aligned with LK-SD-001 through LK-SD-029."""

    domain_id: str
    name: str
    capabilities: tuple[str, ...] = ()
    description: str = ""
    metadata: Dict[str, Any] = field(default_factory=dict)


def load_lalkitab_service_domains(yaml_path: Union[str, Path]) -> List[LalKitabServiceDomain]:
    """Load LK-SD-* service domain definitions from a machine-readable YAML file."""
    path = Path(yaml_path)
    if not path.is_file():
        raise FileNotFoundError(f"Service domains YAML not found: {path}")
    raw = yaml.safe_load(path.read_text(encoding="utf-8")) or {}
    items = raw.get("service_domains", raw if isinstance(raw, list) else [])
    domains: List[LalKitabServiceDomain] = []
    for item in items:
        if not isinstance(item, dict) or not item.get("id"):
            continue
        caps = tuple(str(c) for c in item.get("capabilities", ()))
        domains.append(
            LalKitabServiceDomain(
                domain_id=str(item["id"]),
                name=str(item.get("name", item["id"])),
                capabilities=caps,
                description=str(item.get("description", "")),
                metadata={k: v for k, v in item.items() if k not in {"id", "name", "capabilities", "description"}},
            )
        )
    return domains


def build_lalkitab_scenario_graph(domains: Iterable[LalKitabServiceDomain]) -> Dict[str, Any]:
    """Emit a deterministic G_what/G_how scenario graph map for LK-SD-* domains."""
    nodes: Dict[str, Dict[str, Any]] = {}
    edges: List[Dict[str, str]] = []
    for sd in domains:
        nodes[sd.domain_id] = {
            "id": sd.domain_id,
            "type": "ServiceDomain",
            "standard": "LAL_KITAB",
            "name": sd.name,
            "description": sd.description,
        }
        for cap_id in sd.capabilities:
            nodes.setdefault(cap_id, {"id": cap_id, "type": "Requirement", "standard": "LAL_KITAB"})
            edges.append({"source": sd.domain_id, "target": cap_id, "relation": "EXPOSES"})
    return {"nodes": nodes, "edges": edges}
