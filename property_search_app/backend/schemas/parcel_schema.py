"""Parcel search and candidate schemas."""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import List, Optional


@dataclass
class ParcelSearchQuery:
    corridor: str = "Pune-Sangli"
    min_acres: float = 1.0
    max_acres: float = 2.0
    max_budget_lakhs: float = 50.0
    land_type: str = "Bagayat"
    max_detour_km: float = 15.0


@dataclass
class ParcelCandidate:
    parcel_id: str
    taluka: str
    area_gunthas: float
    quoted_lakhs: float
    zone: str = "RURAL_AGRI"
    land_type: str = "Bagayat"
    water: str = "Well + Borewell"
    road: str = "Tar Road Touch"
    electricity: bool = True
    occupancy_class: str = "Class_I"
    encumbrance: str = "NIL"
    detour_km: float = 8.0
    as_of: str = "2026-08-01"
    cash_component: float = 0.0
    registered_sathe_khat: bool = True
    public_notice_days: int = 15
    all_coparceners_signed: bool = True
    physical_kabja_verified: bool = True
    vkss_no_dues: bool = True
    mojani_verified: bool = True
    months_since_deed: int = 1
    source_url: str = ""
    lat: float = 0.0
    lon: float = 0.0


@dataclass
class TitleEvaluationResult:
    parcel_id: str
    eligible: bool
    vetoes: List[str] = field(default_factory=list)
    stamp_duty_lakhs: float = 0.0
    all_in_lakhs: float = 0.0
    score: float = 0.0
    notes: Optional[str] = None
