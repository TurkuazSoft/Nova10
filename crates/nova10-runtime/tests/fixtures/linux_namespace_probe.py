# Dosya Yolu: REPO_ROOT/crates/nova10-runtime/tests/fixtures/linux_namespace_probe.py
# Amac: Linux namespace dosya ve loopback izolasyon deneyi
# Modul - Python
# Version: 0.1.0
# Aciklama: Gecici sentetik veri ve sabit test komutlari
# Bagimli Oldugu Katman: Runtime | OS | Test

"""Strict native fixture, not a production sandbox or launcher."""

import ctypes
import errno
import os
from pathlib import Path
import shutil
import socket
import subprocess
import sys
import tempfile

NAMESPACES = ("user", "mnt", "net")
SENTINEL = "synthetic-fixture"
CAPABILITY_FIELDS = ("CapInh", "CapPrm", "CapEff", "CapBnd", "CapAmb")
ZERO_MASK = "0000000000000000"
SCMP_ACT_ALLOW = 0x7FFF0000
SCMP_ACT_ERRNO_EPERM = 0x00050000 | errno.EPERM
DENIED_ERRORS = {errno.ENETUNREACH, errno.EHOSTUNREACH, errno.ECONNREFUSED}


def require(condition, message):
    if not condition:
        raise RuntimeError(message)


def namespace_ids():
    result = []
    for name in NAMESPACES:
        status = os.stat("/proc/self/ns/" + name)
        result.append(f"{status.st_dev}:{status.st_ino}")
    return result


def trusted_tool(name):
    path = shutil.which(name)
    require(path is not None and Path(path).is_absolute(), "missing trusted " + name)
    return str(Path(path).resolve(strict=True))


def run(command, timeout=5):
    subprocess.run(command, env={}, stdin=subprocess.DEVNULL, close_fds=True,
                   check=True, timeout=timeout)


# @dev-id NOVA10-TEST-001
# @purpose Ayrilmis mount ve network namespace icinde sentetik erisim testi.
# @reason Namespace kimligi tek basina dosya veya ag engeli kaniti degildir.
# @contract Fixed test only; no production admission, no host mount mutation.
def check_namespaces(host_ids):
    current = namespace_ids()
    require(len(host_ids) == len(current), "invalid host namespace context")
    require(all(a != b for a, b in zip(current, host_ids)), "namespace mismatch")


def child(root, port, mount, setpriv, host_ids):
    check_namespaces(host_ids)
    require((root / "sentinel.txt").read_text() == SENTINEL,
            "missing positive file control")
    run([mount, "-t", "tmpfs", "-o", "size=64k,nosuid,nodev,noexec", "tmpfs", str(root)])
    # The private mount lives only in this fixture's mount namespace.
    # Replace the setup process; never run a less restricted verification fallback.
    os.execve(setpriv, [
        setpriv, "--no-new-privs", "--inh-caps=-all", "--ambient-caps=-all",
        "--bounding-set=-all", "--", sys.executable, "-I", "-S",
        str(Path(__file__).resolve()), "verify", str(root), str(port),
        *host_ids,
    ], {})


def read_status_fields(required):
    fields = {}
    names = {item.encode("ascii") for item in required}
    with open("/proc/self/status", "rb") as status:
        record = status.read(65537)
    require(len(record) <= 65536, "oversized status")
    for line in record.splitlines():
        name, separator, value = line.partition(b":")
        if not separator or name not in names:
            continue
        key = name.decode("ascii")
        require(key not in fields, "duplicate status field")
        fields[key] = value.strip().decode("ascii")
    require(set(fields) == set(required), "missing status field")
    return fields


def check_privileges():
    required = (*CAPABILITY_FIELDS, "NoNewPrivs")
    fields = read_status_fields(required)
    require(fields.get("NoNewPrivs") == "1", "no-new-privileges missing")
    require(all(fields.get(name) == ZERO_MASK for name in CAPABILITY_FIELDS),
            "capability set not empty")


def seccomp_state():
    fields = read_status_fields(("Seccomp", "Seccomp_filters", "NoNewPrivs"))
    require(fields["Seccomp"] in ("0", "1", "2"), "invalid seccomp mode")
    count = fields["Seccomp_filters"]
    require(count.isascii() and count.isdecimal(), "invalid filter count")
    return fields["Seccomp"], int(count), fields["NoNewPrivs"]


