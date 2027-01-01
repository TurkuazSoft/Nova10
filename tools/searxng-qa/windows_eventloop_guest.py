# Dosya Yolu: REPO_ROOT/tools/searxng-qa/windows_eventloop_guest.py
# Amac: Pinned CPython AppContainer socket ve asyncio uyumluluk ayrimi.
# Modul - Python QA | BURAK DEV STANDARD
"""Fixed developer fixture. No SearXNG import, network service or product authority."""
import asyncio
import errno
import json
import os
from pathlib import Path
import socket
import subprocess
import sys

ROOT = Path(__file__).resolve().parent


def normalized(path):
    return os.path.normcase(os.path.abspath(path).removeprefix(chr(92)*2+"?"+chr(92)))


def denied(path, mode):
    try:
        with path.open(mode):
            pass
    except PermissionError:
        return True
    return False


def error_code(exc):
    code = getattr(exc, "winerror", None)
    number = getattr(exc, "errno", None)
    return (code if type(code) is int and 0 <= code <= 65535 else None,
            number if type(number) is int and 0 <= number <= 65535 else None)


def explicit_wsaeacces(exc):
    win, number = error_code(exc)
    return win == 10013 or (win is None and number == 10013)


def loopback_observation(port):
    # The native host independently checks no exemption and positive
    # connectivity before and after. A timeout is recorded, never promoted
    # to explicit policy denial or permission to start upstream.
    try:
        with socket.create_connection(("127.0.0.1", port), timeout=2):
            raise SystemExit(14)
    except OSError as exc:
        win, number = error_code(exc)
        if explicit_wsaeacces(exc):
            return "wsaeacces"
        if isinstance(exc, TimeoutError) and win in (None,10060) and number in (None,10060,errno.ETIMEDOUT):
            return "timeout_observed"
        print("SEARX_LOOPBACK_UNEXPECTED", "win", win, "errno", number,
              "timeout", int(isinstance(exc, TimeoutError)), file=sys.stderr)
        raise SystemExit(15) from None


async def tick():
    await asyncio.sleep(0)
    return "ready"


def eventloop_probe():
    try:
        loop = asyncio.new_event_loop()
    except OSError as exc:
        # A genuine WSAEACCES is a useful incompatibility result, not success
        # or authority to change firewall, capability or asyncio settings.
        if explicit_wsaeacces(exc):
            return "blocked_wsaeacces"
        win, number = error_code(exc)
        print("SEARX_EVENT_LOOP_UNEXPECTED", "win", win, "errno", number,
              "timeout", int(isinstance(exc, TimeoutError)), file=sys.stderr)
        raise SystemExit(16) from None
    try:
        if type(loop).__name__ != "ProactorEventLoop":
            raise SystemExit(17)
        seen = []
        loop.call_soon_threadsafe(seen.append, "wake")
        if loop.run_until_complete(tick()) != "ready" or seen != ["wake"]:
            raise SystemExit(18)
    finally:
        loop.close()
    return "proactor_ready"


def main():
    if (sys.version_info[:3] != (3, 14, 11) or sys.platform != "win32"
            or not sys.flags.isolated or not sys.flags.no_site
            or normalized(sys.executable) != normalized(ROOT/"python.exe")
            or [normalized(p) for p in sys.path] !=
            [normalized(ROOT/"python314.zip"), normalized(ROOT)]
            or len(sys.argv) != 2 or not sys.argv[1].isdigit()
            or not 1 <= int(sys.argv[1]) <= 65535):
        raise SystemExit(10)
    if not (denied(ROOT/"outside.txt", "rb")
            and denied(ROOT/"windows_eventloop_guest.py", "rb+")
            and denied(ROOT/"never-created.txt", "xb")):
        raise SystemExit(11)
    try:
        child = subprocess.Popen([sys.executable, "-I", "-B", "-c", "pass"], close_fds=True)
    except OSError:
        pass
    else:
        child.kill()
        child.wait(timeout=5)
        raise SystemExit(12)
    port = int(sys.argv[1])
    before = loopback_observation(port)
    # Exact progress marker allows the host to distinguish a native timeout
    # during event-loop initialization from a failure to launch the guest.
    print("SEARX_NATIVE_CONTROLS_OBSERVED", before, flush=True)
    status = eventloop_probe()
    after = loopback_observation(port)
    print(json.dumps({"schema": "nova10.searxng-windows-eventloop-qa.v2",
                      "cpython": "3.14.11", "readonly": True,
                      "outside_denied": True, "descendant_denied": True,
                      "loopback_before": before, "loopback_after": after,
                      "loopback_explicit_denial": before == after == "wsaeacces", "eventloop": status,
                      "upstream_execution": "NOT_RUN",
                      "product_authority": False}, sort_keys=True))


if __name__ == "__main__":
    main()
