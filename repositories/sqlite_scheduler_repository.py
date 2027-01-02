# 📄 Dosya Yolu: /nova9/repositories/sqlite_scheduler_repository.py
# 📌 Amac: Resource Scheduler request state'ini SQLite uzerinde kalici saklamak
# 📌 Repo - Python
# Version: 1.17.0
# Aciklama: Priority queue, active-worker uniqueness, optimistic revision, placement explanation ve recovery state icin SQLite implementasyonudur.

# Bagimli Oldugu Katman: Repo

import json
from contextlib import closing
import sqlite3
from datetime import datetime
from pathlib import Path
from typing import Optional, Sequence

from repositories.scheduler_repository import SchedulerRepository
from services.scheduler_contracts import (
    ACTIVE_SCHEDULING_STATES,
    PlacementKind,
    SchedulingRequestRecord,
    SchedulingState,
)


class SqliteSchedulerRepository(SchedulerRepository):
    def __init__(self, database_path: str, busy_timeout_ms: int) -> None:
        self._database_path = database_path
        self._busy_timeout_ms = busy_timeout_ms

    def _connect(self) -> sqlite3.Connection:
        path = Path(self._database_path)
        path.parent.mkdir(parents=True, exist_ok=True)
        connection = sqlite3.connect(path)
        connection.row_factory = sqlite3.Row
        connection.execute("PRAGMA journal_mode = WAL")
        connection.execute("PRAGMA synchronous = FULL")
        connection.execute(f"PRAGMA busy_timeout = {self._busy_timeout_ms}")
        return connection

    def initialize(self) -> None:
        active_states_sql = ", ".join(
            "'" + state.value + "'"
            for state in ACTIVE_SCHEDULING_STATES
        )
        schema = f"""
        CREATE TABLE IF NOT EXISTS scheduler_requests (
            request_id TEXT PRIMARY KEY,
            worker_id TEXT NOT NULL,
            workload_type TEXT NOT NULL,
            model_id TEXT NULL,
            min_cpu_count INTEGER NOT NULL,
            min_memory_mb INTEGER NOT NULL,
            model_vram_mb INTEGER NOT NULL,
            runtime_vram_mb INTEGER NOT NULL,
            min_gpu_count INTEGER NOT NULL,
            max_gpu_count INTEGER NOT NULL,
            allow_multi_gpu INTEGER NOT NULL,
            allow_cpu_fallback INTEGER NOT NULL,
            preferred_backend TEXT NULL,
            preferred_architecture TEXT NULL,
            priority INTEGER NOT NULL,
            state TEXT NOT NULL,
            selected_device_ids_json TEXT NOT NULL,
            placement_kind TEXT NULL,
            placement_score INTEGER NULL,
            selected_vram_mb INTEGER NOT NULL DEFAULT 0,
            resource_lease_id TEXT NULL,
            explanation_codes_json TEXT NOT NULL,
            next_attempt_at TEXT NULL,
            last_error_code TEXT NULL,
            created_at TEXT NOT NULL,
            updated_at TEXT NOT NULL,
            revision INTEGER NOT NULL
        );
        CREATE INDEX IF NOT EXISTS idx_scheduler_due
            ON scheduler_requests(state, next_attempt_at, priority, created_at);
        CREATE INDEX IF NOT EXISTS idx_scheduler_worker
            ON scheduler_requests(worker_id, state);
        CREATE UNIQUE INDEX IF NOT EXISTS uq_scheduler_active_worker
            ON scheduler_requests(worker_id)
            WHERE state IN ({active_states_sql});
        """
        with closing(self._connect()) as connection, connection:
            connection.executescript(schema)
            columns = {
                row["name"]
                for row in connection.execute(
                    "PRAGMA table_info(scheduler_requests)"
                ).fetchall()
            }
            if "placement_score" not in columns:
                connection.execute(
                    "ALTER TABLE scheduler_requests "
                    "ADD COLUMN placement_score INTEGER NULL"
                )
            if "selected_vram_mb" not in columns:
                connection.execute(
                    "ALTER TABLE scheduler_requests "
                    "ADD COLUMN selected_vram_mb INTEGER NOT NULL DEFAULT 0"
                )

    def insert_request(self, request: SchedulingRequestRecord) -> bool:
        sql = """
        INSERT INTO scheduler_requests (
            request_id, worker_id, workload_type, model_id,
            min_cpu_count, min_memory_mb, model_vram_mb,
            runtime_vram_mb, min_gpu_count, max_gpu_count,
            allow_multi_gpu, allow_cpu_fallback,
            preferred_backend, preferred_architecture,
            priority, state, selected_device_ids_json,
            placement_kind, placement_score, selected_vram_mb,
            resource_lease_id, explanation_codes_json, next_attempt_at,
            last_error_code, created_at, updated_at, revision
        ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
        """
        try:
            with closing(self._connect()) as connection, connection:
                connection.execute(sql, self._values(request))
            return True
        except sqlite3.IntegrityError:
            return False

    def get_request(
        self,
        request_id: str,
    ) -> Optional[SchedulingRequestRecord]:
        with closing(self._connect()) as connection, connection:
            row = connection.execute(
                "SELECT * FROM scheduler_requests WHERE request_id = ?",
                (request_id,),
            ).fetchone()
        return self._map(row) if row else None

    def update_request(
        self,
        request: SchedulingRequestRecord,
        expected_revision: int,
    ) -> bool:
        sql = """
        UPDATE scheduler_requests
        SET state = ?, selected_device_ids_json = ?,
            placement_kind = ?, placement_score = ?,
            selected_vram_mb = ?, resource_lease_id = ?,
            explanation_codes_json = ?, next_attempt_at = ?,
            last_error_code = ?, updated_at = ?, revision = ?
        WHERE request_id = ? AND revision = ?
        """
        values = (
            request.state.value,
            json.dumps(request.selected_device_ids),
            request.placement_kind.value if request.placement_kind else None,
            request.placement_score,
            request.selected_vram_mb,
            request.resource_lease_id,
            json.dumps(request.explanation_codes),
            self._iso(request.next_attempt_at),
            request.last_error_code,
            request.updated_at.isoformat(),
            request.revision,
            request.request_id,
            expected_revision,
        )
        with closing(self._connect()) as connection, connection:
            cursor = connection.execute(sql, values)
            return cursor.rowcount == 1

    def list_due(
        self,
        due_at: datetime,
        limit: int,
    ) -> Sequence[SchedulingRequestRecord]:
        with closing(self._connect()) as connection, connection:
            rows = connection.execute(
                """
                SELECT * FROM scheduler_requests
                WHERE state IN (?, ?)
                  AND (next_attempt_at IS NULL OR next_attempt_at <= ?)
                ORDER BY priority DESC, created_at ASC, request_id ASC
                LIMIT ?
                """,
                (
                    SchedulingState.QUEUED.value,
                    SchedulingState.WAITING.value,
                    due_at.isoformat(),
                    limit,
                ),
            ).fetchall()
        return [self._map(row) for row in rows]

    def list_by_states(
        self,
        states: Sequence[SchedulingState],
    ) -> Sequence[SchedulingRequestRecord]:
        if not states:
            return []
        placeholders = ",".join("?" for _ in states)
        sql = (
            "SELECT * FROM scheduler_requests "
            f"WHERE state IN ({placeholders}) "
            "ORDER BY priority DESC, created_at ASC, request_id ASC"
        )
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
    def _map(cls, row: sqlite3.Row) -> SchedulingRequestRecord:
        placement_value = row["placement_kind"]
        return SchedulingRequestRecord(
            request_id=row["request_id"],
            worker_id=row["worker_id"],
            workload_type=row["workload_type"],
            model_id=row["model_id"],
            min_cpu_count=row["min_cpu_count"],
            min_memory_mb=row["min_memory_mb"],
            model_vram_mb=row["model_vram_mb"],
            runtime_vram_mb=row["runtime_vram_mb"],
            min_gpu_count=row["min_gpu_count"],
            max_gpu_count=row["max_gpu_count"],
            allow_multi_gpu=bool(row["allow_multi_gpu"]),
            allow_cpu_fallback=bool(row["allow_cpu_fallback"]),
            preferred_backend=row["preferred_backend"],
            preferred_architecture=row["preferred_architecture"],
            priority=row["priority"],
            state=SchedulingState(row["state"]),
            selected_device_ids=tuple(
                json.loads(row["selected_device_ids_json"])
            ),
            placement_kind=(
                PlacementKind(placement_value)
                if placement_value
                else None
            ),
            placement_score=row["placement_score"],
            selected_vram_mb=row["selected_vram_mb"],
            resource_lease_id=row["resource_lease_id"],
            explanation_codes=tuple(
                json.loads(row["explanation_codes_json"])
            ),
            next_attempt_at=cls._parse(row["next_attempt_at"]),
            last_error_code=row["last_error_code"],
            created_at=datetime.fromisoformat(row["created_at"]),
            updated_at=datetime.fromisoformat(row["updated_at"]),
            revision=row["revision"],
        )

    @staticmethod
    def _values(request: SchedulingRequestRecord) -> tuple:
        return (
            request.request_id,
            request.worker_id,
            request.workload_type,
            request.model_id,
            request.min_cpu_count,
            request.min_memory_mb,
            request.model_vram_mb,
            request.runtime_vram_mb,
            request.min_gpu_count,
            request.max_gpu_count,
            int(request.allow_multi_gpu),
            int(request.allow_cpu_fallback),
            request.preferred_backend,
            request.preferred_architecture,
            request.priority,
            request.state.value,
            json.dumps(request.selected_device_ids),
            request.placement_kind.value if request.placement_kind else None,
            request.placement_score,
            request.selected_vram_mb,
            request.resource_lease_id,
            json.dumps(request.explanation_codes),
            SqliteSchedulerRepository._iso(request.next_attempt_at),
            request.last_error_code,
            request.created_at.isoformat(),
            request.updated_at.isoformat(),
            request.revision,
        )
