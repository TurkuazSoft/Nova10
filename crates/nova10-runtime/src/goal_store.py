# Dosya Yolu: REPO_ROOT/crates/nova10-runtime/src/goal_store.py
# Amac: Yetkisiz goal taslaklari icin SQLite storage adapter
# Modul - Python
# Version: 0.1.0
# Aciklama: Explicit new local database; no authority, plan or execution
# Bagimli Oldugu Katman: Repository | Runtime

import contextlib
import os
import sqlite3
import stat
import sys
import time
import unicodedata
import uuid
from pathlib import Path

NAME = "nova10-goals.sqlite3"
APP_ID = 0x4E313047
VERSION = 1
HEADER = "NOVA10-GOALS/1\n"
MAX_TITLE = 512
MAX_LIST = 20
DRAFTS_SQL = """CREATE TABLE goal_drafts (
    id TEXT PRIMARY KEY NOT NULL,
    title TEXT NOT NULL,
    state TEXT NOT NULL CHECK(state = 'CREATED'),
    revision INTEGER NOT NULL CHECK(revision = 1),
    created_at INTEGER NOT NULL
)"""
EVENTS_SQL = """CREATE TABLE goal_events (
    goal_id TEXT PRIMARY KEY NOT NULL REFERENCES goal_drafts(id),
    event_type TEXT NOT NULL CHECK(event_type = 'GOAL_CREATED'),
    created_at INTEGER NOT NULL
)"""


def check_node(path, directory=False, missing=False):
    try:
        info = path.lstat()
    except FileNotFoundError:
        if missing:
            return False
        raise
    if stat.S_ISLNK(info.st_mode) or getattr(info, "st_file_attributes", 0) & 0x400:
        raise ValueError("linked path")
    if not (stat.S_ISDIR(info.st_mode) if directory else stat.S_ISREG(info.st_mode)):
        raise ValueError("invalid node")
    return True


def database_path(raw, operation):
    directory = Path(raw)
    if not directory.is_absolute() or ".." in directory.parts:
        raise ValueError("absolute local directory required")
    if os.name == "nt" and (len(directory.drive) != 2 or directory.drive[1] != ":"
                            or any(":" in part for part in directory.parts[1:])):
        raise ValueError("local drive required")
    for parent in reversed((directory, *directory.parents)):
        check_node(parent, directory=True)
    path = directory / NAME
    sidecars = [path.with_name(NAME + suffix) for suffix in ("-wal", "-shm", "-journal")]
    exists = check_node(path, missing=True)
    for sidecar in sidecars:
        if check_node(sidecar, missing=True) and (operation == "init" or not exists):
            raise ValueError("unexpected sidecar")
    if operation == "init" and exists:
        raise ValueError("database exists")
    if operation != "init" and not exists:
        raise ValueError("database not initialized")
    return path


def open_database(path, operation):
    if operation == "init":
        fd = os.open(path, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
        os.close(fd)
    mode = "ro" if operation == "list" else "rw"
    connection = sqlite3.connect(path.as_uri() + "?mode=" + mode, uri=True, timeout=3)
    try:
        connection.execute("PRAGMA trusted_schema=OFF")
        connection.execute("PRAGMA foreign_keys=ON")
        if operation == "init":
            if connection.execute("PRAGMA journal_mode=WAL").fetchone()[0] != "wal":
                raise ValueError("WAL unavailable")
            connection.execute("PRAGMA synchronous=FULL")
            with connection:
                connection.execute("BEGIN IMMEDIATE")
                connection.execute(DRAFTS_SQL)
                connection.execute(EVENTS_SQL)
                connection.execute(f"PRAGMA application_id={APP_ID}")
                connection.execute(f"PRAGMA user_version={VERSION}")
        if connection.execute("PRAGMA application_id").fetchone() != (APP_ID,):
            raise ValueError("foreign database")
        if connection.execute("PRAGMA user_version").fetchone() != (VERSION,):
            raise ValueError("unsupported schema")
        actual = connection.execute(
            "SELECT name, sql FROM sqlite_schema WHERE name NOT LIKE 'sqlite_%' ORDER BY name"
        ).fetchall()
        if actual != [("goal_drafts", DRAFTS_SQL), ("goal_events", EVENTS_SQL)]:
            raise ValueError("unexpected schema")
        if connection.execute("PRAGMA journal_mode").fetchone()[0] != "wal":
            raise ValueError("unexpected journal mode")
        if operation != "list":
            connection.execute("PRAGMA synchronous=FULL")
        return connection
    except BaseException:
        connection.close()
        raise


def valid_title(title):
    return (isinstance(title, str) and bool(title.strip())
            and len(title.encode("utf-8")) <= MAX_TITLE
            and not any(unicodedata.category(ch) == "Cc" for ch in title))


def valid_id(value):
    return (isinstance(value, str) and len(value) == 32
            and all(ch in "0123456789abcdef" for ch in value))


# @dev-id NOVA10-GOAL-003
# @purpose Store explicit inert drafts and their creation event atomically.
# @contract No READY/RUNNING writes, no imported database, no user SQL.
def run(operation, directory, raw):
    if operation not in ("init", "create", "list"):
        raise ValueError("unsupported operation")
    title = raw.decode("utf-8")
    if (operation == "create" and not valid_title(title)) or (operation != "create" and raw):
        raise ValueError("invalid payload")
    path = database_path(directory, operation)
    with contextlib.closing(open_database(path, operation)) as connection:
        rows = []
        if operation == "create":
            goal_id = uuid.uuid4().hex
            now = int(time.time())
            with connection:
                connection.execute("BEGIN IMMEDIATE")
                connection.execute(
                    "INSERT INTO goal_drafts VALUES (?, ?, 'CREATED', 1, ?)",
                    (goal_id, title, now),
                )
                connection.execute(
                    "INSERT INTO goal_events VALUES (?, 'GOAL_CREATED', ?)", (goal_id, now)
                )
            rows = [(goal_id, "CREATED", 1, title)]
        elif operation == "list":
            rows = connection.execute(
                "SELECT id,state,revision,title FROM goal_drafts ORDER BY rowid DESC LIMIT ?",
                (MAX_LIST,),
            ).fetchall()
        result = HEADER
        for goal_id, state, revision, title in rows:
            if not valid_id(goal_id) or state != "CREATED" or revision != 1 or not valid_title(title):
                raise ValueError("invalid stored draft")
            result += f"{goal_id}\t{state}\t{revision}\t{title}\n"
        return result.encode("utf-8")


def main():
    if len(sys.argv) != 3:
        return 2
    try:
        raw = sys.stdin.buffer.read(MAX_TITLE + 1)
        if len(raw) > MAX_TITLE:
            raise ValueError("oversized payload")
        sys.stdout.buffer.write(run(sys.argv[1], sys.argv[2], raw))
        return 0
    except (OSError, ValueError, sqlite3.Error):
        return 2


if __name__ == "__main__":
    sys.exit(main())
