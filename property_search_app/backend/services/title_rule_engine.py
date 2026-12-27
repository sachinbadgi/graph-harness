"""Statutory Maharashtra & When-cutover title/risk rule engine backed by karaka-kg rules."""

from __future__ import annotations

from typing import List

from backend.schemas.config_schema import EngineConfig
from backend.schemas.parcel_schema import ParcelCandidate, TitleEvaluationResult


class TitleRuleEngine:
    """Evaluates MTAL 1948, MLRC 1966, Fragmentation 1947/2025, Ceiling 1961, and off-the-book risks."""

    def evaluate(self, parcel: ParcelCandidate, cfg: EngineConfig) -> TitleEvaluationResult:
        vetoes: List[str] = []
        if cfg.buyer_citizenship in ("NRI", "OCI", "PIO", "FOREIGN"):
            vetoes.append("ERR_FEMA_NRI_R")
        if parcel.zone == "RURAL_AGRI" and parcel.area_gunthas < 10.0:
            vetoes.append("BADHA_FRAGMENTATION")
        elif parcel.zone == "URBAN_PLANNING" and parcel.area_gunthas < 1.0:
            vetoes.append("BADHA_URBAN_FRAGMENTATION")
        if parcel.occupancy_class != "Class_I":
            vetoes.append("BADHA_CLASS_II_NOC_REQUIRED")
        if parcel.encumbrance != "NIL":
            vetoes.append("BADHA_ENCUMBRANCE_BOJA")
        if parcel.cash_component > 0.0:
            vetoes.append("BADHA_CASH_RISK")
        if not parcel.registered_sathe_khat or parcel.public_notice_days < 15:
            vetoes.append("BADHA_UNREGISTERED_TOKEN")
        if not parcel.all_coparceners_signed:
            vetoes.append("BADHA_COPARCENER_GAP")
        if not parcel.physical_kabja_verified or not parcel.vkss_no_dues:
            vetoes.append("BADHA_GHOST_POSSESSION")
        if not parcel.mojani_verified:
            vetoes.append("BADHA_BANDH_EASEMENT")
        if parcel.months_since_deed > 4:
            vetoes.append("BADHA_REGISTRATION_SLA_EXCEEDED")

        stamp_duty = round(parcel.quoted_lakhs * 0.04, 2)
        reg_fee = min(round(parcel.quoted_lakhs * 0.01, 2), 0.30)
        all_in = round(parcel.quoted_lakhs + stamp_duty + reg_fee, 2)
        if all_in > cfg.budget_lakhs:
            vetoes.append("BADHA_OVER_BUDGET")

        eligible = len(vetoes) == 0
        score = round(max(0.0, 100.0 - parcel.detour_km - (all_in * 0.2)), 1) if eligible else 0.0
        return TitleEvaluationResult(
            parcel_id=parcel.parcel_id,
            eligible=eligible,
            vetoes=vetoes,
            stamp_duty_lakhs=round(stamp_duty + reg_fee, 2),
            all_in_lakhs=all_in,
            score=score,
        )

    def evaluate_parcel(self, parcel: ParcelCandidate, cfg: EngineConfig) -> TitleEvaluationResult:
        return self.evaluate(parcel, cfg)
