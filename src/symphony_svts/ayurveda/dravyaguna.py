"""Deterministic Dravyaguna (Ayurvedic pharmacology) RGVV evaluator.

Computes net Vata/Pitta/Kapha dosha effects from Rasa (taste), Guna
(20 physical/pharmacological qualities), Virya (thermal potency), and
Vipaka (post-digestive effect) using pure table-driven rules, with optional
explicit dosha_karma overrides and multi-herb formulation aggregation.
"""

from __future__ import annotations

from dataclasses import dataclass
from enum import Enum

DOSHAS: tuple[str, ...] = ("Vata", "Pitta", "Kapha")

# Table-driven (Vata, Pitta, Kapha) deltas: -1 pacifies, +1 aggravates, 0 neutral.
RASA_DOSHA_TABLE: dict[str, tuple[int, int, int]] = {
    "madhura": (-1, -1, 1),
    "amla": (-1, 1, 1),
    "lavana": (-1, 1, 1),
    "katu": (1, 1, -1),
    "tikta": (1, -1, -1),
    "kashaya": (1, -1, -1),
}

# 20 Gurvadi Gunas (10 opposing pairs).
GUNA_DOSHA_TABLE: dict[str, tuple[int, int, int]] = {
    "guru": (-1, 0, 1),
    "laghu": (1, 0, -1),
    "shita": (1, -1, 1),
    "ushna": (-1, 1, -1),
    "snigdha": (-1, 1, 1),
    "ruksha": (1, 0, -1),
    "manda": (0, -1, 1),
    "tikshna": (0, 1, -1),
    "sthira": (-1, 0, 1),
    "sara": (1, 1, -1),
    "mridu": (-1, -1, 1),
    "kathina": (1, 0, 1),
    "vishada": (1, 0, -1),
    "picchila": (-1, 0, 1),
    "shlakshna": (-1, -1, 1),
    "khara": (1, 0, -1),
    "sukshma": (1, 1, -1),
    "sthula": (-1, 0, 1),
    "sandra": (-1, 0, 1),
    "drava": (-1, 1, 1),
}

VIRYA_DOSHA_TABLE: dict[str, tuple[int, int, int]] = {
    "ushna": (-1, 1, -1),
    "shita": (1, -1, 1),
}

VIPAKA_DOSHA_TABLE: dict[str, tuple[int, int, int]] = {
    "madhura": (-1, -1, 1),
    "amla": (-1, 1, 1),
    "katu": (1, 1, -1),
}

_CANONICAL_VIRYA: dict[str, str] = {"ushna": "Ushna", "shita": "Shita"}
_CANONICAL_VIPAKA: dict[str, str] = {
    "madhura": "Madhura",
    "amla": "Amla",
    "katu": "Katu",
}


class DoshaEffect(str, Enum):
    """Net effect of a dravya or formulation on a single dosha."""

    PACIFIES = "PACIFIES"
    AGGRAVATES = "AGGRAVATES"
    NEUTRAL = "NEUTRAL"


@dataclass(frozen=True)
class DravyaProfile:
    """Pharmacological profile of a single medicinal substance (Dravya)."""

    id: str
    name: str
    rasas: tuple[str, ...] = ()
    gunas: tuple[str, ...] = ()
    virya: str = ""
    vipaka: str = ""
    dosha_karma: dict[str, int] | None = None
    phytochemicals: tuple[str, ...] = ()
    protein_targets: tuple[str, ...] = ()
    mesh_ids: tuple[str, ...] = ()
    doid_ids: tuple[str, ...] = ()


@dataclass(frozen=True)
class DravyagunaScore:
    """Deterministic RGVV evaluation output for a dravya or formulation."""

    dravya_id: str
    name: str
    net_scores: dict[str, int]
    net_effect: dict[str, DoshaEffect]
    tridosha_balancing: bool
    thermal_potency: str
    post_digestive_effect: str
    phytochemical_count: int
    target_count: int


DravyaScore = DravyagunaScore


def _normalize_key(value: str | None) -> str:
    return value.strip().lower() if isinstance(value, str) else ""


