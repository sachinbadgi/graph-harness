"""Deterministic Nidana -> Samprapti -> Lakshana -> Roga -> Dravya -> Anupana clinical reasoner."""

from __future__ import annotations

from dataclasses import dataclass
from enum import Enum

_DOSHAS = ("vata", "pitta", "kapha")


class ContraindicationStatus(str, Enum):
    """Clinical safety classification for a candidate Dravya in a case."""

    SAFE = "SAFE"
    CAUTION = "CAUTION"
    CONTRAINDICATED = "CONTRAINDICATED"


@dataclass(frozen=True)
class ClinicalCase:
    """Structured Ayurvedic clinical presentation and candidate intervention."""

    prakriti: str
    aggravated_doshas: tuple[str, ...] = ()
    nidanas: tuple[str, ...] = ()
    samprapti: str = ""
    lakshanas: tuple[str, ...] = ()
    roga: str = ""
    candidate_dravya: str = ""
    dravya_virya: str = ""
    dravya_dosha_karma: dict[str, int] | None = None
    anupana: str = ""
    apathya_conditions: tuple[str, ...] = ()
    patient_conditions: tuple[str, ...] = ()


@dataclass(frozen=True)
class ChikitsaAdvisory:
    """Deterministic clinical reasoning output and contraindication advisory."""

    candidate_dravya: str
    contraindication: ContraindicationStatus
    warnings: tuple[str, ...]
    recommended_anupana: str
    chain: tuple[str, ...]
    prakriti_compatible: bool
    reasoning: str


def _norm(value: str) -> str:
    """Normalize a string for case-insensitive matching."""
    return value.strip().lower()


def _extract_doshas(text: str) -> set[str]:
    """Extract canonical Dosha names mentioned in free text."""
    normed = _norm(text)
    return {d for d in _DOSHAS if d in normed}


def _dosha_karma_value(dosha_karma: dict[str, int] | None, dosha: str) -> int:
    """Return the signed Dosha karma value for a Dosha, defaulting to 0."""
    if not dosha_karma:
        return 0
    target = _norm(dosha)
    for key, val in dosha_karma.items():
        if _norm(key) == target:
            return val
    return 0


def _matches_condition(apathya: str, candidate: str) -> bool:
    """Return True if an apathya rule matches a clinical condition string."""
    a, c = _norm(apathya), _norm(candidate)
    return bool(a and c and (a == c or c in a or a in c))


def _recommend_anupana(
    case: ClinicalCase, aggravated: set[str], prakriti_doshas: set[str]
) -> str:
    """Select an explicit or Dosha/Roga-appropriate default Anupana."""
    if case.anupana.strip():
        return case.anupana.strip()
    roga_norm = _norm(case.roga)
    is_pitta_dominant = (
        "pitta" in aggravated
        or (not aggravated and "pitta" in prakriti_doshas)
        or any(term in roga_norm for term in ("amlapitta", "daha", "raktapitta", "pitta"))
    )
    if is_pitta_dominant:
        return "Cool Milk / Honey-Ghee"
    return "Warm Water (Ushnodaka)"


def _check_apathya(case: ClinicalCase, aggravated: set[str]) -> tuple[list[str], bool]:
    """Check explicit apathya rules against aggravated Doshas, conditions, lakshanas, and roga."""
    warnings: list[str] = []
    condition_groups: tuple[tuple[str, tuple[str, ...]], ...] = (
        ("patient condition", case.patient_conditions),
        ("lakshana", case.lakshanas),
        ("roga", (case.roga,) if case.roga else ()),
    )
    for apathya in case.apathya_conditions:
        ap_norm = _norm(apathya)
        if not ap_norm:
            continue
        for dosha in sorted(aggravated):
            if dosha in ap_norm:
                warnings.append(
                    f"Apathya contraindication '{apathya}' matches aggravated dosha '{dosha.title()}'."
                )
        for label, values in condition_groups:
            for val in values:
                if _matches_condition(apathya, val):
                    warnings.append(
                        f"Apathya contraindication '{apathya}' matches {label} '{val}'."
                    )
    return warnings, bool(warnings)


