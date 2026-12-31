"""ArchUnit-Style Deterministic Architecture Tests for the Lal Kitab Domain Layer.

Mirrors tests/test_finance_architecture.py to enforce strict isolation for symphony_svts.lal_kitab:
1. Mutual Isolation of all 5 Lal Kitab adapters (no cross-imports).
2. Core L1/L2/L3 never import symphony_svts.lal_kitab; goswami_corpus stays isolated from Core L2/L3.
3. Disjoint ownership boundary matrix.
4. APPROVED-only, non-duplicate CitationSpan corpus validation via temporary SQLite fixtures.
5. Strictly scoped TypeRegistry hooks (zero side effects on finance/shopping/lending specs).
"""

import sqlite3
import sys
from pathlib import Path
from pytest_archon import archrule

_PLUGIN_SRC = str(Path(__file__).resolve().parents[1] / "examples" / "lal_kitab_plugin" / "src")
if _PLUGIN_SRC not in sys.path:
    sys.path.insert(0, _PLUGIN_SRC)


# ─────────────────────────────────────────────────────────────────────────────
# 1. ADAPTERS ISOLATION & CORE DECOUPLING
# ─────────────────────────────────────────────────────────────────────────────

def test_lal_kitab_adapters_layer_isolation():
    """Each Lal Kitab adapter module must stay strictly decoupled from the others."""
    modules = {
        "goswami_corpus": "lal_kitab_plugin.goswami_corpus",
        "lalkitab_domains": "lal_kitab_plugin.lalkitab_domains",
        "varshphal_clock": "lal_kitab_plugin.varshphal_clock",
        "remedy_guardrails": "lal_kitab_plugin.remedy_guardrails",
        "canonical_3tier_gate": "lal_kitab_plugin.canonical_3tier_gate",
    }
    for name, target in modules.items():
        others = [f"{mod}*" for other_name, mod in modules.items() if other_name != name]
        archrule(f"lk_{name}_isolation").match(target).should_not_import(*others).check("lal_kitab_plugin")


def test_core_does_not_import_lal_kitab_and_corpus_isolated_from_core_layers():
    """Core L1/L2/L3 never depend on lal_kitab; goswami_corpus never imports Core L2/L3 or finance."""
    (
        archrule("core_no_lal_kitab")
        .match(
            "symphony_svts.graph",
            "symphony_svts.solver",
            "symphony_svts.schema",
            "symphony_svts.dual_graph",
            "symphony_svts.behavior",
            "symphony_svts.codegen",
            "symphony_svts.plugin",
            "symphony_svts.runtime",
            "symphony_svts.tooling.*",
            "symphony_svts.reverse.*",
            "symphony_svts.temporal.*",
            "symphony_svts.finance.*",
        )
        .should_not_import("symphony_svts.lal_kitab*", "lal_kitab_plugin*")
        .check("symphony_svts")
    )
    (
        archrule("goswami_corpus_no_core_layer2_or_3")
        .match("lal_kitab_plugin.goswami_corpus")
        .should_not_import(
            "symphony_svts.schema",
            "symphony_svts.dual_graph",
            "symphony_svts.codegen",
            "symphony_svts.plugin",
            "symphony_svts.runtime",
            "symphony_svts.tooling.*",
            "symphony_svts.finance.*",
        )
        .check("lal_kitab_plugin")
    )


