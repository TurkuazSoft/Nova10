# Dosya Yolu: REPO_ROOT/tools/postgresql_driver_qa.py
# Amac: Izole PostgreSQL surucu ve sunucu sahiplik siniri
# Modul - Python QA | Version: 0.1.0
# Aciklama: Sentetik aday; urun veya gercek veri erisim yetkisi vermez.
# Bagimli Oldugu Katman: Repository | QA
"""Explicit isolated driver proof; not loaded by the application."""
from contextlib import contextmanager
import hashlib
import os
from pathlib import Path
import uuid
from threading import Lock

DRIVER_VERSION = "3.3.11"
LIBPQ_VERSION = 170012
LIBPQ_SHA256 = "12d76c9f131d8857e4c465300a1a1bc08307a9d4b580d2c0c1cbc7cf21e66135"


def require(condition, code):
    if not condition:
        raise RuntimeError(code)


def verify_driver(library_dir):
    if os.name == "nt":
        import ctypes
        lib = (Path(library_dir) / "libpq.dll").resolve(strict=True)
        require(hashlib.sha256(lib.read_bytes()).hexdigest() ==
                "a443a5e6fea650de4640de3afb0aa4d167304c9ea87de40cefc274aad4e9e39b",
                "PG_DRIVER_LIBPQ_HASH")
        # Keep DLL directory and explicit library handle alive through the fixture.
        global _windows_dll_dir, _windows_libpq
        _windows_dll_dir = os.add_dll_directory(str(lib.parent))
        _windows_libpq = ctypes.WinDLL(str(lib), winmode=0x1100)
    import psycopg

    require(psycopg.__version__ == DRIVER_VERSION and
            psycopg.pq.__impl__ == "python" and
            psycopg.pq.version() == LIBPQ_VERSION, "PG_DRIVER_PIN")
    if os.name == "nt":
        kernel = ctypes.WinDLL("kernel32", use_last_error=True)
        kernel.GetModuleFileNameW.argtypes = [ctypes.c_void_p, ctypes.c_wchar_p, ctypes.c_uint32]
        kernel.GetModuleFileNameW.restype = ctypes.c_uint32
        from psycopg.pq import _pq_ctypes
        # Verify the module handle actually used by Psycopg, not just our preload.
        handle = _pq_ctypes.pq._handle
        buf = ctypes.create_unicode_buffer(32768)
        count = kernel.GetModuleFileNameW(handle, buf, len(buf))
        require(0 < count < len(buf) and Path(buf.value).resolve(strict=True) == lib,
                "PG_DRIVER_LIBPQ_ORIGIN")
        return
    lib = (Path(library_dir) / "libpq.so.5.17").resolve(strict=True)
    require(hashlib.sha256(lib.read_bytes()).hexdigest() == LIBPQ_SHA256,
            "PG_DRIVER_LIBPQ_HASH")
    mapped = {line.split(maxsplit=5)[-1] for line in
              Path("/proc/self/maps").read_text().splitlines()
              if "/libpq.so" in line}
    require(mapped == {str(lib)}, "PG_DRIVER_LIBPQ_ORIGIN")


