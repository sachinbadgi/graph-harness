"""Tests for structured HTTP BatchJobState execution and outbound stub assertions."""

import ast
from pathlib import Path

import pytest
import yaml

from symphony_svts.behavior import default_batch_handler
from symphony_svts.codegen import render_skeleton_test
from symphony_svts.solver import TopologyPattern, TopologySkeleton


def test_batch_structured_http_emits_snapshot_call_poll_and_assert_outbound():
    node = {
        "id": "How_BatchReval",
        "type": "BatchJobState",
        "endpoint": "/batch/reval",
        "method": "POST",
        "expect_status": 202,
        "local_stub": True,
        "command": ["python3", "-c", "print('must not run')"],
        "execution": {
            "before_snapshot": "/api/state",
            "poll": {"endpoint": "/batch/status", "expect_text": "COMPLETED", "timeout_ms": 300},
            "after_snapshot": "/api/state",
            "assert_outbound": [{"method": "POST", "path": "/webhooks/batch", "min_calls": 2}],
        },
    }
    code = default_batch_handler(node, {"request_client": "api", "case_vars": {"as_of": "2026-01-01"}})
    ast.parse(code)
    assert "subprocess.run" not in code
    assert "python3" not in code
    assert "_svts_batch_before = api.get('/api/state').json()" in code
    assert "response = api.post('/batch/reval', headers={'X-As-Of-Date': '2026-01-01'})" in code
    assert "assert response.status == 202" in code
    assert "for _ in range(3):" in code
    assert 'if "COMPLETED" in api.get("/batch/status", headers={\'X-As-Of-Date\': \'2026-01-01\'}).text(): break' in code
    assert "_svts_batch_after = api.get('/api/state').json()" in code
    assert "svts_local_stub.assert_outbound('POST', '/webhooks/batch', min_calls=2)" in code


def test_batch_structured_http_parametrize_and_default_ok_and_no_stub_calls():
    node = {
        "id": "How_BatchSweep",
        "type": "BatchJobState",
        "endpoint": "/batch/sweep",
        "execution": {
            "assert_outbound": [{"method": "POST", "path": "/webhooks/ignored"}],
        },
    }
    code = default_batch_handler(node, {"actor": "page", "parametrize": True, "case_vars": {"as_of": "2019-06-01"}})
    ast.parse(code)
    assert "subprocess.run" not in code
    assert "response = page.request.post('/batch/sweep', headers={'X-As-Of-Date': case_meta['as_of']})" in code
    assert "expect(response).to_be_ok()" in code
    assert "assert_outbound" not in code


def test_batch_standalone_skeleton_wires_api_stub_and_threading():
    node = {
        "id": "B1",
        "type": "BatchJobState",
        "endpoint": "/batch/run",
        "method": "post",
        "local_stub": True,
        "execution": {
            "poll": {"endpoint": "/batch/poll", "expect_text": "done"},
            "assert_outbound": [{"method": "POST", "path": "/ext/notify"}],
        },
    }
    skel = TopologySkeleton(TopologyPattern.ONE_P, "batch_http", ["B1"], set(), {}, [node], [])
    rendered = render_skeleton_test(skel)
    ast.parse(rendered)
    assert "subprocess.run" not in rendered
    assert "playwright" in rendered and "svts_local_stub" in rendered
    assert "import threading" in rendered
    assert "svts_local_stub.assert_outbound('POST', '/ext/notify', min_calls=1)" in rendered


def test_batch_command_fallback_requires_non_empty_list():
    with pytest.raises(AssertionError, match="non-empty list"):
        default_batch_handler({"id": "B_Empty", "type": "BatchJobState"}, {})
    with pytest.raises(AssertionError, match="non-empty list"):
        default_batch_handler({"id": "B_Empty", "type": "BatchJobState", "command": []}, {})


def test_commercial_lending_how_yaml_has_no_python3_shell_commands():
    how_path = Path("examples/commercial_lending/how.yaml")
    raw = how_path.read_text(encoding="utf-8")
    assert "python3" not in raw
    doc = yaml.safe_load(raw)
    batch_nodes = {n["id"]: n for n in doc["nodes"] if n.get("type") == "BatchJobState"}
    assert set(batch_nodes) >= {"How_BatchCovenantSweep", "How_BatchCollateralReval", "How_BatchHeadroomCalc"}
    for nid in ("How_BatchCovenantSweep", "How_BatchCollateralReval", "How_BatchHeadroomCalc"):
        node = batch_nodes[nid]
        assert "command" not in node
        assert node["endpoint"].startswith("/batch/")
        assert isinstance(node.get("execution"), dict)
