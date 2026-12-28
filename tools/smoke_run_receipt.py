# Dosya Yolu: REPO_ROOT/tools/smoke_run_receipt.py
# Amac: Gercek smoke kosulari icin on kontrol ve degismez kanit
# Modul - Python Test Tool
# Version: 0.1.0
# Aciklama: BURAK-TEST-001/002; yalniz test araci, urun runner'i degil
# Bagimli Oldugu Katman: Test | Documentation

from contextlib import contextmanager
from datetime import datetime, timezone
import hashlib
from importlib import metadata
import json
import os
from pathlib import Path
import platform
import re
import shutil
import socket
import sqlite3
import subprocess
import sys
import tempfile
import time
import traceback
from uuid import uuid4

from tools.webui_assets import load_webui_assets

REPO = "https://github.com/TurkuazSoft/Nova10"
GATES = ("nova10.smoke.memory", "nova10.smoke.memory-enrollment")


class PreflightError(RuntimeError):
    pass


def file_sha256(path):
    digest = hashlib.sha256()
    with path.open("rb") as stream:
        for chunk in iter(lambda: stream.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def check_digest(observed, expected, code):
    if expected is not None and (re.fullmatch(r"[0-9a-f]{64}", expected) is None
                                 or observed != expected):
        raise PreflightError(code)


def check_port(port):
    try:
        with socket.socket() as probe:
            # Same Linux restart semantics as the real loopback server.
            probe.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
            probe.bind(("127.0.0.1", port))
    except OSError:
        raise PreflightError("NOVA10_QA_PORT_UNAVAILABLE") from None


def new_run_directory(base: Path):
    if not base.is_absolute() or base.resolve() != base:
        raise PreflightError("NOVA10_QA_REPORT_PATH_INVALID")
    base.mkdir(mode=0o700, parents=True, exist_ok=True)
    if base.resolve() != base or not base.is_dir():
        raise PreflightError("NOVA10_QA_REPORT_PATH_INVALID")
    run_id = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%SZ") + "-" + uuid4().hex
    directory = base / run_id
    directory.mkdir(mode=0o700)  # exclusive; no reuse or overwrite
    return directory


def utc_now():
    return datetime.now(timezone.utc).isoformat()


def git_bytes(root, *args):
    try:
        result = subprocess.run(["git", *args], cwd=root, stdout=subprocess.PIPE,
                                stderr=subprocess.DEVNULL, timeout=15, check=True)
    except (OSError, subprocess.SubprocessError):
        raise PreflightError("NOVA10_QA_GIT_UNAVAILABLE") from None
    return result.stdout


# @dev-id NOVA10-TEST-RECEIPT-001
# @purpose Capture exact input identity and immutable sanitized smoke-run evidence.
# @contract Missing prerequisites are NOT_RUN; a dirty/unpinned result never serves
# as clean candidate evidence. No retry, secret output, or production mutation.
class SmokeRunReceipt:
    def __init__(self, root, report_base, *, expected_head=None, expected_chromium_sha256=None):
        self.root = root
        self.directory = new_run_directory(report_base)
        self.path = self.directory / "receipt.json"
        self.started = time.monotonic()
        self.record = {
            "schema_version": 1, "run_id": self.directory.name,
            "started_utc": utc_now(), "repository": REPO,
            "expected_head": expected_head or "UNKNOWN",
            "expected_chromium_sha256": expected_chromium_sha256 or "UNKNOWN",
            "command": "python -B -m tools.verify_memory_browser_smoke --chromium <trusted executable>",
            "scenario": "isolated memory browser / synthetic Windows account; no actual Windows or model",
            "platform": {"os": platform.system(), "architecture": platform.machine(),
                         "python": platform.python_version(), "sqlite": sqlite3.sqlite_version},
            "artifact_delivery": "NOT_APPLICABLE", "source_state": "UNKNOWN",
            "source_and_browser_pin_verified": False,
            "preflight": "NOT_RUN",
            "gates": {gate: {"status": "NOT_RUN"} for gate in GATES},
            "retry_count": 0,
        }
        self.expected_head = expected_head
        self.expected_chromium = expected_chromium_sha256
        self.stage = "preflight.start"

    def preflight(self, chromium):
        self.stage = "preflight.platform"
        if not sys.platform.startswith("linux"):
            raise PreflightError("NOVA10_QA_LINUX_REQUIRED")
        self.stage = "preflight.repository"
        remote = git_bytes(self.root, "remote", "get-url", "origin").decode("utf-8").strip()
        if remote not in (REPO, REPO + ".git", "git@github.com:TurkuazSoft/Nova10.git"):
            raise PreflightError("NOVA10_QA_REPOSITORY_MISMATCH")
        head, tree = git_bytes(self.root, "rev-parse", "HEAD", "HEAD^{tree}").decode("ascii").split()
        dirty = bool(git_bytes(self.root, "status", "--porcelain", "-z"))
        self.record.update(source_commit=head, source_tree=tree,
                           source_state="DIRTY" if dirty else "CLEAN")
        if self.expected_head is not None and (not re.fullmatch(r"[0-9a-f]{40}", self.expected_head)
                                                or self.expected_head != head or dirty):
            raise PreflightError("NOVA10_QA_CANDIDATE_MISMATCH")
        self.stage = "preflight.locks"
        inputs = ("Cargo.lock", "webui/package-lock.json", "requirements.txt",
                  "tools/test-registry.json", "tools/verify_memory_browser_smoke.py",
                  "tools/test_local_memory_enrollment.py", "tools/test_web_workspace.py",
                  "tools/smoke_run_receipt.py", "tools/test_smoke_run_receipt.py")
        try:
            self.record["input_sha256"] = {name:file_sha256(self.root/name) for name in inputs}
            self.record["platform"]["playwright"] = metadata.version("playwright")
            self.record["platform"]["pyyaml"] = metadata.version("PyYAML")
            self.record["platform"]["psutil"] = metadata.version("psutil")
        except (OSError, metadata.PackageNotFoundError):
            raise PreflightError("NOVA10_QA_INPUT_MISSING") from None
        self.stage = "preflight.artifact"
        try:
            if not chromium.is_file() or not os.access(chromium, os.X_OK):
                raise OSError()
            if (chromium.name == "chrome-headless-shell"
                    and not (chromium.parent / "v8_context_snapshot.bin").is_file()):
                raise OSError()
            observed = file_sha256(chromium)
            self.record["chromium_sha256"] = observed
            check_digest(observed, self.expected_chromium, "NOVA10_QA_CHROMIUM_MISMATCH")
            assets = load_webui_assets(self.root / "webui/dist")
            self.record["loaded_asset_sha256"] = {
                path:hashlib.sha256(payload).hexdigest() for path, (_,payload) in sorted(assets.items())}
        except (OSError, ValueError):
            raise PreflightError("NOVA10_QA_ASSET_OR_BROWSER_MISSING") from None
        self.stage = "preflight.instance"
        if min(shutil.disk_usage(self.root).free, shutil.disk_usage(tempfile.gettempdir()).free) < 64 * 1024 * 1024:
            raise PreflightError("NOVA10_QA_DISK_UNAVAILABLE")
        check_port(8766)
        self.record["source_and_browser_pin_verified"] = bool(self.expected_head and self.expected_chromium and not dirty)
        self.record["preflight"] = "PASS"
        self.stage = "ready"

    def step(self, name):
        if self.stage not in GATES or re.fullmatch(r"[a-z0-9.-]{1,80}",name) is None:
            raise RuntimeError("NOVA10_QA_STEP_INVALID")
        result=self.record["gates"][self.stage]
        if result["status"] != "IN_PROGRESS":
            raise RuntimeError("NOVA10_QA_STEP_INVALID")
        if "current_step" in result:
            result.setdefault("completed_steps",[]).append(result["current_step"])
        result["current_step"]=name

    def verify_inputs_unchanged(self, chromium):
        self.stage = "postflight.inputs"
        head,tree = git_bytes(self.root,"rev-parse","HEAD","HEAD^{tree}").decode("ascii").split()
        dirty=bool(git_bytes(self.root,"status","--porcelain","-z"))
        assets=load_webui_assets(self.root/"webui/dist")
        if (head != self.record["source_commit"] or tree != self.record["source_tree"]
                or (dirty and self.record["source_state"] == "CLEAN")
                or file_sha256(chromium) != self.record["chromium_sha256"]
                or any(file_sha256(self.root/name) != expected
                       for name,expected in self.record["input_sha256"].items())
                or {path:hashlib.sha256(payload).hexdigest()
                    for path,(_,payload) in assets.items()} != self.record["loaded_asset_sha256"]):
            raise RuntimeError("NOVA10_QA_INPUT_CHANGED")

    @contextmanager
    def gate(self, gate, expected):
        if self.record["preflight"] != "PASS" or gate not in GATES:
            raise RuntimeError("NOVA10_QA_GATE_INVALID")
        result = self.record["gates"][gate]
        if result["status"] != "NOT_RUN":
            raise RuntimeError("NOVA10_QA_GATE_RETRY_DENIED")
        start = time.monotonic()
        self.stage = gate
        result.update(status="IN_PROGRESS", expected=expected)
        try:
            yield
        except BaseException as exc:
            # Do not print raw errors/logs (Playwright can include input/token
            # values). The stage and a fixed class are sufficient for a focused rerun.
            points=[]
            for frame in traceback.extract_tb(exc.__traceback__):
                path=Path(frame.filename)
                if path.name in ("verify_memory_browser_smoke.py","verify_browser_smoke.py",
                                 "verify_product_smoke.py"):
                    points.append({"file":path.name,"line":frame.lineno,"function":frame.name})
            result.update(status="FAIL", error_code="NOVA10_QA_GATE_FAILED",
                          failure_class="UNKNOWN", observed="assertion or runtime did not complete",
                          exception_class=type(exc).__name__, failure_points=points[-4:],
                          next_control="reproduce smallest failed gate with sanitized diagnostic")
            raise RuntimeError("NOVA10_QA_GATE_FAILED:" + gate) from None
        else:
            if "current_step" in result:
                result.setdefault("completed_steps",[]).append(result.pop("current_step"))
            result.update(status="PASS", observed="all gate assertions completed")
        finally:
            result["duration_seconds"] = round(time.monotonic()-start, 3)

    def finalize(self, status, *, error_code=None):
        self.record.update(status=status, exit_code={"PASS":0,"FAIL":1,"NOT_RUN":2}[status], finished_utc=utc_now(),
                           duration_seconds=round(time.monotonic()-self.started, 3))
        if error_code is not None:
            self.record.update(error_code=error_code, first_failed_stage=self.stage,
                               failure_class="preflight" if status=="NOT_RUN" else "UNKNOWN",
                               next_control="correct prerequisite" if status=="NOT_RUN"
                               else "inspect first failed gate; do not repeat blindly")
        if status == "PASS" and (self.record["preflight"] != "PASS" or
                any(gate["status"] != "PASS" for gate in self.record["gates"].values())):
            raise RuntimeError("NOVA10_QA_INCOMPLETE_PASS")
        # Each result belongs to one immutable run. Exclusive create prevents
        # stale evidence from being replaced even on caller retry.
        fd = os.open(self.path, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
        with os.fdopen(fd, "w", encoding="utf-8") as stream:
            json.dump(self.record, stream, indent=2, sort_keys=True)
            stream.write("\n")
        return self.path
