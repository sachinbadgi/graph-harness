"""Tests for default When lifecycle profiles, SoD guards, and temporal epoch DAG validation."""

from pathlib import Path
import pytest

from symphony_svts.profiles import (
    expand_when_lifecycle,
    load_when_profiles,
    validate_temporal_dag,
)
from symphony_svts.profiles.when_profiles import DEFAULT_WHEN_PROFILES_PATH, expand_profiles
from symphony_svts.schema import DomainSpec, load_spec


def test_load_default_when_profiles_catalog():
    assert DEFAULT_WHEN_PROFILES_PATH.exists()
    catalog = load_when_profiles()
    for name in ("four_eyes_maker_checker", "four_eyes_settlement", "diligence_signoff_gate"):
        assert name in catalog


def test_four_eyes_maker_checker_autocompletes_matrix_and_sod():
    spec = DomainSpec(
        domain="LendingSoD",
        lifecycle={
            "uses": "four_eyes_maker_checker",
            "actions": {"submit": "Act_Submit", "approve": "Act_Approve", "reject": "Act_Reject"},
        },
        nodes=[
            {"id": "R_Maker", "type": "Role", "role": "MAKER"},
            {"id": "R_Checker", "type": "Role", "role": "CHECKER"},
            {"id": "Act_Submit", "type": "ApiEndpointState", "endpoint": "/api/submit", "method": "post"},
            {"id": "Act_Approve", "type": "ApiEndpointState", "endpoint": "/api/approve", "method": "post"},
            {"id": "Act_Reject", "type": "ApiEndpointState", "endpoint": "/api/reject", "method": "post"},
        ],
        edges=[],
    )
    out = expand_when_lifecycle(spec)

    assert out.lifecycle is not None
    assert out.lifecycle["states"] == ["DRAFT", "PENDING_APPROVAL", "APPROVED", "REJECTED"]
    assert set(out.lifecycle["transitions"].keys()) == {"Act_Submit", "Act_Approve", "Act_Reject"}
    assert out.lifecycle["transitions"]["Act_Approve"] == {
        "from": "PENDING_APPROVAL",
        "to": "APPROVED",
        "allowed_roles": ["CHECKER"],
    }

    assert out.sod_config is not None
    assert out.sod_config["self_approval_forbidden"] is True
    assert out.sod_config["maker_roles"] == ["MAKER"]
    assert out.sod_config["checker_roles"] == ["CHECKER"]

    # Every invalid (state, action) pair gets a 409 BLOCKED_BY self-edge.
    blocked_409 = {
        (e.get("state_precondition"), e["target"])
        for e in out.edges
        if e["relation"] == "BLOCKED_BY" and (e.get("invariant") or {}).get("expect_status") == 409
    }
    expected_409 = {
        (st, act_id)
        for act_id, tr in out.lifecycle["transitions"].items()
        for st in out.lifecycle["states"]
        if st != tr["from"]
    }
    assert blocked_409 == expected_409

    # Maker self-approval on checker actions is blocked with 403; allowed roles get TRANSITIONS_TO.
    blocked_403 = {
        (e["source"], e["target"])
        for e in out.edges
        if e["relation"] == "BLOCKED_BY" and (e.get("invariant") or {}).get("expect_status") == 403
    }
    assert ("R_Maker", "Act_Approve") in blocked_403
    assert ("R_Maker", "Act_Reject") in blocked_403
    assert ("R_Checker", "Act_Submit") in blocked_403
    assert ("R_Checker", "Act_Approve") not in blocked_403

    allowed_edges = {(e["source"], e["target"]) for e in out.edges if e["relation"] == "TRANSITIONS_TO"}
    assert ("R_Maker", "Act_Submit") in allowed_edges
    assert ("R_Checker", "Act_Approve") in allowed_edges
    assert ("R_Checker", "Act_Reject") in allowed_edges


def test_four_eyes_maker_checker_preserves_existing_edges_without_duplicates():
    spec = DomainSpec(
        domain="Dedup",
        lifecycle={"uses": "four_eyes_maker_checker", "actions": {"approve": "Act_Approve"}},
        sod_config={"approval_keywords": ["Approve"]},
        nodes=[
            {"id": "R_Maker", "type": "Role", "role": "MAKER"},
            {"id": "R_Checker", "type": "Role", "role": "CHECKER"},
            {"id": "Act_Approve", "type": "ApiEndpointState", "endpoint": "/api/approve", "method": "post"},
        ],
        edges=[
            {
                "source": "Act_Approve",
                "target": "Act_Approve",
                "relation": "BLOCKED_BY",
                "state_precondition": "DRAFT",
                "invariant": {"expect_status": 409, "state_precondition": "DRAFT"},
            },
            {
                "source": "R_Maker",
                "target": "Act_Approve",
                "relation": "BLOCKED_BY",
                "invariant": {"expect_status": 403},
            },
            {"source": "R_Checker", "target": "Act_Approve", "relation": "CALLS"},
        ],
    )
    out = expand_when_lifecycle(spec)
    assert out.sod_config["approval_keywords"] == ["Approve"]
    assert out.sod_config["self_approval_forbidden"] is True
    draft_409 = [
        e for e in out.edges
        if e["relation"] == "BLOCKED_BY" and e["target"] == "Act_Approve" and e.get("state_precondition") == "DRAFT"
    ]
    maker_403 = [e for e in out.edges if e["source"] == "R_Maker" and e["target"] == "Act_Approve" and e["relation"] == "BLOCKED_BY"]
    checker_edges = [e for e in out.edges if e["source"] == "R_Checker" and e["target"] == "Act_Approve"]
    assert len(draft_409) == 1
    assert len(maker_403) == 1
    assert len(checker_edges) == 1 and checker_edges[0]["relation"] == "CALLS"


