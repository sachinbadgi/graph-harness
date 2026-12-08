from symphony_svts.ayurveda.ayurjnanam import (
    AYURJNANAM_ENTITY_TYPES,
    AYURJNANAM_RELATION_TYPES,
    AyurvedaOntologyIndex,
    validate_ayurveda_ref,
)
from symphony_svts.ayurveda.chikitsa import (
    ChikitsaReasoner,
    ClinicalCase,
    ContraindicationStatus,
)
from symphony_svts.ayurveda.dravyaguna import (
    DoshaEffect,
    DravyagunaEvaluator,
    DravyaProfile,
)
from symphony_svts.ayurveda.kg import AyurvedaKnowledgeGraph
from symphony_svts.ayurveda.sanskrit import (
    EpistemicType,
    SanskritPipeline,
    StagedTriple,
    to_slp1,
)


def test_ayurjnanam_ontology_counts_and_synonym_resolution():
    assert len(AYURJNANAM_ENTITY_TYPES) == 25
    assert len(AYURJNANAM_RELATION_TYPES) == 29
    idx = AyurvedaOntologyIndex.from_seed()
    assert idx.resolve_synonym("Guduchi") == "dravya:guduci"
    assert idx.resolve_synonym("Amrita") == "dravya:guduci"
    assert validate_ayurveda_ref("AYUR:DRAVYA:GUDUCI", idx) is True
    assert validate_ayurveda_ref("AYUR:UNKNOWN:XYZ", idx) is False


def test_ayurjnanam_edge_cases_and_index_methods():
    idx = AyurvedaOntologyIndex.from_seed()

    # Case-insensitivity and whitespace handling
    assert idx.resolve_synonym("  guduchi  ") == "dravya:guduci"
    assert idx.resolve_synonym("amrita") == "dravya:guduci"
    assert idx.resolve_ref("  ayur:dravya:guduci  ") == "dravya:guduci"

    # None and empty/whitespace inputs
    assert idx.resolve_synonym("") is None
    assert idx.resolve_synonym("   ") is None
    assert idx.resolve_synonym(None) is None  # type: ignore[arg-type]
    assert validate_ayurveda_ref("", idx) is False
    assert validate_ayurveda_ref("   ", idx) is False
    assert validate_ayurveda_ref(None, idx) is False  # type: ignore[arg-type]

    # MeSH and DOID reference validation
    assert validate_ayurveda_ref("MeSH:D003371", idx) is True
    assert validate_ayurveda_ref("DOID:0050117", idx) is True
    assert validate_ayurveda_ref("MeSH:", idx) is False
    assert validate_ayurveda_ref("DOID:abc", idx) is False

    # Malformed AYUR reference with whitespace-only name segment
    assert validate_ayurveda_ref("AYUR:DRAVYA:   ", idx) is False
    assert validate_ayurveda_ref("AYUR:DRAVYA:", idx) is False

    # Entity lookup, listing, and type validation helpers
    guduci = idx.get_entity("dravya:guduci")
    assert guduci is not None
    assert guduci["botanical_name"] == "Tinospora cordifolia"
    assert idx.get_entity("dravya:nonexistent") is None

    all_entities = idx.list_entities()
    dravyas = idx.list_entities("Dravya")
    assert len(all_entities) > len(dravyas)
    assert len(dravyas) == 15

    assert idx.is_valid_entity_type("Dravya") is True
    assert idx.is_valid_entity_type("UnknownType") is False
    assert idx.is_valid_relation_type("INDICATED_IN") is True
    assert idx.is_valid_relation_type("UNKNOWN_REL") is False


def test_four_boundary_sanskrit_pipeline_provenance_and_staging():
    assert to_slp1("guḍūcī") == "guqUcI"
    pipeline = SanskritPipeline()
    result = pipeline.run_verse(
        text="guḍūcī kaṭukā tiktā uṣṇā jvaraharā",
        corpus="bhavaprakasha",
        section="guducyadivarga",
        verse="1.8",
    )
    assert result.uri_prefix == "bhavaprakasha:guducyadivarga:1.8"
    assert len(result.tokens) >= 5
    assert all(t.karaka_role is not None for t in result.tokens)
    assert any(
        tr.predicate == "HAS_RASA" and tr.epistemic_type == EpistemicType.DOCTRINAL_IDENTITY
        for tr in result.staged_triples
    )


