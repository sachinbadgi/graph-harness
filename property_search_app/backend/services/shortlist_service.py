"""Ranked shortlist service."""

from __future__ import annotations

from backend.repositories.shortlist_repository import ShortlistRepository
from backend.schemas.parcel_schema import ParcelSearchQuery
from backend.schemas.shortlist_schema import ShortlistItem, ShortlistResponse
from backend.services.farmland_search_service import BaseService, FarmlandSearchService


class ShortlistService(BaseService):
    def __init__(
        self,
        repo: ShortlistRepository | None = None,
        search_service: FarmlandSearchService | None = None,
    ) -> None:
        self._repo = repo or ShortlistRepository()
        self._search_service = search_service or FarmlandSearchService()

    def list(self, query: ParcelSearchQuery | None = None) -> ShortlistResponse:
        out = self._search_service.search(query or ParcelSearchQuery())
        items = [
            ShortlistItem(
                parcel_id=c["parcel_id"],
                taluka=c["taluka"],
                acres=c["acres"],
                all_in_lakhs=c["all_in_lakhs"],
                score=c["score"],
            )
            for c in out["candidates"]
        ]
        self._repo.replace_all(items)
        return ShortlistResponse(status=200, items=items)
