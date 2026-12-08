from symphony_svts.ayurveda.ayurjnanam import (
    AYURJNANAM_ENTITY_TYPES,
    AYURJNANAM_RELATION_TYPES,
    AyurvedaOntologyIndex,
    validate_ayurveda_ref,
)
from symphony_svts.ayurveda.dravyaguna import (
    DoshaEffect,
    DravyagunaEvaluator,
    DravyaProfile,
)
from symphony_svts.ayurveda.sanskrit import (
    EpistemicType,
    SanskritPipeline,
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

