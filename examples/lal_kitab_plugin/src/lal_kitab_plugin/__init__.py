"""Lal Kitab Domain Extension Layer for SYMPHONY-SVTS.

Mirrors symphony_svts.finance: mutually isolated adapters registered via
entry_points('symphony_svts.domains') with strictly scoped TypeRegistry hooks.
"""

from pathlib import Path
import json
import re
import sqlite3
from typing import Any, Dict, List, Optional, Set

from lal_kitab_plugin.canonical_3tier_gate import (
    STANDARD_REGISTRY,
    Convergence3TierResult,
    LalKitabStandardDispatcher,
    evaluate_3tier_convergence,
    register_standard,
)
from lal_kitab_plugin.goswami_corpus import (
    GoswamiCorpusIndex,
    GoswamiRuleCitation,
    build_scaffold_nodes,
    extract_lal_kitab_defaults,
    load_goswami_corpus,
    resolve_rules_db_path,
    validate_rule_ref,
)
from lal_kitab_plugin.lalkitab_domains import (
    LalKitabServiceDomain,
    build_lalkitab_scenario_graph,
    load_lalkitab_service_domains,
)
from lal_kitab_plugin.reference_data import (
    CANONICAL_CYCLE_35YR,
    CANONICAL_DEBILITATION,
    CANONICAL_EXALTATION,
    CANONICAL_LAMP_HOUSES,
    CANONICAL_PAKKA_AAYU,
    CANONICAL_PAKKA_GHAR,
    DEFAULT_REF_XLSX_PATH,
    load_reference_tables,
    validate_reference_data_alignment,
    validate_reference_xlsx_alignment,
)
from lal_kitab_plugin.xlsx_io import read_xlsx, write_xlsx
from lal_kitab_plugin.remedy_guardrails import (
    RemedyGuardrailResult,
    evaluate_remedy_proposal,
)
from lal_kitab_plugin.varshphal_clock import (
    CYCLE_35YR_SEQUENCE,
    LAMP_HOUSES,
    PAKKA_AAYU_AGES,
    build_g_when_epochs,
    cycle_35yr_ruler,
    din_mars_house,
    maheena_sun_house,
)


def _is_lal_kitab_spec(spec: Any) -> bool:
    if str(getattr(spec, "domain", "")).lower().startswith("lal_kitab"):
        return True
    return any(str(n.get("standard", "")).upper() == "LAL_KITAB" for n in getattr(spec, "nodes", ()))


def register_lal_kitab_plugin(behavior_reg: Any, type_reg: Any) -> None:
    """Register strictly scoped spec/lint/scaffold hooks for LAL_KITAB specs only."""
    corpus_cache: Dict[str, GoswamiCorpusIndex] = {}

    def _get_corpus(db_path: Path) -> GoswamiCorpusIndex:
        key = str(db_path.resolve())
        if key not in corpus_cache:
            corpus_cache[key] = load_goswami_corpus(db_path)
        return corpus_cache[key]

    def _enrich(spec: Any) -> None:
        if not _is_lal_kitab_spec(spec):
            return
        for k, v in extract_lal_kitab_defaults().items():
            spec.params.setdefault(k, v)
        if spec.temporal_baselines is None:
            spec.temporal_baselines = {}
        for ep_id, ep_cfg in build_g_when_epochs().items():
            spec.temporal_baselines.setdefault(ep_id, ep_cfg)

    def _lint(node: Dict[str, Any], path: Path) -> Optional[str]:
        if str(node.get("standard", "")).upper() != "LAL_KITAB":
            return None
        ref = node.get("rule_id") or node.get("source_rule_id")
        if not ref:
            return None
        db_path = resolve_rules_db_path()
        if db_path is None:
            return None
        ok, reason = validate_rule_ref(str(ref), _get_corpus(db_path))
        if not ok:
            return f"{path}: Node '{node.get('id')}' has invalid Lal Kitab rule_id '{ref}' ({reason})"
        return None

    def _scaffold(standards_dir: str, nodes: List[Dict[str, Any]]) -> None:
        candidate = Path(standards_dir) / "enriched_rules.db"
        if candidate.is_file():
            nodes.extend(build_scaffold_nodes(_get_corpus(candidate)))

    type_reg.spec_hooks.append(_enrich)
    type_reg.lint_hooks.append(_lint)
    type_reg.scaffold_hooks.append(_scaffold)


