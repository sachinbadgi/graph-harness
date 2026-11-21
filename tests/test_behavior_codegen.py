"""Tests verifying the Behavior Registry generates executable Playwright statements."""

from symphony_svts.behavior import get_node_behavior, get_relation_behavior
from symphony_svts.codegen import render_skeleton_test
from symphony_svts.solver import TopologyPattern, TopologySkeleton


def test_behavior_codegen_renders_aria_snapshot():
    """Verify ViewState node with aria_snapshot renders expect(...).to_match_aria_snapshot."""
    node = {
        "id": "page_home",
        "type": "ViewState",
        "route": "/",
        "aria_snapshot": '- heading "Catalog" [level=1]',
    }
    code = get_node_behavior(node)
    assert 'page.goto("/")' in code
    assert 'expect(page.locator("body")).to_match_aria_snapshot' in code
    assert '- heading "Catalog" [level=1]' in code


def test_behavior_codegen_renders_api_request():
    """Verify Endpoint node renders page.request call."""
    node = {
        "id": "api_health",
        "type": "Endpoint",
        "endpoint": "/api/health",
        "method": "get",
    }
    code = get_node_behavior(node)
    assert 'response = page.request.get("/api/health")' in code
    assert "expect(response).to_be_ok()" in code


def test_behavior_codegen_renders_security_barrier():
    """Verify BLOCKED_BY relation renders invariant assertions."""
    edge = {
        "relation": "BLOCKED_BY",
        "invariant": {
            "expect_url": "/admin",
            "expect_text": "Access Denied",
        },
    }
    code = get_relation_behavior(edge)
    assert 'expect(page).to_have_url("/admin")' in code
    assert 'expect(page.locator("body")).to_contain_text("Access Denied")' in code
