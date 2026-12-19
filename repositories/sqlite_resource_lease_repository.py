# Dosya Yolu: REPO_ROOT/repositories/sqlite_resource_lease_repository.py
# Amac: Runtime resource lease verisini SQLite uzerinde exclusive device lock ile saklamak
# Repo - Python
# Version: 1.17.1
# Aciklama: Worker lease, active lease inventory ve device ownership kayitlarini transaction icinde atomik yonetir.

# Bagimli Oldugu Katman: Repo

from contextlib import closing
import sqlite3
from datetime import datetime
from pathlib import Path
from typing import Optional

from repositories.resource_lease_repository import ResourceLeaseRepository
from services.runtime_contracts import DesiredWorkerState, ResourceLease, WorkerState


class SqliteResourceLeaseRepository(ResourceLeaseRepository):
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
        CREATE TABLE IF NOT EXISTS runtime_resource_leases (
            lease_id TEXT PRIMARY KEY,
            worker_id TEXT NOT NULL UNIQUE,
            issued_at TEXT NOT NULL,
            expires_at TEXT NOT NULL
        );
        CREATE TABLE IF NOT EXISTS runtime_resource_lease_devices (
            device_id TEXT PRIMARY KEY,
            lease_id TEXT NOT NULL,
            FOREIGN KEY(lease_id)
                REFERENCES runtime_resource_leases(lease_id)
                ON DELETE CASCADE
        );
        CREATE INDEX IF NOT EXISTS idx_runtime_resource_lease_expiry
            ON runtime_resource_leases(expires_at);
        """
        with closing(self._connect()) as connection, connection:
            connection.executescript(schema)

    def acquire(self, lease: ResourceLease) -> bool:
        connection = self._connect()
        try:
            connection.execute("BEGIN IMMEDIATE")
            connection.execute(
                """
                INSERT INTO runtime_resource_leases (
                    lease_id, worker_id, issued_at, expires_at
                ) VALUES (?, ?, ?, ?)
                """,
                (
                    lease.lease_id,
                    lease.worker_id,
                    lease.issued_at.isoformat(),
                    lease.expires_at.isoformat(),
                ),
            )
            for device_id in lease.device_ids:
                connection.execute(
                    """
                    INSERT INTO runtime_resource_lease_devices (
                        device_id, lease_id
                    ) VALUES (?, ?)
                    """,
                    (device_id, lease.lease_id),
                )
            connection.commit()
            return True
        except sqlite3.IntegrityError:
            connection.rollback()
            return False
        finally:
            connection.close()

    def get_by_worker(self, worker_id: str) -> Optional[ResourceLease]:
        with closing(self._connect()) as connection, connection:
            row = connection.execute(
                """
                SELECT * FROM runtime_resource_leases
                WHERE worker_id = ?
                """,
                (worker_id,),
            ).fetchone()
            if row is None:
                return None
            devices = connection.execute(
                """
                SELECT device_id
                FROM runtime_resource_lease_devices
                WHERE lease_id = ?
                ORDER BY device_id
                """,
                (row["lease_id"],),
            ).fetchall()

        return ResourceLease(
            lease_id=row["lease_id"],
            worker_id=row["worker_id"],
            device_ids=tuple(item["device_id"] for item in devices),
            issued_at=datetime.fromisoformat(row["issued_at"]),
            expires_at=datetime.fromisoformat(row["expires_at"]),
        )

    def list_active(self, now: datetime):
        with closing(self._connect()) as connection, connection:
            rows = connection.execute(
                """
                SELECT * FROM runtime_resource_leases
                WHERE expires_at > ?
                ORDER BY issued_at, lease_id
                """,
                (now.isoformat(),),
            ).fetchall()

            result = []
            for row in rows:
                devices = connection.execute(
                    """
                    SELECT device_id
                    FROM runtime_resource_lease_devices
                    WHERE lease_id = ?
                    ORDER BY device_id
                    """,
                    (row["lease_id"],),
                ).fetchall()
                result.append(
                    ResourceLease(
                        lease_id=row["lease_id"],
                        worker_id=row["worker_id"],
                        device_ids=tuple(
                            item["device_id"]
                            for item in devices
                        ),
                        issued_at=datetime.fromisoformat(
                            row["issued_at"]
                        ),
                        expires_at=datetime.fromisoformat(
                            row["expires_at"]
                        ),
                    )
                )
        return result

    def list_reserved_device_ids(self) -> frozenset[str]:
        with closing(self._connect()) as connection:
            rows = connection.execute(
                "SELECT device_id FROM runtime_resource_lease_devices"
            ).fetchall()
        return frozenset(row["device_id"] for row in rows)

    def renew(self, lease_id: str, expires_at: datetime) -> bool:
        with closing(self._connect()) as connection, connection:
            cursor = connection.execute(
                """
                UPDATE runtime_resource_leases
                SET expires_at = ?
                WHERE lease_id = ?
                """,
                (expires_at.isoformat(), lease_id),
            )
            return cursor.rowcount == 1

    def release(self, lease_id: str) -> None:
        with closing(self._connect()) as connection, connection:
            connection.execute(
                "DELETE FROM runtime_resource_leases WHERE lease_id = ?",
                (lease_id,),
            )

    def purge_expired(self, now: datetime) -> int:
        # @dev-id NOVA10-RESOURCE-RETENTION-001
        # @purpose Do not equate expiry with confirmed device release.
        # @contract Only a later, clean durable STOPPED record permits expiry cleanup.
        if now.utcoffset() is None:
            raise ValueError("RESOURCE_LEASE_TIME_INVALID")
        with closing(self._connect()) as connection, connection:
            connection.execute("BEGIN IMMEDIATE")
            if connection.execute(
                "SELECT 1 FROM sqlite_master WHERE type = 'table' AND name = 'runtime_workers'"
            ).fetchone() is None:
                return 0
            cursor = connection.execute(
                """
                DELETE FROM runtime_resource_leases
                WHERE expires_at <= ?
                  AND EXISTS (
                      SELECT 1 FROM runtime_workers AS w
                      WHERE w.worker_id = runtime_resource_leases.worker_id
                        AND w.state = ? AND w.desired_state = ?
                        AND w.pid IS NULL AND w.process_token IS NULL
                        AND w.current_resource_lease_id IS NULL
                        AND w.updated_at > runtime_resource_leases.issued_at
                  )
                """,
                (now.isoformat(), WorkerState.STOPPED.value, DesiredWorkerState.STOPPED.value),
            )
            return cursor.rowcount
