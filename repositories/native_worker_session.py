# Dosya Yolu: REPO_ROOT/repositories/native_worker_session.py
# Amac: Native worker observation oturumunu mevcut SQLite transaction icinde saklamak
# Repo - Python
# Version: 0.1.0
# Aciklama: Latest session correlation; no authority or process exit proof.
# Bagimli Oldugu Katman: Repository

import sqlite3
from uuid import UUID


SESSION_SCHEMA = """
CREATE TABLE IF NOT EXISTS runtime_native_worker_sessions (
    worker_id TEXT PRIMARY KEY REFERENCES runtime_workers(worker_id),
    session_id TEXT NOT NULL UNIQUE,
    pid INTEGER NOT NULL CHECK(pid > 0),
    process_token TEXT NOT NULL,
    start_revision INTEGER NOT NULL CHECK(start_revision > 0)
);
"""


def valid_session_id(value: str | None) -> bool:
    if not isinstance(value, str) or len(value) != 32:
        return False
    try:
        parsed = UUID(hex=value)
    except ValueError:
        return False
    return parsed.version == 4 and parsed.hex == value


# @dev-id NOVA10-NATIVE-SESSION-001
# @purpose Store the observation generation with the successful worker start.
# @contract Caller owns the transaction; no independent commit or authority.
def record_session(connection: sqlite3.Connection, worker_id: str, pid: int,
                   token: str, revision: int, session_id: str | None) -> None:
    if session_id is None:
        connection.execute(
            "DELETE FROM runtime_native_worker_sessions WHERE worker_id = ?", (worker_id,),
        )
        return
    if not valid_session_id(session_id):
        raise ValueError("NOVA10_NATIVE_SESSION_INVALID")
    connection.execute(
        """INSERT INTO runtime_native_worker_sessions
           (worker_id, session_id, pid, process_token, start_revision)
           VALUES (?, ?, ?, ?, ?)
           ON CONFLICT(worker_id) DO UPDATE SET session_id = excluded.session_id,
           pid = excluded.pid, process_token = excluded.process_token,
           start_revision = excluded.start_revision""",
        (worker_id, session_id, pid, token, revision),
    )


def session_matches(connection: sqlite3.Connection, worker_id: str, pid: int,
                    token: str, revision: int, session_id: str | None) -> bool:
    row = connection.execute(
        "SELECT session_id, pid, process_token, start_revision "
        "FROM runtime_native_worker_sessions WHERE worker_id = ?", (worker_id,),
    ).fetchone()
    if row is None:
        return session_id is None
    return (valid_session_id(session_id) and row[0] == session_id
            and row[1] == pid and row[2] == token and row[3] <= revision)
