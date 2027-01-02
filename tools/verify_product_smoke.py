# Dosya Yolu: REPO_ROOT/tools/verify_product_smoke.py
# Amac: Kanonik Nova10 CLI ve yerel WebUI gercek runtime kabulunu sinamak
# Modul - Python Test
# Version: 0.1.2
# Aciklama: Izole Linux state, gercek loopback HTTP, tekrar baslatma testi
# Bagimli Oldugu Katman: CLI | Controller | Repository
"""Run an isolated Linux acceptance smoke against a built default nova10 CLI."""
import argparse
from contextlib import contextmanager
import http.client
import json
import os
from pathlib import Path
import pty
import re
import select
import signal
import subprocess
import sys
import tempfile
import time


def require(condition, label):
    if not condition:
        raise RuntimeError(label)


def request(method, path, expected, body=None, headers=None):
    headers = dict(headers or {})
    if body is not None:
        headers["Content-Type"] = "application/json"
        body = json.dumps(body)
    conn = http.client.HTTPConnection("127.0.0.1", 8766, timeout=4)
    try:
        conn.request(method, path, body=body, headers=headers)
        reply = conn.getresponse()
        payload = reply.read(2_000_000)
        require(reply.status == expected, f"{method} {path}: {reply.status}, expected {expected}")
        if "application/json" in reply.getheader("Content-Type", ""):
            payload = json.loads(payload)
        return payload, reply.getheader("Set-Cookie")
    finally:
        conn.close()


@contextmanager
def running_runtime(binary, root, env):
    # Pairing codes and cookies remain in test process memory, never logged.
    master, slave = pty.openpty()
    proc = subprocess.Popen(
        [str(binary), "run", "--app-root", str(root), "--python", sys.executable],
        env=env, stdin=slave, stderr=slave, stdout=slave, start_new_session=True,
    )
    os.close(slave)
    transcript = bytearray()
    try:
        deadline = time.monotonic() + 20
        code = None
        while time.monotonic() < deadline and proc.poll() is None:
            if select.select([master], [], [], 0.2)[0]:
                try:
                    transcript.extend(os.read(master, 4096))
                except OSError:
                    break
                require(len(transcript) <= 65536, "runtime output limit")
                match = re.search(rb"Tek kullanimlik esleme kodu: ([A-Za-z0-9_-]{43})\r?\n", transcript)
                if match:
                    code = match[1].decode("ascii")
                    break
        errors = sorted(set(re.findall(rb"NOVA10_[A-Z0-9_]+", transcript)))
        require(code is not None and b"OBSERVATION_READY" in transcript,
                f"runtime readiness/pairing absent: {errors}")
        yield code
    finally:
        try:
            if proc.poll() is None:
                os.killpg(proc.pid, signal.SIGTERM)
                try:
                    proc.wait(timeout=10)
                except subprocess.TimeoutExpired:
                    os.killpg(proc.pid, signal.SIGKILL)
                    proc.wait(timeout=5)
                    raise RuntimeError("runtime did not stop gracefully")
            if sys.exc_info()[0] is None:
                require(proc.returncode == 0, "runtime exited nonzero")
        finally:
            os.close(master)


def launch(binary, root, env, action):
    with running_runtime(binary, root, env) as code:
        html, _ = request("GET", "/", 200)
        require(b"/assets/" in html, "built WebUI not served")
        for asset in re.findall(rb'(?:src|href)="(/assets/[^"]+)"', html):
            request("GET", asset.decode("ascii"), 200)
        before, _ = request("GET", "/api/auth/me", 200)
        require(not before["authenticated"], "unauthenticated session")
        origin = {"Origin": "http://127.0.0.1:8766"}
        login, cookie = request("POST", "/api/auth/login", 200, {"code": code}, origin)
        require(cookie and login["csrf"], "pairing proof missing")
        headers = {**origin, "Cookie": cookie.split(";", 1)[0], "X-Nova10-CSRF": login["csrf"]}
        status, _ = request("GET", "/api/auth/me", 200, headers=headers)
        require(status["authenticated"] and status["workspace_ready"], "workspace not ready")
        request("GET", "/api/projects", 403, headers={"Cookie": headers["Cookie"]})
        request("POST", "/api/auth/login", 403, {"code": code}, origin)
        action(headers)
        request("POST", "/api/auth/logout", 200, headers=headers)
        status, _ = request("GET", "/api/auth/me", 200, headers=headers)
        require(not status["authenticated"], "logout did not revoke proof")