def _check_virya(
    case: ClinicalCase, aggravated: set[str], prakriti_doshas: set[str]
) -> tuple[list[str], ContraindicationStatus, bool]:
    """Evaluate thermal potency (Virya) against aggravated Doshas and Prakriti."""
    virya = _norm(case.dravya_virya)
    warnings: list[str] = []
    status = ContraindicationStatus.SAFE
    prakriti_compatible = True

    if virya == "ushna":
        if _dosha_karma_value(case.dravya_dosha_karma, "pitta") >= 0:
            if "pitta" in aggravated:
                warnings.append(
                    "Ushna virya dravya may aggravate Pitta when Pitta-pacifying karma is absent."
                )
                return warnings, ContraindicationStatus.CONTRAINDICATED, False
            if "pitta" in prakriti_doshas:
                warnings.append(
                    f"Ushna virya requires caution for '{case.prakriti}' prakriti without Pitta-pacifying karma."
                )
                return warnings, ContraindicationStatus.CAUTION, False
    elif virya == "shita":
        for dosha in ("vata", "kapha"):
            if _dosha_karma_value(case.dravya_dosha_karma, dosha) >= 0:
                if dosha in aggravated:
                    warnings.append(
                        f"Shita virya may aggravate '{dosha.title()}' unless balanced by {dosha.title()}-pacifying karma."
                    )
                    status = ContraindicationStatus.CAUTION
                    if dosha in prakriti_doshas:
                        prakriti_compatible = False
                elif dosha in prakriti_doshas:
                    warnings.append(
                        f"Shita virya requires caution for '{case.prakriti}' prakriti without {dosha.title()}-pacifying karma."
                    )
                    status = ContraindicationStatus.CAUTION
                    prakriti_compatible = False

    return warnings, status, prakriti_compatible


def _check_prakriti_karma(
    case: ClinicalCase, prakriti_doshas: set[str]
) -> tuple[list[str], bool]:
    """Check whether explicit dosha_karma aggravates any Prakriti Dosha."""
    warnings: list[str] = []
    for dosha in sorted(prakriti_doshas):
        if _dosha_karma_value(case.dravya_dosha_karma, dosha) > 0:
            warnings.append(
                f"Dravya dosha_karma aggravates '{dosha.title()}' in '{case.prakriti}' prakriti."
            )
    return warnings, not warnings


class ChikitsaReasoner:
    """Evaluates Ayurvedic clinical cases against Dravya properties and Apathya rules."""

    def evaluate_case(self, case: ClinicalCase) -> ChikitsaAdvisory:
        """Build causal chain, check apathya/virya contraindications, and select Anupana."""
        aggravated = {d for item in case.aggravated_doshas for d in _extract_doshas(item)}
        prakriti_doshas = _extract_doshas(case.prakriti)

        apathya_warnings, is_contraindicated = _check_apathya(case, aggravated)
        virya_warnings, virya_status, virya_compat = _check_virya(
            case, aggravated, prakriti_doshas
        )
        karma_warnings, karma_compat = _check_prakriti_karma(case, prakriti_doshas)

        warnings = [*apathya_warnings, *virya_warnings, *karma_warnings]
        if is_contraindicated or virya_status == ContraindicationStatus.CONTRAINDICATED:
            status = ContraindicationStatus.CONTRAINDICATED
        elif virya_status == ContraindicationStatus.CAUTION or not karma_compat:
            status = ContraindicationStatus.CAUTION
        else:
            status = ContraindicationStatus.SAFE

        prakriti_compatible = (
            status != ContraindicationStatus.CONTRAINDICATED
            and virya_compat
            and karma_compat
        )

        recommended_anupana = _recommend_anupana(case, aggravated, prakriti_doshas)
        chain = (
            f"Nidana: {', '.join(case.nidanas) if case.nidanas else 'unspecified'}",
            f"Samprapti: {case.samprapti or 'unspecified'}",
            f"Lakshana: {', '.join(case.lakshanas) if case.lakshanas else 'unspecified'}",
            f"Roga: {case.roga or 'unspecified'}",
            f"Dravya: {case.candidate_dravya or 'unspecified'}",
            f"Anupana: {recommended_anupana}",
        )
        reasoning = (
            f"Evaluated '{case.candidate_dravya or 'unspecified'}' "
            f"(virya={case.dravya_virya or 'unspecified'}) for prakriti='{case.prakriti}' "
            f"with status={status.value} and {len(warnings)} warning(s)."
        )
        return ChikitsaAdvisory(
            candidate_dravya=case.candidate_dravya,
            contraindication=status,
            warnings=tuple(warnings),
            recommended_anupana=recommended_anupana,
            chain=chain,
            prakriti_compatible=prakriti_compatible,
            reasoning=reasoning,
        )
