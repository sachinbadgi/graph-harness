"""Repository for off-the-book Bādha risk audit logs."""

from __future__ import annotations

from typing import Dict

from backend.repositories.parcel_repository import BaseRepository
from backend.schemas.risk_audit_schema import RiskAuditReport


class RiskAuditRepository(BaseRepository):
    def __init__(self) -> None:
        super().__init__()
        self._audits: Dict[str, RiskAuditReport] = {}

    def save_audit(self, report: RiskAuditReport) -> RiskAuditReport:
        self._audits[report.parcel_id] = report
        self.session.commit()
        return report

    def get_audit(self, parcel_id: str) -> RiskAuditReport | None:
        return self._audits.get(parcel_id)
