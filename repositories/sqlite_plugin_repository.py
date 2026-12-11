# 📄 Dosya Yolu: /nova9/repositories/sqlite_plugin_repository.py
# 📌 Amac: Plugin registry ve version kayitlarini SQLite uzerinde kalici saklamak
# 📌 Repo - Python
# Version: 1.17.0
# Aciklama: Atomic install/version activation, optimistic revision ve immutable plugin version kayitlari kullanan SQLite implementasyonudur.

# Bagimli Oldugu Katman: Repo

from contextlib import closing
import sqlite3
from datetime import datetime
from pathlib import Path
from typing import Optional, Sequence

from repositories.plugin_repository import PluginRepository
from services.plugin_contracts import (
    PluginRecord,
    PluginRuntimeMode,
    PluginState,
    PluginVersionRecord,
)


class SqlitePluginRepository(PluginRepository):
    def __init__(self, database_path: str, busy_timeout_ms: int) -> None:
        self._database_path = database_path
        self._busy_timeout_ms = busy_timeout_ms

    def _connect(self) -> sqlite3.Connection:
        path = Path(self._database_path)
        path.parent.mkdir(parents=True, exist_ok=True)
        connection = sqlite3.connect(path)
        connection.row_factory = sqlite3.Row
        connection.execute("PRAGMA foreign_keys = ON")
        connection.execute("PRAGMA journal_mode = WAL")
        connection.execute("PRAGMA synchronous = FULL")
        connection.execute(f"PRAGMA busy_timeout = {self._busy_timeout_ms}")
        return connection

    def initialize(self) -> None:
        schema = """
        CREATE TABLE IF NOT EXISTS plugin_registry (
            plugin_id TEXT PRIMARY KEY,
            name TEXT NOT NULL,
            state TEXT NOT NULL,
            active_version TEXT NULL,
            previous_version TEXT NULL,
            runtime_mode TEXT NOT NULL,
            sandbox_profile_id TEXT NOT NULL,
            config_ref TEXT NULL,
            sandbox_ref TEXT NULL,
            worker_id TEXT NULL,
            manifest_hash TEXT NOT NULL,
            last_error_code TEXT NULL,
            created_at TEXT NOT NULL,
            updated_at TEXT NOT NULL,
            revision INTEGER NOT NULL
        );
        CREATE TABLE IF NOT EXISTS plugin_versions (
            plugin_id TEXT NOT NULL,
            version TEXT NOT NULL,
            package_digest TEXT NOT NULL,
            manifest_yaml TEXT NOT NULL,
            installed_at TEXT NOT NULL,
            PRIMARY KEY(plugin_id, version),
            FOREIGN KEY(plugin_id)
                REFERENCES plugin_registry(plugin_id)
        );
        CREATE INDEX IF NOT EXISTS idx_plugin_registry_state
            ON plugin_registry(state);
        """
        with closing(self._connect()) as connection, connection:
            connection.executescript(schema)

    def install_plugin(
        self,
        plugin: PluginRecord,
        version: PluginVersionRecord,
    ) -> None:
        connection = self._connect()
        try:
            connection.execute("BEGIN IMMEDIATE")
            connection.execute(
                """
                INSERT INTO plugin_registry (
                    plugin_id, name, state, active_version, previous_version,
                    runtime_mode, sandbox_profile_id, config_ref, sandbox_ref,
                    worker_id, manifest_hash, last_error_code, created_at,
                    updated_at, revision
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                self._plugin_values(plugin),
            )
            connection.execute(
                """
                INSERT INTO plugin_versions (
                    plugin_id, version, package_digest,
                    manifest_yaml, installed_at
                ) VALUES (?, ?, ?, ?, ?)
                """,
                (
                    version.plugin_id,
                    version.version,
                    version.package_digest,
                    version.manifest_yaml,
                    version.installed_at.isoformat(),
                ),
            )
            connection.commit()
        except Exception:
            connection.rollback()
            raise
        finally:
            connection.close()

    def save_version_and_update_plugin(
        self,
        plugin: PluginRecord,
        version: PluginVersionRecord,
        expected_revision: int,
    ) -> bool:
        connection = self._connect()
        try:
            connection.execute("BEGIN IMMEDIATE")
            connection.execute(
                """
                INSERT INTO plugin_versions (
                    plugin_id, version, package_digest,
                    manifest_yaml, installed_at
                ) VALUES (?, ?, ?, ?, ?)
                """,
                (
                    version.plugin_id,
                    version.version,
                    version.package_digest,
                    version.manifest_yaml,
                    version.installed_at.isoformat(),
                ),
            )
            cursor = connection.execute(
                """
                UPDATE plugin_registry
                SET name = ?, state = ?, active_version = ?,
                    previous_version = ?, runtime_mode = ?,
                    sandbox_profile_id = ?, config_ref = ?,
                    sandbox_ref = ?, worker_id = ?, manifest_hash = ?,
                    last_error_code = ?, updated_at = ?, revision = ?
                WHERE plugin_id = ? AND revision = ?
                """,
                (
                    plugin.name,
                    plugin.state.value,
                    plugin.active_version,
                    plugin.previous_version,
                    plugin.runtime_mode.value,
                    plugin.sandbox_profile_id,
                    plugin.config_ref,
                    plugin.sandbox_ref,
                    plugin.worker_id,
                    plugin.manifest_hash,
                    plugin.last_error_code,
                    plugin.updated_at.isoformat(),
                    plugin.revision,
                    plugin.plugin_id,
                    expected_revision,
                ),
            )
            if cursor.rowcount != 1:
                connection.rollback()
                return False
            connection.commit()
            return True
        except Exception:
            connection.rollback()
            raise
        finally:
            connection.close()

    def insert_plugin(self, plugin: PluginRecord) -> None:
        with closing(self._connect()) as connection, connection:
            connection.execute(
                """
                INSERT INTO plugin_registry (
                    plugin_id, name, state, active_version, previous_version,
                    runtime_mode, sandbox_profile_id, config_ref, sandbox_ref,
                    worker_id, manifest_hash, last_error_code, created_at,
                    updated_at, revision
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                self._plugin_values(plugin),
            )

    def get_plugin(self, plugin_id: str) -> Optional[PluginRecord]:
        with closing(self._connect()) as connection, connection:
            row = connection.execute(
                "SELECT * FROM plugin_registry WHERE plugin_id = ?",
                (plugin_id,),
            ).fetchone()
        return self._map_plugin(row) if row else None

    def update_plugin(
        self,
        plugin: PluginRecord,
        expected_revision: int,
    ) -> bool:
        with closing(self._connect()) as connection, connection:
            cursor = connection.execute(
                """
                UPDATE plugin_registry
                SET name = ?, state = ?, active_version = ?,
                    previous_version = ?, runtime_mode = ?,
                    sandbox_profile_id = ?, config_ref = ?,
                    sandbox_ref = ?, worker_id = ?, manifest_hash = ?,
                    last_error_code = ?, updated_at = ?, revision = ?
                WHERE plugin_id = ? AND revision = ?
                """,
                (
                    plugin.name,
                    plugin.state.value,
                    plugin.active_version,
                    plugin.previous_version,
                    plugin.runtime_mode.value,
                    plugin.sandbox_profile_id,
                    plugin.config_ref,
                    plugin.sandbox_ref,
                    plugin.worker_id,
                    plugin.manifest_hash,
                    plugin.last_error_code,
                    plugin.updated_at.isoformat(),
                    plugin.revision,
                    plugin.plugin_id,
                    expected_revision,
                ),
            )
            return cursor.rowcount == 1

    def list_plugins(self) -> Sequence[PluginRecord]:
        with closing(self._connect()) as connection, connection:
            rows = connection.execute(
                "SELECT * FROM plugin_registry ORDER BY plugin_id"
            ).fetchall()
        return [self._map_plugin(row) for row in rows]

    def save_version(self, version: PluginVersionRecord) -> None:
        with closing(self._connect()) as connection, connection:
            connection.execute(
                """
                INSERT INTO plugin_versions (
                    plugin_id, version, package_digest,
                    manifest_yaml, installed_at
                ) VALUES (?, ?, ?, ?, ?)
                """,
                (
                    version.plugin_id,
                    version.version,
                    version.package_digest,
                    version.manifest_yaml,
                    version.installed_at.isoformat(),
                ),
            )

    def get_version(
        self,
        plugin_id: str,
        version: str,
    ) -> Optional[PluginVersionRecord]:
        with closing(self._connect()) as connection, connection:
            row = connection.execute(
                """
                SELECT * FROM plugin_versions
                WHERE plugin_id = ? AND version = ?
                """,
                (plugin_id, version),
            ).fetchone()
        return self._map_version(row) if row else None

    def list_versions(self, plugin_id: str) -> Sequence[PluginVersionRecord]:
        with closing(self._connect()) as connection, connection:
            rows = connection.execute(
                """
                SELECT * FROM plugin_versions
                WHERE plugin_id = ?
                ORDER BY installed_at DESC
                """,
                (plugin_id,),
            ).fetchall()
        return [self._map_version(row) for row in rows]

    @staticmethod
    def _plugin_values(plugin: PluginRecord) -> tuple:
        return (
            plugin.plugin_id,
            plugin.name,
            plugin.state.value,
            plugin.active_version,
            plugin.previous_version,
            plugin.runtime_mode.value,
            plugin.sandbox_profile_id,
            plugin.config_ref,
            plugin.sandbox_ref,
            plugin.worker_id,
            plugin.manifest_hash,
            plugin.last_error_code,
            plugin.created_at.isoformat(),
            plugin.updated_at.isoformat(),
            plugin.revision,
        )

    @staticmethod
    def _map_plugin(row: sqlite3.Row) -> PluginRecord:
        return PluginRecord(
            plugin_id=row["plugin_id"],
            name=row["name"],
            state=PluginState(row["state"]),
            active_version=row["active_version"],
            previous_version=row["previous_version"],
            runtime_mode=PluginRuntimeMode(row["runtime_mode"]),
            sandbox_profile_id=row["sandbox_profile_id"],
            config_ref=row["config_ref"],
            sandbox_ref=row["sandbox_ref"],
            worker_id=row["worker_id"],
            manifest_hash=row["manifest_hash"],
            last_error_code=row["last_error_code"],
            created_at=datetime.fromisoformat(row["created_at"]),
            updated_at=datetime.fromisoformat(row["updated_at"]),
            revision=row["revision"],
        )

    @staticmethod
    def _map_version(row: sqlite3.Row) -> PluginVersionRecord:
        return PluginVersionRecord(
            plugin_id=row["plugin_id"],
            version=row["version"],
            package_digest=row["package_digest"],
            manifest_yaml=row["manifest_yaml"],
            installed_at=datetime.fromisoformat(row["installed_at"]),
        )
