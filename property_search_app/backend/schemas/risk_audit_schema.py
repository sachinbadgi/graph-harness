"""Off-the-book Maharashtra property risk audit schemas."""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import List


@dataclass
class BadhaRiskItem:
    code: str
    rule_ref: str
    severity: str
    detail: str


@dataclass
class RiskAuditReport:
    parcel_id: str
    passed: bool
    risks: List[BadhaRiskItem] = field(default_factory=list)
