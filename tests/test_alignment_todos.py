"""Tests for high-level What / deep test generation / tracked unaligned-logic TODOs."""

import json
from pathlib import Path

from symphony_svts.codegen import collect_alignment_todos, generate_tests
from symphony_svts.schema import DomainSpec


def test_collect_and_emit_alignment_todos(tmp_path: Path):
    spec_yaml = tmp_path / "spec.yaml"
    spec_yaml.write_text(
        """
domain: todo_demo
nodes:
  - {id: Req_Main, type: Requirement, title: High-level business goal}
  - {id: Req_Orphan, type: Requirement, title: Unbound requirement}
  - {id: Role_User, type: Role, role: USER}
  - {id: How_Main, type: ApiEndpointState, endpoint: /api/main, method: get, expect_status: 200}
  - {id: How_Unaligned, type: ApiEndpointState, endpoint: /api/extra, method: get, expect_status: 200}
edges:
  - {source: Role_User, target: How_Main, edge_type: ApiActionEdge, relation: CALLS}
  - {source: Role_User, target: How_Unaligned, edge_type: ApiActionEdge, relation: CALLS}
bindings:
  - {what_id: Req_Main, how_targets: [How_Main], channel: api, policy: any_how}
""",
        encoding="utf-8",
    )
    out_dir = tmp_path / "gen"
    generated = generate_tests(str(spec_yaml), output_dir=str(out_dir), strict=False)

    manifest = out_dir / "alignment_todos.json"
    todo_test = out_dir / "test_svts_alignment_todos.py"
    assert manifest.is_file()
    assert todo_test.is_file()
    assert str(todo_test) in generated

    items = json.loads(manifest.read_text(encoding="utf-8"))
    by_id = {item["id"]: item for item in items}
    assert by_id["Req_Orphan"]["kind"] == "unbound_what"
    assert by_id["Req_Orphan"]["disposition"] == "UPLIFT_OR_DISCARD"
    assert by_id["How_Unaligned"]["kind"] == "unbound_how"
    assert by_id["How_Unaligned"]["disposition"] == "UPLIFT_OR_DISCARD"

    code = todo_test.read_text(encoding="utf-8")
    assert "TODO[UPLIFT_OR_DISCARD]" in code
    assert "test_todo_unbound_how_How_Unaligned" in code
    assert "test_todo_unbound_what_Req_Orphan" in code


def test_collect_alignment_todos_empty_when_fully_aligned():
    spec = DomainSpec(
        domain="aligned",
        nodes=[
            {"id": "Req_A", "type": "Requirement"},
            {"id": "Role_U", "type": "Role", "role": "USER"},
            {"id": "How_A", "type": "ApiEndpointState", "endpoint": "/a", "method": "get"},
        ],
        edges=[{"source": "Role_U", "target": "How_A", "edge_type": "ApiActionEdge", "relation": "CALLS"}],
        bindings=[{"what_id": "Req_A", "how_targets": ["How_A"], "channel": "api", "policy": "any_how"}],
    )
    assert collect_alignment_todos(spec) == []
