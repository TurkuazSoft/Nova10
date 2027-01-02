# 📄 Dosya Yolu: /nova9/repositories/plugin_repository.py
# 📌 Amac: Plugin registry ve version storage erisim kontratini tanimlamak
# 📌 Repo - Python
# Version: 1.6.1
# Aciklama: Install ve version activation islemlerini transaction siniri ile Service katmanindan izole eder.

# Bagimli Oldugu Katman: Repo

from abc import ABC, abstractmethod
from typing import Optional, Sequence

from services.plugin_contracts import (
    PluginRecord,
    PluginVersionRecord,
)


class PluginRepository(ABC):
    @abstractmethod
    def initialize(self) -> None:
        raise NotImplementedError

    @abstractmethod
    def install_plugin(
        self,
        plugin: PluginRecord,
        version: PluginVersionRecord,
    ) -> None:
        raise NotImplementedError

    @abstractmethod
    def save_version_and_update_plugin(
        self,
        plugin: PluginRecord,
        version: PluginVersionRecord,
        expected_revision: int,
    ) -> bool:
        raise NotImplementedError

    @abstractmethod
    def insert_plugin(self, plugin: PluginRecord) -> None:
        raise NotImplementedError

    @abstractmethod
    def get_plugin(self, plugin_id: str) -> Optional[PluginRecord]:
        raise NotImplementedError

    @abstractmethod
    def update_plugin(
        self,
        plugin: PluginRecord,
        expected_revision: int,
    ) -> bool:
        raise NotImplementedError

    @abstractmethod
    def list_plugins(self) -> Sequence[PluginRecord]:
        raise NotImplementedError

    @abstractmethod
    def save_version(self, version: PluginVersionRecord) -> None:
        raise NotImplementedError

    @abstractmethod
    def get_version(
        self,
        plugin_id: str,
        version: str,
    ) -> Optional[PluginVersionRecord]:
        raise NotImplementedError

    @abstractmethod
    def list_versions(self, plugin_id: str) -> Sequence[PluginVersionRecord]:
        raise NotImplementedError
