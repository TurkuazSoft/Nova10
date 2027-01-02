# Dosya Yolu: REPO_ROOT/tools/verify_searxng_daemon_candidate.py
# Amac: Gercek upstream SearXNG ile izole, sentetik yerel arama QA.
# Modul - Python QA | BURAK DEV STANDARD
"""Explicit developer-only Linux daemon acceptance; no product authority."""
import argparse
import hashlib
import http.client
from importlib import metadata
import json
import os
from pathlib import Path
import re
import platform
import secrets
import socket
import sqlite3
import subprocess
import sys
import tempfile
import time
from types import SimpleNamespace
import unittest
from unittest.mock import Mock

import yaml

from controllers.web_workspace_controller import WebWorkspaceController
from repositories.sqlite_workspace import SQLiteWorkspace
from services.web_workspace_chat import WorkspaceLocalChat
from services.web_workspace_data import WorkspaceData
from services.web_workspace_research import WorkspaceResearch
from services.web_workspace_session import WorkspaceSession
from tools.control_plane_http_server import ControlPlaneHttpServer
from tools.test_web_workspace import HttpTests

UPSTREAM_HEAD = "66aa12c6f5fa1a76d4be1918c6c1cd296f18a749"
UPSTREAM_TREE = "dd5eea632f112f250b2e82284df7390cc594a857"
ROOT = Path(__file__).resolve().parent.parent
LOCK = ROOT / "tools/searxng-qa/requirements-linux-py312.lock"
GUEST = ROOT / "tools/searxng_fixed_daemon_guest.py"
QUERY = "Türkçe OEM ön kapı 9807289880"
ROWS = [(QUERY, "Sentetik kapı", "https://example.com/door", "Ön kapı 9807289880"),
        ("Başka kayıt", "Başka", "https://example.com/other", "Başka kayıt")]
EXPECTED = {"title": ROWS[0][1], "url": ROWS[0][2], "snippet": ROWS[0][3]}


def need(condition, code):
    if not condition:
        raise RuntimeError(code)