def test_lal_kitab_boundary_matrix_invariants():
    """Formal capability matrix across the 5 Lal Kitab adapters must be mutually disjoint."""
    boundary_matrix = {
        "GOSWAMI_CORPUS": {
            "owns": {"enriched_rules_sqlite_index", "citation_span_lookup", "approved_only_filter", "duplicate_suppression", "rule_ref_validation"},
            "banned": {"varshphal_rotation", "remedy_guardrails", "http_endpoints"},
        },
        "LALKITAB_DOMAINS": {
            "owns": {"service_domain_catalog", "domain_scenario_graph", "lk_sd_node_mapping"},
            "banned": {"sqlite_rule_queries", "pakka_aayu_math", "upaya_vetoes"},
        },
        "VARSHPHAL_CLOCK": {
            "owns": {"pakka_aayu_maturity", "cycle_35yr_ruler", "maheena_din_rotation", "g_when_epoch_slices"},
            "banned": {"sqlite_rule_queries", "remedy_exclusivity", "openapi_routes"},
        },
        "REMEDY_GUARDRAILS": {
            "owns": {"rashi_graha_phal_gate", "dharmi_teva_protection", "forty_three_day_window", "badha_veto_check"},
            "banned": {"sqlite_rule_queries", "varshphal_rotation", "domain_catalog"},
        },
        "CANONICAL_3TIER_GATE": {
            "owns": {"standard_registry_dispatch", "tier1_natal_promise_gate", "tier2_epoch_awakening_gate", "tier3_lamp_trigger_gate"},
            "banned": {"direct_adapter_cross_imports", "http_endpoints"},
        },
    }
    all_owned = []
    for module, spec in boundary_matrix.items():
        assert spec["owns"].isdisjoint(spec["banned"]), f"{module} overlaps owned and banned capabilities"
        all_owned.extend(spec["owns"])
    assert len(all_owned) == len(set(all_owned)), "Lal Kitab adapter capabilities must be mutually exclusive"


# ─────────────────────────────────────────────────────────────────────────────
# 2. ADAPTER DETERMINISTIC CONTRACTS
# ─────────────────────────────────────────────────────────────────────────────

def _make_sample_enriched_db(db_path: Path) -> Path:
    con = sqlite3.connect(str(db_path))
    con.execute(
        """
        CREATE TABLE enriched_deterministic_rules (
            id TEXT PRIMARY KEY,
            source_rule_id TEXT,
            source_page INTEGER,
            domain TEXT,
            audit_status TEXT,
            duplicate_of TEXT,
            primary_locus TEXT,
            confidence_score REAL,
            vernacular_translation TEXT,
            sthala_dwelling_vastu TEXT,
            kaal_era_translation TEXT,
            patra_lifestyle_karma TEXT,
            prohibitions_parhez TEXT,
            remedy_transference_upaya TEXT
        )
        """
    )
    rows = [
        ("R_OK", "SRC_1", 120, "career", "APPROVED", None, "SELF_PHYSICAL", 0.91, "Verse 1", "East door", "Remote work", "Honest service", "No alcohol", "Offer wheat"),
        ("R_FLAG", "SRC_2", 210, "marriage", "FLAGGED", None, "LIVING_RELATIVES", 0.62, "Verse 2", "Bedroom", "Modern bond", "Patience", "Avoid deceit", "Donate milk"),
        ("R_DUP", "SRC_3", 121, "career", "APPROVED", "R_OK", "SELF_PHYSICAL", 0.70, "Verse 3", "East door", "Remote work", "Honest service", "No alcohol", "Offer wheat"),
        ("R_NOPAGE", "SRC_4", 0, "wealth", "APPROVED", None, "INANIMATE_ENVIRONMENT", 0.80, "Verse 4", "North", "Assets", "Savings", "No debt", "Silver coin"),
        ("R_RANGE_PAGE", "SRC_5", "Page 298-302", "career", "APPROVED", None, "SELF_PHYSICAL", 0.85, "Verse 5", "West", "Role", "Duty", "No sloth", "Copper coin"),
    ]
    con.executemany("INSERT INTO enriched_deterministic_rules VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?)", rows)
    con.commit()
    con.close()
    return db_path


def test_goswami_corpus_enforces_approved_non_duplicate_and_citation_page(tmp_path: Path):
    """Only APPROVED, non-duplicate rules with valid source_page pass validate_rule_ref."""
    from lal_kitab_plugin.goswami_corpus import load_goswami_corpus, validate_rule_ref

    idx = load_goswami_corpus(_make_sample_enriched_db(tmp_path / "enriched_rules.db"))
    assert "R_OK" in idx.approved_rules
    assert "R_FLAG" not in idx.approved_rules
    assert "R_DUP" not in idx.approved_rules
    assert "R_NOPAGE" not in idx.approved_rules
    assert "R_RANGE_PAGE" in idx.approved_rules
    assert idx.approved_rules["R_RANGE_PAGE"].source_page == 298
    assert validate_rule_ref("R_OK", idx)[0] is True
    assert validate_rule_ref("R_FLAG", idx)[0] is False
    assert validate_rule_ref("R_DUP", idx)[0] is False
    assert validate_rule_ref("R_NOPAGE", idx)[0] is False
    assert validate_rule_ref("R_MISSING", idx)[0] is False
    span = idx.approved_rules["R_OK"]
    assert span.source_page == 120
    assert span.sthala == "East door" and span.kaal == "Remote work" and span.patra == "Honest service"


