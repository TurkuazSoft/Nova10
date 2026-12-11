# 📄 Dosya Yolu: /nova9/repositories/sqlite_semantic_milestone_repository.py
# 📌 Amac: Immutable semantic milestone ve dependency graph verisini SQLite uzerinde kalici saklamak
# 📌 Repo - Python
# Version: 1.21.0
# Aciklama: Goal ve execution plan foreign key baglari, replay-safe definition checksum ve immutable dependency edge persistence uygular.

# Bagimli Oldugu Katman: Repo

from contextlib import closing
import sqlite3
from datetime import datetime
from pathlib import Path
from typing import Sequence

from repositories.semantic_milestone_repository import (
    SemanticMilestoneRepository,
)
from services.semantic_milestone_contracts import (
    SemanticMilestoneRecord,
)


class SqliteSemanticMilestoneRepository(
    SemanticMilestoneRepository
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
        CREATE TABLE IF NOT EXISTS semantic_milestones (
            milestone_id TEXT PRIMARY KEY,
            goal_id TEXT NOT NULL,
            authority_envelope_id TEXT NOT NULL,
            plan_id TEXT NOT NULL,
            plan_checksum TEXT NOT NULL,
            title TEXT NOT NULL,
            start_sequence INTEGER NOT NULL,
            end_sequence INTEGER NOT NULL,
            success_contract_json TEXT NOT NULL,
            required_evidence_json TEXT NOT NULL,
            required INTEGER NOT NULL,
            definition_checksum TEXT NOT NULL,
            created_at TEXT NOT NULL,
            CHECK(start_sequence > 0),
            CHECK(end_sequence >= start_sequence),
            UNIQUE(goal_id, definition_checksum),
            FOREIGN KEY(goal_id)
                REFERENCES goals(goal_id)
                ON DELETE CASCADE,
            FOREIGN KEY(plan_id)
                REFERENCES goal_execution_plans(plan_id)
                ON DELETE RESTRICT
        );

        CREATE INDEX IF NOT EXISTS
            idx_semantic_milestones_goal
            ON semantic_milestones(
                goal_id,
                created_at,
                milestone_id
            );

        CREATE TABLE IF NOT EXISTS
            semantic_milestone_dependencies (
                milestone_id TEXT NOT NULL,
                dependency_milestone_id TEXT NOT NULL,
                created_at TEXT NOT NULL,
                PRIMARY KEY (
                    milestone_id,
                    dependency_milestone_id
                ),
                CHECK (
                    milestone_id
                    <> dependency_milestone_id
                ),
                FOREIGN KEY(milestone_id)
                    REFERENCES semantic_milestones(
                        milestone_id
                    )
                    ON DELETE CASCADE,
                FOREIGN KEY(dependency_milestone_id)
                    REFERENCES semantic_milestones(
                        milestone_id
                    )
                    ON DELETE RESTRICT
            );

        CREATE INDEX IF NOT EXISTS
            idx_semantic_milestone_dependency
            ON semantic_milestone_dependencies(
                dependency_milestone_id,
                milestone_id
            );
        """
        with closing(self._connect()) as connection, connection:
            connection.executescript(schema)

    def insert_with_dependencies(
        self,
        milestone: SemanticMilestoneRecord,
        dependency_ids: Sequence[str],
    ) -> bool:
        connection = self._connect()
        try:
            connection.execute("BEGIN IMMEDIATE")
            connection.execute(
                """
                INSERT INTO semantic_milestones (
                    milestone_id,
                    goal_id,
                    authority_envelope_id,
                    plan_id,
                    plan_checksum,
                    title,
                    start_sequence,
                    end_sequence,
                    success_contract_json,
                    required_evidence_json,
                    required,
                    definition_checksum,
                    created_at
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                self._values(milestone),
            )
            for dependency_id in dependency_ids:
                connection.execute(
                    """
                    INSERT INTO
                        semantic_milestone_dependencies (
                            milestone_id,
                            dependency_milestone_id,
                            created_at
                        )
                    VALUES (?, ?, ?)
                    """,
                    (
                        milestone.milestone_id,
                        dependency_id,
                        milestone.created_at.isoformat(),
                    ),
                )
            connection.commit()
            return True
        except sqlite3.IntegrityError:
            connection.rollback()
            return False
        except Exception:
            connection.rollback()
            raise
        finally:
            connection.close()

    def get(
        self,
        milestone_id: str,
    ) -> SemanticMilestoneRecord | None:
        return self._one(
            """
            SELECT *
            FROM semantic_milestones
            WHERE milestone_id = ?
            """,
            (milestone_id,),
        )

    def get_by_goal_checksum(
        self,
        goal_id: str,
        definition_checksum: str,
    ) -> SemanticMilestoneRecord | None:
        return self._one(
            """
            SELECT *
            FROM semantic_milestones
            WHERE goal_id = ?
              AND definition_checksum = ?
            """,
            (
                goal_id,
                definition_checksum,
            ),
        )

    def list_for_goal(
        self,
        goal_id: str,
    ) -> Sequence[SemanticMilestoneRecord]:
        with closing(self._connect()) as connection, connection:
            rows = connection.execute(
                """
                SELECT *
                FROM semantic_milestones
                WHERE goal_id = ?
                ORDER BY created_at, milestone_id
                """,
                (goal_id,),
            ).fetchall()
        return tuple(
            self._map(row)
            for row in rows
        )

    def list_dependency_ids(
        self,
        milestone_id: str,
    ) -> Sequence[str]:
        with closing(self._connect()) as connection, connection:
            rows = connection.execute(
                """
                SELECT dependency_milestone_id
                FROM semantic_milestone_dependencies
                WHERE milestone_id = ?
                ORDER BY dependency_milestone_id
                """,
                (milestone_id,),
            ).fetchall()
        return tuple(
            row["dependency_milestone_id"]
            for row in rows
        )

    def _one(
        self,
        sql: str,
        params: tuple,
    ) -> SemanticMilestoneRecord | None:
        with closing(self._connect()) as connection, connection:
            row = connection.execute(
                sql,
                params,
            ).fetchone()
        return self._map(row) if row else None

    @staticmethod
    def _values(
        milestone: SemanticMilestoneRecord,
    ) -> tuple:
        return (
            milestone.milestone_id,
            milestone.goal_id,
            milestone.authority_envelope_id,
            milestone.plan_id,
            milestone.plan_checksum,
            milestone.title,
            milestone.start_sequence,
            milestone.end_sequence,
            milestone.success_contract_json,
            milestone.required_evidence_json,
            1 if milestone.required else 0,
            milestone.definition_checksum,
            milestone.created_at.isoformat(),
        )

    @staticmethod
    def _map(
        row: sqlite3.Row,
    ) -> SemanticMilestoneRecord:
        return SemanticMilestoneRecord(
            milestone_id=row["milestone_id"],
            goal_id=row["goal_id"],
            authority_envelope_id=(
                row["authority_envelope_id"]
            ),
            plan_id=row["plan_id"],
            plan_checksum=row["plan_checksum"],
            title=row["title"],
            start_sequence=row["start_sequence"],
            end_sequence=row["end_sequence"],
            success_contract_json=(
                row["success_contract_json"]
            ),
            required_evidence_json=(
                row["required_evidence_json"]
            ),
            required=bool(row["required"]),
            definition_checksum=(
                row["definition_checksum"]
            ),
            created_at=datetime.fromisoformat(
                row["created_at"]
            ),
        )
