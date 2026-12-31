"""Tests for progressive SDLC verification depth audits (L1, L2, L3)."""

import pytest

from symphony_svts.schema import DomainSpec, load_spec
from symphony_svts.verify import audit_depth as reexported_audit_depth
from symphony_svts.verify.depth import audit_depth


def test_audit_depth_reexported():
    assert reexported_audit_depth is audit_depth


def test_progressive_depth_flags_l2_and_l3_gaps_cleanly():
    spec = DomainSpec(
        domain="DepthTest",
        nodes=[
            {"id": "Req_Get", "type": "Requirement"},
            {"id": "Api_Get", "type": "ApiEndpointState", "endpoint": "/items", "method": "get"},
            {"id": "Req_Mut", "type": "Requirement"},
            {"id": "Api_Mut", "type": "ApiEndpointState", "endpoint": "/items", "method": "post"},
            {"id": "Rule_Single", "type": "Rule", "field": "ltv", "op": "<=", "max": 0.8},
            {"id": "Rule_Multi", "type": "Rule", "field": "dti", "op": "<=", "max": 0.4},
        ],
        edges=[],
        bindings=[
            {"what_id": "Req_Get", "how_targets": ["Api_Get"], "channel": "api", "invariant": {"expect_status": 200}},
            {"what_id": "Req_Mut", "how_targets": ["Api_Mut"], "channel": "api", "invariant": {"expect_status": 200}},
            {"what_id": "Rule_Single", "how_targets": ["Api_Mut"], "channel": "api", "inputs": {"ltv": 0.7}},
            {"what_id": "Rule_Multi", "how_targets": ["Api_Mut"], "channel": "api", "inputs": {"dti": 0.3}},
            {"what_id": "Rule_Multi", "how_targets": ["Api_Mut"], "channel": "api", "inputs": {"dti": 0.5}},
        ],
    )
    assert audit_depth(spec, "L1") == []

    l2 = audit_depth(spec, "L2")
    assert any("readback" in g for g in l2)
    assert any("structural-only GET" in g for g in l2)
    assert not any("single-vector" in g for g in l2)

    l3 = audit_depth(spec, "L3")
    assert len(l3) == len(l2) + 1
    assert any("single-vector" in g and "Rule_Single" in g for g in l3)
    assert not any("Rule_Multi" in g for g in l3)


def test_l2_accepts_readback_and_content_oracles():
    spec = DomainSpec(
        domain="CleanDepth",
        nodes=[
            {"id": "Req_Get", "type": "Requirement"},
            {"id": "Api_Get", "type": "Endpoint", "endpoint": "/items", "method": "get"},
            {"id": "Api_Mut", "type": "Endpoint", "endpoint": "/items", "method": "put", "readback": {"endpoint": "/items"}},
            {"id": "Rule_Dup", "type": "Rule"},
        ],
        edges=[],
        bindings=[
            {"what_id": "Req_Get", "how_targets": ["Api_Get"], "channel": "api", "invariant": {"expect_keys": ["id"]}},
            {"what_id": "Rule_Dup", "how_targets": ["Api_Mut"], "channel": "api", "inputs": {"x": 1}},
            {"what_id": "Rule_Dup", "how_targets": ["Api_Mut"], "channel": "api", "inputs": {"x": 1}},
        ],
    )
    assert audit_depth(spec, "L2") == []
    l3 = audit_depth(spec, "L3")
    assert len(l3) == 1 and "single-vector" in l3[0] and "Rule_Dup" in l3[0]


def test_invalid_depth_raises_value_error():
    spec = DomainSpec(domain="InvalidDepth", nodes=[], edges=[])
    with pytest.raises(ValueError, match="Unsupported depth"):
        audit_depth(spec, "L4")


def test_audit_depth_on_lal_kitab_example():
    spec = load_spec("examples/lal_kitab")
    l1 = audit_depth(spec, "L1")
    l2 = audit_depth(spec, "L2")
    l3 = audit_depth(spec, "L3")
    assert l1 == []
    # Only How_VarshphalView remains an active honest UI gap (#annual-domain-filters duplicates #domain-filters).
    assert len(l2) == 1
    assert "How_VarshphalView" in l2[0]
    assert l3 == l2
    for deferred_id in ("How_StateLedger", "How_RulesInspector", "How_LoginScreen"):
        assert not any(deferred_id in g for g in l2), f"Deferred UI screen {deferred_id} should not be flagged: {l2}"
    for deep_id in (
        "How_KundaliInput",
        "How_EnrichedChart",
        "How_AspectNetwork",
        "How_RemedyPanel",
        "How_ForensicReport",
        "How_MonthlyDailyView",
        "How_MarriageTimingPanel",
    ):
        assert not any(deep_id in g for g in l2), f"Unexpected L2 finding for {deep_id}: {l2}"


