"""Unit tests for the optional Temporal (G_when) graph, baseline slicing, and quality diff."""

import pytest
import networkx as nx

from symphony_svts.graph import CycleDetectedError, build_kg
from symphony_svts.temporal import (
    WHEN_TYPES,
    build_when_kg,
    bucketize_quality_discrepancies,
    diff_epoch_constraints,
    slice_for_epoch,
)


def test_build_when_kg_accepts_lineage_dag_and_rejects_cycles():
    nodes = [
        {"id": "LegacyA_2019", "type": "Epoch", "as_of": "2019-01-01"},
        {"id": "LegacyB_2021", "type": "Epoch", "as_of": "2021-01-01"},
        {"id": "Cutover_2026", "type": "Cutover", "as_of": "2026-01-01"},
    ]
    edges = [
        {"source": "LegacyA_2019", "target": "Cutover_2026", "relation": "MERGES_INTO"},
        {"source": "LegacyB_2021", "target": "Cutover_2026", "relation": "PRECEDES"},
    ]
    g_when = build_when_kg(nodes, edges)
    assert set(g_when.nodes()) == {"LegacyA_2019", "LegacyB_2021", "Cutover_2026"}
    assert "Epoch" in WHEN_TYPES and "Cutover" in WHEN_TYPES

    with pytest.raises(CycleDetectedError):
        build_when_kg(
            nodes[:2],
            [
                {"source": "LegacyA_2019", "target": "LegacyB_2021", "relation": "PRECEDES"},
                {"source": "LegacyB_2021", "target": "LegacyA_2019", "relation": "SUPERSEDES"},
            ],
        )


def test_slice_for_epoch_fast_path_and_zero_copy_filtering():
    g_what = build_kg(
        [
            {"id": "Rule_Global", "type": "Rule", "field": "currency", "op": "non_empty"},
            {"id": "Rule_2019", "type": "Rule", "field": "ltv", "op": "<=", "when_id": "Epoch_2019"},
            {"id": "Rule_2026", "type": "Rule", "field": "ltv", "op": "<=", "when_id": "Epoch_2026"},
        ],
        [],
    )
    g_how = build_kg(
        [
            {"id": "Ep_Common", "type": "Endpoint", "endpoint": "/health", "method": "get"},
            {"id": "Ep_Legacy", "type": "Endpoint", "endpoint": "/v1/loans", "method": "post", "when_id": "Epoch_2019"},
            {"id": "Ep_Target", "type": "Endpoint", "endpoint": "/v2/loans", "method": "post", "when_id": "Epoch_2026"},
        ],
        [],
    )

    # Fast path (no epoch): returns views with all nodes
    w_all, h_all = slice_for_epoch(g_what, g_how, epoch_id=None)
    assert set(w_all.nodes()) == {"Rule_Global", "Rule_2019", "Rule_2026"}
    assert set(h_all.nodes()) == {"Ep_Common", "Ep_Legacy", "Ep_Target"}

    # Epoch slice: keeps global nodes + matching epoch nodes without copying
    w_19, h_19 = slice_for_epoch(g_what, g_how, epoch_id="Epoch_2019")
    assert set(w_19.nodes()) == {"Rule_Global", "Rule_2019"}
    assert set(h_19.nodes()) == {"Ep_Common", "Ep_Legacy"}
    assert isinstance(w_19, nx.DiGraph)


def test_diff_epoch_constraints_detects_tightened_rules_and_schema_deltas():
    w_old = build_kg(
        [
            {"id": "R_Ltv", "type": "Rule", "field": "ltv", "op": "<=", "max": 0.90},
            {"id": "R_OldOnly", "type": "Rule", "field": "legacy_code", "op": "non_empty"},
        ],
        [],
    )
    h_old = build_kg(
        [{"id": "Ep", "type": "Endpoint", "endpoint": "/loans", "fields": ["id", "ltv", "legacy_code"]}],
        [],
    )
    w_new = build_kg(
        [
            {"id": "R_Ltv", "type": "Rule", "field": "ltv", "op": "<=", "max": 0.80},
            {"id": "R_TaxId", "type": "Rule", "field": "tax_id", "op": "non_empty"},
        ],
        [],
    )
    h_new = build_kg(
        [{"id": "Ep", "type": "Endpoint", "endpoint": "/loans", "fields": ["id", "ltv", "tax_id"]}],
        [],
    )

    diff = diff_epoch_constraints(w_old, h_old, w_new, h_new)
    assert "R_TaxId" in diff["added_rules"]
    assert "R_OldOnly" in diff["removed_rules"]
    assert any(c["id"] == "R_Ltv" and c["old_max"] == 0.90 and c["new_max"] == 0.80 for c in diff["changed_rules"])
    assert "tax_id" in diff["added_fields"]
    assert "legacy_code" in diff["deprecated_fields"]


def test_bucketize_quality_discrepancies_tracks_per_epoch_debt():
    records = [
        {"id": "1", "when_id": "Epoch_2019", "ltv": 0.75, "tax_id": "T1"},
        {"id": "2", "when_id": "Epoch_2019", "ltv": 0.88, "tax_id": ""},       # coerced/quarantined
        {"id": "3", "when_id": "Epoch_2019", "ltv": None, "tax_id": "T3"},     # defaulted/quarantined
        {"id": "4", "when_id": "Epoch_2021", "ltv": 0.70, "tax_id": "T4", "_orphan": True},
    ]
    rules = [
        {"id": "R_Ltv", "field": "ltv", "op": "<=", "max": 0.80, "on_mismatch": "quarantined"},
        {"id": "R_TaxId", "field": "tax_id", "op": "non_empty", "on_mismatch": "defaulted"},
    ]
    report = bucketize_quality_discrepancies(records, rules)
    assert report["total"] == 4
    assert report["passed"] == 1
    assert report["buckets"]["quarantined"] == 2
    assert report["buckets"]["defaulted"] == 1
    assert report["buckets"]["orphaned"] == 1
    assert report["by_epoch"]["Epoch_2019"]["quarantined"] == 2
