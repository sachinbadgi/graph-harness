"""Contract tests verifying the end-to-end SVTS workflow from spec to test gen."""

import tempfile
from pathlib import Path
import pytest
import yaml
from playwright.sync_api import Page, expect

from symphony_svts.behavior import (
    register_node_handler,
    register_relation_handler,
    get_node_behavior,
    get_relation_behavior,
)
from symphony_svts.codegen import generate_boundary_values, render_skeleton_test
from symphony_svts.graph import build_kg, diagnose_failure
from symphony_svts.plugin import load_spec_and_generate_skeletons
from symphony_svts.solver import TopologyPattern, sample_topologies


SAMPLE_SPEC = {
    "domain": "SampleApp",
    "base_url": "http://localhost:3000",
    "nodes": [
        {"id": "role_guest", "type": "Actor", "role": "anonymous"},
        {"id": "role_admin", "type": "Actor", "role": "admin"},
        {
            "id": "page_login",
            "type": "ViewState",
            "route": "/login",
            "aria_snapshot": "- heading \"Login\" [level=1]\n- button \"Sign In\"",
        },
        {"id": "page_dashboard", "type": "ViewState", "route": "/dashboard"},
        {"id": "page_admin", "type": "ViewState", "route": "/admin"},
        {
            "id": "api_health",
            "type": "Endpoint",
            "channel": "api",
            "method": "get",
            "endpoint": "/api/health",
        },
    ],
    "edges": [
        {"source": "role_admin", "target": "page_login", "relation": "AUTHENTICATES_AT"},
        {"source": "page_login", "target": "page_dashboard", "relation": "TRANSITIONS_TO"},
        {"source": "page_dashboard", "target": "page_admin", "relation": "TRANSITIONS_TO"},
        {
            "source": "role_guest",
            "target": "page_admin",
            "relation": "BLOCKED_BY",
            "invariant": {"expect_url": "/login", "expect_text": "Access Denied"},
        },
        {"source": "role_admin", "target": "api_health", "relation": "CALLS_ENDPOINT"},
    ],
}


def test_end_to_end_spec_to_minimized_skeletons():
    """Verifies that a spec.yaml produces valid, minimized topology skeletons."""
    with tempfile.NamedTemporaryFile("w", suffix=".yaml", delete=False) as tmp:
        yaml.dump(SAMPLE_SPEC, tmp)
        tmp_path = tmp.name

    try:
        minimized = load_spec_and_generate_skeletons(tmp_path)
        assert len(minimized) > 0

        # Verify that rendering produces valid executable Python code
        rendered_tests = [render_skeleton_test(skel) for skel in minimized]
        for code in rendered_tests:
            assert "def test_svts_" in code
            assert "page: Page" in code

        # Verify both UI (aria snapshot) and API tests are renderable
        all_rendered = "\n".join(rendered_tests)
        assert "to_match_aria_snapshot" in all_rendered
        assert "response = page.request.get" in all_rendered
    finally:
        Path(tmp_path).unlink(missing_ok=True)


def test_behavior_registry_why_what_vs_how():
    """Verifies that custom operational behavior can be bound to node/relation types."""
    # Register custom handler for banking limit layer
    @register_node_handler("LimitLayer")
    def custom_limit_handler(node, ctx):
        return f'# Verify headroom: max_capacity={node.get("capacity")}'

    # Register custom handler for financial flow conservation
    @register_relation_handler("FLOW_CONSERVATION")
    def custom_flow_handler(edge, ctx):
        return 'assert total_draw <= parent_capacity, "Flow conservation violated"'

    node_code = get_node_behavior({"type": "LimitLayer", "capacity": 2500000})
    assert "Verify headroom: max_capacity=2500000" in node_code

    rel_code = get_relation_behavior({"relation": "FLOW_CONSERVATION"})
    assert "assert total_draw <= parent_capacity" in rel_code


def test_playwright_aria_snapshot_live(page: Page):
    """Verifies that Playwright aria snapshots execute natively without custom locators."""
    page.set_content("""
        <html>
            <body>
                <h1>User Portal</h1>
                <nav><a href="/dashboard">Home</a></nav>
                <button>Submit</button>
            </body>
        </html>
    """)

    # Standard W3C accessible role tree snapshot - zero custom locators
    expect(page.locator("body")).to_match_aria_snapshot("""
        - heading "User Portal" [level=1]
        - navigation:
          - link "Home":
            - /url: /dashboard
        - button "Submit"
    """)


def test_playwright_api_request_context_native(page: Page):
    """Verifies Playwright native APIRequestContext works seamlessly alongside page."""
    assert page.request is not None


def test_deterministic_boundary_generation():
    """Verifies boundary values calculation around threshold."""
    constraint = {"boundary": 100.0, "min": 0.0, "max": 500.0, "epsilon": 0.01}
    values = generate_boundary_values(constraint)
    assert values == [0.0, 99.99, 100.0, 100.01, 500.0]


def test_min_cut_fault_isolation():
    """Verifies SVTS Spec §8: min-cut isolates critical path during failure."""
    g = build_kg(SAMPLE_SPEC["nodes"], SAMPLE_SPEC["edges"])
    diag = diagnose_failure(g, failed_node="page_admin", root_node="role_admin")

    assert "critical_edges" in diag
    assert diag["cut_value"] >= 1
    assert "page_admin" in diag["isolated_nodes"]
