"""TDD tests for Tasks 4-6: time-scoped solver, deterministic clock codegen, and temporal lint/report."""

import ast
from pathlib import Path

from symphony_svts.behavior import default_batch_handler, default_endpoint_handler
from symphony_svts.codegen import generate_dynamic_data
from symphony_svts.schema import BindingModel, DomainSpec
from symphony_svts.solver import TopologyPattern, TopologySkeleton, verify_state_observability
from symphony_svts.tooling.lint import lint_spec_directory
from symphony_svts.tooling.report import compute_dual_coverage


def test_task4_solver_per_epoch_observability():
    nodes = [
        {"id": "S_Draft", "when_id": "Epoch_2019", "aria_snapshot": "- heading 'Draft'"},
        {"id": "S_Legacy", "when_id": "Epoch_2019", "aria_snapshot": "- heading 'Legacy'"},
        {"id": "S_Target", "when_id": "Cutover_2026", "aria_snapshot": "- heading 'Target'"},
    ]
    edges = [
        {"source": "S_Draft", "target": "S_Legacy", "when_id": "Epoch_2019"},
        {"source": "S_Draft", "target": "S_Target", "when_id": "Cutover_2026"},
    ]
    res_19 = verify_state_observability(nodes, edges, epoch_id="Epoch_2019")
    assert res_19["observability_score"] == 1.0
    assert res_19["silent_transitions"] == []


def test_task5_deterministic_clock_and_as_of_injection():
    d1 = generate_dynamic_data({"id": "uuid", "created": "timestamp"}, clock_anchor=1700000000)
    d2 = generate_dynamic_data({"id": "id", "created": "timestamp"}, clock_anchor=1700000000)
    assert d1["created"] == 1700000000 and d2["created"] == 1700000000
    assert generate_dynamic_data()["timestamp"] == 1700000000

    ep_code = default_endpoint_handler(
        {"id": "How_ApiBureauCheck", "type": "ApiEndpointState", "endpoint": "/api/bureau/check", "method": "post", "data": {"app": "A1"}},
        {"actor": "page", "case_vars": {"as_of": "2019-06-01"}},
    )
    assert "X-As-Of-Date" in ep_code and "2019-06-01" in ep_code
    ast.parse(ep_code)

    batch_code = default_batch_handler(
        {"id": "How_BatchMigrate", "type": "BatchJobState", "command": ["python3", "migrate.py"]},
        {"case_vars": {"as_of": "2019-06-01", "inputs": {"batch": "legacy"}}},
    )
    assert "SVTS_AS_OF" in batch_code and "2019-06-01" in batch_code
    ast.parse(batch_code)


def test_task6_lint_catches_unknown_when_id_and_report_tracks_temporal_coverage(tmp_path: Path):
    (tmp_path / "how.yaml").write_text(
        "domain: Mig\n"
        "nodes:\n"
        "  - {id: Ep_Onboard, type: ApiEndpointState, endpoint: /onboard, method: post, expect_status: 200}\n"
        "edges: []\n",
        encoding="utf-8",
    )
    (tmp_path / "what.yaml").write_text(
        "domain: Mig\n"
        "temporal_baselines:\n"
        "  Epoch_2019: {clock_anchor: '2019-06-01'}\n"
        "  Cutover_2026: {clock_anchor: '2026-01-01'}\n"
        "nodes:\n"
        "  - {id: Epoch_2019, type: Epoch}\n"
        "  - {id: Cutover_2026, type: Cutover}\n"
        "  - {id: R1, type: Requirement, when_id: Epoch_2019}\n"
        "  - {id: R_Bad, type: Requirement, when_id: Unknown_Epoch}\n"
        "edges: []\n"
        "bindings:\n"
        "  - {what_id: R1, how_targets: [Ep_Onboard], channel: api, when_id: Epoch_2019}\n"
        "  - {what_id: R_Bad, how_targets: [Ep_Onboard], channel: api}\n",
        encoding="utf-8",
    )
    errs = lint_spec_directory(str(tmp_path))
    assert any("Unknown_Epoch" in e for e in errs)

    spec = DomainSpec(
        domain="Mig",
        temporal_baselines={"Epoch_2019": {"clock_anchor": "2019-06-01"}, "Cutover_2026": {"clock_anchor": "2026-01-01"}},
        nodes=[
            {"id": "Epoch_2019", "type": "Epoch"},
            {"id": "Cutover_2026", "type": "Cutover"},
            {"id": "R1", "type": "Requirement", "when_id": "Epoch_2019"},
            {"id": "Ep_Onboard", "type": "Endpoint", "endpoint": "/onboard", "method": "post"},
        ],
        edges=[],
        bindings=[BindingModel(what_id="R1", how_targets=["Ep_Onboard"], when_id="Epoch_2019")],
    )
    skel = TopologySkeleton(TopologyPattern.ONE_P, "s1", ["Ep_Onboard"], set(), {"what_cases": [{"when_id": "Epoch_2019"}]}, [spec.nodes[-1]], [])
    cov = compute_dual_coverage(spec, [skel])
    assert cov["temporal_matrix_coverage"] == 0.5
    assert cov["temporal_gaps"] == ["Cutover_2026"]


def test_when_id_propagates_as_of_header_into_generated_tests(tmp_path: Path):
    from symphony_svts.codegen import generate_tests

    (tmp_path / "how.yaml").write_text(
        "domain: Mig\n"
        "nodes:\n"
        "  - {id: Role_User, type: Role, role: USER}\n"
        "  - {id: Ep_Check, type: ApiEndpointState, endpoint: /api/check, method: post, expect_status: 200}\n"
        "edges:\n"
        "  - {source: Role_User, target: Ep_Check, relation: TRANSITIONS_TO}\n",
        encoding="utf-8",
    )
    (tmp_path / "when.yaml").write_text(
        "domain: Mig\n"
        "temporal_baselines:\n"
        "  Epoch_Legacy2019: {clock_anchor: '2019-06-01'}\n"
        "  Cutover_2026: {clock_anchor: '2026-01-01'}\n"
        "nodes:\n"
        "  - {id: Epoch_Legacy2019, type: Epoch}\n"
        "  - {id: Cutover_2026, type: Cutover}\n"
        "  - {id: R_19, type: Requirement, when_id: Epoch_Legacy2019}\n"
        "  - {id: R_26, type: Requirement, when_id: Cutover_2026}\n"
        "edges: []\n"
        "bindings:\n"
        "  - {what_id: R_19, how_targets: [Ep_Check], channel: api, when_id: Epoch_Legacy2019, inputs: {amt: 100}}\n"
        "  - {what_id: R_26, how_targets: [Ep_Check], channel: api, when_id: Cutover_2026, inputs: {amt: 200}}\n",
        encoding="utf-8",
    )
    out_dir = tmp_path / "gen"
    files = generate_tests(str(tmp_path), output_dir=str(out_dir))
    assert len(files) == 2
    contents = "\n".join(Path(f).read_text(encoding="utf-8") for f in files)
    assert "X-As-Of-Date" in contents
    assert "2019-06-01" in contents and "2026-01-01" in contents

    p_dir = tmp_path / "gen_param"
    p_files = generate_tests(str(tmp_path), output_dir=str(p_dir), parametrize=True)
    assert len(p_files) == 1
    p_code = Path(p_files[0]).read_text(encoding="utf-8")
    assert "@pytest.mark.parametrize" in p_code
    assert "case_meta['as_of']" in p_code and "case_meta['inputs']" in p_code
    ast.parse(p_code)
