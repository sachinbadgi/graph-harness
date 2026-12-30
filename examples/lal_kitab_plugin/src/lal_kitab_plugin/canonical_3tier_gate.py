"""Pluggable Lal Kitab standard dispatcher & Canonical 3-Tier convergence gate."""

from dataclasses import dataclass
from typing import Any, Callable, Dict, Optional


@dataclass(frozen=True)
class Convergence3TierResult:
    """Outcome of the permanent Canonical 3-Tier Reactive Kundli gate."""

    passes: bool
    reason: str


def evaluate_3tier_convergence(
    *,
    natal_promise_present: bool,
    awakened: bool,
    in_lamp_house: bool,
) -> Convergence3TierResult:
    """Enforce Tier-1 natal promise plus Tier-2/Tier-3 awakening or Lamp House trigger."""
    if not natal_promise_present:
        return Convergence3TierResult(passes=False, reason="ABSENT_FROM_NATAL_PROMISE")
    if not (awakened or in_lamp_house):
        return Convergence3TierResult(passes=False, reason="DORMANT_AND_NOT_IN_LAMP_HOUSE")
    return Convergence3TierResult(passes=True, reason="CONVERGED")


STANDARD_REGISTRY: Dict[str, Callable[[Dict[str, Any]], bool]] = {
    "GOSWAMI_1952": lambda n: bool(n.get("source_page") or n.get("rule_id")),
    "VARSHPHAL_CLOCK": lambda n: n.get("type") in {"Epoch", "Temporal", "Cycle"},
    "REMEDY_GUARDRAILS": lambda n: n.get("type") in {"RemedyRule", "ParhezRule"},
}


def register_standard(name: str, predicate: Callable[[Dict[str, Any]], bool]) -> None:
    """Register an external Lal Kitab sub-standard without modifying this module."""
    if not name or not callable(predicate):
        raise ValueError("Standard name and callable predicate are required")
    STANDARD_REGISTRY[name] = predicate


class LalKitabStandardDispatcher:
    """Routes spec nodes to their governing Lal Kitab standard deterministically."""

    def route_node(self, node: Dict[str, Any]) -> Optional[str]:
        explicit = node.get("standard")
        if explicit in STANDARD_REGISTRY:
            return str(explicit)
        for name, predicate in STANDARD_REGISTRY.items():
            if predicate(node):
                return name
        return None