def test_sanskrit_pipeline_edge_cases_and_grounding_gate():
    assert to_slp1("kaṭukā") == "kawukA"
    assert to_slp1("uṣṇā") == "uzRA"
    assert to_slp1("") == ""

    pipeline = SanskritPipeline()

    # Empty and whitespace inputs
    empty_res = pipeline.run_verse("   \n  ", "bhavaprakasha", "guducyadivarga", "1.0")
    assert empty_res.slp1_text == ""
    assert empty_res.tokens == []
    assert empty_res.staged_triples == []

    # Devanagari input produces identical SLP1 and compound decomposition
    deva_res = pipeline.run_verse(
        text="गुडूची कटुका तिक्ता उष्णा ज्वरहरा",
        corpus="bhavaprakasha",
        section="guducyadivarga",
        verse="1.8",
    )
    assert deva_res.slp1_text == "guqUcI kawukA tiktA uzRA jvaraharA"
    assert [t.slp1 for t in deva_res.tokens[-2:]] == ["jvara", "harA"]
    assert any(
        tr.subject_id == "dravya:guduci"
        and tr.predicate == "INDICATED_IN"
        and tr.object_id == "roga:jvara"
        and tr.epistemic_type == EpistemicType.COMPOUND_INTERNAL
        and tr.grounded is True
        and tr.validation_errors == []
        for tr in deva_res.staged_triples
    )

    # Lemma-grounding gate rejects ungrounded subject or compound object
    ungrounded_res = pipeline.run_verse(
        text="ajñātadravya ajñātarogaharā",
        corpus="test",
        section="sec",
        verse="1.1",
    )
    assert len(ungrounded_res.staged_triples) == 1
    rejected = ungrounded_res.staged_triples[0]
    assert rejected.grounded is False
    assert "ungrounded_subject" in rejected.validation_errors
    assert "ungrounded_object" in rejected.validation_errors

    # Boundary 4 rejects disallowed predicates via local allow-list
    bad_pred = pipeline.validate_staged_triple(
        rejected.__class__(
            subject_id="dravya:guduci",
            predicate="INVENTED_PREDICATE",
            object_id="roga:jvara",
            epistemic_type=EpistemicType.DOCTRINAL_IDENTITY,
            provenance_uri="test:sec:1.1:1:0",
            confidence=0.9,
            grounded=True,
        )
    )
    assert bad_pred.grounded is False
    assert any(err.startswith("disallowed_predicate:") for err in bad_pred.validation_errors)


def test_dravyaguna_rgvv_and_dosha_karma():
    evaluator = DravyagunaEvaluator()
    profile = DravyaProfile(
        id="dravya:guduci",
        name="Guduchi",
        rasas=("Tikta", "Kashaya"),
        gunas=("Laghu", "Snigdha"),
        virya="Ushna",
        vipaka="Madhura",
        dosha_karma={"Vata": -1, "Pitta": -1, "Kapha": -1},
    )
    score = evaluator.evaluate(profile)
    assert score.tridosha_balancing is True
    assert score.net_effect["Pitta"] == DoshaEffect.PACIFIES


