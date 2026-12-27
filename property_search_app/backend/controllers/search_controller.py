from typing import Any, Dict, Optional

from property_search_app.backend.schemas.config_schema import EngineConfig
from property_search_app.backend.schemas.parcel_schema import ParcelSearchQuery
from property_search_app.backend.services.farmland_search_service import FarmlandSearchService


class APIRouter:
    pass


class SearchController(APIRouter):
    def __init__(self, service: Optional[FarmlandSearchService] = None) -> None:
        self._service = service or FarmlandSearchService()

    def search(
        self,
        query: ParcelSearchQuery,
        cfg: Optional[EngineConfig] = None,
    ) -> Dict[str, Any]:
        active_cfg = cfg or EngineConfig()
        self._service.validate_config(active_cfg)
        return self._service.search(query, cfg=active_cfg)
