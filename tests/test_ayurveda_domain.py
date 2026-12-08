from symphony_svts.ayurveda.ayurjnanam import (
    AYURJNANAM_ENTITY_TYPES,
    AYURJNANAM_RELATION_TYPES,
    AyurvedaOntologyIndex,
    validate_ayurveda_ref,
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
