from typing import Any, Dict, Optional

from property_search_app.backend.schemas.config_schema import EngineConfig
from property_search_app.backend.services.config_service import ConfigService


class APIRouter:
    pass


class ConfigController(APIRouter):
    def __init__(self, service: Optional[ConfigService] = None) -> None:
        self._service = service or ConfigService()

    def put_config(
        self,
        cfg: EngineConfig,
        role: str = "PRIMARY_BUYER",
    ) -> Dict[str, Any]:
        self._service.enforce_rbac_broker_block(role)
        saved = self._service.put_config(cfg, role=role)
        return {"status": 200, "config": saved}
