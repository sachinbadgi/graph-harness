"""Ranked shortlist response schemas."""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import List


@dataclass
class ShortlistItem:
    parcel_id: str
    taluka: str
    acres: float
    all_in_lakhs: float
    score: float


@dataclass
class ShortlistResponse:
    status: int
    items: List[ShortlistItem] = field(default_factory=list)
