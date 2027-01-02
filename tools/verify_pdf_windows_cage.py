# Dosya Yolu: REPO_ROOT/tools/verify_pdf_windows_cage.py
# Amac: Windows x64 gerçek sabit PDF parser ve AppContainer/Job aday kabulü.
# Modul - Python QA | BURAK DEV STANDARD
"""Only a fixed generated PDF in a disposable, verified CPython stage."""
import hashlib
import json
import os
from pathlib import Path
import platform
import re
import subprocess
import tempfile

from tools.verify_pdf_text_qa import (fetch_wheel, validate_wheel, pdf_fixture, digest, require)
from tools.windows_qa_package import (pinned_inputs, obtain_inputs, extract_verified_zip)

ROOT = Path(__file__).resolve().parents[1]
EXPECTED = "f2c5aadf2b53ee2a80758bc79982eaf4bc3b7b43340dfefded425103d205172b"


def run():
    require(platform.system() == "Windows" and platform.machine().upper() in ("AMD64", "X86_64"),
            "PDF_NATIVE_QA_PLATFORM")
    sha = subprocess.check_output(["git", "rev-parse", "HEAD"], cwd=ROOT, text=True).strip()
    require(os.environ.get("GITHUB_ACTIONS")=="true" and os.environ.get("GITHUB_REPOSITORY")=="TurkuazSoft/Nova10"
            and os.environ.get("EXPECTED_PDF_SOURCE")==sha, "PDF_NATIVE_QA_EXACT_SOURCE")
    require(not subprocess.check_output(["git","status","--porcelain","-z"],cwd=ROOT),
            "PDF_NATIVE_QA_DIRTY")
    with tempfile.TemporaryDirectory(prefix="nova10-pdf-native-") as tmp:
        # Windows TEMP may be represented by an 8.3/redirected spelling;
        # resolve the newly owned directory, never relax package path validation.
        parent = Path(tmp).resolve(strict=True)
        require(parent.is_dir() and not parent.is_symlink(), "PDF_NATIVE_QA_STAGE")
        manifest = pinned_inputs(ROOT / "scripts/windows-qa-inputs.json")
        cpython = manifest["cpython"]
        require(cpython["version"] == "3.14.11", "PDF_NATIVE_QA_CPYTHON")
        archive = obtain_inputs({"cpython":cpython}, parent/"downloads")["cpython"]
        runtime = parent/"runtime"
        extract_verified_zip(archive, runtime)
        wheel = fetch_wheel()
        license_sha = validate_wheel(wheel)
        (runtime/"pypdf.whl").write_bytes(wheel)
        for file in ("pdf_text_worker.py","pdf_windows_guest.py"):
            (runtime/file).write_bytes((ROOT/"tools/pdf_qa"/file).read_bytes())
        (runtime/"outside.txt").write_bytes(b"synthetic host sentinel")
        # Deliberately no app, global site packages or other interpreters.
        (runtime/"python314._pth").write_bytes(b"python314.zip\n.\n")
        sample = pdf_fixture(["OEM 9807289880","OEM 1610428480",None])
        require(digest(sample)==EXPECTED,"PDF_NATIVE_QA_FIXTURE")
        (parent/"fixture.pdf").write_bytes(sample)
        lines = []
        for f in sorted(runtime.iterdir(),key=lambda p:p.name):
            require(f.is_file() and not f.is_symlink(),"PDF_NATIVE_QA_FLAT_RUNTIME")
            with f.open("rb") as stream:
                file_sha = hashlib.file_digest(stream, "sha256").hexdigest()
            lines.append(f"{file_sha}\t{f.name}")
        inventory = ("\n".join(lines)+"\n").encode("ascii")
        (parent/"inventory.tsv").write_bytes(inventory)
        env = dict(os.environ, NOVA10_PDF_NATIVE_QA="fixed-synthetic-only",
                   NOVA10_PDF_QA_ROOT=str(parent), NOVA10_PDF_INVENTORY_SHA=digest(inventory))
        result = subprocess.run(["cargo","test","--locked","-p","nova10-runtime","--test",
                                 "pdf_windows_custody","--","--ignored","--exact","fixed_pdf_native_custody","--nocapture"],
                                cwd=ROOT,env=env,timeout=240,check=False,capture_output=True)
        if result.returncode != 0:
            # No raw stdout/stderr from worker or path-containing tracebacks.
            # Fixed test assertion/compile category and trusted case identifier.
            evidence=(result.stdout+result.stderr).decode("utf-8",errors="replace")
            print("PDF_NATIVE_WINDOWS_QA_FAILED",result.returncode,
                  "rust_codes",sorted(set(re.findall(r"error\[E[0-9]{4}\]",evidence))),
                  "test_lines",sorted(set(re.findall(r"pdf_windows_custody\.rs:[0-9]+:[0-9]+",evidence))),
                  "child",re.findall(r"PDF_QA_CHILD_EXIT [^\r\n]{1,250}",evidence),
                  "stderr",re.findall(r'PDF_QA_STDERR bytes=[0-9]+ kind=(?:None|Some\("[a-z_]+"\))',evidence))
            raise RuntimeError("PDF_NATIVE_QA_CUSTODY")
        require(b"NOVA10_FIXED_PDF_WINDOWS_CUSTODY_PASS" in result.stdout,"PDF_NATIVE_QA_MARKER")
        # Report the classified fixed warning, not raw machine paths.
        diagnostics = re.findall(rb'PDF_QA_STDERR bytes=([0-9]+) kind=Some\("([a-z_]+)"\)',result.stdout)
        require(len(diagnostics)==1 and diagnostics[0][1] in
                (b"empty",b"pinned_executable_realpath_warning"),"PDF_NATIVE_QA_STDERR_CLASS")
        stderr_kind=diagnostics[0][1].decode("ascii")
        with (parent/"stdout").open("rb") as f:
            output = f.read(4*1024*1024+1)
        require(0<len(output)<=4*1024*1024, "PDF_NATIVE_QA_RESULT_SIZE")
        receipt = json.loads(output)
        require(receipt=={"schema":"nova10.pdf-native-windows-qa.v1","source_sha256":EXPECTED,
                          "pages":3,"text_pages":2,"ocr":False,"readonly":True,"outside_denied":True,
                          "socket_connect_denied":True,"descendant_denied":True,
                          "product_authority":False}, "PDF_NATIVE_QA_RECEIPT")
        print("PDF_NATIVE_WINDOWS_QA",json.dumps({"source":sha,"status":"PASS","receipt":receipt,
                "license_sha256":license_sha,"inventory_sha256":digest(inventory),
                "runtime_files":len(lines),"startup_stderr":stderr_kind,"user_pdf":"NOT_RUN"},sort_keys=True))


if __name__ == "__main__":
    run()
