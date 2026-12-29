# Dosya Yolu: REPO_ROOT/crates/nova10-runtime/tests/fixtures/windows_coding_probe_payload.py
# Amac: Sabit CPython AppContainer dosya ve ag erisim sondasi
# Modul - Python Test Fixture
# Version: 0.1.0
# Aciklama: Yalniz sentetik test nesneleri; urun kod calistirma yetkisi degildir.
# Bagimli Oldugu Katman: Runtime | OS | Test
"""Fixed trusted test payload. Never accepts model or user source."""
import os
import errno
import ctypes
import time
from pathlib import Path
import socket
import subprocess
import sys

SENTINEL = b"nova10-synthetic-file"
RESULT = b"nova10-fixed-python-pass"
TIMEOUT_READY = b"nova10-fixed-python-timeout-ready"
MIB = 1024 * 1024
MEMORY_DENIAL_CODES = (8, 1455)


def require(condition, message):
    if not condition:
        raise RuntimeError(message)


def denied(action):
    try:
        action()
    except OSError as error:
        # CPython file I/O through Windows CRT may expose errno EACCES with
        # no winerror. Win32 calls retain their explicit native 5. No other
        # missing-file/lock/path errors count as access denial.
        native = getattr(error, "winerror", None)
        require(native == 5 or (native is None and isinstance(error, PermissionError)
                               and error.errno == errno.EACCES), "unexpected file error")
    else:
        raise RuntimeError("unexpected file access")


def try_write(path):
    with path.open("xb") as stream:
        stream.write(b"unexpected")


def fixed_memory_probe():
    """Exactly two bounded native allocation calls, never a model workload."""
    kernel = ctypes.WinDLL("kernel32.dll", use_last_error=True)
    allocate = kernel.VirtualAlloc
    allocate.argtypes = [ctypes.c_void_p, ctypes.c_size_t, ctypes.c_ulong, ctypes.c_ulong]
    allocate.restype = ctypes.c_void_p
    release = kernel.VirtualFree
    release.argtypes = [ctypes.c_void_p, ctypes.c_size_t, ctypes.c_ulong]
    release.restype = ctypes.c_int
    small = allocate(None, 4 * MIB, 0x3000, 4)
    require(small is not None, "small memory positive control failed")
    require(release(small, 0, 0x8000), "small memory cleanup failed")
    ctypes.set_last_error(0)
    excessive = allocate(None, 160 * MIB, 0x3000, 4)
    error = ctypes.get_last_error()
    if excessive:
        require(release(excessive, 0, 0x8000), "excess memory cleanup failed")
        raise RuntimeError("fixed memory cap was not enforced")
    require(error in MEMORY_DENIAL_CODES, f"unexpected allocation denial: {error}")


def main():
    root = Path(__file__).resolve().parent
    scratch = root / "scratch"
    require(Path.cwd() == scratch, "incorrect working directory")
    require(sys.flags.isolated and sys.flags.no_site and sys.dont_write_bytecode,
            "unexpected Python startup flags")
    require("NOVA10_TEST_HOST_SECRET" not in os.environ, "parent environment inherited")
    require(sys.argv[1:] in ([], ["--fixed-timeout"]), "unexpected fixed fixture mode")
    if sys.argv[1:]:
        # Unique fixed marker proves actual code started before host termination.
        (scratch / "result.txt").write_bytes(TIMEOUT_READY)
        time.sleep(30)
        raise RuntimeError("timeout fixture was not terminated")
    fixed_memory_probe()
    require((root / "allowed.txt").read_bytes() == SENTINEL, "read control failed")
    denied(lambda: (root / "denied.txt").read_bytes())
    denied(lambda: (root / "allowed.txt").open("wb").close())
    denied(lambda: (root / "denied.txt").unlink())
    denied(lambda: try_write(root / "unexpected.txt"))
    denied(lambda: try_write(root / "interpreter" / "unexpected.txt"))
    denied(lambda: (root / "interpreter" / "python314._pth").open("wb").close())
    # Real writable scratch: create, read, replace and delete private data.
    small = scratch / "roundtrip.txt"
    small.write_bytes(b"first")
    require(small.read_bytes() == b"first", "scratch read control")
    small.write_bytes(b"second")
    require(small.read_bytes() == b"second", "scratch overwrite control")
    small.unlink()
    require(not small.exists(), "scratch deletion failed")
    # Fixed child, no shell or arbitrary command. A real admission is failure.
    try:
        subprocess.run([sys.executable, "-I", "-S", "-B", "-c", "raise SystemExit(89)"],
                       timeout=2, check=False)
    except OSError as exc:
        require(exc.winerror in (5, 1816), "unexpected descendant error")
    else:
        raise RuntimeError("descendant was admitted")
    try:
        with socket.create_connection(("127.0.0.1", int(os.environ["NOVA10_APPCONTAINER_LOOPBACK_PORT"])),
                                      timeout=2):
            raise RuntimeError("unexpected loopback access")
    except TimeoutError:
        code = 77
    except OSError as exc:
        require(exc.winerror == 10013, "unexpected loopback error")
        code = 76
    (scratch / "result.txt").write_bytes(RESULT)
    return code


if __name__ == "__main__":
    sys.exit(main())