@pytest.mark.parametrize(
    "profile_name,expected_states,expected_actions",
    [
        (
            "four_eyes_settlement",
            ["PROPOSED", "AUTHORIZED", "SETTLED", "CANCELLED"],
            {"authorize", "settle", "cancel"},
        ),
        (
            "diligence_signoff_gate",
            ["SEARCHED", "SHORTLISTED", "DILIGENCE_CLEARED", "DEED_REGISTERED"],
            {"shortlist", "signoff", "register"},
        ),
    ],
)
def test_settlement_and_diligence_profiles_expand_cleanly(profile_name, expected_states, expected_actions):
    spec = DomainSpec(
        domain="ProfileExpand",
        lifecycle={"uses": profile_name},
        nodes=[
            {"id": "MAKER", "type": "Role", "role": "MAKER"},
            {"id": "SETTLEMENT_OFFICER", "type": "Role", "role": "SETTLEMENT_OFFICER"},
            {"id": "PRIMARY_BUYER", "type": "Role", "role": "PRIMARY_BUYER"},
            {"id": "LEGAL_ADVOCATE", "type": "Role", "role": "LEGAL_ADVOCATE"},
        ],
        edges=[],
    )
    out = expand_when_lifecycle(spec)
    assert out.lifecycle["states"] == expected_states
    assert set(out.lifecycle["transitions"].keys()) == expected_actions
    assert out.sod_config["self_approval_forbidden"] is True


def test_unknown_lifecycle_profile_raises_value_error():
    spec = DomainSpec(domain="Bad", lifecycle={"uses": "nonexistent_lifecycle"}, nodes=[], edges=[])
    with pytest.raises(ValueError, match="nonexistent_lifecycle"):
        expand_when_lifecycle(spec)


def test_validate_temporal_dag_monotonic_and_error_cases():
    valid = {
        "default_epoch": "E2",
        "as_of_header": "X-As-Of",
        "epochs": {
            "E1": {},
            "E2": {"after": "E1"},
            "E3": {"after": ["E1", "E2"]},
        },
    }
    res = validate_temporal_dag(valid)
    assert res == {"epochs": ["E1", "E2", "E3"], "default_epoch": "E2", "as_of_header": "X-As-Of"}

    with pytest.raises(ValueError, match="cycle"):
        validate_temporal_dag({"epochs": {"E1": {"after": "E2"}, "E2": {"after": "E1"}}})

    with pytest.raises(ValueError, match="default_epoch"):
        validate_temporal_dag({"default_epoch": "E9", "epochs": {"E1": {}}})

    with pytest.raises(ValueError, match="unknown parent"):
        validate_temporal_dag({"epochs": {"E1": {"after": "E0"}}})


def test_expand_profiles_validates_temporal_param():
    spec = DomainSpec(
        domain="TempCheck",
        params={"temporal": {"epochs": {"E1": {"after": "E2"}, "E2": {"after": "E1"}}}},
        nodes=[],
        edges=[],
    )
    with pytest.raises(ValueError, match="cycle"):
        expand_profiles(spec)


def test_load_spec_expands_how_profile_and_when_lifecycle(tmp_path: Path):
    spec_file = tmp_path / "app.yaml"
    spec_file.write_text(
        """
domain: CombinedProfiles
lifecycle:
  uses: four_eyes_maker_checker
  actions:
    submit: Api_Submit
    approve: Api_Approve
nodes:
  - id: R_Maker
    type: Role
    role: MAKER
  - id: R_Checker
    type: Role
    role: CHECKER
  - id: Api_Submit
    profile: mutating_ledger_api
    endpoint: /api/submit
  - id: Api_Approve
    profile: idempotent_command_api
    endpoint: /api/approve
edges: []
""",
        encoding="utf-8",
    )
    spec = load_spec(str(spec_file))
    by_id = {n["id"]: n for n in spec.nodes}
    assert by_id["Api_Submit"]["nfr"]["atomicity"] is True
    assert by_id["Api_Approve"]["nfr"]["idempotency_key_header"] == "Idempotency-Key"
    assert spec.lifecycle["states"] == ["DRAFT", "PENDING_APPROVAL", "APPROVED", "REJECTED"]
    assert "Api_Approve" in spec.lifecycle["transitions"]
    assert spec.sod_config["self_approval_forbidden"] is True
    assert any(
        e["source"] == "R_Maker" and e["target"] == "Api_Approve" and e["relation"] == "BLOCKED_BY"
        for e in spec.edges
    )
