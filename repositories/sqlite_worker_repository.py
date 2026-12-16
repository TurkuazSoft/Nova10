# Dosya Yolu: REPO_ROOT/repositories/sqlite_worker_repository.py
# Amac: Runtime worker state bilgisini SQLite uzerinde kalici saklamak
# Repo - Python
# Version: 1.17.10
# Aciklama: Worker lifecycle, execution context, heartbeat, process identity, resource lease, restart budget ve device affinity icin SQLite implementasyonudur.

# Bagimli Oldugu Katman: Repo

import json
from contextlib import closing
from dataclasses import replace
import sqlite3
from datetime import datetime
from pathlib import Path
from typing import Callable, Optional, Sequence

from repositories.worker_repository import WorkerRepository
from repositories.native_worker_session import SESSION_SCHEMA, record_session, session_matches, valid_session_id
from services.runtime_contracts import (
    DesiredWorkerState,
    ResourceLease,
    RestartPolicy,
    WorkerRecord,
    WorkerState,
)


class SqliteWorkerRepository(WorkerRepository):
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
        CREATE TABLE IF NOT EXISTS runtime_workers (
            worker_id TEXT PRIMARY KEY,
            worker_type TEXT NOT NULL,
            launcher_profile_id TEXT NOT NULL,
            restart_policy TEXT NOT NULL,
            desired_state TEXT NOT NULL,
            state TEXT NOT NULL,
            assigned_device_ids_json TEXT NOT NULL,
            execution_context_ref TEXT NULL,
            current_resource_lease_id TEXT NULL,
            heartbeat_interval_seconds INTEGER NOT NULL,
            stale_after_seconds INTEGER NOT NULL,
            pid INTEGER NULL,
            process_token TEXT NULL,
            heartbeat_at TEXT NULL,
            restart_window_started_at TEXT NOT NULL,
            restart_count INTEGER NOT NULL,
            max_restarts INTEGER NOT NULL,
            restart_window_seconds INTEGER NOT NULL,
            restart_backoff_seconds INTEGER NOT NULL,
            next_restart_at TEXT NULL,
            last_exit_code INTEGER NULL,
            last_error_code TEXT NULL,
            created_at TEXT NOT NULL,
            updated_at TEXT NOT NULL,
            revision INTEGER NOT NULL
        );
        CREATE INDEX IF NOT EXISTS idx_runtime_workers_state
            ON runtime_workers(state);
        """
        with closing(self._connect()) as connection, connection:
            connection.executescript(schema + SESSION_SCHEMA)
            columns = {
                row["name"]
                for row in connection.execute(
                    "PRAGMA table_info(runtime_workers)"
                ).fetchall()
            }
            if "execution_context_ref" not in columns:
                connection.execute(
                    "ALTER TABLE runtime_workers "
                    "ADD COLUMN execution_context_ref TEXT NULL"
                )

    def insert_worker(self, worker: WorkerRecord) -> None:
        with closing(self._connect()) as connection, connection:
            connection.execute(
                """
                INSERT INTO runtime_workers (
                    worker_id, worker_type, launcher_profile_id, restart_policy,
                    desired_state, state, assigned_device_ids_json,
                    execution_context_ref, current_resource_lease_id,
                    heartbeat_interval_seconds,
                    stale_after_seconds, pid, process_token, heartbeat_at,
                    restart_window_started_at, restart_count, max_restarts,
                    restart_window_seconds, restart_backoff_seconds,
                    next_restart_at, last_exit_code, last_error_code,
                    created_at, updated_at, revision
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                self._values(worker),
            )

    def get_worker(self, worker_id: str) -> Optional[WorkerRecord]:
        with closing(self._connect()) as connection, connection:
            row = connection.execute(
                "SELECT * FROM runtime_workers WHERE worker_id = ?",
                (worker_id,),
            ).fetchone()
        return self._map(row) if row else None

    def update_worker(self, worker: WorkerRecord, expected_revision: int) -> bool:
        # @dev-id NOVA10-WORKER-REVISION-001
        # @purpose Keep optimistic worker generations strictly increasing.
        # @contract Invalid revisions cannot write or revive stale snapshots.
        if (
            type(expected_revision) is not int
            or expected_revision < 1
            or type(worker.revision) is not int
            or worker.revision != expected_revision + 1
        ):
            return False
        with closing(self._connect()) as connection, connection:
            cursor = connection.execute(
                """
                UPDATE runtime_workers
                SET desired_state = ?, state = ?, assigned_device_ids_json = ?,
                    execution_context_ref = ?, current_resource_lease_id = ?,
                    heartbeat_interval_seconds = ?,
                    stale_after_seconds = ?, pid = ?, process_token = ?,
                    heartbeat_at = ?, restart_window_started_at = ?,
                    restart_count = ?, max_restarts = ?,
                    restart_window_seconds = ?, restart_backoff_seconds = ?,
                    next_restart_at = ?, last_exit_code = ?,
                    last_error_code = ?, updated_at = ?, revision = ?
                WHERE worker_id = ? AND revision = ?
                """,
                (
                    worker.desired_state.value,
                    worker.state.value,
                    json.dumps(worker.assigned_device_ids),
                    worker.execution_context_ref,
                    worker.current_resource_lease_id,
                    worker.heartbeat_interval_seconds,
                    worker.stale_after_seconds,
                    worker.pid,
                    worker.process_token,
                    self._iso(worker.heartbeat_at),
                    worker.restart_window_started_at.isoformat(),
                    worker.restart_count,
                    worker.max_restarts,
                    worker.restart_window_seconds,
                    worker.restart_backoff_seconds,
                    self._iso(worker.next_restart_at),
                    worker.last_exit_code,
                    worker.last_error_code,
                    worker.updated_at.isoformat(),
                    worker.revision,
                    worker.worker_id,
                    expected_revision,
                ),
            )
            return cursor.rowcount == 1

    # @dev-id NOVA10-WORKER-START-001
    # @purpose Commit the start intent and exclusive device reservation together.
    # @contract No OS launch inside the transaction; stale snapshots cannot reserve.
    def begin_start(
        self, observed: WorkerRecord,
        prepare: Callable[[], tuple[datetime, ResourceLease | None]],
    ) -> WorkerRecord | None:
        with closing(self._connect()) as connection, connection:
            connection.execute("BEGIN IMMEDIATE")
            row = connection.execute(
                "SELECT * FROM runtime_workers WHERE worker_id = ?",
                (observed.worker_id,),
            ).fetchone()
            if row is None:
                return None
            current = self._map(row)
            if (current != observed or current.state not in {
                    WorkerState.REGISTERED, WorkerState.STOPPED,
                    WorkerState.CRASHED, WorkerState.BACKOFF,
                } or current.pid is not None or current.process_token is not None
                    or current.current_resource_lease_id is not None
                    or type(current.revision) is not int or current.revision < 1):
                return None
            now, lease = prepare()
            if (now.utcoffset() is None or current.updated_at.utcoffset() is None
                    or now < current.updated_at):
                raise ValueError("WORKER_START_TIME_INVALID")
            if current.next_restart_at is not None and current.next_restart_at > now:
                raise ValueError("RESTART_BACKOFF")
            devices = tuple(sorted(set(current.assigned_device_ids)))
            if (bool(devices) != (lease is not None)
                    or (lease is not None and (
                        not lease.lease_id or lease.worker_id != current.worker_id
                        or lease.device_ids != devices or lease.issued_at != now
                        or lease.expires_at.utcoffset() is None or lease.expires_at <= now))):
                raise ValueError("WORKER_START_LEASE_INVALID")
            if connection.execute(
                "SELECT 1 FROM runtime_resource_leases WHERE worker_id = ?",
                (current.worker_id,),
            ).fetchone() is not None:
                raise RuntimeError("RESOURCE_LEASE_BUSY")
            if lease is not None:
                try:
                    connection.execute(
                        "INSERT INTO runtime_resource_leases "
                        "(lease_id, worker_id, issued_at, expires_at) VALUES (?, ?, ?, ?)",
                        (lease.lease_id, lease.worker_id, lease.issued_at.isoformat(),
                         lease.expires_at.isoformat()),
                    )
                    connection.executemany(
                        "INSERT INTO runtime_resource_lease_devices (device_id, lease_id) VALUES (?, ?)",
                        ((device, lease.lease_id) for device in devices),
                    )
                except sqlite3.IntegrityError as exc:
                    raise RuntimeError("RESOURCE_LEASE_BUSY") from exc
            starting = replace(current, state=WorkerState.STARTING,
                               desired_state=DesiredWorkerState.RUNNING,
                               current_resource_lease_id=lease.lease_id if lease else None,
                               updated_at=now, revision=current.revision + 1)
            cursor = connection.execute(
                "UPDATE runtime_workers SET state = ?, desired_state = ?, "
                "current_resource_lease_id = ?, updated_at = ?, revision = ? "
                "WHERE worker_id = ? AND revision = ?",
                (starting.state.value, starting.desired_state.value,
                 starting.current_resource_lease_id, now.isoformat(), starting.revision,
                 current.worker_id, current.revision),
            )
            if cursor.rowcount != 1:
                raise RuntimeError("WORKER_CONCURRENT_UPDATE")
            # Retire the previous generation only after a new start is committed.
            connection.execute(
                "DELETE FROM runtime_native_worker_sessions WHERE worker_id = ?", (current.worker_id,),
            )
            return starting

    # @dev-id NOVA10-WORKER-START-004
    # @purpose Bind native process identity and session before RUNNING finalization.
    # @contract Exact STARTING snapshot; no execution grant or independent lease release.
    def record_native_start(self, observed: WorkerRecord, recorded: WorkerRecord,
                            *, session_id: str) -> bool:
        if (observed.state is not WorkerState.STARTING
                or observed.desired_state is not DesiredWorkerState.RUNNING
                or observed.pid is not None or observed.process_token is not None
                or type(observed.revision) is not int or observed.revision < 1
                or type(recorded.pid) is not int or recorded.pid <= 0
                or not isinstance(recorded.process_token, str) or not recorded.process_token
                or type(recorded.revision) is not int
                or not valid_session_id(session_id)
                or recorded != replace(observed, pid=recorded.pid,
                                      process_token=recorded.process_token, heartbeat_at=None,
                                      revision=observed.revision + 1)):
            return False
        with closing(self._connect()) as connection, connection:
            connection.execute("BEGIN IMMEDIATE")
            row = connection.execute(
                "SELECT * FROM runtime_workers WHERE worker_id = ?", (observed.worker_id,),
            ).fetchone()
            if row is None or self._map(row) != observed:
                return False
            if not session_matches(connection, observed.worker_id, recorded.pid,
                                   recorded.process_token, recorded.revision, None):
                return False
            cursor = connection.execute(
                "UPDATE runtime_workers SET pid = ?, process_token = ?, heartbeat_at = NULL, "
                "revision = ? WHERE worker_id = ? AND revision = ?",
                (recorded.pid, recorded.process_token, recorded.revision,
                 observed.worker_id, observed.revision),
            )
            if cursor.rowcount != 1:
                raise RuntimeError("WORKER_CONCURRENT_UPDATE")
            record_session(connection, recorded.worker_id, recorded.pid,
                           recorded.process_token, recorded.revision, session_id)
            return True

    # @dev-id NOVA10-WORKER-START-003
    # @purpose Finalize a recorded startup only with its current reservation.
    # @contract Exact snapshot and lease validation under one write transaction.
    def complete_start(self, observed: WorkerRecord, timing: Callable[[], datetime],
                       *, native_session_id: str | None = None) -> WorkerRecord | None:
        with closing(self._connect()) as connection, connection:
            connection.execute("BEGIN IMMEDIATE")
            row = connection.execute(
                "SELECT * FROM runtime_workers WHERE worker_id = ?", (observed.worker_id,),
            ).fetchone()
            if row is None:
                return None
            current = self._map(row)
            if (current != observed or current.state is not WorkerState.STARTING
                    or current.desired_state is not DesiredWorkerState.RUNNING
                    or type(current.revision) is not int or current.revision < 1
                    or type(current.pid) is not int or current.pid <= 0
                    or not isinstance(current.process_token, str) or not current.process_token
                    or current.heartbeat_at is not None):
                return None
            if not session_matches(connection, current.worker_id, current.pid,
                                   current.process_token, current.revision, native_session_id):
                return None
            now = timing()
            if (now.utcoffset() is None or current.updated_at.utcoffset() is None
                    or now < current.updated_at):
                raise ValueError("WORKER_START_TIME_INVALID")
            lease = connection.execute(
                "SELECT * FROM runtime_resource_leases WHERE worker_id = ?", (current.worker_id,),
            ).fetchone()
            expected = tuple(sorted(set(current.assigned_device_ids)))
            if not expected:
                if lease is not None or current.current_resource_lease_id is not None:
                    return None
            else:
                if (lease is None or not current.current_resource_lease_id
                        or lease["lease_id"] != current.current_resource_lease_id):
                    return None
                issued = datetime.fromisoformat(lease["issued_at"])
                expiry = datetime.fromisoformat(lease["expires_at"])
                if (issued.utcoffset() is None or expiry.utcoffset() is None
                        or issued > now or expiry <= now):
                    return None
                devices = connection.execute(
                    "SELECT device_id FROM runtime_resource_lease_devices WHERE lease_id = ? ORDER BY device_id",
                    (lease["lease_id"],),
                ).fetchall()
                if tuple(item["device_id"] for item in devices) != expected:
                    return None
            running = replace(current, state=WorkerState.RUNNING, heartbeat_at=now,
                              next_restart_at=None, last_error_code=None, updated_at=now,
                              revision=current.revision + 1)
            cursor = connection.execute(
                "UPDATE runtime_workers SET state = ?, heartbeat_at = ?, next_restart_at = NULL, "
                "last_error_code = NULL, updated_at = ?, revision = ? WHERE worker_id = ? AND revision = ?",
                (running.state.value, now.isoformat(), now.isoformat(), running.revision,
                 current.worker_id, current.revision),
            )
            if cursor.rowcount != 1:
                raise RuntimeError("WORKER_CONCURRENT_UPDATE")
            return running

    def has_native_session(self, worker_id: str) -> bool:
        with closing(self._connect()) as connection:
            return connection.execute(
                "SELECT 1 FROM runtime_native_worker_sessions WHERE worker_id = ?", (worker_id,),
            ).fetchone() is not None

    # @dev-id NOVA10-WORKER-STOP-003
    # @purpose Commit the stopped record and release its exact reservation together.
    # @contract Caller confirms process exit; storage rejects stale or conflicting snapshots.
    def complete_stop(self, observed: WorkerRecord, stopped: WorkerRecord,
                      *, native_session_id: str | None = None) -> bool:
        if (observed.state not in {WorkerState.STOPPING, WorkerState.REGISTERED, WorkerState.STOPPED}
                or (observed.pid is None) != (observed.process_token is None)
                or (observed.state is not WorkerState.STOPPING and observed.pid is not None)
                or (observed.pid is None and observed.current_resource_lease_id is not None)
                or (observed.pid is not None and (type(observed.pid) is not int or observed.pid <= 0
                    or not isinstance(observed.process_token, str) or not observed.process_token))
                or type(observed.revision) is not int or observed.revision < 1
                or type(stopped.revision) is not int
                or stopped.updated_at.utcoffset() is None
                or observed.updated_at.utcoffset() is None
                or stopped.updated_at < observed.updated_at
                or stopped != replace(observed, state=WorkerState.STOPPED,
                                      desired_state=DesiredWorkerState.STOPPED,
                                      current_resource_lease_id=None, pid=None,
                                      process_token=None, heartbeat_at=None,
                                      next_restart_at=None, updated_at=stopped.updated_at,
                                      revision=observed.revision + 1)):
            return False
        with closing(self._connect()) as connection, connection:
            connection.execute("BEGIN IMMEDIATE")
            row = connection.execute(
                "SELECT * FROM runtime_workers WHERE worker_id = ?",
                (observed.worker_id,),
            ).fetchone()
            if row is None or self._map(row) != observed:
                return False
            # Verify the same native generation inside the exit/release transaction.
            # Historical sessions on identityless records are not active exits.
            if observed.pid is None:
                if native_session_id is not None:
                    return False
            elif not session_matches(connection, observed.worker_id, observed.pid,
                                     observed.process_token, observed.revision, native_session_id):
                return False
            lease = connection.execute(
                "SELECT lease_id FROM runtime_resource_leases WHERE worker_id = ?",
                (observed.worker_id,),
            ).fetchone()
            if lease is not None:
                if lease["lease_id"] != observed.current_resource_lease_id:
                    return False
                cursor = connection.execute(
                    "DELETE FROM runtime_resource_leases WHERE lease_id = ? AND worker_id = ?",
                    (lease["lease_id"], observed.worker_id),
                )
                if cursor.rowcount != 1:
                    raise RuntimeError("WORKER_CONCURRENT_UPDATE")
            cursor = connection.execute(
                "UPDATE runtime_workers SET state = ?, desired_state = ?, "
                "current_resource_lease_id = NULL, pid = NULL, process_token = NULL, "
                "heartbeat_at = NULL, next_restart_at = NULL, updated_at = ?, revision = ? "
                "WHERE worker_id = ? AND revision = ?",
                (stopped.state.value, stopped.desired_state.value, stopped.updated_at.isoformat(),
                 stopped.revision, observed.worker_id, observed.revision),
            )
            if cursor.rowcount != 1:
                raise RuntimeError("WORKER_CONCURRENT_UPDATE")
            return True

    # @dev-id NOVA10-WORKER-EXIT-001
    # @purpose Commit exit recovery and reservation release together.
    # @contract An observed exit or explicitly rejected launch is required by the caller.
    def complete_exit(self, observed: WorkerRecord, updated: WorkerRecord,
                      *, launch_rejected: bool = False,
                      native_session_id: str | None = None) -> bool:
        if (type(launch_rejected) is not bool
                or observed.state not in {WorkerState.RUNNING, WorkerState.STARTING, WorkerState.STOPPING}
                or type(observed.revision) is not int or observed.revision < 1
                or type(updated.revision) is not int
                or updated.updated_at.utcoffset() is None
                or observed.updated_at.utcoffset() is None
                or updated.updated_at < observed.updated_at
                or updated.state not in {WorkerState.STOPPED, WorkerState.BACKOFF, WorkerState.QUARANTINED}
                or (observed.desired_state is DesiredWorkerState.STOPPED and updated.state is not WorkerState.STOPPED)
                or type(updated.restart_count) is not int or updated.restart_count < 0
                or updated.restart_window_started_at.utcoffset() is None
                or updated.restart_window_started_at > updated.updated_at
                or type(updated.last_exit_code) is not int
                or (updated.state is WorkerState.BACKOFF) != (updated.next_restart_at is not None)
                or (updated.next_restart_at is not None and (
                    updated.next_restart_at.utcoffset() is None or updated.next_restart_at < updated.updated_at))):
            return False
        if launch_rejected:
            if (observed.state is not WorkerState.STARTING or observed.pid is not None
                    or observed.process_token is not None):
                return False
        elif (type(observed.pid) is not int or observed.pid <= 0
              or not isinstance(observed.process_token, str) or not observed.process_token):
            return False
        if updated != replace(
            observed, state=updated.state, current_resource_lease_id=None,
            pid=None, process_token=None, heartbeat_at=None,
            restart_count=updated.restart_count,
            restart_window_started_at=updated.restart_window_started_at,
            next_restart_at=updated.next_restart_at, last_exit_code=updated.last_exit_code,
            last_error_code=updated.last_error_code, updated_at=updated.updated_at,
            revision=observed.revision + 1,
        ):
            return False
        with closing(self._connect()) as connection, connection:
            connection.execute("BEGIN IMMEDIATE")
            row = connection.execute(
                "SELECT * FROM runtime_workers WHERE worker_id = ?",
                (observed.worker_id,),
            ).fetchone()
            if row is None or self._map(row) != observed:
                return False
            # Verify the same native generation inside the exit/release transaction.
            # Historical sessions on identityless records are not active exits.
            if observed.pid is None:
                if native_session_id is not None:
                    return False
            elif not session_matches(connection, observed.worker_id, observed.pid,
                                     observed.process_token, observed.revision, native_session_id):
                return False
            lease = connection.execute(
                "SELECT lease_id FROM runtime_resource_leases WHERE worker_id = ?",
                (observed.worker_id,),
            ).fetchone()
            if lease is not None:
                if lease["lease_id"] != observed.current_resource_lease_id:
                    return False
                cursor = connection.execute(
                    "DELETE FROM runtime_resource_leases WHERE lease_id = ? AND worker_id = ?",
                    (lease["lease_id"], observed.worker_id),
                )
                if cursor.rowcount != 1:
                    raise RuntimeError("WORKER_CONCURRENT_UPDATE")
            cursor = connection.execute(
                "UPDATE runtime_workers SET state = ?, current_resource_lease_id = NULL, "
                "pid = NULL, process_token = NULL, heartbeat_at = NULL, "
                "restart_count = ?, restart_window_started_at = ?, next_restart_at = ?, "
                "last_exit_code = ?, last_error_code = ?, updated_at = ?, revision = ? "
                "WHERE worker_id = ? AND revision = ?",
                (updated.state.value, updated.restart_count, updated.restart_window_started_at.isoformat(),
                 self._iso(updated.next_restart_at), updated.last_exit_code, updated.last_error_code,
                 updated.updated_at.isoformat(), updated.revision, observed.worker_id, observed.revision),
            )
            if cursor.rowcount != 1:
                raise RuntimeError("WORKER_CONCURRENT_UPDATE")
            return True

    # @dev-id NOVA10-WORKER-HEARTBEAT-001
    # @purpose Refresh an observed worker and its exact lease atomically.
    # @contract No update or process effect on a stale or inconsistent snapshot.
    def refresh_observed_heartbeat(
        self, observed: WorkerRecord,
        timing: Callable[[], tuple[datetime, datetime]],
        *, native_session_id: str | None = None,
    ) -> WorkerRecord | None:
        with closing(self._connect()) as connection, connection:
            connection.execute("BEGIN IMMEDIATE")
            row = connection.execute(
                "SELECT * FROM runtime_workers WHERE worker_id = ?",
                (observed.worker_id,),
            ).fetchone()
            if row is None:
                return None
            current = self._map(row)
            if (
                current != observed
                or current.state is not WorkerState.RUNNING
                or current.desired_state is not DesiredWorkerState.RUNNING
                or type(current.revision) is not int or current.revision < 1
                or type(current.pid) is not int or current.pid <= 0
                or not current.process_token
            ):
                return None

            if not session_matches(connection, current.worker_id, current.pid,
                                   current.process_token, current.revision, native_session_id):
                return None

            # Sample time only after acquiring the transaction write lock.
            now, deadline = timing()
            if now.utcoffset() is None or deadline.utcoffset() is None or deadline <= now:
                raise ValueError("WORKER_HEARTBEAT_TIME_INVALID")
            if (current.updated_at.utcoffset() is None or current.updated_at > now
                    or (current.heartbeat_at is not None and
                        (current.heartbeat_at.utcoffset() is None or current.heartbeat_at > now))):
                return None

            lease = connection.execute(
                "SELECT * FROM runtime_resource_leases WHERE worker_id = ?",
                (current.worker_id,),
            ).fetchone()
            if current.current_resource_lease_id is None:
                if current.assigned_device_ids or lease is not None:
                    return None
            else:
                if lease is None or lease["lease_id"] != current.current_resource_lease_id:
                    return None
                issued = datetime.fromisoformat(lease["issued_at"])
                expiry = datetime.fromisoformat(lease["expires_at"])
                if (issued.utcoffset() is None or expiry.utcoffset() is None
                        or issued > now or expiry <= now):
                    return None
                devices = connection.execute(
                    "SELECT device_id FROM runtime_resource_lease_devices WHERE lease_id = ? ORDER BY device_id",
                    (lease["lease_id"],),
                ).fetchall()
                expected = tuple(sorted(set(current.assigned_device_ids)))
                if not expected or tuple(item["device_id"] for item in devices) != expected:
                    return None
                if deadline > expiry:
                    cursor = connection.execute(
                        "UPDATE runtime_resource_leases SET expires_at = ? WHERE lease_id = ? AND worker_id = ?",
                        (deadline.isoformat(), lease["lease_id"], current.worker_id),
                    )
                    if cursor.rowcount != 1:
                        raise RuntimeError("WORKER_HEARTBEAT_CONCURRENT_UPDATE")

            updated = replace(current, heartbeat_at=now, updated_at=now,
                              revision=current.revision + 1)
            cursor = connection.execute(
                "UPDATE runtime_workers SET heartbeat_at = ?, updated_at = ?, revision = ? "
                "WHERE worker_id = ? AND revision = ?",
                (now.isoformat(), now.isoformat(), updated.revision,
                 current.worker_id, current.revision),
            )
            if cursor.rowcount != 1:
                raise RuntimeError("WORKER_HEARTBEAT_CONCURRENT_UPDATE")
            return updated

    def list_by_states(self, states: Sequence[WorkerState]) -> Sequence[WorkerRecord]:
        if not states:
            return []
        placeholders = ",".join("?" for _ in states)
        sql = f"SELECT * FROM runtime_workers WHERE state IN ({placeholders}) ORDER BY created_at"
        with closing(self._connect()) as connection, connection:
            rows = connection.execute(
                sql,
                tuple(state.value for state in states),
            ).fetchall()
        return [self._map(row) for row in rows]

    @staticmethod
    def _iso(value: Optional[datetime]) -> Optional[str]:
        return value.isoformat() if value else None

    @staticmethod
    def _parse(value: Optional[str]) -> Optional[datetime]:
        return datetime.fromisoformat(value) if value else None

    @classmethod
    def _map(cls, row: sqlite3.Row) -> WorkerRecord:
        return WorkerRecord(
            worker_id=row["worker_id"],
            worker_type=row["worker_type"],
            launcher_profile_id=row["launcher_profile_id"],
            restart_policy=RestartPolicy(row["restart_policy"]),
            desired_state=DesiredWorkerState(row["desired_state"]),
            state=WorkerState(row["state"]),
            assigned_device_ids=tuple(json.loads(row["assigned_device_ids_json"])),
            execution_context_ref=row["execution_context_ref"],
            current_resource_lease_id=row["current_resource_lease_id"],
            heartbeat_interval_seconds=row["heartbeat_interval_seconds"],
            stale_after_seconds=row["stale_after_seconds"],
            pid=row["pid"],
            process_token=row["process_token"],
            heartbeat_at=cls._parse(row["heartbeat_at"]),
            restart_window_started_at=datetime.fromisoformat(
                row["restart_window_started_at"]
            ),
            restart_count=row["restart_count"],
            max_restarts=row["max_restarts"],
            restart_window_seconds=row["restart_window_seconds"],
            restart_backoff_seconds=row["restart_backoff_seconds"],
            next_restart_at=cls._parse(row["next_restart_at"]),
            last_exit_code=row["last_exit_code"],
            last_error_code=row["last_error_code"],
            created_at=datetime.fromisoformat(row["created_at"]),
            updated_at=datetime.fromisoformat(row["updated_at"]),
            revision=row["revision"],
        )

    @staticmethod
    def _values(worker: WorkerRecord) -> tuple:
        return (
            worker.worker_id,
            worker.worker_type,
            worker.launcher_profile_id,
            worker.restart_policy.value,
            worker.desired_state.value,
            worker.state.value,
            json.dumps(worker.assigned_device_ids),
            worker.execution_context_ref,
            worker.current_resource_lease_id,
            worker.heartbeat_interval_seconds,
            worker.stale_after_seconds,
            worker.pid,
            worker.process_token,
            SqliteWorkerRepository._iso(worker.heartbeat_at),
            worker.restart_window_started_at.isoformat(),
            worker.restart_count,
            worker.max_restarts,
            worker.restart_window_seconds,
            worker.restart_backoff_seconds,
            SqliteWorkerRepository._iso(worker.next_restart_at),
            worker.last_exit_code,
            worker.last_error_code,
            worker.created_at.isoformat(),
            worker.updated_at.isoformat(),
            worker.revision,
        )
