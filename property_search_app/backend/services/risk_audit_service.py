"""Off-the-book Maharashtra property risk audit service."""

from __future__ import annotations

from typing import List

from backend.repositories.parcel_repository import ParcelRepository
from backend.repositories.risk_audit_repository import RiskAuditRepository
from backend.schemas.config_schema import EngineConfig
from backend.schemas.risk_audit_schema import BadhaRiskItem, RiskAuditReport
from backend.services.farmland_search_service import BaseService
from backend.services.title_rule_engine import TitleRuleEngine


class RiskAuditService(BaseService):
    def __init__(
        self,
        parcel_repo: ParcelRepository | None = None,
        audit_repo: RiskAuditRepository | None = None,
        rule_engine: TitleRuleEngine | None = None,
    ) -> None:
        self._parcel_repo = parcel_repo or ParcelRepository()
        self._audit_repo = audit_repo or RiskAuditRepository()
        self._rule_engine = rule_engine or TitleRuleEngine()

    def audit(self, parcel_id: str, cfg: EngineConfig | None = None) -> RiskAuditReport:
        parcel = self._parcel_repo.get_by_id(parcel_id)
        if parcel is None:
            return RiskAuditReport(parcel_id=parcel_id, passed=False, risks=[BadhaRiskItem("ERR_NOT_FOUND", "REPO", "HIGH", "Parcel not found")])
        res = self._rule_engine.evaluate(parcel, cfg or EngineConfig())
        risks: List[BadhaRiskItem] = [
            BadhaRiskItem(code=v, rule_ref="KARAKA_KG_REQ_12", severity="HIGH", detail=f"Veto triggered: {v}")
            for v in res.vetoes
        ]
        report = RiskAuditReport(parcel_id=parcel_id, passed=len(risks) == 0, risks=risks)
        return self._audit_repo.save_audit(report)