def test_l2_flags_missing_and_duplicate_ui_screens():
    spec = DomainSpec(
        domain="UiDepthGaps",
        nodes=[
            {"id": "S_Missing", "type": "ScreenState", "route": "/solo"},
            {"id": "S_Dup1", "type": "ScreenState", "route": "/app/", "aria_snapshot": "- banner: App", "click": ["A"]},
            {"id": "S_Dup2", "type": "ViewState", "route": "/app/", "aria_snapshot": "- banner: App", "click_tab": ["B"]},
            {"id": "S_Dup3", "type": "ModalState", "route": "/app/", "aria_snapshot": "- banner: App"},
            {"id": "S_Deferred", "type": "ScreenState", "route": "/app/"},
        ],
        edges=[],
    )
    spec.nodes[-1]["deferred"] = True

    l2 = audit_depth(spec, "L2")
    assert any("L2: UI screen 'S_Missing' lacks unique aria_snapshot or interaction" == g for g in l2)
    for dup_id in ("S_Dup1", "S_Dup2", "S_Dup3"):
        assert any(f"L2: UI screen '{dup_id}' lacks unique aria_snapshot or interaction" == g for g in l2)
    assert any("S_Dup3" in g and "generic duplicate screen" in g for g in l2)
    assert not any("S_Dup1" in g and "generic duplicate screen" in g for g in l2)
    assert not any("S_Dup2" in g and "generic duplicate screen" in g for g in l2)
    assert not any("S_Deferred" in g for g in l2)


def test_l3_flags_benchmark_and_fuzzer_nodes_without_multi_vector_contracts():
    from symphony_svts.schema import BindingModel
    bad = DomainSpec(
        domain="BenchFuzz",
        nodes=[
            {"id": "Req_Bench", "type": "Requirement"},
            {"id": "Bench_Cohort", "type": "DesignPatternCheck", "verification_kind": "benchmark"},
            {"id": "Fuzz_Engine", "type": "DesignPatternCheck", "verification_kind": "fuzzer", "evidence_schema": ["seed", "p_value"]},
        ],
        edges=[],
        bindings=[
            BindingModel(what_id="Req_Bench", how_targets=["Fuzz_Engine"], channel="code", inputs={"seed": 42}),
        ],
    )
    errs = audit_depth(bad, "L3")
    assert any("benchmark node 'Bench_Cohort' missing structured" in e for e in errs)
    assert any("fuzzer node 'Fuzz_Engine' has 1 distinct verification vector" in e for e in errs)

    good = bad.model_copy(update={
        "nodes": [
            {"id": "Req_Bench", "type": "Requirement"},
            {"id": "Bench_Cohort", "type": "DesignPatternCheck", "verification_kind": "benchmark", "evidence_schema": ["tp", "fp", "fn", "tn"]},
        ],
        "bindings": [
            BindingModel(what_id="Req_Bench", how_targets=["Bench_Cohort"], channel="code", inputs={"rodden": "AA"}),
            BindingModel(what_id="Req_Bench", how_targets=["Bench_Cohort"], channel="code", inputs={"rodden": "A"}),
        ],
    })
    assert audit_depth(good, "L3") == []


def test_l2_passes_unique_interactive_ui_screens():
    spec = DomainSpec(
        domain="UiDepthClean",
        nodes=[
            {"id": "S_Form", "type": "ScreenState", "route": "/app/", "aria_snapshot": "- main: Form", "form": {"fields": []}},
            {"id": "S_Tab", "type": "ViewState", "route": "/app/", "aria_snapshot": "- tabpanel: Tab", "click_tab": ["Tab"]},
            {"id": "S_Solo", "type": "ModalState", "route": "/help", "aria_snapshot": "- dialog: Help"},
        ],
        edges=[],
    )
    assert audit_depth(spec, "L2") == []
