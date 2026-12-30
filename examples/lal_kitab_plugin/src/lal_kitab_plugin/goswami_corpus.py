"""Read-only Goswami 1952 corpus & CitationSpan index for SYMPHONY-SVTS.

Loads verified rules from enriched_rules.db strictly enforcing audit_status = 'APPROVED',
non-duplicate suppression, and positive source_page provenance. Zero Core L2/L3 deps.
"""

from contextlib import closing
from dataclasses import dataclass, field
import hashlib
import json
import os
from pathlib import Path
import re
import sqlite3
from typing import Any, Dict, List, Mapping, Optional, Tuple, Union


@dataclass(frozen=True)
class GoswamiRuleCitation:
    """Verified rule record with authentic Goswami 1952 citation and ContextPocket pillars."""

    rule_id: str
    source_rule_id: str
    source_page: int
    domain: str
    primary_locus: str
    confidence_score: float
    vernacular_translation: str
    sthala: str = ""
    kaal: str = ""
    patra: str = ""
    parhez: str = ""
    upaya: str = ""


@dataclass(frozen=True)
class GoswamiCorpusIndex:
    """In-memory index separating APPROVED canonical rules from rejected records."""

    approved_rules: Dict[str, GoswamiRuleCitation]
    by_source_rule_id: Dict[str, str]
    rejected_reasons: Dict[str, str] = field(default_factory=dict)


def resolve_rules_db_path(explicit_path: Optional[Union[str, Path]] = None) -> Optional[Path]:
    """Resolve enriched_rules.db strictly from explicit arg or LAL_KITAB_RULES_DB_PATH env."""
    raw = explicit_path or os.environ.get("LAL_KITAB_RULES_DB_PATH")
    if not raw:
        return None
    path = Path(raw)
    return path if path.is_file() else None


def _parse_source_page(value: Any) -> int:
    """Extract first positive page integer from numeric or text values like 'Page 298-302'."""
    if value is None:
        return 0
    if isinstance(value, (int, float)):
        return int(value)
    match = re.search(r"\d+", str(value))
    return int(match.group(0)) if match else 0


def load_goswami_corpus(db_path: Union[str, Path]) -> GoswamiCorpusIndex:
    """Load enriched_deterministic_rules and partition APPROVED vs rejected rows."""
    path = Path(db_path)
    if not path.is_file():
        raise FileNotFoundError(f"Lal Kitab enriched rules DB not found: {path}")

    approved: Dict[str, GoswamiRuleCitation] = {}
    by_source: Dict[str, str] = {}
    rejected: Dict[str, str] = {}

    with closing(sqlite3.connect(str(path))) as con:
        con.row_factory = sqlite3.Row
        cur = con.execute(
            """
            SELECT id, source_rule_id, source_page, domain, audit_status, duplicate_of,
                   primary_locus, confidence_score, vernacular_translation,
                   sthala_dwelling_vastu, kaal_era_translation, patra_lifestyle_karma,
                   prohibitions_parhez, remedy_transference_upaya
            FROM enriched_deterministic_rules
            """
        )
        for row in cur.fetchall():
            rid = str(row["id"])
            status = str(row["audit_status"] or "").upper()
            dup = str(row["duplicate_of"] or "").strip()
            page = _parse_source_page(row["source_page"])

            if status != "APPROVED":
                rejected[rid] = f"audit_status={status or 'MISSING'}"
                continue
            if dup:
                rejected[rid] = f"duplicate_of={dup}"
                continue
            if page <= 0:
                rejected[rid] = "missing_source_page"
                continue

            src_id = str(row["source_rule_id"] or rid)
            approved[rid] = GoswamiRuleCitation(
                rule_id=rid,
                source_rule_id=src_id,
                source_page=page,
                domain=str(row["domain"] or "general"),
                primary_locus=str(row["primary_locus"] or ""),
                confidence_score=float(row["confidence_score"] or 0.0),
                vernacular_translation=str(row["vernacular_translation"] or ""),
                sthala=str(row["sthala_dwelling_vastu"] or ""),
                kaal=str(row["kaal_era_translation"] or ""),
                patra=str(row["patra_lifestyle_karma"] or ""),
                parhez=str(row["prohibitions_parhez"] or ""),
                upaya=str(row["remedy_transference_upaya"] or ""),
            )
            by_source[src_id] = rid

    return GoswamiCorpusIndex(approved_rules=approved, by_source_rule_id=by_source, rejected_reasons=rejected)


def validate_rule_ref(rule_ref: str, index: GoswamiCorpusIndex) -> Tuple[bool, str]:
    """Validate a rule_id or source_rule_id against the APPROVED Goswami corpus index."""
    if rule_ref in index.approved_rules:
        return True, "APPROVED"
    if rule_ref in index.by_source_rule_id:
        return True, "APPROVED"
    if rule_ref in index.rejected_reasons:
        return False, index.rejected_reasons[rule_ref]
    return False, "not_found"