def test_varshphal_clock_cycle_and_epoch_slicing():
    """Varshphal clock resolves Pakka Aayu, 35-year cycle ruler, Maheena/Din rotations, and G_when epochs."""
    from lal_kitab_plugin.varshphal_clock import (
        PAKKA_AAYU_AGES,
        build_g_when_epochs,
        cycle_35yr_ruler,
        din_mars_house,
        maheena_sun_house,
    )

    assert PAKKA_AAYU_AGES["Jupiter"] == 16 and PAKKA_AAYU_AGES["Saturn"] == 36
    assert cycle_35yr_ruler(1) == "Saturn"
    assert cycle_35yr_ruler(16) == "Jupiter"
    assert cycle_35yr_ruler(36) == "Saturn"
    assert maheena_sun_house(1) == 1 and maheena_sun_house(12) == 12
    assert din_mars_house(1, 1) == 1 and din_mars_house(1, 13) == 1
    epochs = build_g_when_epochs(max_age=75)
    assert "epoch_cycle_1" in epochs and "epoch_cycle_2" in epochs and "epoch_cycle_3" in epochs


def test_remedy_guardrails_badha_vetoes():
    """Remedy guardrail evaluator enforces Rashi Phal, 43-day daylight window, Dharmi Teva, and non-overlap."""
    from lal_kitab_plugin.remedy_guardrails import evaluate_remedy_proposal

    ok = evaluate_remedy_proposal(fate_type="RASHI_PHAL", duration_days=43, start_hour=9, end_hour=15, dharmi_teva=False, is_graha_shifting=False, is_gemstone_for_malefic=False, overlaps_active_remedy=False)
    assert ok.allowed is True and ok.vetoes == ()

    bad = evaluate_remedy_proposal(fate_type="GRAHA_PHAL", duration_days=21, start_hour=20, end_hour=22, dharmi_teva=True, is_graha_shifting=True, is_gemstone_for_malefic=True, overlaps_active_remedy=True)
    assert bad.allowed is False
    assert {"GRAHA_PHAL_UNALTERABLE", "DURATION_NOT_43_DAYS", "OUTSIDE_DAYLIGHT_WINDOW", "DHARMI_TEVA_NO_SHIFT", "NO_GEMSTONE_FOR_MALEFIC", "ACTIVE_REMEDY_OVERLAP"}.issubset(set(bad.vetoes))


def test_lalkitab_domains_and_canonical_3tier_gate():
    """Service domain catalog builds scenario graphs; 3-tier gate enforces natal promise + awakening/lamp."""
    from lal_kitab_plugin.canonical_3tier_gate import (
        STANDARD_REGISTRY,
        evaluate_3tier_convergence,
        LalKitabStandardDispatcher,
        register_standard,
    )
    from lal_kitab_plugin.lalkitab_domains import build_lalkitab_scenario_graph, LalKitabServiceDomain

    graph = build_lalkitab_scenario_graph([LalKitabServiceDomain(domain_id="LK-SD-007", name="Aspect & Geometry")])
    assert "LK-SD-007" in graph["nodes"]

    assert evaluate_3tier_convergence(natal_promise_present=False, awakened=True, in_lamp_house=True).passes is False
    assert evaluate_3tier_convergence(natal_promise_present=True, awakened=False, in_lamp_house=False).passes is False
    assert evaluate_3tier_convergence(natal_promise_present=True, awakened=False, in_lamp_house=True).passes is True

    assert {"GOSWAMI_1952", "VARSHPHAL_CLOCK", "REMEDY_GUARDRAILS"}.issubset(STANDARD_REGISTRY.keys())
    try:
        register_standard("CUSTOM_LK", lambda n: n.get("custom_lk") is True)
        assert LalKitabStandardDispatcher().route_node({"id": "N1", "custom_lk": True}) == "CUSTOM_LK"
    finally:
        STANDARD_REGISTRY.pop("CUSTOM_LK", None)


