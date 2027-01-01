# Dosya Yolu: REPO_ROOT/tools/searxng-qa/fixed_stdio_guest.py
# Amac: Sabit Linux WSGI stdin/stdout QA, Windows native tasarim kaniti.
# Modul - Python QA | BURAK DEV STANDARD
"""Developer-only fixed offline WSGI protocol experiment; Linux only."""
import contextlib
import ctypes
import errno
import subprocess
import struct
import sys
from tools.searxng_fixed_daemon_guest import deny_new_connections

QUERY = "Türkçe OEM ön kapı 9807289880"
VALID = {QUERY, "missing fixture"}

def deny_exec():
    lib=ctypes.CDLL("libseccomp.so.2",use_errno=True)
    lib.seccomp_init.argtypes=[ctypes.c_uint32];lib.seccomp_init.restype=ctypes.c_void_p
    lib.seccomp_syscall_resolve_name.argtypes=[ctypes.c_char_p];lib.seccomp_syscall_resolve_name.restype=ctypes.c_int
    lib.seccomp_rule_add.argtypes=[ctypes.c_void_p,ctypes.c_uint32,ctypes.c_int,ctypes.c_uint];lib.seccomp_rule_add.restype=ctypes.c_int
    lib.seccomp_load.argtypes=[ctypes.c_void_p];lib.seccomp_load.restype=ctypes.c_int
    lib.seccomp_release.argtypes=[ctypes.c_void_p]
    ctx=lib.seccomp_init(0x7fff0000)
    if not ctx:raise RuntimeError("EXEC_FILTER")
    try:
        for name in (b"execve",b"execveat"):
            nr=lib.seccomp_syscall_resolve_name(name)
            if nr<0 or lib.seccomp_rule_add(ctx,0x00050000|errno.EPERM,nr,0)!=0:raise RuntimeError("EXEC_FILTER")
        if lib.seccomp_load(ctx)!=0:raise RuntimeError("EXEC_FILTER")
    finally:lib.seccomp_release(ctx)
    try:subprocess.run(["/bin/true"],check=True,timeout=3)
    except PermissionError as exc:
        if exc.errno!=errno.EPERM:raise
    else:raise RuntimeError("EXEC_ALLOWED")

def main():
    if sys.platform != "linux":raise RuntimeError("PLATFORM")
    # No command, URL, host, mode or data path in the request.
    raw=sys.stdin.buffer.read(261)
    if len(raw)<4 or len(raw)>260:raise RuntimeError("FRAME")
    size=struct.unpack(">I",raw[:4])[0]
    if size!=len(raw)-4 or not 0<size<=256:raise RuntimeError("FRAME")
    query=raw[4:].decode("utf-8")
    if query not in VALID:raise RuntimeError("QUERY")
    with contextlib.redirect_stdout(sys.stderr):
        # Kernel boundary before actual upstream import (not a Python-only gate).
        deny_new_connections()
        deny_exec()
        from searx.webapp import app
        from searx import settings
        from werkzeug.test import Client
        from werkzeug.wrappers import Response
        if [(e["name"],e["engine"]) for e in settings["engines"]]!=[("nova10 qa fixture","sqlite")]:
            raise RuntimeError("ENGINE")
        client=Client(app,Response,use_cookies=False)
        # Direct WSGI invocation: no listener or loopback network from child.
        response=client.post("/search",data={"q":query,"format":"json"},base_url="http://127.0.0.1",environ_overrides={"REMOTE_ADDR":"127.0.0.1"})
        body=response.get_data()
        if response.status_code!=200 or len(body)>65536:raise RuntimeError("RESPONSE")
    sys.stdout.buffer.write(struct.pack(">I",len(body))+body)
    sys.stdout.buffer.flush()

if __name__=="__main__":main()