def _effect_from_score(score: int) -> DoshaEffect:
    if score < 0:
        return DoshaEffect.PACIFIES
    if score > 0:
        return DoshaEffect.AGGRAVATES
    return DoshaEffect.NEUTRAL


def _effects_map(scores: dict[str, int]) -> dict[str, DoshaEffect]:
    return {dosha: _effect_from_score(scores[dosha]) for dosha in DOSHAS}


def _add_delta(scores: dict[str, int], delta: tuple[int, int, int] | None) -> None:
    if delta is None:
        return
    for dosha, change in zip(DOSHAS, delta):
        scores[dosha] += change


class DravyagunaEvaluator:
    """Deterministic table-driven evaluator for Dravya RGVV and formulations."""

    def evaluate(self, profile: DravyaProfile) -> DravyagunaScore:
        """Compute dosha scores and pharmacological summary for a single dravya."""
        scores: dict[str, int] = {dosha: 0 for dosha in DOSHAS}

        for rasa in profile.rasas:
            _add_delta(scores, RASA_DOSHA_TABLE.get(_normalize_key(rasa)))

        for guna in profile.gunas:
            _add_delta(scores, GUNA_DOSHA_TABLE.get(_normalize_key(guna)))

        virya_key = _normalize_key(profile.virya)
        _add_delta(scores, VIRYA_DOSHA_TABLE.get(virya_key))

        vipaka_key = _normalize_key(profile.vipaka)
        _add_delta(scores, VIPAKA_DOSHA_TABLE.get(vipaka_key))

        if profile.dosha_karma:
            for dosha in DOSHAS:
                if dosha in profile.dosha_karma:
                    scores[dosha] = int(profile.dosha_karma[dosha])

        net_effect = _effects_map(scores)
        tridosha_balancing = all(
            effect == DoshaEffect.PACIFIES for effect in net_effect.values()
        )

        return DravyagunaScore(
            dravya_id=profile.id,
            name=profile.name,
            net_scores=scores,
            net_effect=net_effect,
            tridosha_balancing=tridosha_balancing,
            thermal_potency=_CANONICAL_VIRYA.get(virya_key, "Unknown"),
            post_digestive_effect=_CANONICAL_VIPAKA.get(vipaka_key, "Unknown"),
            phytochemical_count=len(profile.phytochemicals),
            target_count=len(profile.protein_targets),
        )

    def evaluate_formulation(
        self, profiles: list[DravyaProfile], name: str = "Yoga"
    ) -> DravyagunaScore:
        """Aggregate RGVV dosha scores across a multi-herb formulation (Yoga)."""
        aggregated: dict[str, int] = {dosha: 0 for dosha in DOSHAS}
        viryas: set[str] = set()
        vipakas: set[str] = set()
        phytochemicals: set[str] = set()
        targets: set[str] = set()

        for profile in profiles:
            single = self.evaluate(profile)
            for dosha in DOSHAS:
                aggregated[dosha] += single.net_scores[dosha]
            if single.thermal_potency != "Unknown":
                viryas.add(single.thermal_potency)
            if single.post_digestive_effect != "Unknown":
                vipakas.add(single.post_digestive_effect)
            phytochemicals.update(profile.phytochemicals)
            targets.update(profile.protein_targets)

        net_effect = _effects_map(aggregated)
        tridosha_balancing = all(
            effect == DoshaEffect.PACIFIES for effect in net_effect.values()
        )

        thermal_potency = (
            next(iter(viryas))
            if len(viryas) == 1
            else ("Balanced" if len(viryas) > 1 else "Unknown")
        )
        post_digestive_effect = (
            next(iter(vipakas))
            if len(vipakas) == 1
            else ("Mixed" if len(vipakas) > 1 else "Unknown")
        )
        slug = "_".join(name.strip().lower().split()) or "yoga"

        return DravyagunaScore(
            dravya_id=f"yoga:{slug}",
            name=name,
            net_scores=aggregated,
            net_effect=net_effect,
            tridosha_balancing=tridosha_balancing,
            thermal_potency=thermal_potency,
            post_digestive_effect=post_digestive_effect,
            phytochemical_count=len(phytochemicals),
            target_count=len(targets),
        )
