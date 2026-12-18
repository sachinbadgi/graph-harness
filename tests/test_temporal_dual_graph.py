"""TDD tests for optional When overlay in schema.py and dual_graph.py."""

from pathlib import Path
from symphony_svts.dual_graph import build_dual_kg
from symphony_svts.schema import BindingModel, DomainSpec, load_spec, merge_specs


def test_schema_accepts_optional_when_fields_and_merges_baselines():
    b = BindingModel(what_id="Req1", how_targets=["Ep1"], when_id="Epoch_2019", effective_window=["Epoch_2019", "Epoch_2021"])
    assert b.when_id == "Epoch_2019"
    assert b.effective_window == ["Epoch_2019", "Epoch_2021"]

    s1 = DomainSpec(
        domain="Migration",
        nodes=[{"id": "Epoch_2019", "type": "Epoch"}, {"id": "Req1", "type": "Requirement"}],
        edges=[],
        temporal_baselines={"Epoch_2019": {"clock_anchor": "2019-06-01", "lifecycle": {"states": ["DRAFT", "LEGACY_CLOSED"]}}},
    )
    s2 = DomainSpec(
        domain="Migration",
        nodes=[{"id": "Epoch_2026", "type": "Epoch"}, {"id": "Ep1", "type": "Endpoint", "endpoint": "/v2/items", "method": "get"}],
        edges=[],
        bindings=[b],
        temporal_baselines={"Epoch_2026": {"clock_anchor": "2026-01-01"}},
    )
    merged = merge_specs(s1, s2, domain="Migration")
    assert set(merged.temporal_baselines.keys()) == {"Epoch_2019", "Epoch_2026"}
    assert merged.bindings[0].when_id == "Epoch_2019"


def test_build_dual_kg_fast_path_vs_epoch_slicing():
    spec = DomainSpec(
        domain="Migration",
        nodes=[
            {"id": "Epoch_2019", "type": "Epoch"},
            {"id": "Epoch_2026", "type": "Epoch"},
            {"id": "Req_Common", "type": "Requirement"},
            {"id": "Req_2019", "type": "Requirement", "when_id": "Epoch_2019"},
            {"id": "Req_2026", "type": "Requirement", "when_id": "Epoch_2026"},
            {"id": "Ep_Common", "type": "Endpoint", "endpoint": "/health", "method": "get"},
            {"id": "Ep_2019", "type": "Endpoint", "endpoint": "/v1/migrate", "method": "post", "when_id": "Epoch_2019"},
            {"id": "Ep_2026", "type": "Endpoint", "endpoint": "/v2/migrate", "method": "post", "when_id": "Epoch_2026"},
        ],
        edges=[{"source": "Epoch_2019", "target": "Epoch_2026", "relation": "PRECEDES"}],
    )

    # Fast path (epoch_id=None): all What and How nodes present
    g_what_all, g_how_all = build_dual_kg(spec)
    assert set(g_what_all.nodes()) == {"Req_Common", "Req_2019", "Req_2026"}
    assert set(g_how_all.nodes()) == {"Ep_Common", "Ep_2019", "Ep_2026"}

    # Epoch-scoped slice: only global + Epoch_2019 nodes
    g_what_19, g_how_19 = build_dual_kg(spec, epoch_id="Epoch_2019")
    assert set(g_what_19.nodes()) == {"Req_Common", "Req_2019"}
    assert set(g_how_19.nodes()) == {"Ep_Common", "Ep_2019"}


def test_shopping_sample_app_unchanged_on_fast_path():
    if not Path("examples/shopping").exists():
        import pytest
        pytest.skip("examples/shopping removed on dev/finance-lending")
    spec = load_spec(Path("examples/shopping"))
    assert spec.temporal_baselines is None
    g_what, g_how = build_dual_kg(spec)
    assert g_what.number_of_nodes() > 0 and g_how.number_of_nodes() > 0