def sha(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def pin(upstream):
    def git(*args):
        return subprocess.check_output(["git", "-C", str(upstream), *args],
                                       text=True, timeout=10).strip()
    need(git("rev-parse", "HEAD") == UPSTREAM_HEAD and
         git("rev-parse", "HEAD^{tree}") == UPSTREAM_TREE and
         not git("status", "--porcelain", "--untracked-files=all"),
         "QA_SEARXNG_SOURCE_PIN")


def dependencies():
    expected = dict(re.findall(r"(?m)^([a-z0-9-]+)==([^ \\]+) \\", LOCK.read_text()))
    installed = {re.sub(r"[-_.]+", "-", x.metadata["Name"]).lower(): x.version
                 for x in metadata.distributions()}
    need(len(expected) == 35 and installed == expected, "QA_SEARXNG_DEPENDENCY_LOCK")
    return len(expected)


def stage(root, upstream, port):
    db = root / "fixture.sqlite"
    with sqlite3.connect(db) as conn:
        conn.execute("CREATE TABLE result(query TEXT, title TEXT, url TEXT, content TEXT)")
        conn.executemany("INSERT INTO result VALUES(?,?,?,?)", ROWS)
    defaults = yaml.safe_load((upstream / "searx/settings.yml").read_text())
    config = {
        "use_default_settings": {"engines": {"keep_only": ["nova10 qa fixture"]}},
        "general": {"debug": False, "enable_metrics": False},
        "server": {"bind_address": "127.0.0.1", "port": port,
                   "secret_key": secrets.token_hex(32), "limiter": False,
                   "public_instance": False, "image_proxy": False, "method": "POST"},
        "search": {"formats": ["json"], "autocomplete": "", "favicon_resolver": ""},
        "valkey": {"url": False},
        "plugins": {key: {"active": False} for key in defaults["plugins"]},
        "engines": [{"name": "nova10 qa fixture", "engine": "sqlite", "shortcut": "nqa",
                     "categories": ["general"], "result_type": "MainResult",
                     "database": str(db), "query_str": "SELECT title,url,content FROM result WHERE query = :query",
                     "disabled": False}],
    }
    (root / "settings.yml").write_text(yaml.safe_dump(config))
    limiter = (upstream / "searx/limiter.toml").read_bytes()
    (root / "limiter.toml").write_bytes(limiter)
    return db


class PairedClient(unittest.TestCase):
    request = HttpTests.request
    login = HttpTests.login

    def __init__(self, service, repo):
        super().__init__()
        native = Mock()
        native.handle.return_value = SimpleNamespace(status_code=401, body={"ok": False},
                                                      request_id="fixture")
        controller = WebWorkspaceController(WorkspaceSession(), {}, WorkspaceData(repo),
                                            local_chat=WorkspaceLocalChat(repo, None),
                                            research_access=service)
        self.server = ControlPlaneHttpServer(native, "127.0.0.1", 0, 2, 1024,
                                             web_workspace=controller)

    def open(self):
        self.host, self.port = self.server.start()
        self.origin, self.code = self.server.issue_workspace_pairing()
        self.origin = self.origin.rstrip("/")
        self.cookie = self.login()

    def call(self, method, path, data=None, *, csrf=True):
        headers = {"Cookie": self.cookie, "Origin": self.origin}
        if csrf:
            headers["X-Nova10-CSRF"] = self.proof
        status, _, raw = self.request(method, path, data, headers)
        return status, json.loads(raw)


def verify(upstream, receipt, *, owner_fixture=None):
    need(sys.platform == "linux" and platform.machine() == "x86_64"
         and sys.version_info[:2] == (3, 12)
         and sys.prefix != sys.base_prefix, "QA_SEARXNG_ISOLATED_PYTHON")
    pin(upstream)
    count = dependencies()
    checkout = subprocess.check_output(["git", "rev-parse", "HEAD"], cwd=ROOT, text=True).strip()
    with tempfile.TemporaryDirectory(prefix="nova10-searxng-fixed-") as td, socket.socket() as listener:
        root = Path(td).resolve()
        listener.bind(("127.0.0.1", 0))
        listener.listen()
        port = listener.getsockname()[1]
        db = stage(root, upstream, port)
        before = sha(db)
        env = {"PATH": "/usr/bin:/bin", "HOME": str(root), "TMPDIR": str(root),
               "SEARXNG_SETTINGS_PATH": str(root / "settings.yml"),
               "SEARXNG_DISABLE_ETC_SETTINGS": "1", "PYTHONNOUSERSITE": "1",
               "PYTHONDONTWRITEBYTECODE": "1", "PYTHONPATH": str(upstream)}
        log = root / "daemon.log"
        with log.open("xb") as output:
            proc = subprocess.Popen([sys.executable, "-B", "-s", str(GUEST), str(listener.fileno())],
                                    cwd=upstream, env=env, pass_fds=(listener.fileno(),),
                                    stdout=output, stderr=output, start_new_session=True)
            service = client = None
            try:
                deadline = time.monotonic() + 15
                while time.monotonic() < deadline:
                    need(proc.poll() is None, "QA_SEARXNG_CHILD_EXIT")
                    need(log.stat().st_size <= 65536, "QA_SEARXNG_LOG_LIMIT")
                    if b"QA_SEARXNG_INHERITED_READY" in log.read_bytes().splitlines():
                        break
                    time.sleep(.05)
                else:
                    raise RuntimeError("QA_SEARXNG_START_TIMEOUT")
                # The host retains the inherited listener throughout the run.
                with socket.socket() as rival:
                    try:
                        rival.bind(("127.0.0.1", port))
                    except OSError:
                        pass
                    else:
                        raise RuntimeError("QA_SEARXNG_PORT_REBOUND")
                conn = http.client.HTTPConnection("127.0.0.1", port, timeout=3)
                try:
                    conn.request("GET", "/config")
                    response = conn.getresponse()
                    need(response.status == 200, "QA_SEARXNG_CONFIG_STATUS")
                    cfg = json.loads(response.read(131072))
                finally:
                    conn.close()
                need([(e["name"], e["enabled"]) for e in cfg["engines"]] ==
                     [("nova10 qa fixture", True)] and cfg["public_instance"] is False
                     and not any(p["enabled"] for p in cfg["plugins"]),
                     "QA_SEARXNG_CONFIG_BOUNDARY")
                repo = SQLiteWorkspace(root / "workspace.sqlite")
                repo.initialize()
                baseline = repo.backup_snapshot()
                service = WorkspaceResearch(admitted_local_port=port)
                client = PairedClient(service, repo)
                client.open()
                configure = {"provider": "searxng-local", "confirm": True}
                search = {"query": QUERY, "confirm": True}
                need(client.call("POST", "/api/research/search", search)[0] == 403,
                     "QA_SEARXNG_DEFAULT_OFF")
                need(client.call("POST", "/api/research/configure", dict(configure, port=1234))[0] == 400,
                     "QA_SEARXNG_PORT_INPUT")
                need(client.call("POST", "/api/admin/research", configure)[0] == 404,
                     "QA_SEARXNG_NO_ADMIN_SCOPE")
                need(client.call("POST", "/api/research/configure", configure)[0] == 200,
                     "QA_SEARXNG_SELECT")
                need(client.call("POST", "/api/research/search", search, csrf=False)[0] == 403,
                     "QA_SEARXNG_CSRF")
                status, result = client.call("POST", "/api/research/search", search)
                need(status == 200 and result.get("provider") == "searxng-local"
                     and result.get("results") == [EXPECTED], "QA_SEARXNG_REAL_SEARCH")
                status, result = client.call("POST", "/api/research/search",
                                             {"query": "missing fixture", "confirm": True})
                need(status == 200 and result.get("results") == [], "QA_SEARXNG_EXACT_QUERY")
                need(repo.backup_snapshot() == baseline and sha(db) == before,
                     "QA_SEARXNG_NO_PERSISTENCE")
                service.withdraw_local_provider()
                need(client.call("POST", "/api/research/search", search)[0] == 403 and
                     client.call("POST", "/api/research/configure", configure)[0] == 403,
                     "QA_SEARXNG_WITHDRAW")
                need(proc.poll() is None, "QA_SEARXNG_UNEXPECTED_STOP")
                # Optional developer-only real PG fixture, while the exact
                # inherited listener/child and offline DB remain in custody.
                if owner_fixture is not None:
                    need(owner_fixture(port) is True,"QA_SEARXNG_PG_OWNER")
                    need(proc.poll() is None and sha(db)==before,"QA_SEARXNG_PG_CUSTODY")
            finally:
                if service is not None:
                    service.withdraw_local_provider()
                if client is not None:
                    client.server.stop()
                if proc.poll() is None:
                    proc.terminate()
                    try:
                        proc.wait(timeout=5)
                    except subprocess.TimeoutExpired:
                        proc.kill()
                        proc.wait(timeout=5)
                        raise RuntimeError("QA_SEARXNG_STOP_TIMEOUT")
            need(proc.returncode == -15, "QA_SEARXNG_STOP")
            # Fresh cache: upstream attempts ClearURL fetching even with
            # the tracker plugin disabled. Treat this as a qualification
            # hazard, not as an offline success without the kernel guard.
            diagnostic = log.read_bytes()
            need(len(diagnostic) <= 65536 and
                 b"TRACKER_PATTERNS: failed fetching ClearURL rule lists" in diagnostic,
                 "QA_SEARXNG_STARTUP_EGRESS_EVIDENCE")
        need(sha(db) == before, "QA_SEARXNG_SOURCE_CHANGED")
        pin(upstream)
        evidence = {"schema": "nova10.searxng-fixed-daemon.qa.v1",
                    "nova10_base_commit": checkout, "upstream_commit": UPSTREAM_HEAD,
                    "upstream_tree": UPSTREAM_TREE, "lock_sha256": sha(LOCK),
                    "guest_sha256": sha(GUEST), "harness_sha256": sha(Path(__file__)),
                    "dependency_count": count,
                    "fixture_sha256": before, "actual_upstream_http": "PASS",
                    "paired_http": "PASS", "exact_turkish_query": "PASS",
                    "seccomp_new_socket_connect_denial": "PASS",
                    "only_offline_sqlite_engine": "PASS",
                    "explicit_selection_and_csrf": "PASS", "no_persistence": "PASS",
                    "withdraw_and_stop": "PASS", "qa_only": True,
                    "external_search": "NOT_RUN", "startup_network_attempts": "BLOCKED", "native_owner": "PG_DURABLE_FIXTURE_PASS" if owner_fixture is not None else "NOT_RUN",
                    "windows_portable": "NOT_RUN", "product_authority": False,
                    "release_authorized": False}
    with receipt.open("x", encoding="utf-8") as f:
        json.dump(evidence, f, indent=2, sort_keys=True)
    print("QA_SEARXNG_REAL_OFFLINE_DAEMON_PASS")


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--upstream", type=Path, required=True)
    p.add_argument("--receipt", type=Path, required=True)
    a = p.parse_args()
    verify(a.upstream.resolve(strict=True), a.receipt.resolve())
