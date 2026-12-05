"""Unit and CLI tests covering remaining gaps A.1-A.6 and B.7-B.8."""

import json
from pathlib import Path
from symphony_svts.behavior import get_node_behavior
from symphony_svts.codegen import compile_spec, expand_skeleton_cases, render_skeleton_test
from symphony_svts.dual_graph import build_dual_kg
from symphony_svts.runtime import ExecutionTraceLogger
from symphony_svts.schema import BindingModel, DomainSpec
from symphony_svts.solver import TopologyPattern, TopologySkeleton, analyze_multidimensional_health
from symphony_svts.tooling.cli import main as cli_main
from symphony_svts.tooling.report import write_svts_report


def test_a1_what_meta_propagated_and_injected_into_render(tmp_path: Path):
    spec_file = tmp_path / "dual_mcdc.yaml"
    spec_file.write_text(
        "domain: GateTest\n"
        "nodes:\n"
        "  - {id: G1, type: ConvergenceGate, conditions: [c1, c2], constraint: {min: 0.0, max: 0.75, epsilon: 0.01}, oracle: {expect_status: 422}}\n"
        "  - {id: E1, type: ApiEndpointState, endpoint: /eval, method: post, data: {ltv: 0.5}}\n"
        "  - {id: R1, type: Role, role: USER}\n"
        "edges:\n"
        "  - {source: R1, target: E1}\n"
        "bindings:\n"
        "  - {what_id: G1, how_targets: [E1], channel: api}\n",
        encoding="utf-8",
    )
    _, skels, _ = compile_spec(str(spec_file), coverage="full")
    e_skel = next(s for s in skels if "E1" in s.path)
    cases = expand_skeleton_cases(e_skel, coverage="full")
    assert any("mcdc" in c for c in cases)
    assert any(c.get("boundary_value") == 0.76 for c in cases)
    code = render_skeleton_test(e_skel, case_vars={"boundary_value": 0.76})
    assert "0.76" in code


def test_a2_a3_inline_edge_rule_teardown_and_nonweb_adapters():
    skel = TopologySkeleton(
        TopologyPattern.TWO_P, "nonweb", ["B1", "Q1"], {("B1", "Q1")}, {},
        step_nodes=[
            {"id": "B1", "type": "BatchJobState", "command": ["echo", "etl"]},
            {"id": "Q1", "type": "AsyncQueueState", "poll_endpoint": "/jobs/1", "expect_status_text": "done"},
        ],
        step_edges=[{"source": "B1", "target": "Q1", "condition": "total > 0", "teardown_endpoint": "/cleanup"}],
    )
    code = render_skeleton_test(skel)
    assert "subprocess.run(['echo', 'etl'], check=True)" in code
    assert "for _ in range(50):" in code and 'assert "done" in api.get("/jobs/1").text()' in code
    assert "assert (total > 0)" in code
    assert 'api.post("/cleanup")' in code


def test_a4_capture_text_and_a5_runtime_logger_and_a6_configs(tmp_path: Path):
    ui_code = get_node_behavior({"id": "V1", "type": "ViewState", "capture_text": {"order_id": "#order-id"}})
    assert 'captured["order_id"] = page.locator("#order-id").inner_text()' in ui_code

    log_file = tmp_path / "trace.jsonl"
    logger = ExecutionTraceLogger(str(log_file))
    logger.log("node", "V1", status="passed")
    assert len(logger.events) == 1 and "V1" in log_file.read_text(encoding="utf-8")

    spec = DomainSpec(
        domain="CustomCost",
        edge_costs={"UiActionEdge": 2.0},
        sod_config={"maker_role": "INIT", "checker_role": "APPROVER", "approval_keywords": ("SignOff",)},
        nodes=[{"id": "S1", "type": "ScreenState"}, {"id": "S2", "type": "ScreenState"}],
        edges=[{"source": "S1", "target": "S2", "edge_type": "UiActionEdge"}],
    )
    _, g_how = build_dual_kg(spec)
    assert g_how["S1"]["S2"]["cost"] == 2.0
    health = analyze_multidimensional_health(spec.nodes, spec.edges, sod_config=spec.sod_config)
    assert health["governance_perspective"]["is_four_eyes_sound"] is True


def test_b7_b8_cli_and_traceability_report(tmp_path: Path):
    spec_p = tmp_path / "s.yaml"
    spec_p.write_text("domain: CliApp\nnodes:\n  - {id: A, type: ApiEndpointState, endpoint: /a}\nedges: []\n", encoding="utf-8")
    openapi_p = tmp_path / "openapi.json"
    openapi_p.write_text('{"paths": {"/a": {"get": {}}}}', encoding="utf-8")
    assert cli_main(["drift", str(spec_p), str(openapi_p)]) == 0
    assert cli_main(["schema", str(spec_p), "--out", str(tmp_path / "schema.json")]) == 0

    spec = DomainSpec(domain="Rep", nodes=[{"id": "A", "type": "ViewState"}, {"id": "B", "type": "ViewState"}], edges=[{"source": "A", "target": "B"}])
    skels = [TopologySkeleton(TopologyPattern.ONE_P, "A_B", ["A", "B"], {("A", "B")}, {})]
    out = write_svts_report(spec, skels, failed_nodes=["B"], out_dir=str(tmp_path / "rep"))
    data = json.loads(out["json"].read_text(encoding="utf-8"))
    assert "B" in data["diagnostics"]
    assert "A -> B" in out["html"].read_text(encoding="utf-8")
