"""Layer 2: Pydantic v2 domain schemas for requirements specifications."""

from pathlib import Path
from typing import Any, Dict, List, Optional
from pydantic import BaseModel, Field, field_validator
import yaml


def _flatten_properties(node: Dict[str, Any]) -> Dict[str, Any]:
    """Merge nested ``properties`` dict into top-level keys (top-level wins)."""
    props = node.get("properties")
    if isinstance(props, dict):
        return {**props, **{k: v for k, v in node.items() if k != "properties"}}
    return node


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
    reset_endpoint: Optional[str] = None
    nodes: List[Dict[str, Any]]
    edges: List[Dict[str, Any]]

    @field_validator("nodes", mode="before")
    @classmethod
    def _flatten_nodes(cls, nodes: Any) -> List[Dict[str, Any]]:
        return [_flatten_properties(n) for n in (nodes or [])]

    @field_validator("edges", mode="before")
    @classmethod
    def _validate_edges(cls, edges: Any) -> List[Dict[str, Any]]:
        return [EdgeModel.model_validate(e).model_dump(exclude_none=True) for e in (edges or [])]


def merge_specs(*specs: DomainSpec, domain: str = "Domain") -> DomainSpec:
    """Composes multiple DomainSpecs (e.g. BIAN/CDM/ACTUS + UI overlay) by node id."""
    nodes_by_id: Dict[str, Dict[str, Any]] = {}
    edges: List[Dict[str, Any]] = []
    base_url = "http://localhost:3000"
    for spec in specs:
        base_url = spec.base_url or base_url
        for n in spec.nodes:
            nodes_by_id[n["id"]] = {**nodes_by_id.get(n["id"], {}), **n}
        edges.extend(spec.edges)
    return DomainSpec(domain=domain, base_url=base_url, nodes=list(nodes_by_id.values()), edges=edges)


def load_spec_directory(directory: str, domain: str = "Domain") -> DomainSpec:
    """Aggregates modular YAML specification files from a directory."""
    specs = [
        DomainSpec(domain=domain, **(yaml.safe_load(p.read_text(encoding="utf-8")) or {}))
        for p in sorted(Path(directory).glob("*.yaml"))
    ]
    return merge_specs(*specs, domain=domain)
