"""TDD tests for Tri-Graph (When) support in finance layer and commercial_lending."""

from pathlib import Path
from symphony_svts.dual_graph import build_dual_kg, TypeRegistry
from symphony_svts.finance.fibo import register_finance_plugin
from symphony_svts.schema import load_spec
from symphony_svts.temporal import (
    bucketize_quality_discrepancies,
    build_when_kg,
    diff_epoch_constraints,
)


def test_commercial_lending_when_graph_and_epoch_slicing():
    spec = load_spec(Path("examples/commercial_lending"))
    assert spec.temporal_baselines is not None
    assert "Epoch_Legacy2019" in spec.temporal_baselines
    assert "Cutover_2026" in spec.temporal_baselines

    g_when = build_when_kg(spec.nodes, spec.edges)
    assert set(g_when.nodes()) == {"Epoch_Legacy2019", "Cutover_2026"}
    assert g_when.has_edge("Epoch_Legacy2019", "Cutover_2026")

    w_19, _ = build_dual_kg(spec, epoch_id="Epoch_Legacy2019")
    w_26, _ = build_dual_kg(spec, epoch_id="Cutover_2026")
    assert "Rule_LegacyMaxLtv" in w_19.nodes()
    assert "Rule_LegacyMaxLtv" not in w_26.nodes()
    assert "Rule_TargetMaxLtv" in w_26.nodes()


def test_commercial_lending_epoch_diff_and_ltv_discrepancy_buckets():
    spec = load_spec(Path("examples/commercial_lending"))
    w_19, h_19 = build_dual_kg(spec, epoch_id="Epoch_Legacy2019")
    w_26, h_26 = build_dual_kg(spec, epoch_id="Cutover_2026")

    diff = diff_epoch_constraints(w_19, h_19, w_26, h_26)
    assert "Rule_TargetMaxLtv" in diff["added_rules"]
    assert "Rule_LegacyMaxLtv" in diff["removed_rules"]

    # Legacy 2019 loan at 0.85 LTV passed legacy 0.90 cap, but flags under 2026 0.80 cap
    records = [
        {"id": "LN-19-01", "when_id": "Epoch_Legacy2019", "max_ltv_covenant": 0.72},
        {"id": "LN-19-02", "when_id": "Epoch_Legacy2019", "max_ltv_covenant": 0.85},
    ]
    target_rules = [
        {"id": "Rule_TargetMaxLtv", "field": "max_ltv_covenant", "op": "<=", "max": 0.80, "on_mismatch": "quarantined"},
    ]
    res = bucketize_quality_discrepancies(records, target_rules)
    assert res["passed"] == 1
    assert res["buckets"]["quarantined"] == 1
    assert res["by_epoch"]["Epoch_Legacy2019"]["quarantined"] == 1


def test_finance_plugin_enriches_temporal_baseline_params():
    spec = load_spec(Path("examples/commercial_lending"))
    treg = TypeRegistry()
    register_finance_plugin(None, treg)
    for hook in treg.spec_hooks:
        hook(spec)
    assert spec.temporal_baselines["Epoch_Legacy2019"]["params"]["max_ltv_covenant_max"] == 0.90
    assert spec.temporal_baselines["Cutover_2026"]["params"]["max_ltv_covenant_max"] == 0.80
