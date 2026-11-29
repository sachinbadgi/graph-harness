"""BIAN OpenAPI 3.x Parser & Scenario Topology Builder Tests.

Tests parsing of official BIAN OAS3 specifications and converting them into
SYMPHONY-SVTS DomainSpec Knowledge Graph structures.
"""

from pathlib import Path
import pytest

from symphony_svts.finance.bian import (
    BianServiceDomain,
    BianOperation,
    parse_bian_openapi,
    build_bian_scenario_graph,
)
from symphony_svts.schema import DomainSpec

STANDARDS_DIR = Path(__file__).parent.parent / "standards" / "bian"
ALLOCATION_YAML = STANDARDS_DIR / "CollateralAllocationManagement.yaml"


def test_parse_official_bian_openapi_spec():
    """Verify parsing of official BIAN CollateralAllocationManagement.yaml."""
    assert ALLOCATION_YAML.exists(), f"BIAN artifact missing: {ALLOCATION_YAML}"

    domain = parse_bian_openapi(ALLOCATION_YAML)

    assert isinstance(domain, BianServiceDomain)
    assert domain.name == "Collateral Allocation Management"
    assert "allocation of party owned assets" in domain.description.lower()
    assert domain.version == "13.0.0"

    # Operations extraction
    op_ids = {op.operation_id for op in domain.operations}
    assert "Update" in op_ids
    assert "Retrieve" in op_ids

    # Find Update operation
    update_op = next(op for op in domain.operations if op.operation_id == "Update")
    assert update_op.http_method == "PUT"
    assert "CollateralAllocationManagement" in update_op.path
    assert update_op.control_record == "CollateralAssetAllocation"


def test_bian_service_to_symphony_domain_spec():
    """Verify BIAN service domain operations convert into a valid SYMPHONY-SVTS DomainSpec."""
    domain = parse_bian_openapi(ALLOCATION_YAML)
    spec = domain.to_symphony_spec()

    assert isinstance(spec, DomainSpec)
    assert spec.domain == "Collateral Allocation Management"

    # Should contain Service Domain root node and Control Record nodes
    node_ids = {n["id"] for n in spec.nodes}
    assert "CollateralAllocationManagement" in node_ids
    assert "CR_CollateralAssetAllocation" in node_ids

    # Should contain operation edges (Update, Retrieve)
    relations = {e["relation"] for e in spec.edges}
    assert "UPDATE" in relations or "RETRIEVE" in relations


def test_bian_multi_service_scenario_graph():
    """Verify composing multiple BIAN service domains into an end-to-end scenario DAG."""
    # Scenario: Corporate Loan requests Collateral Allocation, which queries Asset Administration
    scenario_edges = [
        ("CorporateLoan", "CollateralAllocationManagement", "REQUESTS_ALLOCATION"),
        ("CollateralAllocationManagement", "CollateralAssetAdministration", "EVALUATES_VALUATION"),
    ]
    
    spec = build_bian_scenario_graph(
        scenario_name="Commercial_Loan_Collateral_Pledge",
        service_domains=[
            "CorporateLoan",
            "CollateralAllocationManagement",
            "CollateralAssetAdministration",
        ],
        scenario_interactions=scenario_edges,
    )

    assert spec.domain == "Commercial_Loan_Collateral_Pledge"
    assert len(spec.nodes) == 3
    assert len(spec.edges) == 2

    edge_map = {(e["source"], e["target"]): e["relation"] for e in spec.edges}
    assert edge_map[("CorporateLoan", "CollateralAllocationManagement")] == "REQUESTS_ALLOCATION"
    assert edge_map[("CollateralAllocationManagement", "CollateralAssetAdministration")] == "EVALUATES_VALUATION"


def test_bian_emits_endpoints_cardinality_and_merges_with_ui_overlay():
    """BIAN specs emit Endpoint nodes with 1:N/1:1 cardinality and merge cleanly with UI overlay specs."""
    from symphony_svts.schema import merge_specs

    loan_spec = parse_bian_openapi(STANDARDS_DIR / "CorporateLoan.yaml").to_symphony_spec()
    endpoints = {n["id"]: n for n in loan_spec.nodes if n["type"] == "Endpoint"}
    assert "CorporateLoan_Initiate" in endpoints
    assert endpoints["CorporateLoan_Initiate"]["cardinality"] == "1:1"
    assert endpoints["CorporateLoan_ExecuteWithdrawal"]["cardinality"] == "1:N"

    ui_overlay = DomainSpec(
        domain="UI_Overlay",
        nodes=[{"id": "MakerDashboardScreen", "type": "ViewState", "route": "/dashboard"}],
        edges=[],
    )
    merged = merge_specs(loan_spec, ui_overlay, domain="ComposedLending")
    merged_ids = {n["id"] for n in merged.nodes}
    assert "CorporateLoan_Initiate" in merged_ids
    assert "MakerDashboardScreen" in merged_ids
