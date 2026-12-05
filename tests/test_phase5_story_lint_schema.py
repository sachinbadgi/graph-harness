"""Tests for Phase 5: Anchor-preserving merge_specs, conflict linter, and JSON Schema generator."""

import json
from pathlib import Path
import pytest

from symphony_svts.schema import DomainSpec, load_spec_directory, merge_specs
from symphony_svts.tooling.lint import generate_json_schema, lint_spec_directory


def test_merge_specs_preserves_anchor_refs_and_detects_conflicts():
    base = DomainSpec(
        domain="Core",
        nodes=[{"id": "RoleMaker", "type": "Role", "role": "MAKER"}, {"id": "Dash", "type": "ViewState", "route": "/dashboard"}],
        edges=[],
    )
    story = DomainSpec(
        domain="Story1",
        nodes=[{"id": "RoleMaker"}],
        edges=[{"source": "RoleMaker", "target": "Dash"}],
    )
    merged = merge_specs(base, story, domain="Merged", strict=True)
    by_id = {n["id"]: n for n in merged.nodes}
    assert by_id["RoleMaker"]["type"] == "Role"
    assert by_id["RoleMaker"]["role"] == "MAKER"

    conflict_story = DomainSpec(
        domain="Story2",
        nodes=[{"id": "Dash", "type": "ViewState", "route": "/user/dashboard"}],
        edges=[],
    )
    with pytest.raises(ValueError, match="Dash.*route"):
        merge_specs(base, conflict_story, strict=True)


def test_lint_spec_directory_and_generate_json_schema(tmp_path: Path):
    (tmp_path / "base.yaml").write_text(
        "domain: Base\nnodes:\n  - id: Dash\n    type: ViewState\n    route: /dashboard\nedges: []\n",
        encoding="utf-8",
    )
    sub = tmp_path / "stories"
    sub.mkdir()
    (sub / "us1.yaml").write_text(
        "domain: US1\nnodes:\n  - id: Dash\n    type: ViewState\n    route: /v2/dashboard\nedges: []\n",
        encoding="utf-8",
    )
    errors = lint_spec_directory(str(tmp_path))
    assert len(errors) == 1
    assert "Dash" in errors[0] and "route" in errors[0]

    clean_spec = load_spec_directory(str(tmp_path), pattern="base.yaml")
    out_file = tmp_path / "build" / "spec-schema.json"
    written = generate_json_schema(clean_spec, out_path=str(out_file))
    schema = json.loads(written.read_text(encoding="utf-8"))
    edge_props = schema["properties"]["edges"]["items"]["properties"]
    assert "Dash" in edge_props["source"]["enum"]
    assert "Dash" in edge_props["target"]["enum"]

    generic_file = tmp_path / "build" / "generic-schema.json"
    generic_written = generate_json_schema(clean_spec, out_path=str(generic_file), include_node_enums=False)
    generic_schema = json.loads(generic_written.read_text(encoding="utf-8"))
    generic_edge_props = generic_schema["properties"]["edges"]["items"]["properties"]
    assert "enum" not in generic_edge_props["source"]
    assert "enum" not in generic_edge_props["target"]