def test_dravyaguna_edge_cases_and_formulation():
    evaluator = DravyagunaEvaluator()

    # Inferred RGVV scoring without explicit dosha_karma (Shunthi-like warming profile)
    shunthi = DravyaProfile(
        id="dravya:shunthi",
        name="Shunthi",
        rasas=("Katu",),
        gunas=("Laghu", "Snigdha"),
        virya="Ushna",
        vipaka="Madhura",
        phytochemicals=("gingerol", "shogaol"),
        protein_targets=("TRPV1", "COX2"),
    )
    shunthi_score = evaluator.evaluate(shunthi)
    # Katu (+1,+1,-1) + Laghu (+1,0,-1) + Snigdha (-1,+1,+1) + Ushna (-1,+1,-1) + Madhura (-1,-1,+1)
    assert shunthi_score.net_scores == {"Vata": -1, "Pitta": 2, "Kapha": -1}
    assert shunthi_score.net_effect["Vata"] == DoshaEffect.PACIFIES
    assert shunthi_score.net_effect["Pitta"] == DoshaEffect.AGGRAVATES
    assert shunthi_score.net_effect["Kapha"] == DoshaEffect.PACIFIES
    assert shunthi_score.tridosha_balancing is False
    assert shunthi_score.thermal_potency == "Ushna"
    assert shunthi_score.post_digestive_effect == "Madhura"
    assert shunthi_score.phytochemical_count == 2
    assert shunthi_score.target_count == 2

    # Invalid and empty Rasa/Guna/Virya/Vipaka handling
    empty_profile = DravyaProfile(
        id="dravya:unknown",
        name="Unknown",
        rasas=("", "InvalidRasa"),
        gunas=("UnknownGuna",),
        virya="InvalidVirya",
        vipaka="",
    )
    empty_score = evaluator.evaluate(empty_profile)
    assert empty_score.net_scores == {"Vata": 0, "Pitta": 0, "Kapha": 0}
    assert all(eff == DoshaEffect.NEUTRAL for eff in empty_score.net_effect.values())
    assert empty_score.tridosha_balancing is False
    assert empty_score.thermal_potency == "Unknown"
    assert empty_score.post_digestive_effect == "Unknown"

    # Multi-herb formulation aggregation (Triphala-style balancing)
    amalaki = DravyaProfile(
        id="dravya:amalaki",
        name="Amalaki",
        rasas=("Amla", "Madhura", "Tikta", "Kashaya"),
        gunas=("Laghu", "Ruksha"),
        virya="Shita",
        vipaka="Madhura",
        dosha_karma={"Vata": -1, "Pitta": -1, "Kapha": 0},
        phytochemicals=("ascorbic_acid", "gallic_acid"),
        protein_targets=("NFKB1", "COX2"),
    )
    bibhitaki = DravyaProfile(
        id="dravya:bibhitaki",
        name="Bibhitaki",
        rasas=("Kashaya",),
        gunas=("Ruksha", "Laghu"),
        virya="Ushna",
        vipaka="Madhura",
        dosha_karma={"Vata": 0, "Pitta": -1, "Kapha": -1},
        phytochemicals=("gallic_acid", "ellagic_acid"),
        protein_targets=("PPARG",),
    )
    yoga = evaluator.evaluate_formulation([shunthi, amalaki, bibhitaki], name="Trikatu Amalaki Yoga")
    assert yoga.dravya_id == "yoga:trikatu_amalaki_yoga"
    assert yoga.net_scores == {"Vata": -2, "Pitta": 0, "Kapha": -2}
    assert yoga.net_effect["Vata"] == DoshaEffect.PACIFIES
    assert yoga.net_effect["Pitta"] == DoshaEffect.NEUTRAL
    assert yoga.net_effect["Kapha"] == DoshaEffect.PACIFIES
    assert yoga.tridosha_balancing is False
    assert yoga.thermal_potency == "Balanced"
    assert yoga.post_digestive_effect == "Madhura"
    assert yoga.phytochemical_count == 5
    assert yoga.target_count == 4

    # Empty formulation
    empty_yoga = evaluator.evaluate_formulation([])
    assert empty_yoga.dravya_id == "yoga:yoga"
    assert empty_yoga.net_scores == {"Vata": 0, "Pitta": 0, "Kapha": 0}
    assert empty_yoga.tridosha_balancing is False


def test_chikitsa_nidana_chain_and_apathya_contraindication():
    reasoner = ChikitsaReasoner()
    case = ClinicalCase(
        prakriti="Pitta",
        aggravated_doshas=("Pitta",),
        lakshanas=("Daha", "Jvara"),
        candidate_dravya="dravya:maricha",
        dravya_virya="Ushna",
        apathya_conditions=("Pitta-vriddhi", "Amlapitta"),
    )
    advisory = reasoner.evaluate_case(case)
    assert advisory.contraindication == ContraindicationStatus.CONTRAINDICATED
    assert len(advisory.warnings) >= 1
    assert advisory.prakriti_compatible is False
    assert len(advisory.chain) == 6
    assert advisory.chain[0].startswith("Nidana:")
    assert advisory.chain[-1].startswith("Anupana:")


