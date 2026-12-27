"""Convergence gate for all statutory and off-the-book Bādha rules."""

from __future__ import annotations

from typing import List

from backend.repositories.diligence_repository import DiligenceRepository
from backend.schemas.config_schema import EngineConfig
from backend.schemas.diligence_schema import DiligenceVerdict
from backend.schemas.parcel_schema import ParcelCandidate
from backend.services.title_rule_engine import TitleRuleEngine


def emit_block(parcel_id: str, vetoes: List[str]) -> Dict[str, object]:  # type: ignore[name-defined]
    return {"blocked": True, "parcel_id": parcel_id, "vetoes": vetoes}


class BaseClearanceGate:
    pass


class DiligenceClearanceGate(BaseClearanceGate):
    def __init__(
        self,
        rule_engine: TitleRuleEngine | None = None,
        diligence_repo: DiligenceRepository | None = None,
    ) -> None:
        self._rule_engine = rule_engine or TitleRuleEngine()
        self._diligence_repo = diligence_repo or DiligenceRepository()

    def evaluate(self, parcel: ParcelCandidate, cfg: EngineConfig) -> DiligenceVerdict:
        res = self._rule_engine.evaluate(parcel, cfg)
        if not res.eligible:
            emit_block(parcel.parcel_id, res.vetoes)
        verdict = DiligenceVerdict(
            parcel_id=parcel.parcel_id,
            cleared=res.eligible,
            occupancy_class=parcel.occupancy_class,
            encumbrance=parcel.encumbrance,
            vetoes=res.vetoes,
        )
        self._diligence_repo.persist_verdict(verdict)
        return verdict
