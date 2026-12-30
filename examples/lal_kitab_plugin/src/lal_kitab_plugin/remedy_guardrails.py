"""Lal Kitab remedy guardrails & Badha inhibitory veto evaluator."""

from dataclasses import dataclass
from typing import List, Tuple


@dataclass(frozen=True)
class RemedyGuardrailResult:
    """Deterministic outcome of evaluating classical Upay/Parhez constraints."""

    allowed: bool
    vetoes: Tuple[str, ...]


def evaluate_remedy_proposal(
    *,
    fate_type: str,
    duration_days: int,
    start_hour: int,
    end_hour: int,
    dharmi_teva: bool = False,
    is_graha_shifting: bool = False,
    is_gemstone_for_malefic: bool = False,
    overlaps_active_remedy: bool = False,
) -> RemedyGuardrailResult:
    """Evaluate hard classical Lal Kitab 1952 Badha vetoes on a proposed remedy."""
    vetoes: List[str] = []
    if fate_type.upper() != "RASHI_PHAL":
        vetoes.append("GRAHA_PHAL_UNALTERABLE")
    if duration_days != 43:
        vetoes.append("DURATION_NOT_43_DAYS")
    if start_hour < 8 or end_hour > 16 or start_hour >= end_hour:
        vetoes.append("OUTSIDE_DAYLIGHT_WINDOW")
    if dharmi_teva and is_graha_shifting:
        vetoes.append("DHARMI_TEVA_NO_SHIFT")
    if is_gemstone_for_malefic:
        vetoes.append("NO_GEMSTONE_FOR_MALEFIC")
    if overlaps_active_remedy:
        vetoes.append("ACTIVE_REMEDY_OVERLAP")
    return RemedyGuardrailResult(allowed=not vetoes, vetoes=tuple(vetoes))
