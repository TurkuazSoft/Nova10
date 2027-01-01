# Dosya Yolu: REPO_ROOT/tools/verify_searxng_windows_probe.py
# Amac: Windows tam CPython girdi ve native event-loop preflight.
# Modul - Python QA | BURAK DEV STANDARD
"""Fixed developer-only CPython probe; no SearXNG or product admission."""
import json
import os
from pathlib import Path
import platform
import re
import subprocess
import tempfile
import sys

from tools.build_pdf_runtime import CPYTHON_SHA, CPYTHON_SIZE
from tools.windows_qa_package import pinned_inputs, obtain_inputs, extract_verified_zip, digest, plain

ROOT = Path(__file__).resolve().parents[1]
INVENTORY_SHA = "3d378697f44f27db7cce81c6efa39ef7f3a4dbd0117269f774e7ff6cbc4ee692"


def need(ok, code):
    if not ok:
        raise RuntimeError(code)


def unique_object(pairs):
    result = {}
    for key, value in pairs:
        need(key not in result, "SEARX_PROBE_RECEIPT_DUPLICATE")
        result[key] = value
    return result


def parsed_receipt(raw):
    need(len(raw) <= 4096, "SEARX_PROBE_RECEIPT_SIZE")
    lines = raw.decode("utf-8").splitlines()
    need(len(lines) == 2, "SEARX_PROBE_RECEIPT_FRAME")
    result = json.loads(lines[1], object_pairs_hook=unique_object)
    need(isinstance(result, dict), "SEARX_PROBE_RECEIPT_TYPE")
    status = result.get("eventloop")
    need(isinstance(status, str) and status in {"blocked_wsaeacces", "proactor_ready"}, "SEARX_PROBE_EVENTLOOP")
    before,after=result.get("loopback_before"),result.get("loopback_after")
    need(type(before) is str and type(after) is str
         and before in {"wsaeacces","timeout_observed"} and after in {"wsaeacces","timeout_observed"}
         and lines[0]=="SEARX_NATIVE_CONTROLS_OBSERVED "+before,"SEARX_PROBE_LOOPBACK_OBSERVATION")
    expected = {"schema": "nova10.searxng-windows-eventloop-qa.v2", "cpython": "3.14.11",
                "readonly": True, "outside_denied": True, "descendant_denied": True,
                "loopback_before":before,"loopback_after":after,
                "loopback_explicit_denial":before==after=="wsaeacces", "eventloop": status, "upstream_execution": "NOT_RUN",
                "product_authority": False}
    # JSON bool and numeric 0/1 must not be interchangeable.
    need(json.dumps(result, sort_keys=True) == json.dumps(expected, sort_keys=True), "SEARX_PROBE_RECEIPT")
    return result


