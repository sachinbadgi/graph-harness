"""Layer 2: Pydantic v2 domain schemas for requirements specifications."""

from pathlib import Path
from typing import Any, Dict, List, Optional
from pydantic import BaseModel, Field
import yaml


class NodeModel(BaseModel):
    """Represents a vertex in the requirements knowledge graph."""

    id: str
    type: str = "ViewState"
    properties: Dict[str, Any] = Field(default_factory=dict)

    model_config = {"extra": "allow"}


class EdgeModel(BaseModel):
    """Represents a directed transition or relational constraint."""

    source: str
    target: str
    relation: str = "TRANSITIONS_TO"
    constraints: Dict[str, Any] = Field(default_factory=dict)
    invariant: Optional[Dict[str, Any]] = None

    model_config = {"extra": "allow"}


class DomainSpec(BaseModel):
    """Complete requirements specification model."""

    domain: str
    base_url: str = "http://localhost:3000"
    nodes: List[Dict[str, Any]]
    edges: List[Dict[str, Any]]


def load_spec_directory(directory: str, domain: str = "Domain") -> DomainSpec:
    """Aggregates modular YAML specification files from a directory."""
    nodes, edges = [], []
    for p in sorted(Path(directory).glob("*.yaml")):
        data = yaml.safe_load(p.read_text(encoding="utf-8")) or {}
        nodes.extend(data.get("nodes", []))
        edges.extend(data.get("edges", []))
    return DomainSpec(domain=domain, nodes=nodes, edges=edges)
