"""FIBO (Financial Industry Business Ontology) RDF/OWL adapter for SYMPHONY-SVTS."""

from dataclasses import dataclass
from pathlib import Path
from typing import Union
import xml.etree.ElementTree as ET

_OWL = "http://www.w3.org/2002/07/owl#"
_RDF = "http://www.w3.org/1999/02/22-rdf-syntax-ns#"


@dataclass(frozen=True)
class FiboOntologyIndex:
    """Extracted FIBO OWL classes, object relations, and datatype attributes."""

    classes: frozenset[str]
    relations: frozenset[str]
    attributes: frozenset[str]

    def has_term(self, term: str) -> bool:
        """Return True if term exists as a FIBO class, relation, or attribute."""
        return term in self.classes or term in self.relations or term in self.attributes


def parse_fibo_rdf(rdf_path: Union[str, Path]) -> FiboOntologyIndex:
    """Parse a local version-controlled FIBO RDF/XML ontology file."""
    path = Path(rdf_path)
    if not path.exists():
        raise FileNotFoundError(f"FIBO RDF file not found: {path}")
    root = ET.fromstring(path.read_text(encoding="utf-8"))
    classes, relations, attributes = set(), set(), set()
    for el in root:
        about = el.attrib.get(f"{{{_RDF}}}about", "")
        name = about.split("#")[-1] if "#" in about else about.split("/")[-1]
        if not name:
            continue
        if el.tag == f"{{{_OWL}}}Class":
            classes.add(name)
        elif el.tag == f"{{{_OWL}}}ObjectProperty":
            relations.add(name)
        elif el.tag == f"{{{_OWL}}}DatatypeProperty":
            attributes.add(name)
    return FiboOntologyIndex(
        classes=frozenset(classes),
        relations=frozenset(relations),
        attributes=frozenset(attributes),
    )


def load_fibo_directory(fibo_dir: Union[str, Path] = "standards/fibo") -> FiboOntologyIndex:
    """Load and merge all FIBO RDF/XML files from a local standards directory."""
    directory = Path(fibo_dir)
    classes, relations, attributes = set(), set(), set()
    for rdf_file in sorted(directory.glob("*.rdf")):
        idx = parse_fibo_rdf(rdf_file)
        classes.update(idx.classes)
        relations.update(idx.relations)
        attributes.update(idx.attributes)
    return FiboOntologyIndex(
        classes=frozenset(classes),
        relations=frozenset(relations),
        attributes=frozenset(attributes),
    )


def validate_fibo_ref(ref: str, index: FiboOntologyIndex) -> bool:
    """Validate a FIBO standard_ref (e.g. 'Guaranty.rdf#hasGuarantor' or 'CollateralizedLoan')."""
    term = ref.split("#", 1)[-1].strip()
    return bool(term) and index.has_term(term)
