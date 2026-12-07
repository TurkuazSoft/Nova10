# Dosya Yolu: REPO_ROOT/crates/nova10-runtime/tests/fixtures/linux_namespace_probe.py
# Amac: Linux namespace dosya ve loopback izolasyon deneyi
# Modul - Python
# Version: 0.1.0
# Aciklama: Gecici sentetik veri ve sabit test komutlari
# Bagimli Oldugu Katman: Runtime | OS | Test

"""Strict native fixture, not a production sandbox or launcher."""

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
    subprocess.run(command, env={}, check=True, timeout=timeout)


# @dev-id NOVA10-TEST-001
# @purpose Ayrilmis mount ve network namespace icinde sentetik erisim testi.
# @reason Namespace kimligi tek basina dosya veya ag engeli kaniti degildir.
# @contract Fixed test only; no production admission, no host mount mutation.
def child(root, port, mount, umount, host_ids):
    current = namespace_ids()
    require(len(host_ids) == len(current), "invalid host namespace context")
    require(all(a != b for a, b in zip(current, host_ids)), "namespace mismatch")
    print("DISTINCT_NAMESPACES", flush=True)
    sentinel = root / "sentinel.txt"
    require(sentinel.read_text() == SENTINEL, "missing positive file control")
    run([mount, "-t", "tmpfs", "-o", "size=64k,nosuid,nodev,noexec", "tmpfs", str(root)])
    try:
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
    finally:
        run([umount, str(root)])


def parent():
    require(sys.platform == "linux", "Linux qualification required")
    unshare, mount, umount = map(trusted_tool, ("unshare", "mount", "umount"))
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
                mount, umount, *namespace_ids(),
            ], timeout=20)
            require(sentinel.read_text() == SENTINEL, "host sentinel changed")
            require(not (root / "isolated.txt").exists(), "private write escaped")
            print("HOST_SENTINEL_INTACT", flush=True)
            print("PRIVATE_FILE_ABSENT", flush=True)
    print("LINUX_NAMESPACE_FIXTURE_PASS", flush=True)


if __name__ == "__main__":
    if len(sys.argv) == 1:
        parent()
    elif len(sys.argv) == 9 and sys.argv[1] == "child":
        child(Path(sys.argv[2]), int(sys.argv[3]), sys.argv[4], sys.argv[5], sys.argv[6:])
    else:
        raise SystemExit("invalid test arguments")
