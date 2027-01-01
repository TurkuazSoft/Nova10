# Dosya Yolu: REPO_ROOT/repositories/postgresql_workspace_restore_candidate.py
# Amac: Izole PostgreSQL kullanici yedegi geri yukleme adayi.
# Modul - Python Repository | BURAK DEV STANDARD
"""Synthetic QA candidate only; not attached to the product/controller.

The dedicated connection is provisioned separately and never exposed to the
ordinary data port. Normal app SQL grants and historical receipt protections
remain unchanged. Restored records are history, not execution authorization.
"""
import hashlib
import hmac
import secrets
import time

from repositories.postgresql_workspace_backup_port import (
    _PROJECTIONS, _inspect_target, _parse_postgresql_backup, _snapshot)
from repositories.postgresql_workspace_preferences import PostgreSQLWorkspacePreferences, SETTINGS_TABLE
from repositories.workspace_repository import WorkspaceConflict
from services.workspace_backup import BACKUP_MAX, TABLES

RESTORE_ROLE = "nova10_qa_restore"


def _check_role(c,role=RESTORE_ROLE):
    if c.execute("SELECT current_user,session_user").fetchone() != (role,role):
        raise PermissionError("WORKSPACE_RESTORE_ROLE_DENIED")


def _insert(c, owner, rows):
    # Fixed validated columns; DB-only generated fields are not accepted
    # from the backup. All writes follow the already-held owner row lock.
    keys = TABLES["workspace_settings"][1:]
    setting = rows["workspace_settings"][0]
    c.execute(f"UPDATE {SETTINGS_TABLE} SET "+",".join(f"{k}=%s" for k in keys)
              +" WHERE owner_id=%s AND id=1",(*(setting[k] for k in keys),owner))
    for table,columns in TABLES.items():
        if table=="workspace_settings":
            continue
        relation,_ = _PROJECTIONS[table]
        keys = ("owner_id",*columns)
        if table=="chat_jobs":
            keys+=("job_order",)
        sql=f"INSERT INTO {relation}({','.join(keys)}) VALUES ({','.join(['%s']*len(keys))})"
        for order,row in enumerate(rows[table],1):
            values=(owner,*(row[k] for k in columns))
            if table=="chat_jobs":
                values+=(order,)
            c.execute(sql,values)


def _same_snapshot(actual, expected):
    # Non-observable SQLite rowid order can differ. IDs and job order
    # remain exact; no comparison skips any row or validated column.
    for table,rows in expected.items():
        current=actual[table]
        if table not in ("chat_jobs","messages"):
            key="request_id" if table=="chat_results" else "id"
            current=sorted(current,key=lambda r:r[key])
            rows=sorted(rows,key=lambda r:r[key])
        elif table=="messages":
            rows=sorted(rows,key=lambda r:r["id"])
        if current!=rows:
            return False
    return True


class PostgreSQLWorkspaceRestoreCandidate:
    """Trusted QA-only restore port, with one short-lived session receipt."""
    def __init__(self, session, connection, admission, *, role=RESTORE_ROLE):
        if role not in (RESTORE_ROLE,"nova10_restore"):
            raise PermissionError("WORKSPACE_RESTORE_ROLE_DENIED")
        self._role=role
        self._session=session
        self._repository=PostgreSQLWorkspacePreferences(connection,admission)
        self._preview=None

    def scoped_for(self,session,admission):
        return self._role=="nova10_restore" and self._session is session and self._repository._admission is admission

    def revoke(self):
        self._preview=None

    def _prepare_bound(self, binding, raw):
        self._preview=None
        rows,counts,digest=_parse_postgresql_backup(raw)
        with self._repository._transaction(binding) as (c,owner):
            _check_role(c,self._role)
            ready=_inspect_target(c,owner,rows)
        receipt=secrets.token_urlsafe(32) if ready else None
        if ready:
            self._preview=(binding,receipt,digest,time.monotonic()+300)
        return {"receipt":receipt,"sha256":digest,"counts":counts,"restore_ready":ready,
                "reason":None if ready else "BACKUP_TARGET_NOT_EMPTY"}

    def inspect_for_restore(self, token, proof, raw):
        # The existing HTTP preview contract needs an explicit nonempty
        # result, not a conflict or a usable receipt. One native read scope.
        return self._session.run_bound(token,proof,lambda binding:self._prepare_bound(binding,raw))

    def prepare(self, token, proof, raw):
        # Preserve the existing trusted QA helper contract.
        def bound(binding):
            result=self._prepare_bound(binding,raw)
            if not result["restore_ready"]:
                raise WorkspaceConflict("BACKUP_TARGET_NOT_EMPTY")
            return {key:result[key] for key in ("receipt","sha256","counts")}
        return self._session.run_bound(token,proof,bound)

    def apply(self, token, proof, raw, receipt, *, confirm):
        def bound(binding):
            preview=self._preview
            self._preview=None
            if (preview is None or preview[0] is not binding or type(receipt) is not str
                    or not receipt.isascii() or not hmac.compare_digest(receipt,preview[1]) or time.monotonic()>=preview[3] or confirm is not True
                    or type(raw) is not bytes or len(raw)>BACKUP_MAX or hashlib.sha256(raw).hexdigest()!=preview[2]):
                raise WorkspaceConflict("BACKUP_INSPECTION_REQUIRED")
            rows,counts,_=_parse_postgresql_backup(raw)
            with self._repository._transaction(binding,write=True) as (c,owner):
                _check_role(c,self._role)
                if not _inspect_target(c,owner,rows):
                    raise WorkspaceConflict("BACKUP_TARGET_NOT_EMPTY")
                _insert(c,owner,rows)
                if not _same_snapshot(_snapshot(c,owner),rows):
                    raise WorkspaceConflict("BACKUP_RESTORE_CHANGED")
            return counts
        return self._session.run_bound_write(token,proof,bound)
