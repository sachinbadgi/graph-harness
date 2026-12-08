"""FIBO (Financial Industry Business Ontology) RDF/OWL adapter for SYMPHONY-SVTS."""

from dataclasses import dataclass, field
from pathlib import Path
from typing import Dict, Set, Union
import xml.etree.ElementTree as ET

_OWL = "http://www.w3.org/2002/07/owl#"
_RDF = "http://www.w3.org/1999/02/22-rdf-syntax-ns#"
_RDFS = "http://www.w3.org/2000/01/rdf-schema#"


def _local_name(uri: str) -> str:
    return uri.split("#")[-1] if "#" in uri else uri.split("/")[-1]


@dataclass(frozen=True)
class FiboOntologyIndex:
    """Extracted FIBO OWL classes, object relations, and datatype attributes."""

    classes: frozenset[str]
    relations: frozenset[str]
    attributes: frozenset[str]
    by_file: Dict[str, frozenset[str]] = field(default_factory=dict)
    subclass_of: Dict[str, frozenset[str]] = field(default_factory=dict)

    def has_term(self, term: str) -> bool:
        """Return True if term exists as a FIBO class, relation, or attribute."""
        return term in self.classes or term in self.relations or term in self.attributes

    def is_subclass_of(self, child: str, parent: str) -> bool:
        """Return True if child is a direct or transitive rdfs:subClassOf parent."""
        if child == parent:
            return child in self.classes
        visited: Set[str] = set()
        stack = list(self.subclass_of.get(child, ()))
        while stack:
            curr = stack.pop()
            if curr == parent:
                return True
            if curr not in visited:
                visited.add(curr)
                stack.extend(self.subclass_of.get(curr, ()))
        return False


def parse_fibo_rdf(rdf_path: Union[str, Path]) -> FiboOntologyIndex:
    """Parse a local version-controlled FIBO RDF/XML ontology file."""
    path = Path(rdf_path)
    if not path.exists():
        raise FileNotFoundError(f"FIBO RDF file not found: {path}")
    root = ET.fromstring(path.read_text(encoding="utf-8"))
    classes, relations, attributes = set(), set(), set()
    subclass_map: Dict[str, frozenset[str]] = {}
    for el in root.iter():
        name = _local_name(el.attrib.get(f"{{{_RDF}}}about", ""))
        if not name:
            continue
        if el.tag == f"{{{_OWL}}}Class":
            classes.add(name)
            parents = {
                _local_name(sub.attrib.get(f"{{{_RDF}}}resource", ""))
                for sub in el.findall(f"{{{_RDFS}}}subClassOf")
            }
            parents.discard("")
            if parents:
                subclass_map[name] = frozenset(parents)
        elif el.tag == f"{{{_OWL}}}ObjectProperty":
            relations.add(name)
        elif el.tag == f"{{{_OWL}}}DatatypeProperty":
            attributes.add(name)
    file_terms = frozenset(classes | relations | attributes)
    return FiboOntologyIndex(
        classes=frozenset(classes),
        relations=frozenset(relations),
        attributes=frozenset(attributes),
        by_file={path.name: file_terms},
        subclass_of=subclass_map,
    )


def load_fibo_directory(fibo_dir: Union[str, Path] = "standards/fibo") -> FiboOntologyIndex:
    """Load and merge all FIBO RDF/XML files from a local standards directory."""
    directory = Path(fibo_dir)
    classes, relations, attributes = set(), set(), set()
    by_file: Dict[str, frozenset[str]] = {}
    subclass_acc: Dict[str, Set[str]] = {}
    for rdf_file in sorted(directory.glob("*.rdf")):
        idx = parse_fibo_rdf(rdf_file)
        classes.update(idx.classes)
        relations.update(idx.relations)
        attributes.update(idx.attributes)
        by_file.update(idx.by_file)
        for child, parents in idx.subclass_of.items():
            subclass_acc.setdefault(child, set()).update(parents)
    return FiboOntologyIndex(
        classes=frozenset(classes),
        relations=frozenset(relations),
        attributes=frozenset(attributes),
        by_file=by_file,
        subclass_of={k: frozenset(v) for k, v in subclass_acc.items()},
    )


def validate_fibo_ref(ref: str, index: FiboOntologyIndex) -> bool:
    """Validate a FIBO standard_ref (e.g. 'Guaranty.rdf#hasGuarantor' or 'CollateralizedLoan')."""
    if "#" in ref:
        file_part, term = ref.split("#", 1)
        file_part, term = file_part.strip(), term.strip()
        if not term:
            return False
        if file_part and index.by_file:
            return file_part in index.by_file and term in index.by_file[file_part]
        return index.has_term(term)
    term = ref.strip()
    return bool(term) and index.has_term(term)
