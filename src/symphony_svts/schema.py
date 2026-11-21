"""Layer 2: Pydantic v2 domain schemas for requirements specifications."""

from typing import Any, Dict, List, Optional
from pydantic import BaseModel, Field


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
