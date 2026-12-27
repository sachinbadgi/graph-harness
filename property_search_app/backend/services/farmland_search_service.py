"""Farmland search service orchestrating repository queries and diligence clearance."""

from __future__ import annotations

from typing import Any, Dict, List

from backend.repositories.parcel_repository import ParcelRepository
from backend.schemas.config_schema import EngineConfig
from backend.schemas.parcel_schema import ParcelSearchQuery
from backend.services.diligence_clearance_gate import DiligenceClearanceGate
from backend.services.title_rule_engine import TitleRuleEngine


class BaseService:
    pass


class FarmlandSearchService(BaseService):
    def __init__(
        self,
        parcel_repo: ParcelRepository | None = None,
        clearance_gate: DiligenceClearanceGate | None = None,
        rule_engine: TitleRuleEngine | None = None,
    ) -> None:
        self._parcel_repo = parcel_repo or ParcelRepository()
        self._clearance_gate = clearance_gate or DiligenceClearanceGate()
        self._rule_engine = rule_engine or TitleRuleEngine()

    def validate_config(self, cfg: EngineConfig) -> bool:
        return cfg.budget_lakhs > 0 and cfg.max_detour_km >= 0

    def search(self, query: ParcelSearchQuery, cfg: EngineConfig | None = None) -> Dict[str, Any]:
        active_cfg = cfg or EngineConfig(
            budget_lakhs=query.max_budget_lakhs,
            max_detour_km=query.max_detour_km,
            min_acres=query.min_acres,
            max_acres=query.max_acres,
        )
        self.validate_config(active_cfg)
        rows = self._parcel_repo.query(query)
        candidates: List[Dict[str, Any]] = []
        for parcel in rows:
            verdict = self._clearance_gate.evaluate(parcel, active_cfg)
            eval_res = self._rule_engine.evaluate(parcel, active_cfg)
            if verdict.cleared:
                candidates.append({
                    "parcel_id": parcel.parcel_id,
                    "taluka": parcel.taluka,
                    "acres": round(parcel.area_gunthas / 40.0, 2),
                    "all_in_lakhs": eval_res.all_in_lakhs,
                    "score": eval_res.score,
                })
        candidates.sort(key=lambda c: c["score"], reverse=True)
        return {"status": 200, "candidates": candidates}
