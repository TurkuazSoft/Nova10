# Dosya Yolu: REPO_ROOT/repositories/sqlite_principal_repository.py
# Amac: Principal, presence ve proje uyeligi kalici storage adaptoru
# Modul - Python Repository
# Version: 1.22.0
# Aciklama: WAL/FULL SQLite, uyelik CAS ve iptal revizyonu
# Bagimli Oldugu Katman: Repository | Domain

from contextlib import closing
import sqlite3
import re
from datetime import datetime, timezone
from pathlib import Path
from typing import Optional

from repositories.principal_repository import PrincipalRepository
from services.project_memory import MemoryConflict, validate_id, validate_revision
from services.project_memory_membership import MAX_MEMBERSHIP_REVISION, MemoryProjectMembership
from services.project_memory_consent import MemoryConsentReceipt
from services.project_memory_session import MAX_ACCOUNT_REVISION, WindowsMemoryAccount
from services.contracts import (
    MEMORY_ONLY_AUTHORITY_PROFILE,
    PresenceLease,
    PresenceState,
    Principal,
    PrincipalStatus,
)


def _memory_active(status: str, profile: str) -> bool:
    return (status == PrincipalStatus.ACTIVE.value and profile != MEMORY_ONLY_AUTHORITY_PROFILE
            or status == PrincipalStatus.MEMORY_ONLY.value and profile == MEMORY_ONLY_AUTHORITY_PROFILE)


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
        CREATE TABLE IF NOT EXISTS memory_project_memberships (
            project_id TEXT NOT NULL,
            principal_id TEXT NOT NULL,
            revision INTEGER NOT NULL CHECK(revision > 0),
            active INTEGER NOT NULL CHECK(active IN (0, 1)),
            PRIMARY KEY(project_id, principal_id),
            FOREIGN KEY(principal_id) REFERENCES principals(principal_id)
                ON DELETE RESTRICT
        );
        CREATE TABLE IF NOT EXISTS memory_windows_accounts (
            principal_id TEXT PRIMARY KEY,
            sid_sha256 TEXT UNIQUE NOT NULL,
            revision INTEGER NOT NULL CHECK(revision > 0),
            active INTEGER NOT NULL CHECK(active IN (0, 1)),
            FOREIGN KEY(principal_id) REFERENCES principals(principal_id)
                ON DELETE RESTRICT
        );
        CREATE TABLE IF NOT EXISTS memory_disclosure_consents (
            session_id TEXT NOT NULL,
            request_id TEXT NOT NULL,
            binding_sha256 TEXT NOT NULL,
            issued_at INTEGER NOT NULL,
            expires_at INTEGER NOT NULL,
            state TEXT NOT NULL CHECK(state IN ('approved','spent','finished','revoked')),
            PRIMARY KEY(session_id, request_id)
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
            connection.execute("BEGIN IMMEDIATE")
            existing = connection.execute(
                "SELECT authority_profile_id FROM principals WHERE principal_id=?",
                (principal.principal_id,)).fetchone()
            # Only the dedicated transaction can create memory-only identities.
            # Suspension/revocation is possible; promotion/reactivation is not.
            reserved = (principal.authority_profile_id == MEMORY_ONLY_AUTHORITY_PROFILE
                        or principal.status is PrincipalStatus.MEMORY_ONLY
                        or (existing is not None and
                            existing[0] == MEMORY_ONLY_AUTHORITY_PROFILE))
            if reserved and (existing is None or existing[0] != MEMORY_ONLY_AUTHORITY_PROFILE
                    or principal.authority_profile_id != MEMORY_ONLY_AUTHORITY_PROFILE
                    or principal.status not in (PrincipalStatus.SUSPENDED, PrincipalStatus.REVOKED)):
                raise PermissionError("PROJECT_MEMORY_ONLY_PRINCIPAL_DENIED")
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
            if principal.status is not PrincipalStatus.ACTIVE:
                # No automatic restoration of memberships after account reactivation.
                connection.execute(
                    """
                    UPDATE memory_project_memberships
                    SET active = 0, revision = CASE
                        WHEN revision < ? THEN revision + 1
                        ELSE revision END
                    WHERE principal_id = ? AND active = 1
                    """, (MAX_MEMBERSHIP_REVISION, principal.principal_id),
                )

                connection.execute(
                    """
                    UPDATE memory_windows_accounts
                    SET active = 0, revision = CASE
                        WHEN revision < ? THEN revision + 1 ELSE revision END
                    WHERE principal_id = ? AND active = 1
                    """, (MAX_ACCOUNT_REVISION, principal.principal_id),
                )

    # @dev-id NOVA10-PROJECTMEM-363
    # @purpose Create a dedicated memory identity and its fresh project atomically.
    # @contract Host confirmation and OS observation checked by caller; no
    # overwrite, resurrection, general identity, or arbitrary project membership.
    def enroll_local_memory(self, principal_id: str, project_id: str, sid_sha256: str) -> None:
        if (type(principal_id) is not str or re.fullmatch(r"mem-local-[0-9a-f]{32}", principal_id) is None
                or type(project_id) is not str or re.fullmatch(r"mem-project-[0-9a-f]{32}", project_id) is None):
            raise ValueError("PROJECT_MEMORY_ENROLLMENT_INVALID")
        account = WindowsMemoryAccount(principal_id, sid_sha256, 1, True)
        member = MemoryProjectMembership(project_id, principal_id, 1, True)
        try:
            with closing(self._connect()) as connection, connection:
                connection.execute("BEGIN IMMEDIATE")
                if (connection.execute("SELECT 1 FROM principals WHERE principal_id=?", (principal_id,)).fetchone()
                        or connection.execute("SELECT 1 FROM memory_windows_accounts WHERE sid_sha256=?",
                                              (sid_sha256,)).fetchone()
                        or connection.execute("SELECT 1 FROM memory_project_memberships WHERE project_id=?",
                                              (project_id,)).fetchone()):
                    raise MemoryConflict("PROJECT_MEMORY_ENROLLMENT_CONFLICT")
                connection.execute("INSERT INTO principals VALUES (?,?,?,?)", (
                    principal_id, PrincipalStatus.MEMORY_ONLY.value, MEMORY_ONLY_AUTHORITY_PROFILE,
                    datetime.now(timezone.utc).isoformat()))
                connection.execute("INSERT INTO memory_windows_accounts VALUES (?,?,?,?)",
                                   (account.principal_id, account.sid_sha256, account.revision, 1))
                connection.execute("INSERT INTO memory_project_memberships VALUES (?,?,?,?)",
                                   (member.project_id, member.principal_id, member.revision, 1))
        except sqlite3.IntegrityError:
            raise MemoryConflict("PROJECT_MEMORY_ENROLLMENT_CONFLICT") from None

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

    # @dev-id NOVA10-PROJECTMEM-331
    # @purpose Read exact membership and active principal in one query.
    # @contract Absent/inactive principal never confers membership.
    def get_memory_membership(self, project_id: str,
                              principal_id: str) -> MemoryProjectMembership | None:
        validate_id(project_id)
        validate_id(principal_id)
        try:
            with closing(self._connect()) as connection, connection:
                row = connection.execute(
                    """
                    SELECT m.revision, m.active, p.status, p.authority_profile_id
                    FROM memory_project_memberships AS m
                    JOIN principals AS p ON p.principal_id = m.principal_id
                    WHERE m.project_id = ? AND m.principal_id = ?
                    """, (project_id, principal_id),
                ).fetchone()
                if row is None:
                    return None
                if row["active"] not in (0, 1):
                    raise ValueError("PROJECT_MEMORY_MEMBERSHIP_INVALID")
                return MemoryProjectMembership(
                    project_id, principal_id, row["revision"],
                    row["active"] == 1 and _memory_active(row["status"], row["authority_profile_id"]),
                )
        except sqlite3.Error:
            raise ValueError("PROJECT_MEMORY_MEMBERSHIP_UNAVAILABLE") from None

    # @dev-id NOVA10-PROJECTMEM-332
    # @purpose Persist explicit trusted-admin membership revisions with atomic CAS.
    # @contract Internal repository write only; never exposed to model/HTTP input.
    def set_memory_membership(self, membership: MemoryProjectMembership,
                              expected_revision: int | None) -> None:
        if not isinstance(membership, MemoryProjectMembership):
            raise ValueError("PROJECT_MEMORY_MEMBERSHIP_INVALID")
        if expected_revision is not None:
            validate_revision(expected_revision)
        if (membership.revision != (1 if expected_revision is None else expected_revision + 1)
                or (expected_revision is None and not membership.active)):
            raise ValueError("PROJECT_MEMORY_MEMBERSHIP_INVALID")
        with closing(self._connect()) as connection, connection:
            connection.execute("BEGIN IMMEDIATE")
            principal = connection.execute(
                "SELECT status, authority_profile_id FROM principals WHERE principal_id = ?",
                (membership.principal_id,),
            ).fetchone()
            if (principal is None or (membership.active and
                    (not _memory_active(principal["status"], principal["authority_profile_id"])
                     or principal["authority_profile_id"] == MEMORY_ONLY_AUTHORITY_PROFILE))):
                raise PermissionError("PROJECT_MEMORY_MEMBERSHIP_PRINCIPAL_DENIED")
            if expected_revision is None:
                cursor = connection.execute(
                    """
                    INSERT INTO memory_project_memberships VALUES (?, ?, ?, ?)
                    ON CONFLICT(project_id, principal_id) DO NOTHING
                    """,
                    (membership.project_id, membership.principal_id,
                     membership.revision, int(membership.active)),
                )
            else:
                cursor = connection.execute(
                    """
                    UPDATE memory_project_memberships SET revision = ?, active = ?
                    WHERE project_id = ? AND principal_id = ? AND revision = ?
                    """,
                    (membership.revision, int(membership.active), membership.project_id,
                     membership.principal_id, expected_revision),
                )
            if cursor.rowcount != 1:
                raise MemoryConflict("PROJECT_MEMORY_MEMBERSHIP_CONFLICT")

    # @dev-id NOVA10-PROJECTMEM-362
    # @purpose Read explicit Windows account enrollment and current principal together.
    # @contract No automatic enrollment or implicit grant from a local OS login.
    def get_memory_windows_account(self, principal_id: str) -> WindowsMemoryAccount | None:
        validate_id(principal_id)
        with closing(self._connect()) as connection, connection:
            row = connection.execute(
                """
                SELECT a.sid_sha256, a.revision, a.active, p.status, p.authority_profile_id
                FROM memory_windows_accounts a
                JOIN principals p ON p.principal_id = a.principal_id
                WHERE a.principal_id = ?
                """, (principal_id,),
            ).fetchone()
        if row is None:
            return None
        if row['active'] not in (0, 1):
            raise ValueError('PROJECT_MEMORY_WINDOWS_ACCOUNT_INVALID')
        return WindowsMemoryAccount(principal_id, row['sid_sha256'], row['revision'],
            row['active'] == 1 and _memory_active(row['status'], row['authority_profile_id']))

    def find_active_memory_account(self, sid_sha256: str) -> WindowsMemoryAccount | None:
        """Host-only lookup of the exact observed SID, never an account directory."""
        if type(sid_sha256) is not str or re.fullmatch(r"[0-9a-f]{64}", sid_sha256) is None:
            raise ValueError("PROJECT_MEMORY_WINDOWS_ACCOUNT_INVALID")
        with closing(self._connect()) as connection, connection:
            row = connection.execute("""SELECT a.principal_id, a.revision
                FROM memory_windows_accounts a JOIN principals p ON p.principal_id=a.principal_id
                WHERE a.sid_sha256=? AND a.active=1 AND
                  ((p.status=? AND p.authority_profile_id<>?) OR
                   (p.status=? AND p.authority_profile_id=?))""",
                (sid_sha256, PrincipalStatus.ACTIVE.value, MEMORY_ONLY_AUTHORITY_PROFILE,
                 PrincipalStatus.MEMORY_ONLY.value, MEMORY_ONLY_AUTHORITY_PROFILE)).fetchone()
        return WindowsMemoryAccount(row[0], sid_sha256, row[1], True) if row else None

    def has_memory_account_sid(self, sid_sha256: str) -> bool:
        """Host preflight: revoked and inactive enrollment also reserve the SID."""
        if type(sid_sha256) is not str or re.fullmatch(r"[0-9a-f]{64}", sid_sha256) is None:
            raise ValueError("PROJECT_MEMORY_WINDOWS_ACCOUNT_INVALID")
        with closing(self._connect()) as connection, connection:
            return connection.execute(
                "SELECT 1 FROM memory_windows_accounts WHERE sid_sha256=?", (sid_sha256,)
            ).fetchone() is not None

    def list_active_memory_memberships(self, principal_id: str, limit: int):
        validate_id(principal_id)
        if type(limit) is not int or not 1 <= limit <= 513:
            raise ValueError("PROJECT_MEMORY_CATALOG_LIMIT")
        with closing(self._connect()) as connection, connection:
            rows = connection.execute("""SELECT m.project_id, m.revision
                FROM memory_project_memberships m JOIN principals p ON p.principal_id=m.principal_id
                WHERE m.principal_id=? AND m.active=1 AND
                  ((p.status=? AND p.authority_profile_id<>?) OR
                   (p.status=? AND p.authority_profile_id=?))
                ORDER BY m.project_id LIMIT ?""",
                (principal_id, PrincipalStatus.ACTIVE.value, MEMORY_ONLY_AUTHORITY_PROFILE,
                 PrincipalStatus.MEMORY_ONLY.value, MEMORY_ONLY_AUTHORITY_PROFILE, limit)).fetchall()
        return tuple(MemoryProjectMembership(row[0], principal_id, row[1], True) for row in rows)

    def set_memory_windows_account(self, account: WindowsMemoryAccount,
                                   expected_revision: int | None) -> None:
        if not isinstance(account, WindowsMemoryAccount):
            raise ValueError('PROJECT_MEMORY_WINDOWS_ACCOUNT_INVALID')
        if expected_revision is not None:
            validate_revision(expected_revision)
        if (account.revision != (1 if expected_revision is None else expected_revision + 1)
                or (expected_revision is None and not account.active)):
            raise ValueError('PROJECT_MEMORY_WINDOWS_ACCOUNT_INVALID')
        try:
            with closing(self._connect()) as connection, connection:
                connection.execute('BEGIN IMMEDIATE')
                principal = connection.execute('SELECT status, authority_profile_id FROM principals WHERE principal_id = ?',
                                               (account.principal_id,)).fetchone()
                if (principal is None or (account.active and
                        (not _memory_active(principal['status'], principal['authority_profile_id'])
                         or principal['authority_profile_id'] == MEMORY_ONLY_AUTHORITY_PROFILE))):
                    raise PermissionError('PROJECT_MEMORY_WINDOWS_ACCOUNT_DENIED')
                if expected_revision is None:
                    cursor = connection.execute(
                        """INSERT INTO memory_windows_accounts VALUES (?, ?, ?, ?)
                           ON CONFLICT(principal_id) DO NOTHING""",
                        (account.principal_id, account.sid_sha256, account.revision, int(account.active)))
                else:
                    # Keep the enrolled SID stable; revoke rather than silently moving an account.
                    cursor = connection.execute(
                        """UPDATE memory_windows_accounts SET revision = ?, active = ?
                           WHERE principal_id = ? AND sid_sha256 = ? AND revision = ?""",
                        (account.revision, int(account.active), account.principal_id,
                         account.sid_sha256, expected_revision))
                if cursor.rowcount != 1:
                    raise MemoryConflict('PROJECT_MEMORY_WINDOWS_ACCOUNT_CONFLICT')
        except sqlite3.IntegrityError:
            raise MemoryConflict('PROJECT_MEMORY_WINDOWS_ACCOUNT_CONFLICT') from None

    # @dev-id NOVA10-PROJECTMEM-341
    # @purpose Retain one-use review receipts, including terminal replay tombstones.
    # @contract Only hashes and receipt metadata; no memory contents or secrets.
    def save_memory_consent(self, receipt: MemoryConsentReceipt) -> None:
        if not isinstance(receipt, MemoryConsentReceipt) or receipt.state != "approved":
            raise ValueError("PROJECT_MEMORY_CONSENT_INVALID")
        with closing(self._connect()) as connection, connection:
            cursor = connection.execute(
                """
                INSERT INTO memory_disclosure_consents VALUES (?, ?, ?, ?, ?, ?)
                ON CONFLICT(session_id, request_id) DO NOTHING
                """, (receipt.session_id, receipt.request_id, receipt.binding_sha256,
                      receipt.issued_at, receipt.expires_at, receipt.state),
            )
            if cursor.rowcount != 1:
                raise MemoryConflict("PROJECT_MEMORY_CONSENT_CONFLICT")

    def get_memory_consent(self, session_id: str, request_id: str) -> MemoryConsentReceipt | None:
        validate_id(session_id)
        validate_id(request_id)
        with closing(self._connect()) as connection, connection:
            row = connection.execute(
                """
                SELECT session_id, request_id, binding_sha256, issued_at, expires_at, state
                FROM memory_disclosure_consents WHERE session_id = ? AND request_id = ?
                """, (session_id, request_id),
            ).fetchone()
        return None if row is None else MemoryConsentReceipt(*row)

    def transition_memory_consent(self, receipt: MemoryConsentReceipt, state: str) -> bool:
        if (not isinstance(receipt, MemoryConsentReceipt)
                or (receipt.state, state) not in (
                    ("approved", "spent"), ("approved", "revoked"),
                    ("spent", "finished"), ("spent", "revoked"))):
            raise ValueError("PROJECT_MEMORY_CONSENT_INVALID")
        with closing(self._connect()) as connection, connection:
            cursor = connection.execute(
                """
                UPDATE memory_disclosure_consents SET state = ?
                WHERE session_id = ? AND request_id = ? AND binding_sha256 = ?
                    AND issued_at = ? AND expires_at = ? AND state = ?
                """, (state, receipt.session_id, receipt.request_id, receipt.binding_sha256,
                      receipt.issued_at, receipt.expires_at, receipt.state),
            )
            return cursor.rowcount == 1

    def revoke_memory_consent(self, receipt: MemoryConsentReceipt) -> None:
        if not isinstance(receipt, MemoryConsentReceipt) or receipt.state != "revoked":
            raise ValueError("PROJECT_MEMORY_CONSENT_INVALID")
        # Retain a tombstone even when cancellation arrives before approval.
        with closing(self._connect()) as connection, connection:
            connection.execute(
                """
                INSERT INTO memory_disclosure_consents VALUES (?, ?, ?, ?, ?, 'revoked')
                ON CONFLICT(session_id, request_id) DO UPDATE SET state = 'revoked'
                WHERE memory_disclosure_consents.binding_sha256 = excluded.binding_sha256
                    AND memory_disclosure_consents.state IN ('approved', 'spent')
                """, (receipt.session_id, receipt.request_id, receipt.binding_sha256,
                      receipt.issued_at, receipt.expires_at),
            )

    def get_presence(
        self,
        principal_id: str,
    ) -> Optional[PresenceLease]:
        with closing(self._connect()) as connection, connection:
            row = connection.execute(
                """
                SELECT pp.* FROM principal_presence pp
                JOIN principals p ON p.principal_id = pp.principal_id
                WHERE pp.principal_id = ? AND p.authority_profile_id <> ?
                """,
                (principal_id, MEMORY_ONLY_AUTHORITY_PROFILE),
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
            connection.execute("BEGIN IMMEDIATE")
            row = connection.execute("SELECT authority_profile_id FROM principals WHERE principal_id=?",
                                     (lease.principal_id,)).fetchone()
            if row is not None and row[0] == MEMORY_ONLY_AUTHORITY_PROFILE:
                raise PermissionError("PROJECT_MEMORY_ONLY_PRINCIPAL_DENIED")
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