def test_register_lal_kitab_plugin_is_strictly_scoped(tmp_path: Path, monkeypatch):
    """Plugin hooks must be strict no-ops for non-Lal-Kitab specs and validate LAL_KITAB nodes."""
    from symphony_svts.dual_graph import TypeRegistry
    from lal_kitab_plugin import register_lal_kitab_advisor, register_lal_kitab_plugin
    from symphony_svts.schema import DomainSpec

    db = _make_sample_enriched_db(tmp_path / "enriched_rules.db")
    monkeypatch.setenv("LAL_KITAB_RULES_DB_PATH", str(db))

    treg = TypeRegistry()
    register_lal_kitab_plugin(None, treg)
    assert len(treg.spec_hooks) == 1 and len(treg.lint_hooks) == 1 and len(treg.scaffold_hooks) == 1

    # Non-Lal-Kitab spec must remain untouched
    other_spec = DomainSpec(domain="shopping_app", nodes=[{"id": "R1", "type": "Rule", "field": "qty"}], edges=[])
    treg.spec_hooks[0](other_spec)
    assert other_spec.params == {}
    assert treg.lint_hooks[0]({"id": "R1", "type": "Rule", "standard": "FINOS_CDM", "rule_id": "R_FLAG"}, Path("what.yaml")) is None

    # Lal Kitab spec gets enriched and validated
    lk_spec = DomainSpec(domain="lal_kitab_v4", nodes=[{"id": "R_OK", "type": "Rule", "standard": "LAL_KITAB", "rule_id": "R_OK"}], edges=[])
    treg.spec_hooks[0](lk_spec)
    assert lk_spec.params["rarity_threshold"] == 3.5
    assert "epoch_cycle_1" in (lk_spec.temporal_baselines or {})
    assert treg.lint_hooks[0]({"id": "N_OK", "standard": "LAL_KITAB", "rule_id": "R_OK"}, Path("what.yaml")) is None
    assert treg.lint_hooks[0]({"id": "N_FLAG", "standard": "LAL_KITAB", "rule_id": "R_FLAG"}, Path("what.yaml")) is not None

    advisor = register_lal_kitab_advisor()
    assert advisor.check(other_spec) == []
    assert advisor.check(lk_spec) == []
    bad_lk = DomainSpec(domain="lal_kitab_v4", nodes=[{"id": "N_FLAG", "type": "Rule", "standard": "LAL_KITAB", "rule_id": "R_FLAG"}], edges=[])
    assert any("R_FLAG" in msg for msg in advisor.check(bad_lk))
    monkeypatch.delenv("LAL_KITAB_RULES_DB_PATH", raising=False)
    assert advisor.check(bad_lk) == []
    assert advisor.guide(lk_spec)


def test_non_vacuous_oracle_depth_and_reference_dataset_metrics():
    """compute_dual_coverage flags status-only 200 bindings and uncovered ReferenceData tables."""
    from symphony_svts.schema import BindingModel, DomainSpec
    from symphony_svts.tooling.report import compute_dual_coverage

    spec = DomainSpec(
        domain="depth_check",
        nodes=[
            {"id": "How_ApiA", "type": "ApiEndpointState", "endpoint": "/a", "method": "GET"},
            {"id": "Req_StatusOnly", "type": "Requirement"},
            {"id": "Req_WithOracle", "type": "Requirement"},
            {"id": "Ref_PakkaGhar", "type": "ReferenceData"},
            {"id": "Ref_35YrCycle", "type": "ReferenceData"},
        ],
        edges=[],
        bindings=[
            BindingModel(what_id="Req_StatusOnly", how_targets=["How_ApiA"], channel="api", invariant={"expect_status": 200}),
            BindingModel(what_id="Req_WithOracle", how_targets=["How_ApiA"], channel="api", invariant={"expect_status": 200, "assert_payload": {"ok": True}}),
            BindingModel(what_id="Ref_35YrCycle", how_targets=["How_ApiA"], channel="api", policy="all_variants", invariant={"expect_status": 200}),
        ],
    )
    cov = compute_dual_coverage(spec, [])
    assert round(cov["oracle_depth_coverage"], 2) == 0.33
    assert cov["oracle_depth_gaps"] == ["Ref_35YrCycle", "Req_StatusOnly"]
    assert cov["reference_dataset_coverage"] == 0.5
    assert cov["reference_dataset_gaps"] == ["Ref_PakkaGhar"]