def test_chikitsa_edge_cases_safe_caution_patient_conditions_and_anupana():
    reasoner = ChikitsaReasoner()

    # SAFE case: Guduchi (Ushna virya, but Pitta-pacifying dosha_karma) in Pitta case
    safe_case = ClinicalCase(
        prakriti="Pitta",
        aggravated_doshas=("Pitta",),
        nidanas=("Atapa-sevana", "Katu-ahara"),
        samprapti="Pitta-prakopa in Amashaya",
        lakshanas=("Jvara", "Daha"),
        roga="Jvara",
        candidate_dravya="dravya:guduci",
        dravya_virya="Ushna",
        dravya_dosha_karma={"Vata": -1, "Pitta": -1, "Kapha": -1},
    )
    safe_adv = reasoner.evaluate_case(safe_case)
    assert safe_adv.contraindication == ContraindicationStatus.SAFE
    assert safe_adv.warnings == ()
    assert safe_adv.prakriti_compatible is True
    assert "Milk" in safe_adv.recommended_anupana or "Honey" in safe_adv.recommended_anupana
    assert safe_adv.chain == (
        "Nidana: Atapa-sevana, Katu-ahara",
        "Samprapti: Pitta-prakopa in Amashaya",
        "Lakshana: Jvara, Daha",
        "Roga: Jvara",
        "Dravya: dravya:guduci",
        f"Anupana: {safe_adv.recommended_anupana}",
    )

    # CAUTION case: Shita virya with Vata aggravation (without Vata-pacifying karma)
    caution_case = ClinicalCase(
        prakriti="Vata",
        aggravated_doshas=("Vata",),
        lakshanas=("Sandhishula",),
        candidate_dravya="dravya:amalaki",
        dravya_virya="Shita",
        dravya_dosha_karma={"Vata": 0, "Pitta": -1, "Kapha": 0},
    )
    caution_adv = reasoner.evaluate_case(caution_case)
    assert caution_adv.contraindication == ContraindicationStatus.CAUTION
    assert len(caution_adv.warnings) >= 1
    assert caution_adv.prakriti_compatible is False
    assert caution_adv.recommended_anupana == "Warm Water (Ushnodaka)"

    # patient_conditions apathya match -> CONTRAINDICATED
    patient_cond_case = ClinicalCase(
        prakriti="Kapha",
        aggravated_doshas=("Kapha",),
        candidate_dravya="dravya:shunthi",
        dravya_virya="Ushna",
        apathya_conditions=("Garbhini", "Raktapitta"),
        patient_conditions=("Garbhini",),
        anupana="Madhu",
    )
    pc_adv = reasoner.evaluate_case(patient_cond_case)
    assert pc_adv.contraindication == ContraindicationStatus.CONTRAINDICATED
    assert any("Garbhini" in w for w in pc_adv.warnings)
    assert pc_adv.recommended_anupana == "Madhu"

    # lakshanas & roga apathya match -> CONTRAINDICATED
    lakshana_roga_case = ClinicalCase(
        prakriti="Kapha",
        lakshanas=("Atisara",),
        roga="Raktapitta",
        candidate_dravya="dravya:haritaki",
        apathya_conditions=("Atisara", "Raktapitta"),
    )
    lr_adv = reasoner.evaluate_case(lakshana_roga_case)
    assert lr_adv.contraindication == ContraindicationStatus.CONTRAINDICATED
    assert any("lakshana 'Atisara'" in w for w in lr_adv.warnings)
    assert any("roga 'Raktapitta'" in w for w in lr_adv.warnings)

    # dravya_dosha_karma prakriti aggravation -> CAUTION
    karma_aggravation_case = ClinicalCase(
        prakriti="Vata-Pitta",
        candidate_dravya="dravya:maricha",
        dravya_dosha_karma={"Vata": 0, "Pitta": 1, "Kapha": -1},
    )
    ka_adv = reasoner.evaluate_case(karma_aggravation_case)
    assert ka_adv.contraindication == ContraindicationStatus.CAUTION
    assert ka_adv.prakriti_compatible is False
    assert any("aggravates 'Pitta'" in w for w in ka_adv.warnings)

    # Shita virya with non-aggravated Kapha prakriti -> CAUTION with warning (consistent state)
    shita_prakriti_case = ClinicalCase(
        prakriti="Kapha",
        candidate_dravya="dravya:shatavari",
        dravya_virya="Shita",
        dravya_dosha_karma={"Vata": -1, "Pitta": -1, "Kapha": 0},
    )
    sp_adv = reasoner.evaluate_case(shita_prakriti_case)
    assert sp_adv.contraindication == ContraindicationStatus.CAUTION
    assert sp_adv.prakriti_compatible is False
    assert len(sp_adv.warnings) >= 1