def verify_linux_memory_enrollment_denial(binary, root):
    """Actual canonical CLI must reject the local-Windows storage override."""
    with tempfile.TemporaryDirectory(prefix="nova10-linux-enroll-denied-") as temp:
        env = dict(os.environ, XDG_DATA_HOME=temp, NOVA10_WEBUI_ENABLED="1",
                   NOVA10_WEBUI_MEMORY_STORAGE="1", NOVA10_WEBUI_MEMORY_GRANT="enroll")
        env.pop("NOVA10_WEBUI_CHAT_FIXTURE", None)
        env.pop("NOVA10_WEBUI_OLLAMA_MODEL", None)
        master, slave = pty.openpty()
        try:
            proc = subprocess.Popen([str(binary), "run", "--app-root", str(root), "--python", sys.executable],
                                    env=env, stdin=slave, stderr=slave, stdout=subprocess.PIPE,
                                    start_new_session=True)
            try:
                payload, _ = proc.communicate(timeout=15)
            except subprocess.TimeoutExpired:
                os.killpg(proc.pid, signal.SIGKILL)
                proc.communicate(timeout=5)
                raise RuntimeError("non-Windows memory enrollment failed to exit") from None
        finally:
            os.close(slave)
            os.close(master)
        require(proc.returncode != 0 and
                b"PROJECT_MEMORY_ENROLLMENT_LOCAL_WINDOWS_REQUIRED" in payload,
                "non-Windows memory enrollment denial missing")
        require(not (Path(temp) / "Nova10/memory").exists(),
                "denied memory enrollment initialized storage")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--binary", required=True, type=Path)
    args = parser.parse_args()
    require(sys.platform.startswith("linux"), "Linux PTY smoke only")
    binary = args.binary.resolve(strict=True)
    root = Path(__file__).resolve().parents[1]
    require((root / "webui/dist/index.html").is_file(), "build WebUI first")
    verify_linux_memory_enrollment_denial(binary, root)
    print("PASS: canonical CLI denies Windows-only memory enrollment on Linux before memory storage")
    with tempfile.TemporaryDirectory(prefix="nova10-product-smoke-") as temp:
        env = dict(os.environ, XDG_DATA_HOME=temp, NOVA10_WEBUI_ENABLED="1")
        env.pop("NOVA10_WEBUI_MEMORY_GRANT", None)
        env.pop("NOVA10_WEBUI_MEMORY_STORAGE", None)
        env.pop("NOVA10_WEBUI_CHAT_FIXTURE", None)
        env.pop("NOVA10_WEBUI_OLLAMA_MODEL", None)
        state = {}

        def create(headers):
            request("GET", "/api/models", 404, headers=headers)
            # A real route now exists but the new session has no active model.
            request("POST", "/api/chat", 403, {"prompt": "disabled"}, headers)
            request("POST", "/api/models/local/activate", 403, {"model":"fake:latest","confirm":True}, headers)
            record, _ = request("POST", "/api/projects", 201, {"name": "QA Project"}, headers)
            state["project"] = record["project"]["id"]
            record, _ = request("POST", "/api/conversations", 201,
                                {"mode": "Ask", "project_id": state["project"]}, headers)
            state["conversation"] = record["conversation"]["id"]
            path = "/api/conversations/" + state["conversation"]
            request("PATCH", path, 200, {"title": "QA Conversation"}, headers)
            result, _ = request("GET", path, 200, headers=headers)
            require(result["conversation"]["title"] == "QA Conversation" and not result["messages"],
                    "conversation title or empty message contract")

        def confirm(headers):
            projects, _ = request("GET", "/api/projects", 200, headers=headers)
            require(any(row["id"] == state["project"] for row in projects["projects"]), "project lost")
            path = "/api/conversations/" + state["conversation"]
            result, _ = request("GET", path, 200, headers=headers)
            require(result["conversation"]["title"] == "QA Conversation", "conversation lost")
            request("POST", "/api/projects/delete", 200, {"id": state["project"], "confirm": True}, headers)
            result, _ = request("GET", path, 200, headers=headers)
            require(result["conversation"]["project_id"] is None, "deletion did not unlink conversation")
            request("POST", "/api/conversations/delete", 200,
                    {"id": state["conversation"], "confirm": True}, headers)
            rows, _ = request("GET", "/api/conversations", 200, headers=headers)
            require(not rows["conversations"], "conversation deletion failed")

        launch(binary, root, env, create)
        print("PASS: canonical CLI, built assets, pairing, denied cookie-only access, project/conversation create")
        launch(binary, root, env, confirm)
        print("PASS: fresh pairing, persistent SQLite data after restart, confirmed delete, logout and shutdown")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