def test_audit_ast_node_coverage_flags_unhandled_approved_rules(tmp_path: Path):
    """audit_ast_node_coverage fails loudly on APPROVED DB rules using unhandled rules_engine AST types."""
    import json
    from lal_kitab_plugin import LalKitabAdvisor, audit_ast_node_coverage
    from symphony_svts.schema import DomainSpec

    db = tmp_path / "data" / "enriched_rules.db"
    db.parent.mkdir(parents=True)
    conn = sqlite3.connect(db)
    conn.execute(
        "CREATE TABLE enriched_deterministic_rules (id TEXT PRIMARY KEY, source_rule_id TEXT, source_page INTEGER, audit_status TEXT, duplicate_of TEXT, domain TEXT, description TEXT, condition TEXT, outcome_type TEXT, polarity TEXT, rarity_weight REAL, primary_locus TEXT, confidence_score REAL, vernacular_translation TEXT, sthala_dwelling_vastu TEXT, kaal_era_translation TEXT, patra_lifestyle_karma TEXT, prohibitions_parhez TEXT, remedy_transference_upaya TEXT)"
    )
    conn.execute(
        "INSERT INTO enriched_deterministic_rules VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
        ("R_OK", "S_OK", 1, "APPROVED", None, "marriage", "ok", json.dumps({"type": "placement", "planet": "Sun"}), "x", "pos", 1.0, "", 1.0, "", "", "", "", "", ""),
    )
    conn.execute(
        "INSERT INTO enriched_deterministic_rules VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
        ("R_BAD", "S_BAD", 2, "APPROVED", None, "career", "bad", json.dumps({"type": "AND", "conditions": [{"type": "trade_sector", "sector": "iron"}]}), "x", "neg", 1.0, "", 1.0, "", "", "", "", "", ""),
    )
    conn.commit()
    conn.close()

    eng = tmp_path / "lalkitab" / "rules" / "rules_engine.py"
    eng.parent.mkdir(parents=True)
    eng.write_text('if n_type == "AND": pass\nelif n_type in ("placement", "conjunction"): pass\n', encoding="utf-8")

    errs = audit_ast_node_coverage(db, eng)
    assert len(errs) == 1
    assert "trade_sector" in errs[0] and "R_BAD" in errs[0]
    assert "R_OK" not in errs[0]

    adv_errs = LalKitabAdvisor().check(DomainSpec(domain="lal_kitab_v4", nodes=[], edges=[]), root=tmp_path)
    assert any("trade_sector" in msg for msg in adv_errs)


def test_reference_data_plugin_validates_ssot_and_detects_drift(tmp_path: Path):
    """reference_data adapter validates lalkitab_reference_tables.yaml against canonical Goswami 1952 tables."""
    import yaml
    from lal_kitab_plugin.reference_data import (
        CANONICAL_CYCLE_35YR,
        CANONICAL_DEBILITATION,
        CANONICAL_EXALTATION,
        CANONICAL_LAMP_HOUSES,
        CANONICAL_PAKKA_AAYU,
        CANONICAL_PAKKA_GHAR,
        validate_reference_data_alignment,
    )

    ref_file = tmp_path / "requirements" / "10-reference-dataset" / "lalkitab_reference_tables.yaml"
    ref_file.parent.mkdir(parents=True)
    good = {
        "matrices": {
            "chirag_houses": list(CANONICAL_LAMP_HOUSES),
            "planet_effective_ages": dict(CANONICAL_PAKKA_AAYU),
            "bhagyodaya_ages": dict(CANONICAL_PAKKA_AAYU),
            "cycle_35_year_ranges": [list(r) for r in CANONICAL_CYCLE_35YR],
            "planet_pakka_ghar": dict(CANONICAL_PAKKA_GHAR),
            "exaltation": CANONICAL_EXALTATION,
            "debilitation": CANONICAL_DEBILITATION,
        }
    }
    ref_file.write_text(yaml.safe_dump(good), encoding="utf-8")
    assert validate_reference_data_alignment(tmp_path) == []

    good["matrices"]["chirag_houses"] = [1, 4, 7]
    ref_file.write_text(yaml.safe_dump(good), encoding="utf-8")
    errs = validate_reference_data_alignment(tmp_path)
    assert any("chirag_houses" in e for e in errs)
