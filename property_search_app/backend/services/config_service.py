"""Engine configuration and RBAC broker enforcement service."""

from __future__ import annotations

from backend.repositories.config_repository import ConfigRepository
from backend.schemas.config_schema import EngineConfig
from backend.services.farmland_search_service import BaseService


class ConfigService(BaseService):
    def __init__(self, repo: ConfigRepository | None = None) -> None:
        self._repo = repo or ConfigRepository()

    def enforce_rbac_broker_block(self, role: str) -> None:
        if role == "BROKER_PARTNER":
            raise PermissionError("BROKER_PARTNER cannot modify buyer engine configuration.")

    def put_config(self, cfg: EngineConfig, role: str = "PRIMARY_BUYER") -> EngineConfig:
        self.enforce_rbac_broker_block(role)
        return self._repo.save_config(cfg)
