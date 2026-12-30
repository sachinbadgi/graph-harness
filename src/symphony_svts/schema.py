"""Layer 2: Pydantic v2 domain schemas for requirements specifications."""

from pathlib import Path
import re
from typing import Any, Dict, List, Literal, Optional, Tuple
from pydantic import BaseModel, Field, field_validator
import yaml

# At least one key from each tuple must be truthy on non-deferred nodes of that type.
REQUIRED_NODE_FIELDS: Dict[str, Tuple[str, ...]] = {
    "Endpoint": ("endpoint",),
    "ApiEndpointState": ("endpoint",),
    "ExternalService": ("intercept_url", "url"),
    "AsyncQueueState": ("poll_endpoint",),
}
_HTTP_METHODS = {"get", "post", "put", "patch", "delete", "head", "options"}


def _flatten_properties(node: Dict[str, Any]) -> Dict[str, Any]:
    """Merge nested ``properties`` dict into top-level keys (top-level wins)."""
    props = node.get("properties")
    return {**props, **{k: v for k, v in node.items() if k != "properties"}} if isinstance(props, dict) else node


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


class BindingModel(BaseModel):
    """Many-to-many binding connecting a What requirement/rule to How execution targets."""

    what_id: str
    how_targets: List[str]
    channel: Literal["ui", "api", "hybrid", "code"] = "api"
    policy: Literal["any_how", "all_variants"] = "any_how"
    invariant: Optional[Dict[str, Any]] = None
    inputs: Optional[Dict[str, Any]] = None
    when_id: Optional[str] = None
    effective_window: Optional[List[str]] = None


class DomainSpec(BaseModel):
    """Complete requirements specification model."""

    domain: str
    base_url: str = "http://localhost:3000"
    reset_endpoint: Optional[str] = None
    nodes: List[Dict[str, Any]]
    edges: List[Dict[str, Any]]
    bindings: List[BindingModel] = Field(default_factory=list)
    edge_costs: Optional[Dict[str, float]] = None
    sod_config: Optional[Dict[str, Any]] = None
    lifecycle: Optional[Dict[str, Any]] = None
    max_skeletons: Optional[int] = None
    plugins: List[str] = Field(default_factory=list)
    params: Dict[str, Any] = Field(default_factory=dict)
    temporal_baselines: Optional[Dict[str, Dict[str, Any]]] = None

    @field_validator("nodes", mode="before")
    @classmethod
    def _flatten_nodes(cls, nodes: Any) -> List[Dict[str, Any]]:
        flat = [_flatten_properties(n) for n in (nodes or [])]
        for n in flat:
            if n.get("mastery") == "external" and not (n.get("seed_endpoint") or n.get("external_service") or n.get("intercept_url")):
                raise ValueError(f"Node {n.get('id')!r} with mastery='external' requires seed_endpoint, external_service, or intercept_url")
            if "method" in n and str(n["method"]).lower() not in _HTTP_METHODS:
                raise ValueError(f"Node {n.get('id')!r} has invalid HTTP method {n['method']!r}")
        return flat

    @field_validator("edges", mode="before")
    @classmethod
    def _validate_edges(cls, edges: Any) -> List[Dict[str, Any]]:
        return [EdgeModel.model_validate(e).model_dump(exclude_none=True) for e in (edges or [])]


_CONFLICT_KEYS = ("type", "route", "role", "endpoint", "method")


def merge_specs(*specs: DomainSpec, domain: str = "Domain", strict: bool = False) -> DomainSpec:
    """Composes multiple DomainSpecs by node id, preserving anchor refs and checking conflicts."""
    nodes_by_id: Dict[str, Dict[str, Any]] = {}
    edges: List[Dict[str, Any]] = []
    bindings: List[BindingModel] = []
    conflicts: List[str] = []
    base_url = "http://localhost:3000"
    reset_endpoint: Optional[str] = None
    sod_config: Optional[Dict[str, Any]] = None
    lifecycle: Optional[Dict[str, Any]] = None
    max_skeletons: Optional[int] = None
    edge_costs: Dict[str, float] = {}
    plugins: List[str] = []; params: Dict[str, Any] = {}
    temporal_baselines: Dict[str, Dict[str, Any]] = {}
    for spec in specs:
        if "base_url" in spec.model_fields_set and spec.base_url: base_url = spec.base_url
        reset_endpoint, sod_config, lifecycle = spec.reset_endpoint or reset_endpoint, spec.sod_config or sod_config, spec.lifecycle or lifecycle
        if spec.max_skeletons is not None: max_skeletons = spec.max_skeletons
        if spec.edge_costs: edge_costs.update(spec.edge_costs)
        if spec.params: params.update(spec.params)
        if spec.temporal_baselines: temporal_baselines.update(spec.temporal_baselines)
        plugins.extend(p for p in spec.plugins if p not in plugins); bindings.extend(spec.bindings)
        for n in spec.nodes:
            nid, existing = n["id"], nodes_by_id.get(n["id"])
            if existing is None: nodes_by_id[nid] = dict(n)
            elif set(n.keys()) <= {"id", "properties"}: continue
            else:
                conflicts.extend(f"Node '{nid}' conflict on '{k}': {existing[k]!r} vs {n[k]!r}" for k in _CONFLICT_KEYS if k in existing and k in n and existing[k] != n[k])
                nodes_by_id[nid] = {**existing, **n}
        edges.extend(spec.edges)
    if strict and conflicts: raise ValueError("; ".join(conflicts))
    return DomainSpec(domain=domain, base_url=base_url, reset_endpoint=reset_endpoint, sod_config=sod_config, lifecycle=lifecycle, max_skeletons=max_skeletons, edge_costs=edge_costs or None, plugins=plugins, params=params, temporal_baselines=temporal_baselines or None, nodes=list(nodes_by_id.values()), edges=edges, bindings=bindings)


