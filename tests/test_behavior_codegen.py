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
    assert '- heading \\"Catalog\\" [level=1]' in code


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


def test_behavior_registry_isolation_and_typed_context():
    from symphony_svts.behavior import BehaviorRegistry, RenderContext

    reg1 = BehaviorRegistry.default().fork()
    reg2 = BehaviorRegistry.default().fork()
    reg1.register_node("CustomState")(lambda n, c: "pass  # reg1")

    assert "CustomState" in reg1.node_handlers
    assert "CustomState" not in reg2.node_handlers

    ctx = RenderContext(roles={"ADMIN": {"id": "ADMIN"}})
    assert ctx.actor == "page"
    assert ctx.pop_edge_actor() is None


def test_build_step_ir_returns_typed_steps():
    from symphony_svts.codegen import StepIR, build_step_ir
    from symphony_svts.solver import TopologyPattern, TopologySkeleton

    skel = TopologySkeleton(
        TopologyPattern.ONE_P, "s", ["A", "B"], {("A", "B")}, {"target": "B"},
        step_nodes=[{"id": "A", "type": "Role", "role": "USER"}, {"id": "B", "type": "Endpoint", "endpoint": "/items", "method": "get"}],
        step_edges=[{"source": "A", "target": "B"}],
    )
    ir = build_step_ir(skel)
    assert all(isinstance(s, StepIR) for s in ir)
    assert ir[-1].node_id == "B"


def test_render_skeleton_test_forwards_registry_and_targeted_invariants():
    from symphony_svts.behavior import BehaviorRegistry
    from symphony_svts.codegen import build_step_ir, render_skeleton_test
    from symphony_svts.solver import TopologyPattern, TopologySkeleton

    reg = BehaviorRegistry.default().fork()
    reg.register_node("CustomStep")(lambda n, c: f"assert True  # {n['id']}")
    skel = TopologySkeleton(
        TopologyPattern.TWO_P, "multi", ["A", "B"], {("A", "B")},
        {"target": "B", "merged_invariants": [{"target": "A", "expect_status": 201}]},
        step_nodes=[{"id": "A", "type": "ApiEndpointState", "endpoint": "/a", "method": "post"}, {"id": "B", "type": "CustomStep"}],
        step_edges=[{"source": "A", "target": "B"}],
    )
    ir = build_step_ir(skel, registry=reg)
    assert "assert response.status == 201" in ir[0].code
    assert "assert True  # B" in ir[1].code
    assert "assert True  # B" in render_skeleton_test(skel, registry=reg)
