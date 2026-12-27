"""Repository for persisted diligence verdicts."""

from __future__ import annotations

from typing import Dict

from backend.repositories.parcel_repository import BaseRepository
from backend.schemas.diligence_schema import DiligenceVerdict


class DiligenceRepository(BaseRepository):
    def __init__(self) -> None:
        super().__init__()
        self._verdicts: Dict[str, DiligenceVerdict] = {}

    def persist_verdict(self, verdict: DiligenceVerdict) -> DiligenceVerdict:
        self._verdicts[verdict.parcel_id] = verdict
        self.session.commit()
        return verdict

    def get_verdict(self, parcel_id: str) -> DiligenceVerdict | None:
        return self._verdicts.get(parcel_id)