def validate_nodes(nodes: List[Dict[str, Any]]) -> None:
    """Checks that merged nodes satisfy REQUIRED_NODE_FIELDS for their type."""
    for n in nodes:
        if (req := REQUIRED_NODE_FIELDS.get(n.get("type", ""))) and not n.get("deferred") and not any(n.get(k) for k in req):
            raise ValueError(f"Node {n.get('id')!r} ({n.get('type')}) requires one of {req}")


def read_yaml(path: str | Path) -> Dict[str, Any]:
    """Loads a YAML file into a dict (empty dict if null/empty)."""
    return yaml.safe_load(Path(path).read_text(encoding="utf-8")) or {}

def write_spec_yaml(spec: "DomainSpec", path: str | Path) -> Path:
    """Writes a DomainSpec to YAML with parent directory creation."""
    t = Path(path); t.parent.mkdir(parents=True, exist_ok=True)
    t.write_text(yaml.safe_dump(spec.model_dump(exclude_none=True), sort_keys=False), encoding="utf-8"); return t

def normalize_rules(spec: DomainSpec, force: bool = False) -> DomainSpec:
    """Normalizes declarative Rule(field, op, on_fail) nodes into constraint + oracle."""
    _OP_KEY = {">=": "min", "<=": "max", "boundary": "boundary", "in": "enum", "non_empty": "non_empty", "iso_date": "iso_date", "bool": "bool"}
    for n in spec.nodes:
        if n.get("field") and n.get("op") in _OP_KEY and (force or not n.get("constraint")):
            k = _OP_KEY[n["op"]]; val = n.get("allowed", []) if k == "enum" else (n.get("default", "") if k in ("non_empty", "iso_date", "bool") else float(spec.params.get(n.get("param") or f"{n['field']}_{k}", 0.0)))
            n["constraint"] = {"field": n["field"], k: val, **({"invalid": n["invalid"]} if "invalid" in n else {})}
        if n.get("on_fail") and (force or not n.get("oracle")): n["oracle"] = n["on_fail"]
    return spec


def load_spec(spec_path: str, domain: str = "Domain", strict: bool = False) -> DomainSpec:
    """Loads a single YAML spec file or merges a directory of YAML specs."""
    p = Path(spec_path)
    spec = normalize_rules(load_spec_directory(str(p), domain=domain, strict=strict) if p.is_dir() else DomainSpec(**read_yaml(p)))
    if any(n.get("profile") for n in spec.nodes) or (spec.lifecycle or {}).get("uses"):
        from symphony_svts.profiles import expand_how_profiles, expand_when_lifecycle
        spec = expand_when_lifecycle(expand_how_profiles(spec))
    validate_nodes(spec.nodes); return spec


def load_spec_directory(directory: str, domain: str = "Domain", pattern: str = "**/*.yaml", strict: bool = False) -> DomainSpec:
    """Aggregates modular YAML specification files from a directory (supports glob patterns)."""
    specs = [DomainSpec(**{"domain": domain, **read_yaml(p)}) for p in sorted(Path(directory).glob(pattern))]
    return merge_specs(*specs, domain=domain, strict=strict)


def detect_openapi_drift(spec: DomainSpec, openapi: Dict[str, Any]) -> Dict[str, Any]:
    """Compares spec Endpoint/ApiEndpointState nodes and edge-bound endpoints against OpenAPI paths."""
    paths: Dict[str, Dict[str, Any]] = openapi.get("paths", {})
    items = [n for n in spec.nodes if n.get("type") in ("Endpoint", "ApiEndpointState", "BatchJobState")] + [e for e in spec.edges if e.get("endpoint")]
    pairs = list(dict.fromkeys((it["endpoint"], str(it.get("method", "get" if "type" in it else "post")).lower()) for it in items if not it.get("deferred") and it.get("endpoint")))
    missing = list(dict.fromkeys(ep for ep, _ in pairs if ep not in paths))
    mismatches = [{"endpoint": ep, "expected": m, "available": sorted(k.lower() for k in paths[ep])} for ep, m in pairs if ep in paths and m not in {k.lower() for k in paths[ep]}]
    eps = {ep for ep, _ in pairs}
    undoc = sorted(p for p in paths if not any(re.fullmatch(re.sub(r"\{[^}]+\}", "[^/]+", p), ep) for ep in eps))
    return {"has_drift": bool(missing or mismatches), "missing_paths": missing, "method_mismatches": mismatches, "undocumented_paths": undoc}
