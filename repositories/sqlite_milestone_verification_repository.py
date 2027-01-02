# 📄 Dosya Yolu: /nova9/repositories/sqlite_milestone_verification_repository.py
# 📌 Amac: Immutable milestone verification receiptlerini SQLite uzerinde kalici saklamak
# 📌 Repo - Python
# Version: 1.21.0
# Aciklama: Milestone basina atomik revision assignment, immutable receipt append, latest lookup ve bounded history sorgulari uygular.

# Bagimli Oldugu Katman: Repo

from contextlib import closing
from dataclasses import replace
import sqlite3
from datetime import datetime
from pathlib import Path
from typing import Sequence

from repositories.milestone_verification_repository import (
    MilestoneVerificationRepository,
)
from services.semantic_milestone_contracts import (
    MilestoneVerificationOutcome,
    MilestoneVerificationRecord,
)


class SqliteMilestoneVerificationRepository(
    MilestoneVerificationRepository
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
            "PRAGMA foreign_keys = ON"
        )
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
        CREATE TABLE IF NOT EXISTS
            semantic_milestone_verifications (
                verification_id TEXT PRIMARY KEY,
                milestone_id TEXT NOT NULL,
                revision INTEGER NOT NULL,
                verifier_id TEXT NOT NULL,
                outcome TEXT NOT NULL,
                evidence_refs_json TEXT NOT NULL,
                failure_code TEXT NULL,
                created_at TEXT NOT NULL,
                UNIQUE(milestone_id, revision),
                FOREIGN KEY(milestone_id)
                    REFERENCES semantic_milestones(
                        milestone_id
                    )
                    ON DELETE CASCADE
            );

        CREATE INDEX IF NOT EXISTS
            idx_semantic_milestone_verification
            ON semantic_milestone_verifications(
                milestone_id,
                revision
            );
        """
        with closing(self._connect()) as connection, connection:
            connection.executescript(schema)

    def append(
        self,
        verification: MilestoneVerificationRecord,
    ) -> MilestoneVerificationRecord:
        connection = self._connect()
        try:
            connection.execute("BEGIN IMMEDIATE")
            row = connection.execute(
                """
                SELECT COALESCE(MAX(revision), 0) + 1
                    AS next_revision
                FROM semantic_milestone_verifications
                WHERE milestone_id = ?
                """,
                (verification.milestone_id,),
            ).fetchone()
            stored = replace(
                verification,
                revision=int(row["next_revision"]),
            )
            connection.execute(
                """
                INSERT INTO
                    semantic_milestone_verifications (
                        verification_id,
                        milestone_id,
                        revision,
                        verifier_id,
                        outcome,
                        evidence_refs_json,
                        failure_code,
                        created_at
                    )
                VALUES (?, ?, ?, ?, ?, ?, ?, ?)
                """,
                self._values(stored),
            )
            connection.commit()
            return stored
        except Exception:
            connection.rollback()
            raise
        finally:
            connection.close()

    def get(
        self,
        verification_id: str,
    ) -> MilestoneVerificationRecord | None:
        return self._one(
            """
            SELECT *
            FROM semantic_milestone_verifications
            WHERE verification_id = ?
            """,
            (verification_id,),
        )

    def get_latest_for_milestone(
        self,
        milestone_id: str,
    ) -> MilestoneVerificationRecord | None:
        return self._one(
            """
            SELECT *
            FROM semantic_milestone_verifications
            WHERE milestone_id = ?
            ORDER BY revision DESC
            LIMIT 1
            """,
            (milestone_id,),
        )

    def list_for_milestone(
        self,
        milestone_id: str,
        limit: int,
    ) -> Sequence[MilestoneVerificationRecord]:
        if limit <= 0:
            return ()
        with closing(self._connect()) as connection, connection:
            rows = connection.execute(
                """
                SELECT *
                FROM semantic_milestone_verifications
                WHERE milestone_id = ?
                ORDER BY revision DESC
                LIMIT ?
                """,
                (
                    milestone_id,
                    limit,
                ),
            ).fetchall()
        return tuple(
            self._map(row)
            for row in rows
        )

    def _one(
        self,
        sql: str,
        params: tuple,
    ) -> MilestoneVerificationRecord | None:
        with closing(self._connect()) as connection, connection:
            row = connection.execute(
                sql,
                params,
            ).fetchone()
        return self._map(row) if row else None

    @staticmethod
    def _values(
        verification: MilestoneVerificationRecord,
    ) -> tuple:
        return (
            verification.verification_id,
            verification.milestone_id,
            verification.revision,
            verification.verifier_id,
            verification.outcome.value,
            verification.evidence_refs_json,
            verification.failure_code,
            verification.created_at.isoformat(),
        )

    @staticmethod
    def _map(
        row: sqlite3.Row,
    ) -> MilestoneVerificationRecord:
        return MilestoneVerificationRecord(
            verification_id=row["verification_id"],
            milestone_id=row["milestone_id"],
            revision=row["revision"],
            verifier_id=row["verifier_id"],
            outcome=MilestoneVerificationOutcome(
                row["outcome"]
            ),
            evidence_refs_json=row[
                "evidence_refs_json"
            ],
            failure_code=row["failure_code"],
            created_at=datetime.fromisoformat(
                row["created_at"]
            ),
        )