def test_kg_hydration_traversal_and_cypher_rdf_export(tmp_path):
    with AyurvedaKnowledgeGraph(db_path=str(tmp_path / "ayurveda.db")) as kg:
        kg.bootstrap_seed()
        hood = kg.neighborhood("dravya:guduci", depth=1)
        assert len(hood["nodes"]) >= 3
        assert len(hood["edges"]) >= 2
        cypher = kg.export_cypher()
        assert "MERGE" in cypher and "dravya:guduci" in cypher
        ttl = kg.export_turtle()
        assert "@prefix ayur:" in ttl


def test_kg_search_staging_lifecycle_paths_and_jsonld(tmp_path):
    db_file = tmp_path / "ayurveda_edge.db"
    kg = AyurvedaKnowledgeGraph(db_path=str(db_file))

    first_boot = kg.bootstrap_seed()
    second_boot = kg.bootstrap_seed()
    assert first_boot["nodes_added"] > 0
    assert second_boot["nodes_added"] == 0
    assert second_boot["edges_added"] == 0

    # search() including synonym match "Amrita" -> dravya:guduci
    syn_hits = kg.search("Amrita")
    assert len(syn_hits) >= 1
    assert syn_hits[0]["id"] == "dravya:guduci"
    dravya_hits = kg.search("Tinospora", entity_type="Dravya")
    assert any(hit["id"] == "dravya:guduci" for hit in dravya_hits)

    # Missing node neighborhood returns empty nodes/edges
    missing_hood = kg.neighborhood("dravya:nonexistent", depth=2)
    assert missing_hood == {"center": "dravya:nonexistent", "nodes": [], "edges": []}

    # stage_triple -> approve_staged_triple -> neighborhood
    staged_id = kg.stage_triple(
        StagedTriple(
            subject_id="dravya:guduci",
            predicate="EXHIBITS_KARMA",
            object_id="karma:rasayana",
            epistemic_type=EpistemicType.DOCTRINAL_IDENTITY,
            provenance_uri="bhavaprakasha:guducyadivarga:1.8:1:0",
            confidence=0.95,
            grounded=True,
        )
    )
    kg.add_node({"id": "karma:rasayana", "type": "Karma", "name": "Rasayana"})
    assert any(item["id"] == staged_id and item["status"] == "STAGED" for item in kg.list_staged("STAGED"))

    approved = kg.approve_staged_triple(staged_id)
    assert approved["status"] == "VERIFIED"
    hood = kg.neighborhood("dravya:guduci", depth=1)
    assert any(
        e["source"] == "dravya:guduci"
        and e["relation"] == "EXHIBITS_KARMA"
        and e["target"] == "karma:rasayana"
        for e in hood["edges"]
    )

    # reject_staged_triple
    rejected_id = kg.stage_triple(
        {
            "subject_id": "dravya:guduci",
            "predicate": "CONTRAINDICATED_IN",
            "object_id": "roga:jvara",
            "provenance_uri": "test:1",
            "confidence": 0.2,
            "grounded": False,
        }
    )
    rejected = kg.reject_staged_triple(rejected_id, reason="Contradicts classical indication")
    assert rejected["status"] == "REJECTED"
    assert rejected["rejection_reason"] == "Contradicts classical indication"
    assert any(item["id"] == rejected_id for item in kg.list_staged("REJECTED"))

    # nidana_chikitsa_paths & stats
    paths = kg.nidana_chikitsa_paths("roga:jvara")
    assert any(
        p[0] == "nidana:agnimandya_nidana" and "roga:jvara" in p and "dravya:guduci" in p
        for p in paths
    )
    lakshana_paths = kg.nidana_chikitsa_paths("lakshana:santapa")
    assert len(lakshana_paths) >= 1

    st = kg.stats()
    assert st["nodes"] >= 30
    assert st["edges"] >= 30
    assert st["verified"] == 1
    assert st["rejected"] == 1
    assert st["staged"] == 0
    assert st["provenance"] >= 1

    # export_jsonld()
    jsonld = kg.export_jsonld()
    assert "@context" in jsonld
    assert "@graph" in jsonld
    assert any(node["@id"] == "dravya:guduci" for node in jsonld["@graph"])

    # Duplicate add_edge is idempotent and does not duplicate provenance
    prov_before = kg.stats()["provenance"]
    kg.add_edge(
        "dravya:guduci",
        "EXHIBITS_KARMA",
        "karma:rasayana",
        provenance={"provenance_uri": "dup:test"},
    )
    assert kg.stats()["provenance"] == prov_before

    # Re-opening persisted DB preserves nodes and approved edges
    kg.close()
    with AyurvedaKnowledgeGraph(db_path=str(db_file)) as reloaded:
        reloaded_hood = reloaded.neighborhood("dravya:guduci", depth=1)
        assert any(e["target"] == "karma:rasayana" for e in reloaded_hood["edges"])


