"""Tests for Phase 6: --story delta filter, deferred API route mocking, and OpenAPI drift detection."""

from pathlib import Path
from symphony_svts.behavior import get_node_behavior
from symphony_svts.plugin import filter_skeletons_by_story, load_spec_and_generate_skeletons
from symphony_svts.schema import DomainSpec
from symphony_svts.tooling.drift import detect_openapi_drift


def test_deferred_endpoint_emits_playwright_route_mock():
    code = get_node_behavior(
        {"id": "FutureApi", "type": "Endpoint", "endpoint": "**/api/v2/loans", "deferred": True, "response": {"ok": True}}
    )
    assert "page.route(" in code
    assert "**/api/v2/loans" in code
    assert "page.request" not in code


def test_filter_skeletons_by_story_keeps_only_story_edges(tmp_path: Path):
    full_spec = tmp_path / "full.yaml"
    full_spec.write_text(
        "domain: Full\n"
        "nodes:\n"
        "  - {id: A, type: ViewState, route: /a}\n"
        "  - {id: B, type: ViewState, route: /b}\n"
        "  - {id: C, type: ViewState, route: /c}\n"
        "edges:\n"
        "  - {source: A, target: B}\n"
        "  - {source: B, target: C}\n",
        encoding="utf-8",
    )
    story = tmp_path / "US-102.yaml"
    story.write_text(
        "domain: US102\nnodes: []\nedges:\n  - {source: B, target: C}\n",
        encoding="utf-8",
    )
    skeletons = load_spec_and_generate_skeletons(str(full_spec))
    filtered = filter_skeletons_by_story(skeletons, str(story))
    assert filtered
    assert all(("B", "C") in s.edges for s in filtered)


def test_detect_openapi_drift_flags_missing_and_mismatched_endpoints():
    spec = DomainSpec(
        domain="Lending",
        nodes=[
            {"id": "CreateLoan", "type": "Endpoint", "endpoint": "/loans", "method": "post"},
            {"id": "GetLoan", "type": "Endpoint", "endpoint": "/loans/1", "method": "delete"},
            {"id": "GhostApi", "type": "Endpoint", "endpoint": "/missing", "method": "get"},
        ],
        edges=[],
    )
    openapi = {
        "paths": {
            "/loans": {"post": {}},
            "/loans/1": {"get": {}},
            "/health": {"get": {}},
        }
    }
    drift = detect_openapi_drift(spec, openapi)
    assert drift["has_drift"] is True
    assert drift["missing_paths"] == ["/missing"]
    assert drift["method_mismatches"] == [{"endpoint": "/loans/1", "expected": "delete", "available": ["get"]}]
    assert drift["undocumented_paths"] == ["/health"]


def test_detect_openapi_drift_includes_edge_bound_endpoints_and_deduplicates():
    spec = DomainSpec(
        domain="Lending",
        nodes=[
            {"id": "A", "type": "Endpoint", "endpoint": "/api/state", "method": "get"},
            {"id": "B", "type": "Endpoint", "endpoint": "/missing", "method": "post"},
            {"id": "C", "type": "Endpoint", "endpoint": "/missing", "method": "post"},
        ],
        edges=[
            {"source": "A", "target": "B", "endpoint": "/loan/repay"},
        ],
    )
    openapi = {"paths": {"/api/state": {"get": {}}, "/loan/repay": {"post": {}}}}
    drift = detect_openapi_drift(spec, openapi)
    assert drift["missing_paths"] == ["/missing"]
    assert drift["undocumented_paths"] == []


def test_detect_openapi_drift_covers_api_endpoint_state():
    spec = DomainSpec(
        domain="Shop",
        nodes=[{"id": "ApiState", "type": "ApiEndpointState", "endpoint": "/cart/add", "method": "post"}],
        edges=[],
    )
    drift = detect_openapi_drift(spec, {"paths": {"/health": {"get": {}}}})
    assert drift["has_drift"] is True
    assert drift["missing_paths"] == ["/cart/add"]
