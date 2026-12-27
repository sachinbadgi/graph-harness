"""Due-diligence verdict and 7/12 audit schemas."""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import List


@dataclass
class DiligenceVerdict:
    parcel_id: str
    cleared: bool
    occupancy_class: str = "Class_I"
    encumbrance: str = "NIL"
    ferfar_status: str = "Clear 30-Yr Chain"
    vetoes: List[str] = field(default_factory=list)


@dataclass
class DiligenceReport:
    status: int
    verdict: DiligenceVerdict
