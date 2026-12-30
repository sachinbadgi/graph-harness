"""Deterministic unit tests for Goswami 1952 passage SHA-256 and scope-parity verification."""

from pathlib import Path
import sys

_PLUGIN_SRC = str(Path(__file__).resolve().parents[1] / "examples" / "lal_kitab_plugin" / "src")
if _PLUGIN_SRC not in sys.path:
    sys.path.insert(0, _PLUGIN_SRC)

from lal_kitab_plugin.goswami_corpus import (
    GoswamiCorpusIndex,
    GoswamiRuleCitation,
    compute_passage_sha256,
    verify_corpus_citations,
)


def _index() -> GoswamiCorpusIndex:
    r1 = GoswamiRuleCitation("R_OK", "R_OK", 278, "marriage", "SELF", 0.9, "v")
    r2 = GoswamiRuleCitation("R_MISSING", "R_MISSING", 999, "marriage", "SELF", 0.9, "v")
    r3 = GoswamiRuleCitation("R_SCOPE", "R_SCOPE", 278, "marriage", "SELF", 0.9, "v")
    return GoswamiCorpusIndex(
        approved_rules={"R_OK": r1, "R_MISSING": r2, "R_SCOPE": r3},
        by_source_rule_id={"R_OK": "R_OK", "R_MISSING": "R_MISSING", "R_SCOPE": "R_SCOPE"},
    )


def test_verify_corpus_citations_catches_hash_missing_scope_and_tolerance() -> None:
    text = "In the annual chart, Mercury or Venus brings marriage."
    sha = compute_passage_sha256(text)
    report = verify_corpus_citations(
        _index(),
        {"278": {"text": text, "sha256": sha}},
        rule_metadata={
            "R_OK": {"timing_mode": "ANNUAL_VARSHPHAL", "ast_chart_scope": "annual_only", "temporal_tolerance_years": 0},
            "R_SCOPE": {"timing_mode": "ANNUAL_TRANSIT", "ast_chart_scope": "birth_only", "temporal_tolerance_years": 2},
        },
    )
    assert report["total"] == 3
    assert report["verified"] == 1
    assert report["failed"] == 2
    assert report["ok"] is False
    assert report["violations"]["R_MISSING"] == ["DOCTRINE_CITATION_MISSING"]
    assert report["violations"]["R_SCOPE"] == ["ANNUAL_SCOPE_MISMATCH", "NON_CANONICAL_TEMPORAL_TOLERANCE"]

    bad_hash = verify_corpus_citations(_index(), {"278": {"text": text, "sha256": "0" * 64}})
    assert bad_hash["violations"]["R_OK"] == ["DOCTRINE_CITATION_HASH_MISMATCH"]


def test_verify_corpus_citations_supports_span_and_ocr_aliases() -> None:
    from lal_kitab_plugin.goswami_corpus import OCR_PLANET_ALIASES, resolve_corpus_span

    assert OCR_PLANET_ALIASES["saturn"] == ("satum",)
    assert OCR_PLANET_ALIASES["sun"] == ("snn",)
    p1 = "Satum starts age 1-6."
    p2 = "Rahu follows ages 7-12."
    pages = {
        "212": {"book_page": 212, "pdf_page": 231, "text": p1, "sha256": compute_passage_sha256(p1)},
        "213": {"book_page": 213, "pdf_page": 232, "text": p2, "sha256": compute_passage_sha256(p2)},
    }
    combined, ok, errs = resolve_corpus_span(pages, start_page=212, end_page=213)
    assert ok is True and errs == []
    assert "Satum" in combined and "Rahu" in combined
    _, ok_bad, errs_bad = resolve_corpus_span(pages, start_page=212, end_page=999)
    assert ok_bad is False and "DOCTRINE_CITATION_MISSING" in errs_bad
