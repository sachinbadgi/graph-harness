"""Buyer profile and engine configuration schema."""

from __future__ import annotations

from dataclasses import dataclass


@dataclass
class EngineConfig:
    buyer_citizenship: str = "RESIDENT_INDIAN"
    buyer_status: str = "JOINT_WITH_MOTHER_FARMER_CERT"
    budget_lakhs: float = 50.0
    max_detour_km: float = 15.0
    min_acres: float = 1.0
    max_acres: float = 2.0
    intended_use: str = "ACTIVE_FARMING_OR_ORCHARD"
    active_role: str = "PRIMARY_BUYER"
