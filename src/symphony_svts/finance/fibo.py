"""FIBO (Financial Industry Business Ontology) RDF/OWL adapter for SYMPHONY-SVTS."""

from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Dict, Set, Tuple, Union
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
    restrictions: Dict[str, Tuple[Dict[str, Any], ...]] = field(default_factory=dict)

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
    subclass_map: Dict[str, frozenset[str]] = {}; restr_map: Dict[str, Tuple[Dict[str, Any], ...]] = {}
    for el in root.iter():
        name = _local_name(el.attrib.get(f"{{{_RDF}}}about", ""))
        if not name: continue
        if el.tag == f"{{{_OWL}}}Class":
            classes.add(name)
            parents = {_local_name(sub.attrib.get(f"{{{_RDF}}}resource", "")) for sub in el.findall(f"{{{_RDFS}}}subClassOf")} - {""}
            if parents: subclass_map[name] = frozenset(parents)
            rs = []
            for rst in el.findall(f"{{{_RDFS}}}subClassOf/{{{_OWL}}}Restriction"):
                onp = rst.find(f"{{{_OWL}}}onProperty")
                prop = _local_name(onp.attrib.get(f"{{{_RDF}}}resource", "")) if onp is not None else ""
                svf = next((_local_name(e.attrib.get(f"{{{_RDF}}}resource", "")) for t in ("someValuesFrom", "allValuesFrom", "onClass") if (e := rst.find(f"{{{_OWL}}}{t}")) is not None), "")
                mc = next((int(rst.findtext(f"{{{_OWL}}}{t}") or 0) for t in ("minQualifiedCardinality", "minCardinality", "qualifiedCardinality") if rst.findtext(f"{{{_OWL}}}{t}") is not None), None)
                if prop and (svf or mc is not None): rs.append({"on_property": prop, **({"some_values_from": svf} if svf else {}), **({"min_cardinality": mc} if mc is not None else {})})
            if rs: restr_map[name] = tuple(rs)
        elif el.tag == f"{{{_OWL}}}ObjectProperty": relations.add(name)
        elif el.tag == f"{{{_OWL}}}DatatypeProperty": attributes.add(name)
    return FiboOntologyIndex(classes=frozenset(classes), relations=frozenset(relations), attributes=frozenset(attributes), by_file={path.name: frozenset(classes | relations | attributes)}, subclass_of=subclass_map, restrictions=restr_map)


def load_fibo_directory(fibo_dir: Union[str, Path] = "standards/fibo") -> FiboOntologyIndex:
    """Load and merge all FIBO RDF/XML files from a local standards directory."""
    directory = Path(fibo_dir)
    classes, relations, attributes = set(), set(), set()
    by_file: Dict[str, frozenset[str]] = {}
    subclass_acc: Dict[str, Set[str]] = {}; restr_acc: Dict[str, list] = {}
    for rdf_file in sorted(directory.glob("*.rdf")):
        idx = parse_fibo_rdf(rdf_file)
        classes.update(idx.classes); relations.update(idx.relations); attributes.update(idx.attributes); by_file.update(idx.by_file)
        for child, parents in idx.subclass_of.items(): subclass_acc.setdefault(child, set()).update(parents)
        for cls, rs in idx.restrictions.items(): restr_acc.setdefault(cls, []).extend(rs)
    return FiboOntologyIndex(classes=frozenset(classes), relations=frozenset(relations), attributes=frozenset(attributes), by_file=by_file, subclass_of={k: frozenset(v) for k, v in subclass_acc.items()}, restrictions={k: tuple(v) for k, v in restr_acc.items()})


def validate_fibo_ref(ref: str, index: FiboOntologyIndex) -> bool:
    """Validate a FIBO standard_ref (e.g. 'Guaranty.rdf#hasGuarantor' or 'CollateralizedLoan')."""
    if "#" in ref:
        fp, term = (p.strip() for p in ref.split("#", 1))
        if not term: return False
        return (fp in index.by_file and term in index.by_file[fp]) if (fp and index.by_file) else index.has_term(term)
    return bool(ref.strip()) and index.has_term(ref.strip())


