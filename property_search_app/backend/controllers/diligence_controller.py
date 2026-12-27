from typing import Any, Dict, Optional

from property_search_app.backend.schemas.config_schema import EngineConfig
from property_search_app.backend.services.diligence_clearance_gate import DiligenceClearanceGate
from property_search_app.backend.services.farmland_search_service import FarmlandSearchService


class APIRouter:
    pass


class DiligenceController(APIRouter):
    def __init__(
        self,
        gate: Optional[DiligenceClearanceGate] = None,
        search_service: Optional[FarmlandSearchService] = None,
    ) -> None:
        self._gate = gate or DiligenceClearanceGate()
        self._search_service = search_service or FarmlandSearchService()

    def get_diligence(
        self,
        parcel_id: str,
        role: str = "LEGAL_ADVOCATE",
        cfg: Optional[EngineConfig] = None,
    ) -> Dict[str, Any]:
        if role == "BROKER_PARTNER":
            return {"status": 403, "error": "Forbidden: BROKER_PARTNER cannot access diligence"}
        parcel = self._search_service._parcel_repo.get_by_id(parcel_id)
        if parcel is None:
            return {"status": 404, "error": f"Parcel {parcel_id} not found"}
        verdict = self._gate.evaluate(parcel, cfg or EngineConfig())
        return {"status": 200, "verdict": verdict}
