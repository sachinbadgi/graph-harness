"""Repository for buyer profile and engine configuration."""

from __future__ import annotations

from backend.repositories.parcel_repository import BaseRepository
from backend.schemas.config_schema import EngineConfig


class ConfigRepository(BaseRepository):
    def __init__(self) -> None:
        super().__init__()
        self._config = EngineConfig()

    def get_config(self) -> EngineConfig:
        return self._config

    def save_config(self, cfg: EngineConfig) -> EngineConfig:
        self._config = cfg
        self.session.commit()
        return self._config
