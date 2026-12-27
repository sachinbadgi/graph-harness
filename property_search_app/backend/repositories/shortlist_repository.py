"""Repository for ranked shortlist items."""

from __future__ import annotations

from typing import List

from backend.repositories.parcel_repository import BaseRepository
from backend.schemas.shortlist_schema import ShortlistItem


class ShortlistRepository(BaseRepository):
    def __init__(self) -> None:
        super().__init__()
        self._items: List[ShortlistItem] = []

    def replace_all(self, items: List[ShortlistItem]) -> List[ShortlistItem]:
        self._items = list(items)
        self.session.commit()
        return self._items

    def list_all(self) -> List[ShortlistItem]:
        return list(self._items)
