"""Tests for fail-closed executed-evidence verification."""

import json
from pathlib import Path

from symphony_svts.runtime import ExecutionTraceLogger
from symphony_svts.schema import DomainSpec
from symphony_svts.verify import verify_executed_evidence


def _sample_spec() -> DomainSpec:
    return DomainSpec(
        domain="VerifyTest",
        nodes=[
            {"id": "Req_A", "type": "Requirement"},
            {"id": "Req_Code", "type": "Requirement"},
            {"id": "Api_A", "type": "ApiEndpointState", "endpoint": "/a", "method": "post"},
            {"id": "Code_A", "type": "CodeUnit"},
            {"id": "Ext_B", "type": "ExternalService", "local_stub": True, "intercept_url": "/ext/b"},
            {"id": "Ext_Live", "type": "ExternalService", "local_stub": False, "intercept_url": "/ext/live"},
        ],
        edges=[],
        bindings=[
            {"what_id": "Req_A", "how_targets": ["Api_A"], "channel": "api", "invariant": {"expect_status": 200}},
            {"what_id": "Req_Code", "how_targets": ["Code_A"], "channel": "code"},
        ],
    )


def test_verify_fails_closed_when_stub_or_binding_did_not_execute(tmp_path: Path):
    spec = _sample_spec()
    ev = tmp_path / "trace.jsonl"
    logger = ExecutionTraceLogger(out_path=str(ev))
    logger.log("assertion", "Api_A", "ok")

    res = verify_executed_evidence(spec, ev, fail_on_unverified=True)
    assert res["verified"] is False
    assert res["unverified_bindings"] == []
    assert res["unverified_stubs"] == ["Ext_B"]
    assert res["failed_targets"] == []
    assert res["executed_count"] == 1
    assert res["fail_on_unverified"] is True


def test_verify_fails_closed_when_target_skipped_or_failed(tmp_path: Path):
    spec = _sample_spec()
    ev = tmp_path / "trace.jsonl"
    logger = ExecutionTraceLogger(out_path=str(ev))
    logger.log("assertion", "Api_A", "ok")
    logger.log("assertion", "Api_A", "skipped")
    logger.log("stub", "Ext_B", "fail")

    res = verify_executed_evidence(spec, ev, fail_on_unverified=True)
    assert res["verified"] is False
    assert "Api_A" in res["unverified_bindings"]
    assert "Ext_B" in res["unverified_stubs"]
    assert res["failed_targets"] == ["Api_A", "Ext_B"]
    assert res["executed_count"] == 3


def test_verify_fails_closed_on_error_status_and_malformed_jsonl(tmp_path: Path):
    spec = _sample_spec()
    ev = tmp_path / "trace.jsonl"
    ev.write_text(
        json.dumps({"kind": "assertion", "target": "Api_A", "status": "ok"}) + "\n"
        + json.dumps({"kind": "stub", "target": "Ext_B", "status": "error"}) + "\n"
        + "{not valid json\n",
        encoding="utf-8",
    )

    res = verify_executed_evidence(spec, ev, fail_on_unverified=True)
    assert res["verified"] is False
    assert "Ext_B" in res["unverified_stubs"]
    assert "Ext_B" in res["failed_targets"]
    assert "<malformed_line:3>" in res["failed_targets"]
    assert res["executed_count"] == 2


def test_verify_passes_when_all_bound_assertions_and_stubs_ok(tmp_path: Path):
    spec = _sample_spec()
    ev = tmp_path / "trace.jsonl"
    logger = ExecutionTraceLogger(out_path=str(ev))
    logger.log("assertion", "Api_A", "ok")
    logger.log("stub", "Ext_B", "ok")

    res = verify_executed_evidence(spec, ev, fail_on_unverified=False)
    assert res["verified"] is True
    assert res["unverified_bindings"] == []
    assert res["unverified_stubs"] == []
    assert res["failed_targets"] == []
    assert res["executed_count"] == 2
    assert res["fail_on_unverified"] is False


def test_verify_fails_closed_when_evidence_file_missing(tmp_path: Path):
    spec = _sample_spec()
    missing = tmp_path / "does_not_exist.jsonl"

    res = verify_executed_evidence(spec, missing, fail_on_unverified=True)
    assert res["verified"] is False
    assert res["unverified_bindings"] == ["Api_A"]
    assert res["unverified_stubs"] == ["Ext_B"]
    assert res["failed_targets"] == []
    assert res["executed_count"] == 0
    assert res["fail_on_unverified"] is True
