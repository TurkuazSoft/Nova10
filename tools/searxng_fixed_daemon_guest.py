# Dosya Yolu: REPO_ROOT/tools/searxng_fixed_daemon_guest.py
# Amac: Sabit, egress engelli SearXNG upstream QA guest.
# Modul - Python QA | BURAK DEV STANDARD
"""Linux-only QA guest: inherited listener, no new sockets or outbound connect.

Not a production sandbox, service installer or admin authorization.
"""
import ctypes
import errno
import socket
import sys


def deny_new_connections():
    # Fail closed if libseccomp or any rule cannot be installed. No arbitrary
    # command, URL, external DNS or engine credentials in this fixed guest.
    lib = ctypes.CDLL("libseccomp.so.2", use_errno=True)
    lib.seccomp_init.argtypes = [ctypes.c_uint32]
    lib.seccomp_init.restype = ctypes.c_void_p
    lib.seccomp_syscall_resolve_name.argtypes = [ctypes.c_char_p]
    lib.seccomp_syscall_resolve_name.restype = ctypes.c_int
    lib.seccomp_rule_add.argtypes = [ctypes.c_void_p, ctypes.c_uint32,
                                    ctypes.c_int, ctypes.c_uint]
    lib.seccomp_rule_add.restype = ctypes.c_int
    lib.seccomp_load.argtypes = [ctypes.c_void_p]
    lib.seccomp_load.restype = ctypes.c_int
    lib.seccomp_release.argtypes = [ctypes.c_void_p]
    lib.seccomp_release.restype = None
    ctx = lib.seccomp_init(0x7fff0000)  # SCMP_ACT_ALLOW
    if not ctx:
        raise RuntimeError("QA_SEARXNG_SECCOMP_INIT")
    try:
        for name in (b"socket", b"connect", b"io_uring_setup"):
            nr = lib.seccomp_syscall_resolve_name(name)
            if nr < 0 or lib.seccomp_rule_add(ctx, 0x00050000 | errno.EPERM, nr, 0) != 0:
                raise RuntimeError("QA_SEARXNG_SECCOMP_RULE")
        if lib.seccomp_load(ctx) != 0:
            raise RuntimeError("QA_SEARXNG_SECCOMP_LOAD")
    finally:
        lib.seccomp_release(ctx)
    for family in (socket.AF_INET, socket.AF_INET6):
        try:
            with socket.socket(family, socket.SOCK_STREAM):
                pass
        except OSError as exc:
            if exc.errno == errno.EPERM:
                continue
            raise
        raise RuntimeError("QA_SEARXNG_SOCKET_ALLOWED")
    # AF_UNIX socketpair is needed for SearXNG's asyncio wakeups;
    # even its connect() syscall must be refused by the filter.
    left, right = socket.socketpair()
    try:
        try:
            left.connect("/nonexistent-nova10-qa")
        except OSError as exc:
            if exc.errno != errno.EPERM:
                raise
        else:
            raise RuntimeError("QA_SEARXNG_CONNECT_ALLOWED")
    finally:
        left.close()
        right.close()


def main():
    if sys.platform != "linux" or len(sys.argv) != 2:
        raise RuntimeError("QA_SEARXNG_PLATFORM")
    fd = int(sys.argv[1])
    with socket.socket(fileno=fd) as inherited:
        host, port = inherited.getsockname()
        if host != "127.0.0.1" or not inherited.getsockopt(socket.SOL_SOCKET, socket.SO_ACCEPTCONN):
            raise RuntimeError("QA_SEARXNG_INHERITED_LISTENER")
        # Werkzeug allocates a temporary socket even when reusing an FD.
        # Complete only that listener adoption before the filter. Do not
        # import/start the actual upstream application until after filtering.
        from werkzeug.serving import make_server
        server = make_server(host, port, lambda *_: (), threaded=True, fd=inherited.fileno())
        deny_new_connections()
        from searx.webapp import app
        from searx import settings
        if [(e["name"], e["engine"]) for e in settings["engines"]] != [
                ("nova10 qa fixture", "sqlite")]:
            raise RuntimeError("QA_SEARXNG_ENGINE_SCOPE")
        server.app = app
        print("QA_SEARXNG_INHERITED_READY", flush=True)
        server.serve_forever()


if __name__ == "__main__":
    main()
