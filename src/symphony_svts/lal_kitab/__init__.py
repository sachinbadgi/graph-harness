"""Lal Kitab Domain Extension Layer for SYMPHONY-SVTS.

Mirrors symphony_svts.finance: mutually isolated adapters registered via
entry_points('symphony_svts.domains') with strictly scoped TypeRegistry hooks.
"""

from pathlib import Path
from typing import Any, Dict, List, Optional

from symphony_svts.lal_kitab.canonical_3tier_gate import (
    STANDARD_REGISTRY,
    Convergence3TierResult,
    LalKitabStandardDispatcher,
    evaluate_3tier_convergence,
    register_standard,
)
from symphony_svts.lal_kitab.goswami_corpus import (
    GoswamiCorpusIndex,
    GoswamiRuleCitation,
    build_scaffold_nodes,
    extract_lal_kitab_defaults,
    load_goswami_corpus,
    resolve_rules_db_path,
    validate_rule_ref,
)
from symphony_svts.lal_kitab.lalkitab_domains import (
    LalKitabServiceDomain,
    build_lalkitab_scenario_graph,
    load_lalkitab_service_domains,
)
from symphony_svts.lal_kitab.remedy_guardrails import (
    RemedyGuardrailResult,
    evaluate_remedy_proposal,
)
from symphony_svts.lal_kitab.varshphal_clock import (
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


__all__ = [
    "CYCLE_35YR_SEQUENCE",
    "Convergence3TierResult",
    "GoswamiCorpusIndex",
    "GoswamiRuleCitation",
    "LAMP_HOUSES",
    "LalKitabServiceDomain",
    "LalKitabStandardDispatcher",
    "PAKKA_AAYU_AGES",
    "RemedyGuardrailResult",
    "STANDARD_REGISTRY",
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
    "maheena_sun_house",
    "register_lal_kitab_plugin",
    "register_standard",
    "resolve_rules_db_path",
    "validate_rule_ref",
]
