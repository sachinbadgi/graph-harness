"""BIAN OpenAPI 3.x Parser & Scenario Topology Builder.

Parses official BIAN OpenAPI specifications into strongly-typed Service Domain models
and transforms them into SYMPHONY-SVTS DomainSpec Knowledge Graph structures.
"""

from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple, Union
import yaml

from symphony_svts.schema import DomainSpec, EdgeModel, NodeModel, merge_specs


_ACTION_TERMS = (
    "Initiate",
    "Create",
    "Activate",
    "Register",
    "Evaluate",
    "Provide",
    "Authorize",
    "Request",
    "Update",
    "Exchange",
    "Control",
    "Execute",
    "Retrieve",
    "Notify",
    "Capture",
    "Grant",
    "Feedback",
)


def _extract_action_term(operation_id: str, summary: str) -> Optional[str]:
    """Extract canonical BIAN action term from operationId or summary."""
    op_lower = operation_id.lower()
    for term in _ACTION_TERMS:
        if op_lower.startswith(term.lower()):
            return term
    words = {w.strip(".,:;()").lower() for w in summary.split()}
    for term in _ACTION_TERMS:
        if term.lower() in words:
            return term
    return None


@dataclass(frozen=True)
class BianOperation:
    """A single service operation within a BIAN Service Domain."""
    operation_id: str
    http_method: str
    path: str
    summary: str
    control_record: Optional[str] = None
    behavior_qualifier: Optional[str] = None
    expect_status: int = 200
    action_term: Optional[str] = None
    error_statuses: Tuple[int, ...] = ()


@dataclass
class BianServiceDomain:
    """Representation of an ingested BIAN Service Domain."""
    name: str
    description: str
    version: str
    operations: List[BianOperation] = field(default_factory=list)
    raw_spec: Dict[str, Any] = field(default_factory=dict)

    def to_dual_specs(self) -> Tuple[DomainSpec, DomainSpec]:
        """Export BIAN service domain as decoupled (what_spec, how_spec) DomainSpecs."""
        sid = "".join(c for c in self.name if c.isalnum())
        what_nodes: List[NodeModel] = [NodeModel(id=sid, type="ServiceDomain", description=self.description, version=self.version)]
        how_nodes: List[NodeModel] = [NodeModel(id=f"{sid}_Session", type="AuthSessionState")]
        what_edges: List[EdgeModel] = []
        how_edges: List[EdgeModel] = []
        seen_crs, ep_ids = set(), []

        for op in self.operations:
            cr_name = op.control_record or "ControlRecord"
            cr_id = f"{sid}_CR_{cr_name}"
            if cr_id not in seen_crs:
                what_nodes.append(NodeModel(id=cr_id, type="ControlRecord", name=cr_name, service_domain=sid))
                seen_crs.add(cr_id)
                what_edges.append(EdgeModel(source=sid, target=cr_id, relation="HAS_CONTROL_RECORD"))

            op_rel, ep_id = op.operation_id.upper(), f"{sid}_{op.operation_id}"
            ep_ids.append(ep_id)
            ep_extra = {"cardinality": "1:N", "min_items": 0} if op.behavior_qualifier else {"cardinality": "1:1", "min_items": 1, "max_items": 1}
            how_nodes.append(NodeModel(id=ep_id, type="Endpoint", method=op.http_method.lower(), endpoint=op.path, expect_status=op.expect_status, **ep_extra))
            what_edges.append(EdgeModel(source=sid, target=cr_id, relation=op_rel, method=op.http_method, path=op.path))
            how_edges.append(EdgeModel(source=cr_id, target=ep_id, relation=op_rel, edge_type="ApiCallEdge", **ep_extra))
            how_edges.append(EdgeModel(source=f"{sid}_Session", target=ep_id, relation="CALLS_API", edge_type="ApiCallEdge"))

        bindings = [{"what_id": sid, "how_targets": ep_ids, "channel": "api", "policy": "all_variants"}] if ep_ids else []
        return DomainSpec(domain=f"{self.name}_What", nodes=[n.model_dump() for n in what_nodes], edges=[e.model_dump() for e in what_edges], bindings=bindings), DomainSpec(domain=f"{self.name}_How", nodes=[n.model_dump() for n in how_nodes], edges=[e.model_dump() for e in how_edges])

    def to_symphony_spec(self) -> DomainSpec:
        """Convert BIAN service domain operations and CRs into a SYMPHONY-SVTS DomainSpec."""
        return merge_specs(*self.to_dual_specs(), domain=self.name)


def parse_bian_openapi(spec_path: Union[str, Path]) -> BianServiceDomain:
    """Parse a BIAN OpenAPI 3.x YAML specification."""
    path = Path(spec_path)
    if not path.exists():
        raise FileNotFoundError(f"BIAN OpenAPI spec not found: {path}")

    with open(path, "r", encoding="utf-8") as f:
        data = yaml.safe_load(f) or {}

    info = data.get("info", {})
    name = info.get("title", path.stem)
    description = info.get("description", "")
    version = str(info.get("version", "1.0.0"))

    operations: List[BianOperation] = []
    paths = data.get("paths", {})

    for route, methods in paths.items():
        if not isinstance(methods, dict):
            continue
        for http_method, details in methods.items():
            if not isinstance(details, dict):
                continue

            op_id = details.get("operationId", f"{http_method.upper()}_{route}")
            summary = details.get("summary", "")
            tags = details.get("tags", [])

            cr_name: Optional[str] = None
            bq_name: Optional[str] = None

            for tag in tags:
                if isinstance(tag, str):
                    if tag.startswith("CR - "):
                        cr_name = tag[5:].strip()
                    elif tag.startswith("BQ - "):
                        bq_name = tag[5:].strip()
                    elif not cr_name:
                        cr_name = tag.strip()

            responses = details.get("responses", {})
            codes = [int(c) for c in responses if str(c).isdigit() and 200 <= int(c) < 400]
            error_codes = tuple(sorted(int(c) for c in responses if str(c).isdigit() and 400 <= int(c) < 600))
            operations.append(
                BianOperation(
                    operation_id=op_id,
                    http_method=http_method.upper(),
                    path=route,
                    summary=summary,
                    control_record=cr_name,
                    behavior_qualifier=bq_name,
                    expect_status=codes[0] if codes else 200,
                    action_term=_extract_action_term(op_id, summary),
                    error_statuses=error_codes,
                )
            )

    return BianServiceDomain(
        name=name,
        description=description,
        version=version,
        operations=operations,
        raw_spec=data,
    )


def build_bian_scenario_graph(
    scenario_name: str,
    service_domains: List[str],
    scenario_interactions: List[Tuple[str, str, str]],
) -> DomainSpec:
    """Build a SYMPHONY-SVTS DomainSpec representing a cross-domain BIAN Business Scenario."""
    nodes = [
        NodeModel(id=domain, type="ServiceDomain", name=domain)
        for domain in service_domains
    ]
    edges = [
        EdgeModel(source=source, target=target, relation=relation)
        for source, target, relation in scenario_interactions
    ]
    return DomainSpec(
        domain=scenario_name,
        nodes=[n.model_dump() for n in nodes],
        edges=[e.model_dump() for e in edges],
    )