def run():
    need(platform.system() == "Windows" and platform.machine().upper() in ("AMD64", "X86_64"),
         "SEARX_PROBE_PLATFORM")
    source = subprocess.check_output(["git", "rev-parse", "HEAD"], cwd=ROOT, text=True).strip()
    need(os.environ.get("GITHUB_ACTIONS") == "true" and
         os.environ.get("GITHUB_REPOSITORY") == "TurkuazSoft/Nova10" and
         os.environ.get("EXPECTED_SEARX_SOURCE") == source and
         not subprocess.check_output(["git", "status", "--porcelain", "--untracked-files=no"], cwd=ROOT),
         "SEARX_PROBE_SOURCE")
    with tempfile.TemporaryDirectory(prefix="n10-searx-probe-") as temp:
        parent = Path(temp).resolve()
        cpython = pinned_inputs(ROOT/"scripts/windows-qa-inputs.json")["cpython"]
        need(cpython["sha256"] == CPYTHON_SHA and cpython["size"] == CPYTHON_SIZE and
             cpython["version"] == "3.14.11", "SEARX_PROBE_CPYTHON_PIN")
        archive = obtain_inputs({"cpython": cpython}, parent/"downloads")["cpython"]
        runtime = parent/"runtime"
        extract_verified_zip(archive, runtime)
        guest = ROOT/"tools/searxng-qa/windows_eventloop_guest.py"
        (runtime/guest.name).write_bytes(guest.read_bytes())
        (runtime/"python314._pth").write_bytes(b"python314.zip\n.\n")
        (runtime/"outside.txt").write_bytes(b"synthetic host sentinel")
        (parent/"input").write_bytes(b"")
        lines = []
        for path in sorted(runtime.iterdir(), key=lambda p: p.name):
            need(path.is_file() and plain(path), "SEARX_PROBE_FLAT_RUNTIME")
            lines.append(f"{digest(path)}\t{path.name}")
        manifest = parent/"inventory.tsv"
        manifest.write_bytes(("\n".join(lines)+"\n").encode("ascii"))
        need(len(lines) == 39 and digest(manifest) == INVENTORY_SHA, "SEARX_PROBE_STAGE_PIN")
        env = dict(os.environ, NOVA10_SEARX_QA="fixed-eventloop-only",
                   NOVA10_SEARX_QA_ROOT=str(parent), NOVA10_SEARX_INVENTORY_SHA=digest(manifest),
                   NOVA10_SEARX_HOST_PYTHON=sys.executable,
                   NOVA10_SEARX_EXEMPTION_HELPER=str(ROOT/"tools/verify_searxng_windows_exemption.py"))
        result = subprocess.run(["cargo", "test", "--locked", "-p", "nova10-runtime", "--test",
                                 "pdf_windows_custody", "--", "--ignored", "--exact",
                                 "searxng_windows_probe::fixed_searxng_windows_eventloop", "--nocapture"],
                                cwd=ROOT, env=env, timeout=240, check=False, capture_output=True)
        evidence = (result.stdout+result.stderr).decode("utf-8", errors="replace")
        if result.returncode or "NOVA10_FIXED_SEARXNG_WINDOWS_CONTROLS_PASS" not in evidence:
            # Only fixed guest diagnostics; never print Python tracebacks or paths.
            err = parent/"stderr"
            out = parent/"stdout"
            guest_error = []
            if err.is_file() and plain(err) and err.stat().st_size <= 4096:
                guest_error = re.findall(rb"SEARX_(?:LOOPBACK|EVENT_LOOP)_UNEXPECTED win (?:None|[0-9]{1,5}) errno (?:None|[0-9]{1,5}) timeout [01]",
                                         err.read_bytes())
            entered = (out.is_file() and plain(out) and out.stat().st_size <= 4096 and
                       out.read_bytes().startswith(b"SEARX_NATIVE_CONTROLS_OBSERVED "))
            print("SEARX_WINDOWS_PROBE_FAILED", result.returncode, "controls_passed", entered,
                  "guest_diagnostics", [item.decode("ascii") for item in guest_error],
                  "rust_codes", sorted(set(re.findall(r"error\[E[0-9]{4}\]", evidence))),
                  "test_lines", sorted(set(re.findall(r"searxng_windows_probe\.rs:[0-9]+:[0-9]+", evidence))),
                  "diagnostics", re.findall(r"SEARX_NATIVE_(?:DEADLINE|EXIT|STDERR) [^\r\n]{1,150}", evidence))
            raise RuntimeError("SEARX_PROBE_NATIVE_CUSTODY")
        raw = (parent/"stdout").read_bytes()
        receipt = parsed_receipt(raw)
        need(evidence.count("SEARX_NATIVE_NO_LOOPBACK_EXEMPTION")==2,"SEARX_PROBE_EXEMPTION_RECEIPT")
        print("SEARX_WINDOWS_EVENTLOOP_QA", json.dumps({"source": source, "status": "diagnostic_completed",
              "loopback_qualification":"EXPLICIT_DENIAL" if receipt["loopback_explicit_denial"] else "TIMEOUT_NOT_QUALIFIED",
              "host_positive_before_after":True,"no_loopback_exemption_before_after":True,
              "runtime_files": len(lines), "inventory_sha256": digest(manifest), "guest_sha256": digest(guest),
              "cpython_archive_sha256": CPYTHON_SHA, "receipt": receipt}, sort_keys=True))


if __name__ == "__main__":
    run()
