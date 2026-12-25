# 📄 Dosya Yolu: /nova9/repositories/sqlite_control_plane_command_repository.py
# 📌 Amac: Control Plane command request-id ledgerini SQLite uzerinde kalici saklamak
# 📌 Repo - Python
# Version: 1.17.0
# Aciklama: Unique request-id, fingerprint, PENDING/APPLIED/FAILED state ve optimistic revision persistence uygular.

# Bagimli Oldugu Katman: Repo

from contextlib import closing
import sqlite3
from datetime import datetime
from pathlib import Path

from repositories.control_plane_command_repository import (
    ControlPlaneCommandRepository,
)
from services.control_plane_command_contracts import (
    ControlPlaneCommandOperation,
    ControlPlaneCommandRecord,
    ControlPlaneCommandState,
)


class SqliteControlPlaneCommandRepository(
    ControlPlaneCommandRepository
):
    def __init__(
        self,
        database_path: str,
        busy_timeout_ms: int,
    ) -> None:
        self._database_path = database_path
        self._busy_timeout_ms = busy_timeout_ms

    def _connect(self) -> sqlite3.Connection:
        path = Path(self._database_path)
        path.parent.mkdir(
            parents=True,
            exist_ok=True,
        )
        connection = sqlite3.connect(path)
        connection.row_factory = sqlite3.Row
        connection.execute(
            "PRAGMA journal_mode = WAL"
        )
        connection.execute(
            "PRAGMA synchronous = FULL"
        )
        connection.execute(
            f"PRAGMA busy_timeout = {self._busy_timeout_ms}"
        )
        return connection

    def initialize(self) -> None:
        schema = """
        CREATE TABLE IF NOT EXISTS control_plane_commands (
            request_id TEXT PRIMARY KEY,
            fingerprint TEXT NOT NULL,
            operation TEXT NOT NULL,
            resource_id TEXT NOT NULL,
            target_value TEXT NULL,
            state TEXT NOT NULL,
            result_state TEXT NULL,
            error_code TEXT NULL,
            error_status_code INTEGER NULL,
            created_at TEXT NOT NULL,
            updated_at TEXT NOT NULL,
            revision INTEGER NOT NULL
        );

        CREATE INDEX IF NOT EXISTS idx_control_plane_commands_state
            ON control_plane_commands(state, updated_at);
        """
        with closing(self._connect()) as connection, connection:
            connection.executescript(schema)

    def begin(
        self,
        record: ControlPlaneCommandRecord,
    ) -> bool:
        try:
            with closing(self._connect()) as connection, connection:
                connection.execute(
                    """
                    INSERT INTO control_plane_commands (
                        request_id,
                        fingerprint,
                        operation,
                        resource_id,
                        target_value,
                        state,
                        result_state,
                        error_code,
                        error_status_code,
                        created_at,
                        updated_at,
                        revision
                    ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                    """,
                    self._values(record),
                )
            return True
        except sqlite3.IntegrityError:
            return False

    def get(
        self,
        request_id: str,
    ) -> ControlPlaneCommandRecord | None:
        with closing(self._connect()) as connection, connection:
            row = connection.execute(
                """
                SELECT *
                FROM control_plane_commands
                WHERE request_id = ?
                """,
                (request_id,),
            ).fetchone()
        return self._map(row) if row else None

    def update(
        self,
        record: ControlPlaneCommandRecord,
        expected_revision: int,
    ) -> bool:
        with closing(self._connect()) as connection, connection:
            cursor = connection.execute(
                """
                UPDATE control_plane_commands
                SET state = ?,
                    result_state = ?,
                    error_code = ?,
                    error_status_code = ?,
                    updated_at = ?,
                    revision = ?
                WHERE request_id = ?
                  AND revision = ?
                """,
                (
                    record.state.value,
                    record.result_state,
                    record.error_code,
                    record.error_status_code,
                    record.updated_at.isoformat(),
                    record.revision,
                    record.request_id,
                    expected_revision,
                ),
            )
            return cursor.rowcount == 1

    @staticmethod
    def _values(
        record: ControlPlaneCommandRecord,
    ) -> tuple:
        return (
            record.request_id,
            record.fingerprint,
            record.operation.value,
            record.resource_id,
            record.target_value,
            record.state.value,
            record.result_state,
            record.error_code,
            record.error_status_code,
            record.created_at.isoformat(),
            record.updated_at.isoformat(),
            record.revision,
        )

    @staticmethod
    def _map(
        row: sqlite3.Row,
    ) -> ControlPlaneCommandRecord:
        return ControlPlaneCommandRecord(
            request_id=row["request_id"],
            fingerprint=row["fingerprint"],
            operation=ControlPlaneCommandOperation(
                row["operation"]
            ),
            resource_id=row["resource_id"],
            target_value=row["target_value"],
            state=ControlPlaneCommandState(
                row["state"]
            ),
            result_state=row["result_state"],
            error_code=row["error_code"],
            error_status_code=row[
                "error_status_code"
            ],
            created_at=datetime.fromisoformat(
                row["created_at"]
            ),
            updated_at=datetime.fromisoformat(
                row["updated_at"]
            ),
            revision=row["revision"],
        )
