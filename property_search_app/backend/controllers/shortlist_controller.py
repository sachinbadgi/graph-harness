from typing import Any, Dict, Optional

from property_search_app.backend.schemas.parcel_schema import ParcelSearchQuery
from property_search_app.backend.services.shortlist_service import ShortlistService


class APIRouter:
    pass


class ShortlistController(APIRouter):
    def __init__(self, service: Optional[ShortlistService] = None) -> None:
        self._service = service or ShortlistService()

    def list(self, query: Optional[ParcelSearchQuery] = None) -> Dict[str, Any]:
        response = self._service.list(query=query)
        return {"status": 200, "shortlist": response}