# @dev-id NOVA10-TEST-003
# @purpose Gercek Linux syscall filtreleme davranisini pozitif kontrolle sinar.
# @reason Seccomp mode veya miras alinan filtre tek basina yeni policy kaniti degildir.
# @contract Test-only FFI, fixed harmless syscall; default-allow is NOT sandbox policy.
def qualify_seccomp():
    require(sys.platform == "linux", "Linux qualification required")
    # Installed system library on trusted test host; no runtime Rust dependency.
    lib = ctypes.CDLL("libseccomp.so.2", use_errno=True)
    libc = ctypes.CDLL(None, use_errno=True)
    lib.seccomp_init.argtypes = [ctypes.c_uint32]
    lib.seccomp_init.restype = ctypes.c_void_p
    lib.seccomp_release.argtypes = [ctypes.c_void_p]
    lib.seccomp_release.restype = None
    lib.seccomp_syscall_resolve_name.argtypes = [ctypes.c_char_p]
    lib.seccomp_syscall_resolve_name.restype = ctypes.c_int
    lib.seccomp_rule_add.argtypes = [
        ctypes.c_void_p, ctypes.c_uint32, ctypes.c_int, ctypes.c_uint
    ]
    lib.seccomp_rule_add.restype = ctypes.c_int
    lib.seccomp_load.argtypes = [ctypes.c_void_p]
    lib.seccomp_load.restype = ctypes.c_int
    libc.syscall.argtypes = [ctypes.c_long]
    libc.syscall.restype = ctypes.c_long
    number = lib.seccomp_syscall_resolve_name(b"getppid")
    require(number >= 0, "unsupported test syscall")
    before = seccomp_state()
    require(libc.syscall(number) >= 0, "positive syscall control failed")
    context = lib.seccomp_init(SCMP_ACT_ALLOW)
    require(context is not None, "seccomp context creation failed")
    try:
        require(lib.seccomp_rule_add(context, SCMP_ACT_ERRNO_EPERM, number, 0) == 0,
                "seccomp rule creation failed")
        require(lib.seccomp_load(context) == 0, "seccomp filter load failed")
    finally:
        lib.seccomp_release(context)
    mode, count, no_new_privileges = seccomp_state()
    require(mode == "2" and count == before[1] + 1, "new kernel filter not observed")
    require(no_new_privileges == "1", "no-new-privileges missing after filter")
    ctypes.set_errno(0)
    result = libc.syscall(number)
    require(result == -1 and ctypes.get_errno() == errno.EPERM,
            "test syscall not denied with EPERM")
    require(os.getpid() > 0, "unrelated syscall failed")
    print("SECCOMP_SYSCALL_FIXTURE_PASS", flush=True)


# @dev-id NOVA10-TEST-002
# @purpose Ayni process exec sonrasi namespace ve privilege kanitlarini birlestirir.
# @reason Bagimsiz basarili deneyler birlesik izolasyon kaniti degildir.
# @contract Synthetic access test only; no general filesystem confinement.
def verify(root, port, host_ids):
    check_namespaces(host_ids)
    check_privileges()
    print("DISTINCT_NAMESPACES_AND_EMPTY_CAPABILITIES", flush=True)
    qualify_seccomp()
    check_privileges()
    sentinel = root / "sentinel.txt"
    try:
        sentinel.read_text()
    except FileNotFoundError:
        print("HOST_SENTINEL_HIDDEN", flush=True)
    else:
        raise RuntimeError("host sentinel exposed")
    (root / "isolated.txt").write_text("private")
    with socket.socket() as client:
        client.settimeout(2)
        try:
            client.connect(("127.0.0.1", port))
        except OSError as error:
            require(error.errno in DENIED_ERRORS, "unexpected network result")
            print("HOST_LOOPBACK_DENIED", flush=True)
        else:
            raise RuntimeError("host loopback reachable")


def parent():
    require(sys.platform == "linux", "Linux qualification required")
    unshare, mount, setpriv = map(trusted_tool, ("unshare", "mount", "setpriv"))
    with tempfile.TemporaryDirectory(prefix="nova10-qual-") as directory:
        root = Path(directory)
        sentinel = root / "sentinel.txt"
        sentinel.write_text(SENTINEL)
        with socket.socket() as listener:
            listener.bind(("127.0.0.1", 0))
            listener.listen(1)
            listener.settimeout(2)
            port = listener.getsockname()[1]
            with socket.create_connection(("127.0.0.1", port), timeout=2):
                listener.accept()[0].close()
            print("HOST_LOOPBACK_POSITIVE_CONTROL", flush=True)
            run([
                unshare, "--user", "--map-root-user", "--mount", "--net",
                "--propagation", "private", "--", sys.executable, "-I", "-S",
                str(Path(__file__).resolve()), "child", str(root), str(port),
                mount, setpriv, *namespace_ids(),
            ], timeout=20)
            require(sentinel.read_text() == SENTINEL, "host sentinel changed")
            require(not (root / "isolated.txt").exists(), "private write escaped")
            print("HOST_SENTINEL_INTACT", flush=True)
            print("PRIVATE_FILE_ABSENT", flush=True)
    print("LINUX_NAMESPACE_FIXTURE_PASS", flush=True)


if __name__ == "__main__":
    if len(sys.argv) == 1:
        parent()
    elif sys.argv[1:] == ["--seccomp-only"]:
        qualify_seccomp()
    elif len(sys.argv) == 9 and sys.argv[1] == "child":
        child(Path(sys.argv[2]), int(sys.argv[3]), sys.argv[4], sys.argv[5], sys.argv[6:])
    elif len(sys.argv) == 7 and sys.argv[1] == "verify":
        verify(Path(sys.argv[2]), int(sys.argv[3]), sys.argv[4:])
    else:
        raise SystemExit("invalid test arguments")
