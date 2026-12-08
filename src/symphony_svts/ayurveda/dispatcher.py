"""Standard Dispatcher & Ayurveda Invariant Composer.

Coordinates multi-standard verification, routing specification nodes to
Ayurjnanam, Sanskrit NLP, Dravyaguna, Chikitsa, and Knowledge Graph modules,
and composing 2i convergent intersection gates between Dravyaguna pharmacology
and Chikitsa clinical safety.
"""

from __future__ import annotations

from dataclasses import dataclass, replace
from enum import Enum
from typing import Any

from symphony_svts.ayurveda.chikitsa import (
    ChikitsaReasoner,
    ClinicalCase,
    ContraindicationStatus,
)
from symphony_svts.ayurveda.dravyaguna import (
    DravyagunaEvaluator,
    DravyaProfile,
)


class StandardType(str, Enum):
    """Supported Ayurveda Knowledge Graph domain standards and modules."""

    AYURJNANAM = "AYURJNANAM"
    SANSKRIT_NLP = "SANSKRIT_NLP"
    DRAVYAGUNA = "DRAVYAGUNA"
    CHIKITSA = "CHIKITSA"
    KNOWLEDGE_GRAPH = "KNOWLEDGE_GRAPH"


@dataclass(frozen=True)
class ConvergenceGateResult:
    """Result of evaluating a 2i convergence gate (Dravya RGVV ∩ ClinicalCase)."""

    is_satisfied: bool
    is_safe: bool
    contraindication: ContraindicationStatus
    tridosha_balancing: bool
    warnings: tuple[str, ...]
    recommended_anupana: str
    chain: tuple[str, ...]


class AyurvedaStandardDispatcher:
    """Deterministically identifies the standard governing an Ayurveda KG node."""

    _EXPLICIT_STANDARDS: dict[str, StandardType] = {
        "AYURJNANAM": StandardType.AYURJNANAM,
        "SANSKRIT_NLP": StandardType.SANSKRIT_NLP,
        "SANSKRIT": StandardType.SANSKRIT_NLP,
        "DRAVYAGUNA": StandardType.DRAVYAGUNA,
        "CHIKITSA": StandardType.CHIKITSA,
        "KNOWLEDGE_GRAPH": StandardType.KNOWLEDGE_GRAPH,
        "KG": StandardType.KNOWLEDGE_GRAPH,
    }
    _NODE_TYPE_STANDARDS: dict[str, StandardType] = {
        "dravya": StandardType.DRAVYAGUNA,
        "yoga": StandardType.DRAVYAGUNA,
        "phytochemical": StandardType.DRAVYAGUNA,
        "rasa": StandardType.DRAVYAGUNA,
        "shloka": StandardType.SANSKRIT_NLP,
        "corpus": StandardType.SANSKRIT_NLP,
        "nighantuparyaya": StandardType.SANSKRIT_NLP,
        "nidana": StandardType.CHIKITSA,
        "samprapti": StandardType.CHIKITSA,
        "lakshana": StandardType.CHIKITSA,
        "roga": StandardType.CHIKITSA,
        "anupana": StandardType.CHIKITSA,
        "apathya": StandardType.CHIKITSA,
        "pathya": StandardType.CHIKITSA,
        "knowledgegraph": StandardType.KNOWLEDGE_GRAPH,
        "graphquery": StandardType.KNOWLEDGE_GRAPH,
    }
    _REF_PREFIXES: tuple[str, ...] = ("AYUR:", "MESH:", "DOID:")

    def route_node(self, node: dict[str, Any], strict: bool = False) -> StandardType:
        """Route a specification node to its governing Ayurveda domain standard."""
        explicit = str(node.get("standard", "")).strip().upper()
        if explicit in self._EXPLICIT_STANDARDS:
            return self._EXPLICIT_STANDARDS[explicit]

        standard_ref = str(node.get("standard_ref", "")).strip().upper()
        if standard_ref and standard_ref.startswith(self._REF_PREFIXES):
            return StandardType.AYURJNANAM

        node_type = str(node.get("type", "")).strip().lower()
        if node_type in self._NODE_TYPE_STANDARDS:
            return self._NODE_TYPE_STANDARDS[node_type]

        if strict:
            raise ValueError(f"Unknown node standard for type={node_type!r}")
        return StandardType.AYURJNANAM


class AyurvedaInvariantComposer:
    """Composes cross-module Ayurveda invariants (Dravyaguna RGVV ∩ Chikitsa safety)."""

    def __init__(
        self,
        dravyaguna_evaluator: DravyagunaEvaluator | None = None,
        chikitsa_reasoner: ChikitsaReasoner | None = None,
    ) -> None:
        self.dravyaguna_evaluator = dravyaguna_evaluator or DravyagunaEvaluator()
        self.chikitsa_reasoner = chikitsa_reasoner or ChikitsaReasoner()

    def evaluate_2i_chikitsa_gate(
        self,
        case: ClinicalCase,
        profile: DravyaProfile,
    ) -> ConvergenceGateResult:
        """Evaluate a 2i convergence gate: Dravya RGVV/Dosha-karma ∩ Patient ClinicalCase/Apathya."""
        score = self.dravyaguna_evaluator.evaluate(profile)
        enriched_case = replace(
            case,
            candidate_dravya=case.candidate_dravya or profile.id,
            dravya_virya=case.dravya_virya or profile.virya,
            dravya_dosha_karma=(
                case.dravya_dosha_karma
                if case.dravya_dosha_karma is not None
                else score.net_scores
            ),
        )
        advisory = self.chikitsa_reasoner.evaluate_case(enriched_case)
        return ConvergenceGateResult(
            is_satisfied=advisory.contraindication != ContraindicationStatus.CONTRAINDICATED,
            is_safe=advisory.contraindication == ContraindicationStatus.SAFE,
            contraindication=advisory.contraindication,
            tridosha_balancing=score.tridosha_balancing,
            warnings=advisory.warnings,
            recommended_anupana=advisory.recommended_anupana,
            chain=advisory.chain,
        )