class FixtureOwnerMessages:
    """Bounded message repository candidate for synthetic SQL schema only.

    Owner lookup is server-owned, never a client owner ID. The lock disallows
    overlapping work on this connection. No arbitrary SQL API for callers.
    Real authorization/revocation and durable principals still need product
    integration; the fixture does not confer an authenticated session.
    """

    def __init__(self, connection, resolve_owner):
        self._connection = connection
        self._resolve_owner = resolve_owner
        self._lock = Lock()

    @contextmanager
    def _transaction(self, binding):
        import psycopg

        with self._lock:
            owner = self._resolve_owner(binding)
            if owner is None:
                raise PermissionError("PG_OWNER_DENIED")
            require(str(uuid.UUID(owner)) == owner, "PG_OWNER_FORMAT")
            con = self._connection
            if con.closed:
                raise RuntimeError("PG_DRIVER_CLOSED")
            if con.info.transaction_status != psycopg.pq.TransactionStatus.IDLE:
                con.close()
                raise RuntimeError("PG_DRIVER_BUSY")
            try:
                with con.transaction():
                    if con.execute("SELECT NULLIF(current_setting('nova10.owner_id',true),'')").fetchone() != (None,):
                        raise RuntimeError("PG_DRIVER_STALE_CONTEXT")
                    con.execute("SELECT set_config('nova10.owner_id',%s,true)", (owner,))
                    yield con, owner
                    if self._resolve_owner(binding) != owner:
                        raise PermissionError("PG_OWNER_REVOKED")
            except RuntimeError as exc:
                if str(exc) == "PG_DRIVER_STALE_CONTEXT":
                    con.close()
                raise

    @staticmethod
    def _text(body):
        require(type(body) is str and 1 <= len(body.encode("utf-8")) <= 16384
                and "\x00" not in body, "PG_DRIVER_BODY")

    @staticmethod
    def _id(value):
        require(type(value) is str and str(uuid.UUID(value)) == value, "PG_DRIVER_ID")

    def bodies(self, binding, body=None):
        if body is not None:
            self._text(body)
        with self._transaction(binding) as (con, _):
            if body is None:
                return con.execute("SELECT body FROM data.messages ORDER BY id LIMIT 129").fetchall()
            return con.execute("SELECT body FROM data.messages WHERE body=%s ORDER BY id LIMIT 129",
                               (body,)).fetchall()

    def update_body(self, binding, message_id, body):
        self._id(message_id)
        self._text(body)
        with self._transaction(binding) as (con, _):
            return con.execute("UPDATE data.messages SET body=%s WHERE id=%s",
                               (body, message_id)).rowcount

    def create_message(self, binding, message_id, conversation_id, body):
        self._id(message_id)
        self._id(conversation_id)
        self._text(body)
        with self._transaction(binding) as (con, owner):
            con.execute("INSERT INTO data.messages VALUES (%s,%s,%s,%s,NULL)",
                        (owner, message_id, conversation_id, body))


def exercise_driver(*, port, role, password, owner_a, owner_b, message_a,
                    message_new, conversation_b):
    import psycopg

    bound_a, bound_b = object(), object()
    live = {bound_a: owner_a, bound_b: owner_b}
    revoke_after_lookup = False

    def resolve(binding):
        nonlocal revoke_after_lookup
        owner = live.get(binding)
        if revoke_after_lookup and owner is not None:
            live.pop(binding)
            revoke_after_lookup = False
        return owner

    with psycopg.connect(host="127.0.0.1", port=port, dbname="nova10_qa",
                         user=role, password=password, connect_timeout=3,
                         autocommit=True, sslmode="disable") as con:
        repo = FixtureOwnerMessages(con, resolve)
        a = [("A: Türkçe OEM 9807289880",)]
        b = [("B: separate fixture",)]
        require(repo.bodies(bound_a) == a and repo.bodies(bound_b) == b, "PG_DRIVER_AB")
        require(con.execute("SELECT count(*) FROM data.messages").fetchone() == (0,),
                "PG_DRIVER_DEFAULT_DENY")
        try:
            repo.bodies(object())
        except PermissionError:
            pass
        else:
            raise RuntimeError("PG_DRIVER_UNBOUND")
        require(repo.bodies(bound_a, "A: Türkçe OEM 9807289880' OR 1=1 --") == [],
                "PG_DRIVER_PARAMETER")
        revoke_after_lookup = True
        try:
            repo.update_body(bound_a, message_a, "revoked candidate")
        except PermissionError:
            pass
        else:
            raise RuntimeError("PG_DRIVER_REVOKE")
        live[bound_a] = owner_a
        require(repo.bodies(bound_a) == a, "PG_DRIVER_ROLLBACK_REVOKE")
        require(repo.update_body(bound_b, message_a, "cross owner") == 0, "PG_DRIVER_CROSS_UPDATE")
        try:
            repo.create_message(bound_a, message_new, conversation_b, "invalid FK")
        except psycopg.errors.ForeignKeyViolation:
            pass
        else:
            raise RuntimeError("PG_DRIVER_CROSS_FK")
        require(repo.bodies(bound_b) == b and repo.bodies(bound_a) == a,
                "PG_DRIVER_REUSE_AFTER_FAILURE")
        con.execute("SELECT set_config('nova10.owner_id',%s,false)", (owner_a,))
        try:
            repo.bodies(bound_b)
        except RuntimeError as exc:
            require(str(exc) == "PG_DRIVER_STALE_CONTEXT", "PG_DRIVER_POISON_ERROR")
        else:
            raise RuntimeError("PG_DRIVER_POISON_ACCEPTED")
        require(con.closed, "PG_DRIVER_POISON_NOT_CLOSED")