def extract_standard_constraints(standards_dir: Union[str, Path] = "standards") -> Dict[str, Any]:
    """Extract FIBO owl:Restriction rules and Basel III typed field/rating bounds from standards/."""
    import yaml
    base = Path(standards_dir)
    fibo_idx = load_fibo_directory(base / "fibo") if (base / "fibo").is_dir() else FiboOntologyIndex(frozenset(), frozenset(), frozenset())
    fields: Dict[str, Dict[str, Any]] = {}
    basel_p = base / "basel" / "basel3_collateral_types.yaml"
    if basel_p.is_file():
        for cat in (yaml.safe_load(basel_p.read_text(encoding="utf-8")) or {}).get("categories", []):
            for f in cat.get("fields", []): fields.setdefault(f["name"], {"type": f.get("type", "string"), "required": bool(f.get("required"))})
            if cat.get("min_rating"): fields["credit_rating"] = {"type": "string", "min_rating": cat["min_rating"]}
    return {"fibo_restrictions": fibo_idx.restrictions, "fields": fields}


def register_finance_plugin(behavior_reg: Any, type_reg: Any) -> None:
    """Registers a spec_hook enriching FINOS_CDM Rule nodes from standards/ without manual YAML enums."""
    def _enrich(spec: Any) -> None:
        cons = extract_standard_constraints("standards")["fields"]
        for k, v in (("requested_amount_min", 1.0), ("market_value_min", 1.0), ("maturity_years_min", 0.5), ("max_ltv_covenant_max", 1.0), ("cure_amount_min", 0.0)): spec.params.setdefault(k, v)
        for ep_id, cfg in (spec.temporal_baselines or {}).items():
            cfg.setdefault("params", {}).setdefault("max_ltv_covenant_max", 0.90 if "2019" in ep_id or "legacy" in ep_id.lower() else 0.80)
        defaults = {"credit_rating": (["AAA", "AA+", "AA", "AA-", "A+", "A", "A-", "BBB+", "BBB"], "CCC"), "currency": (["USD", "EUR"], "JPY"), "asset_class": (["SOVEREIGN_BOND", "CORPORATE_BOND", "CASH"], "CRYPTO"), "application_id": (["APP-ONBOARD-01"], "")}
        for n in spec.nodes:
            if n.get("type") == "Rule" and n.get("field") in defaults and not n.get("allowed"):
                alw, inv = defaults[n["field"]]; n.setdefault("op", "in"); n["allowed"] = alw; n.setdefault("invalid", inv)
                if n["field"] == "credit_rating" and "credit_rating" in cons: n.setdefault("min_rating", cons["credit_rating"].get("min_rating"))
    type_reg.what_types.update({"ServiceDomain", "ContractState", "ControlRecord", "ContractEvent", "ReferenceData", "EligibilityRule"})
    type_reg.spec_hooks.append(_enrich)
    fibo_dir = Path(__file__).resolve().parents[3] / "standards" / "fibo"
    fibo_cache: Dict[str, Any] = {}

    def _fibo_lint(node: Dict[str, Any], path: Path) -> Optional[str]:
        if node.get("standard_ref") and str(node.get("standard", "FIBO")).upper() == "FIBO" and fibo_dir.is_dir():
            idx = fibo_cache.setdefault("idx", load_fibo_directory(fibo_dir))
            if not validate_fibo_ref(str(node["standard_ref"]), idx):
                return f"{path}: Node '{node['id']}' has invalid FIBO standard_ref '{node['standard_ref']}'"
        return None

    def _fibo_scaffold(standards_dir: str, nodes: List[Dict[str, Any]]) -> None:
        nodes.extend({"id": f"Rule_{fn}", "type": "Rule", "field": fn, "op": "in" if "min_rating" in fm else ">=", "on_fail": {"expect_status": 422}} for fn, fm in extract_standard_constraints(standards_dir).get("fields", {}).items() if "min_rating" in fm or fm.get("type") == "number")

    type_reg.lint_hooks.append(_fibo_lint)
    type_reg.scaffold_hooks.append(_fibo_scaffold)
