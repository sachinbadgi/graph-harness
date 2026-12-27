from typing import Any, Dict, Optional

from property_search_app.backend.schemas.config_schema import EngineConfig
from property_search_app.backend.services.risk_audit_service import RiskAuditService


class APIRouter:
    pass


class RiskAuditController(APIRouter):
    def __init__(self, service: Optional[RiskAuditService] = None) -> None:
        self._service = service or RiskAuditService()

    def audit(
        self,
        parcel_id: str,
        cfg: Optional[EngineConfig] = None,
    ) -> Dict[str, Any]:
        report = self._service.audit(parcel_id, cfg=cfg)
        return {"status": 200, "report": report}
