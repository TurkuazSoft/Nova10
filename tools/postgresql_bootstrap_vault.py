# Dosya Yolu: REPO_ROOT/tools/postgresql_bootstrap_vault.py
# Amac: Windows kullanicisi ve cluster kimligine bagli bootstrap kimlik bilgisi.
# Modul - Python Host | BURAK DEV STANDARD
"""Host-only current-user DPAPI. No web route, password export, or role grant.

Windows profile recovery is an independent owner operation. Missing,
unreadable, corrupted or transplanted credentials never generate a new
password. DPAPI is not a boundary against code running as the same OS user.
"""
import ctypes as c
from ctypes import wintypes as w
import os
import re
import uuid

from tools.portable_postgresql import require

MAX_BLOB = 4096
MAGIC = b"NOVA10-PG-DPAPI-V1\x00"
ROLE = frozenset({"nova10_bootstrap", "nova10_qa_bootstrap"})
UI_FORBIDDEN = 1


class _Blob(c.Structure):
    _fields_ = [("cbData", w.DWORD), ("pbData", c.POINTER(c.c_ubyte))]


def canonical_cluster_id(value):
    require(type(value) is str and len(value) == 36, "PG_VAULT_IDENTITY")
    try:
        canonical = str(uuid.UUID(value))
    except ValueError:
        canonical = ""
    require(canonical == value, "PG_VAULT_IDENTITY")
    return canonical


def _entropy(cluster_id, role):
    require(type(role) is str and role in ROLE, "PG_VAULT_ROLE")
    return b"Nova10/pg-bootstrap/v1/" + canonical_cluster_id(cluster_id).encode("ascii") + b"/" + role.encode("ascii")


def _dpapi(data, entropy, *, protect):
    require(os.name == "nt", "PG_VAULT_WINDOWS_REQUIRED")
    require(0 < len(data) <= MAX_BLOB, "PG_VAULT_LENGTH")
    api = c.WinDLL("crypt32.dll", use_last_error=True, winmode=0x800)
    kernel = c.WinDLL("kernel32.dll", use_last_error=True, winmode=0x800)
    kernel.LocalFree.argtypes = [c.c_void_p]
    kernel.LocalFree.restype = c.c_void_p
    data_buffer = (c.c_ubyte * len(data)).from_buffer_copy(data)
    entropy_buffer = (c.c_ubyte * len(entropy)).from_buffer_copy(entropy)
    incoming = _Blob(len(data), data_buffer)
    binding = _Blob(len(entropy), entropy_buffer)
    outgoing = _Blob()
    fn = api.CryptProtectData if protect else api.CryptUnprotectData
    fn.argtypes = [c.POINTER(_Blob), w.LPCWSTR if protect else c.c_void_p,
                   c.POINTER(_Blob), c.c_void_p, c.c_void_p, w.DWORD, c.POINTER(_Blob)]
    fn.restype = w.BOOL
    try:
        # Current-user default only, no LOCAL_MACHINE, no interactive prompt.
        require(fn(c.byref(incoming), None, c.byref(binding), None, None,
                   UI_FORBIDDEN, c.byref(outgoing)), "PG_VAULT_PROTECTION")
        require(bool(outgoing.pbData) and 0 < outgoing.cbData <= MAX_BLOB, "PG_VAULT_LENGTH")
        return c.string_at(outgoing.pbData, outgoing.cbData)
    finally:
        c.memset(data_buffer, 0, len(data_buffer))
        if outgoing.pbData:
            # Native plaintext returned by UnprotectData is wiped before free.
            if not protect and outgoing.cbData <= MAX_BLOB:
                c.memset(outgoing.pbData, 0, outgoing.cbData)
            kernel.LocalFree(c.cast(outgoing.pbData, c.c_void_p))


def seal_bootstrap(cluster_id, role, password):
    require(type(password) is str and re.fullmatch(r"[0-9a-f]{64}", password) is not None,
            "PG_VAULT_PASSWORD")
    sealed = MAGIC + _dpapi(password.encode("ascii"), _entropy(cluster_id, role), protect=True)
    require(len(sealed) <= MAX_BLOB, "PG_VAULT_LENGTH")
    return sealed


def unseal_bootstrap(cluster_id, role, sealed):
    require(type(sealed) is bytes and sealed.startswith(MAGIC) and len(MAGIC) < len(sealed) <= MAX_BLOB,
            "PG_VAULT_FORMAT")
    raw = _dpapi(sealed[len(MAGIC):], _entropy(cluster_id, role), protect=False)
    require(re.fullmatch(rb"[0-9a-f]{64}", raw) is not None, "PG_VAULT_PASSWORD")
    return raw.decode("ascii")