def audit_ast_node_coverage(db_path: Path, engine_path: Path) -> List[str]:
    """Fail-closed check: flags APPROVED DB rules whose AST condition node types are unhandled by rules_engine.py."""
    if not (db_path.is_file() and engine_path.is_file()):
        return []
    src = engine_path.read_text(encoding="utf-8")
    handled: Set[str] = set(re.findall(r'n_type\s*==\s*"([^"]+)"', src))
    for grp in re.findall(r"n_type\s+in\s+\(([^)]+)\)", src):
        handled.update(re.findall(r'"([^"]+)"', grp))
    if not handled:
        return [f"AST coverage check: no n_type handlers parsed from {engine_path}"]
    conn = sqlite3.connect(f"file:{db_path}?mode=ro", uri=True)
    try:
        rows = conn.execute(
            "SELECT id, condition FROM enriched_deterministic_rules WHERE audit_status = 'APPROVED'"
        ).fetchall()
    finally:
        conn.close()
    unhandled: Dict[str, List[str]] = {}

    def _walk(node: Any, seen: Set[str]) -> None:
        if isinstance(node, dict):
            nt = node.get("type")
            if isinstance(nt, str) and nt and nt not in handled:
                seen.add(nt)
            for v in node.values():
                _walk(v, seen)
        elif isinstance(node, list):
            for item in node:
                _walk(item, seen)

    for rid, raw in rows:
        if not raw:
            continue
        try:
            doc = json.loads(raw)
        except json.JSONDecodeError:
            continue
        seen: Set[str] = set()
        _walk(doc, seen)
        for nt in sorted(seen):
            unhandled.setdefault(nt, []).append(str(rid))
    return [
        f"Unhandled AST node type '{nt}' in {len(rids)} APPROVED rule(s): {', '.join(rids)}"
        for nt, rids in sorted(unhandled.items())
    ]


class LalKitabAdvisor:
    """Authoring/PR-lint-time advisor with graceful offline fallback when corpus DB is absent."""

    def guide(self, spec: Any) -> List[str]:
        if not _is_lal_kitab_spec(spec):
            return []
        tips = [
            "lal_kitab: annotate DOCTRINE rules with verified 'rule_id' / 'source_ref' citations",
            f"lal_kitab: design-time reference workbook available at {DEFAULT_REF_XLSX_PATH.name} (rebuild via build_reference_xlsx.py)",
        ]
        if resolve_rules_db_path() is None:
            tips.append("lal_kitab: enriched_rules.db unavailable offline; set LAL_KITAB_RULES_DB_PATH to verify citations")
        return tips

    def check(self, spec: Any, root: Optional[Path] = None) -> List[str]:
        if not _is_lal_kitab_spec(spec):
            return []
        root_p = Path(root) if root is not None else None
        findings: List[str] = list(validate_reference_xlsx_alignment(repo_root=root_p))
        explicit = None
        if root_p is not None:
            for cand in (root_p / "enriched_rules.db", root_p / "data" / "enriched_rules.db"):
                if cand.is_file():
                    explicit = cand
                    break
        db_path = resolve_rules_db_path(explicit)
        if db_path is None:
            return findings
        corpus = load_goswami_corpus(db_path)
        for node in getattr(spec, "nodes", ()):
            if str(node.get("standard", "")).upper() != "LAL_KITAB":
                continue
            ref = node.get("rule_id") or node.get("source_rule_id")
            if not ref:
                continue
            ok, reason = validate_rule_ref(str(ref), corpus)
            if not ok:
                findings.append(f"Node '{node.get('id')}' has invalid Lal Kitab rule_id '{ref}' ({reason})")
        if root_p is not None:
            eng = root_p / "lalkitab" / "rules" / "rules_engine.py"
            if eng.is_file():
                findings.extend(audit_ast_node_coverage(db_path, eng))
            findings.extend(validate_reference_data_alignment(root_p))
        return findings


def register_lal_kitab_advisor() -> LalKitabAdvisor:
    """Entry-point factory for ``symphony_svts.design``."""
    return LalKitabAdvisor()


__all__ = [
    "CYCLE_35YR_SEQUENCE",
    "Convergence3TierResult",
    "GoswamiCorpusIndex",
    "GoswamiRuleCitation",
    "LAMP_HOUSES",
    "LalKitabAdvisor",
    "LalKitabServiceDomain",
    "LalKitabStandardDispatcher",
    "PAKKA_AAYU_AGES",
    "RemedyGuardrailResult",
    "STANDARD_REGISTRY",
    "CANONICAL_CYCLE_35YR",
    "CANONICAL_DEBILITATION",
    "CANONICAL_EXALTATION",
    "CANONICAL_LAMP_HOUSES",
    "CANONICAL_PAKKA_AAYU",
    "CANONICAL_PAKKA_GHAR",
    "DEFAULT_REF_XLSX_PATH",
    "audit_ast_node_coverage",
    "build_g_when_epochs",
    "build_lalkitab_scenario_graph",
    "build_scaffold_nodes",
    "cycle_35yr_ruler",
    "din_mars_house",
    "evaluate_3tier_convergence",
    "evaluate_remedy_proposal",
    "extract_lal_kitab_defaults",
    "load_goswami_corpus",
    "load_lalkitab_service_domains",
    "load_reference_tables",
    "maheena_sun_house",
    "read_xlsx",
    "register_lal_kitab_advisor",
    "register_lal_kitab_plugin",
    "register_standard",
    "resolve_rules_db_path",
    "validate_reference_data_alignment",
    "validate_reference_xlsx_alignment",
    "validate_rule_ref",
    "write_xlsx",
]