def test_dispatcher_and_2i_safety_gate():
    from symphony_svts.ayurveda import (
        AyurvedaInvariantComposer,
        AyurvedaStandardDispatcher,
        StandardType,
    )

    d = AyurvedaStandardDispatcher()
    assert d.route_node({"type": "Dravya"}) == StandardType.DRAVYAGUNA
    assert d.route_node({"type": "Shloka"}) == StandardType.SANSKRIT_NLP
    composer = AyurvedaInvariantComposer()
    gate = composer.evaluate_2i_chikitsa_gate(
        case=ClinicalCase(
            prakriti="Pitta",
            aggravated_doshas=("Pitta",),
            lakshanas=("Jvara",),
            candidate_dravya="dravya:guduci",
            dravya_virya="Ushna",
            apathya_conditions=(),
        ),
        profile=DravyaProfile(
            id="dravya:guduci",
            name="Guduchi",
            rasas=("Tikta",),
            gunas=("Laghu",),
            virya="Ushna",
            vipaka="Madhura",
            dosha_karma={"Vata": -1, "Pitta": -1, "Kapha": -1},
        ),
    )
    assert gate.is_safe is True
    assert gate.is_satisfied is True
    assert gate.tridosha_balancing is True
    assert gate.contraindication == ContraindicationStatus.SAFE


def test_dispatcher_and_2i_safety_gate_edge_cases():
    import pytest

    from symphony_svts.ayurveda import (
        AyurvedaInvariantComposer,
        AyurvedaStandardDispatcher,
        StandardType,
    )

    d = AyurvedaStandardDispatcher()

    # standard_ref routing (AYUR:*, MeSH:*, DOID:*)
    assert d.route_node({"standard_ref": "AYUR:DRAVYA:GUDUCI"}) == StandardType.AYURJNANAM
    assert d.route_node({"standard_ref": "MeSH:D003371"}) == StandardType.AYURJNANAM
    assert d.route_node({"standard_ref": "DOID:0050117"}) == StandardType.AYURJNANAM

    # Explicit standard & remaining node types
    assert d.route_node({"standard": "CHIKITSA", "type": "Dravya"}) == StandardType.CHIKITSA
    assert d.route_node({"type": "Nidana"}) == StandardType.CHIKITSA
    assert d.route_node({"type": "KnowledgeGraph"}) == StandardType.KNOWLEDGE_GRAPH
    assert d.route_node({"type": "UnknownType"}) == StandardType.AYURJNANAM

    # strict=True raises ValueError on unknown node type
    with pytest.raises(ValueError, match="Unknown node standard"):
        d.route_node({"type": "UnknownType"}, strict=True)

    # 2i gate returning is_safe=False / is_satisfied=False on contraindicated case
    composer = AyurvedaInvariantComposer()
    contraindicated_gate = composer.evaluate_2i_chikitsa_gate(
        case=ClinicalCase(
            prakriti="Pitta",
            aggravated_doshas=("Pitta",),
            lakshanas=("Daha", "Amlapitta"),
            apathya_conditions=("Pitta-vriddhi", "Amlapitta"),
        ),
        profile=DravyaProfile(
            id="dravya:maricha",
            name="Maricha",
            rasas=("Katu",),
            gunas=("Laghu", "Tikshna"),
            virya="Ushna",
            vipaka="Katu",
        ),
    )
    assert contraindicated_gate.is_safe is False
    assert contraindicated_gate.is_satisfied is False
    assert contraindicated_gate.contraindication == ContraindicationStatus.CONTRAINDICATED
    assert contraindicated_gate.tridosha_balancing is False
    assert len(contraindicated_gate.warnings) >= 1
    assert any("dravya:maricha" in step for step in contraindicated_gate.chain)

