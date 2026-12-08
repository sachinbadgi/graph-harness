"""AyurJnanam ontology schema, seed corpus index, and reference validation."""

from __future__ import annotations

import json
import re
from pathlib import Path
from typing import Any, Dict, List, Optional, Union

AYURJNANAM_ENTITY_TYPES: frozenset[str] = frozenset(
    {
        "Dravya",
        "Yoga",
        "Phytochemical",
        "Rasa",
        "Guna",
        "Virya",
        "Vipaka",
        "Dosha",
        "Dhatu",
        "Srotas",
        "Mala",
        "Agni",
        "Nidana",
        "Samprapti",
        "Lakshana",
        "Roga",
        "Anupana",
        "Matra",
        "Pathya",
        "Apathya",
        "Karma",
        "Shloka",
        "Corpus",
        "ProteinTarget",
        "NighantuParyaya",
    }
)

AYURJNANAM_RELATION_TYPES: frozenset[str] = frozenset(
    {
        "HAS_RASA",
        "HAS_GUNA",
        "HAS_VIRYA",
        "HAS_VIPAKA",
        "PACIFIES_DOSHA",
        "AGGRAVATES_DOSHA",
        "INDICATED_IN",
        "CONTRAINDICATED_IN",
        "CONTAINS_DRAVYA",
        "CONTAINS_PHYTOCHEMICAL",
        "TARGETS_PROTEIN",
        "CAUSES_SAMPRAPTI",
        "MANIFESTS_LAKSHANA",
        "PROGRESSES_TO_ROGA",
        "TREATED_BY_YOGA",
        "TREATED_BY_DRAVYA",
        "REQUIRES_ANUPANA",
        "HAS_MATRA",
        "HAS_PATHYA",
        "HAS_APATHYA",
        "EXHIBITS_KARMA",
        "HAS_SYNONYM",
        "ATTESTED_IN",
        "SOURCED_FROM",
        "MAPPED_TO_MESH",
        "MAPPED_TO_DOID",
        "AFFECTS_DHATU",
        "AFFECTS_SROTAS",
        "MODULATES_AGNI",
    }
)

_ENTITY_TYPE_LOOKUP: Dict[str, str] = {}
for _etype in AYURJNANAM_ENTITY_TYPES:
    _ENTITY_TYPE_LOOKUP[_etype.upper()] = _etype
    _ENTITY_TYPE_LOOKUP[re.sub(r"(?<!^)(?=[A-Z])", "_", _etype).upper()] = _etype

_DEFAULT_SEED_PATH = (
    Path(__file__).resolve().parents[3] / "standards" / "ayurveda" / "seed_corpus.json"
)
_MESH_RE = re.compile(r"^MeSH:[A-Za-z0-9]+$")
_DOID_RE = re.compile(r"^DOID:[0-9]+$")


class AyurvedaOntologyIndex:
    """Deterministic in-memory index over the AyurJnanam seed corpus."""

    def __init__(
        self,
        entities: List[Dict[str, Any]],
        edges: Optional[List[Dict[str, Any]]] = None,
    ) -> None:
        self._entities: Dict[str, Dict[str, Any]] = {}
        self._synonyms: Dict[str, str] = {}
        self._ref_to_id: Dict[str, str] = {}
        self.edges: List[Dict[str, Any]] = list(edges or [])

        for entity in entities:
            node_id = entity["id"]
            self._entities[node_id] = entity
            self._index_term(node_id, node_id)

            for field in ("name", "botanical_name", "mesh_id", "doid_id", "uri"):
                self._index_term(entity.get(field), node_id)

            for syn in entity.get("synonyms") or []:
                self._index_term(syn, node_id)

            ayur_ref = entity.get("ayur_ref")
            if isinstance(ayur_ref, str) and ayur_ref.strip():
                self._ref_to_id[ayur_ref.strip().upper()] = node_id

    def _index_term(self, term: Any, node_id: str) -> None:
        if not isinstance(term, str):
            return
        normalized = term.strip().casefold()
        if normalized and normalized not in self._synonyms:
            self._synonyms[normalized] = node_id

    @classmethod
    def from_seed(
        cls, seed_path: Optional[Union[str, Path]] = None
    ) -> "AyurvedaOntologyIndex":
        """Load an AyurvedaOntologyIndex from a seed corpus JSON file."""
        path = Path(seed_path) if seed_path is not None else _DEFAULT_SEED_PATH
        with path.open("r", encoding="utf-8") as fh:
            payload = json.load(fh)
        return cls(
            entities=payload.get("entities", []),
            edges=payload.get("edges", []),
        )

    def resolve_synonym(self, term: str) -> Optional[str]:
        """Resolve a synonym, name, or external identifier to a canonical node ID."""
        if not isinstance(term, str) or not term.strip():
            return None
        return self._synonyms.get(term.strip().casefold())

    def resolve_ref(self, ref: str) -> Optional[str]:
        """Resolve an AYUR:<TYPE>:<NAME> reference to a canonical node ID."""
        if not isinstance(ref, str) or not ref.strip():
            return None
        return self._ref_to_id.get(ref.strip().upper())

    def get_entity(self, node_id: str) -> Optional[Dict[str, Any]]:
        """Return the entity record for a canonical node ID, if present."""
        return self._entities.get(node_id)

    def is_valid_entity_type(self, entity_type: str) -> bool:
        """Return True if entity_type is in AYURJNANAM_ENTITY_TYPES."""
        return entity_type in AYURJNANAM_ENTITY_TYPES

    def is_valid_relation_type(self, relation_type: str) -> bool:
        """Return True if relation_type is in AYURJNANAM_RELATION_TYPES."""
        return relation_type in AYURJNANAM_RELATION_TYPES

    def list_entities(
        self, entity_type: Optional[str] = None
    ) -> List[Dict[str, Any]]:
        """List all indexed entities, optionally filtered by entity_type."""
        if entity_type is None:
            return list(self._entities.values())
        return [
            entity
            for entity in self._entities.values()
            if entity.get("type") == entity_type
        ]


def validate_ayurveda_ref(
    ref: str, index: Optional[AyurvedaOntologyIndex] = None
) -> bool:
    """Validate an AYUR:<TYPE>:<NAME>, MeSH:<ID>, or DOID:<ID> reference."""
    if not isinstance(ref, str):
        return False
    candidate = ref.strip()
    if not candidate:
        return False

    if _MESH_RE.fullmatch(candidate) or _DOID_RE.fullmatch(candidate):
        return True

    if candidate.startswith("AYUR:"):
        parts = candidate.split(":", 2)
        if len(parts) != 3:
            return False
        type_part = parts[1].strip()
        name_part = parts[2].strip()
        if not type_part or not name_part:
            return False
        canonical_type = _ENTITY_TYPE_LOOKUP.get(type_part.upper())
        if canonical_type is None:
            return False
        if index is None:
            return True

        node_id = index.resolve_ref(candidate)
        if node_id is None:
            node_id = index.resolve_synonym(name_part)
        if node_id is None:
            node_id = index.resolve_synonym(
                f"{canonical_type.lower()}:{name_part.lower()}"
            )
        if node_id is None:
            return False

        entity = index.get_entity(node_id)
        return entity is not None and entity.get("type") == canonical_type

    return False
