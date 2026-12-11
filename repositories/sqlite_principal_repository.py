# 📄 Dosya Yolu: /nova9/repositories/sqlite_principal_repository.py
# 📌 Amac: Principal ve presence lease verisini SQLite uzerinde kalici saklamak
# 📌 Repo - Python
# Version: 1.17.0
# Aciklama: Principal identity ve son presence lease kaydini WAL/FULL SQLite backend ile yonetir.

# Bagimli Oldugu Katman: Repo

from contextlib import closing
import sqlite3
from datetime import datetime
from pathlib import Path
from typing import Optional

from repositories.principal_repository import PrincipalRepository
from services.contracts import (
    PresenceLease,
    PresenceState,
    Principal,
    PrincipalStatus,
)


class SqlitePrincipalRepository(PrincipalRepository):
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
        CREATE TABLE IF NOT EXISTS principals (
            principal_id TEXT PRIMARY KEY,
            status TEXT NOT NULL,
            authority_profile_id TEXT NOT NULL,
            created_at TEXT NOT NULL
        );
        CREATE TABLE IF NOT EXISTS principal_presence (
            principal_id TEXT PRIMARY KEY,
            state TEXT NOT NULL,
            issued_at TEXT NOT NULL,
            expires_at TEXT NOT NULL,
            FOREIGN KEY(principal_id)
                REFERENCES principals(principal_id)
                ON DELETE CASCADE
        );
        CREATE INDEX IF NOT EXISTS idx_principal_status
            ON principals(status);
        CREATE INDEX IF NOT EXISTS idx_presence_expiry
            ON principal_presence(expires_at);
        """
        with closing(self._connect()) as connection, connection:
            connection.execute("PRAGMA foreign_keys = ON")
            connection.executescript(schema)

    def upsert_principal(self, principal: Principal) -> None:
        with closing(self._connect()) as connection, connection:
            connection.execute(
                """
                INSERT INTO principals (
                    principal_id, status,
                    authority_profile_id, created_at
                ) VALUES (?, ?, ?, ?)
                ON CONFLICT(principal_id) DO UPDATE SET
                    status = excluded.status,
                    authority_profile_id = excluded.authority_profile_id
                """,
                (
                    principal.principal_id,
                    principal.status.value,
                    principal.authority_profile_id,
                    principal.created_at.isoformat(),
                ),
            )

    def get_principal(
        self,
        principal_id: str,
    ) -> Optional[Principal]:
        with closing(self._connect()) as connection, connection:
            row = connection.execute(
                """
                SELECT * FROM principals
                WHERE principal_id = ?
                """,
                (principal_id,),
            ).fetchone()
        if row is None:
            return None
        return Principal(
            principal_id=row["principal_id"],
            status=PrincipalStatus(row["status"]),
            authority_profile_id=row["authority_profile_id"],
            created_at=datetime.fromisoformat(row["created_at"]),
        )

    def get_presence(
        self,
        principal_id: str,
    ) -> Optional[PresenceLease]:
        with closing(self._connect()) as connection, connection:
            row = connection.execute(
                """
                SELECT * FROM principal_presence
                WHERE principal_id = ?
                """,
                (principal_id,),
            ).fetchone()
        if row is None:
            return None
        return PresenceLease(
            principal_id=row["principal_id"],
            state=PresenceState(row["state"]),
            issued_at=datetime.fromisoformat(row["issued_at"]),
            expires_at=datetime.fromisoformat(row["expires_at"]),
        )

    def save_presence(self, lease: PresenceLease) -> None:
        with closing(self._connect()) as connection, connection:
            connection.execute(
                """
                INSERT INTO principal_presence (
                    principal_id, state, issued_at, expires_at
                ) VALUES (?, ?, ?, ?)
                ON CONFLICT(principal_id) DO UPDATE SET
                    state = excluded.state,
                    issued_at = excluded.issued_at,
                    expires_at = excluded.expires_at
                """,
                (
                    lease.principal_id,
                    lease.state.value,
                    lease.issued_at.isoformat(),
                    lease.expires_at.isoformat(),
                ),
            )