def extract_lal_kitab_defaults(defaults_path: Optional[Union[str, Path]] = None) -> Dict[str, Any]:
    """Load optional model_defaults.json strictly via explicit path or env var."""
    raw = defaults_path or os.environ.get("LAL_KITAB_DEFAULTS_PATH")
    params: Dict[str, Any] = {"rarity_threshold": 3.5, "max_milestones_per_domain": 7}
    if raw and Path(raw).is_file():
        data = json.loads(Path(raw).read_text(encoding="utf-8"))
        conc = data.get("concordance", {}) if isinstance(data, dict) else {}
        if "default_rarity_threshold" in conc:
            params["rarity_threshold"] = float(conc["default_rarity_threshold"])
    return params


def build_scaffold_nodes(index: GoswamiCorpusIndex) -> List[Dict[str, Any]]:
    """Build deterministic SVTS Rule nodes from APPROVED Lal Kitab corpus records."""
    return [
        {
            "id": f"LK_Rule_{rid}",
            "type": "Rule",
            "standard": "LAL_KITAB",
            "rule_id": rid,
            "source_page": span.source_page,
            "domain": span.domain,
            "primary_locus": span.primary_locus,
        }
        for rid, span in sorted(index.approved_rules.items())
    ]


_ANNUAL_MODES = frozenset({"ANNUAL_TRANSIT", "ANNUAL_VARSHPHAL"})

OCR_PLANET_ALIASES: Dict[str, Tuple[str, ...]] = {
    "saturn": ("satum",),
    "sun": ("snn",),
    "ketu": ("keiu",),
    "mercury": ("mercurj",),
}


def compute_passage_sha256(passage: str) -> str:
    """Return canonical lowercase SHA-256 hex digest of a cited Goswami 1952 passage."""
    return hashlib.sha256(passage.encode("utf-8")).hexdigest()


def resolve_corpus_span(
    corpus_pages: Mapping[str, Mapping[str, Any]],
    *,
    start_page: int,
    end_page: Optional[int] = None,
) -> Tuple[str, bool, List[str]]:
    """Resolve a single book page or inclusive page span with SHA-256 verification."""
    last = end_page if end_page is not None and end_page >= start_page else start_page
    chunks: List[str] = []
    errs: List[str] = []
    for p in range(start_page, last + 1):
        entry = corpus_pages.get(str(p))
        if not entry or not str(entry.get("text") or "").strip():
            errs.append("DOCTRINE_CITATION_MISSING")
            continue
        txt = str(entry["text"])
        expected = str(entry.get("sha256") or "").strip().lower()
        if not expected or compute_passage_sha256(txt) != expected:
            errs.append("DOCTRINE_CITATION_HASH_MISMATCH")
            continue
        chunks.append(txt)
    return "\n".join(chunks), not errs, sorted(set(errs))


def verify_corpus_citations(
    index: GoswamiCorpusIndex,
    corpus_pages: Mapping[str, Mapping[str, Any]],
    *,
    rule_metadata: Optional[Mapping[str, Mapping[str, Any]]] = None,
) -> Dict[str, Any]:
    """Deterministically verify APPROVED rules against extracted Goswami 1952 page SHA-256 & scope parity."""
    violations: Dict[str, List[str]] = {}
    verified = 0
    for rid, cite in sorted(index.approved_rules.items()):
        errs: List[str] = []
        page_entry = corpus_pages.get(str(cite.source_page))
        if not page_entry or not str(page_entry.get("text") or "").strip():
            errs.append("DOCTRINE_CITATION_MISSING")
        else:
            computed = compute_passage_sha256(str(page_entry["text"]))
            expected = str(page_entry.get("sha256") or "").strip().lower()
            if not expected or computed != expected:
                errs.append("DOCTRINE_CITATION_HASH_MISMATCH")
        meta = (rule_metadata or {}).get(rid) or {}
        tm = str(meta.get("timing_mode") or "").strip().upper()
        scope = str(meta.get("ast_chart_scope") or "").strip().lower()
        if tm in _ANNUAL_MODES and scope == "birth_only":
            errs.append("ANNUAL_SCOPE_MISMATCH")
        if tm in _ANNUAL_MODES and int(meta.get("temporal_tolerance_years", 0)) != 0:
            errs.append("NON_CANONICAL_TEMPORAL_TOLERANCE")
        if errs:
            violations[rid] = errs
        else:
            verified += 1
    return {
        "total": len(index.approved_rules),
        "verified": verified,
        "failed": len(violations),
        "ok": not violations,
        "violations": violations,
    }
