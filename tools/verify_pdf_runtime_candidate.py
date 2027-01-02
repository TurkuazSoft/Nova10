# Dosya Yolu: REPO_ROOT/tools/verify_pdf_runtime_candidate.py
# Amac: Sabit resmî PDF bağımlılıklarının Windows portable aday kabulü.
# Modul - Python QA | BURAK DEV STANDARD
"""Exact vendor artifact proof; does not execute a Windows binary on Linux."""
import json
import os
import re
from pathlib import Path
import subprocess
import tempfile

from tools import build_pdf_runtime as runtime
from tools import windows_qa_package as qa
from tools.verify_pdf_text_qa import fetch_wheel

ROOT=Path(__file__).resolve().parents[1]
EXPECTED_MANIFEST="6dd3734cd81b4af6731fc3f6f97e0c6540c56faa3667468bbe30b93d92eee1d6"
EXPECTED_INVENTORY="76afe2153ab34ff203d0ef8d730baa27578a07a0c080f3df5d03533ae3bb9b5f"


def run():
    source=subprocess.check_output(["git","rev-parse","HEAD"],cwd=ROOT,text=True).strip()
    if os.environ.get("GITHUB_ACTIONS")=="true":
        runtime.require(os.environ.get("GITHUB_REPOSITORY")=="TurkuazSoft/Nova10"
                        and os.environ.get("EXPECTED_PDF_SOURCE")==source
                        and not subprocess.check_output(["git","status","--porcelain","-z"],cwd=ROOT),
                        "PDF_RUNTIME_QA_SOURCE")
    with tempfile.TemporaryDirectory(prefix="nova10-pdf-runtime-qa-") as tmp:
        p=Path(tmp).resolve()
        row=qa.pinned_inputs(ROOT/"scripts/windows-qa-inputs.json")["cpython"]
        runtime.require(row["sha256"]==runtime.CPYTHON_SHA and row["size"]==runtime.CPYTHON_SIZE,
                        "PDF_RUNTIME_QA_PIN")
        cpython=qa.obtain_inputs({"cpython":row},p/"inputs")["cpython"]
        wheel=p/"pypdf.whl"
        wheel.write_bytes(fetch_wheel())
        # Use the Git blob, not a possibly CRLF-converted Windows checkout.
        worker=p/"worker.py"
        worker.write_bytes(subprocess.check_output(
            ["git","cat-file","blob","HEAD:tools/pdf_qa/pdf_text_worker.py"],cwd=ROOT))
        receipt=runtime.build(cpython,wheel,worker,p/"pdf")
        runtime.require(receipt["manifest_sha256"]==EXPECTED_MANIFEST
                        and receipt["inventory_sha256"]==EXPECTED_INVENTORY
                        and receipt["file_count"]==41,"PDF_RUNTIME_QA_EXPECTED")
        runtime.verify(p/"pdf",EXPECTED_MANIFEST)
        env=dict(os.environ,NOVA10_PDF_RUNTIME_PIN_QA="fixed-only",NOVA10_PDF_RUNTIME_PIN_ROOT=str(p/"pdf"))
        checked=subprocess.run(["cargo","test","--locked","-p","nova10-runtime","--features","pdf-native-qa",
                                "--lib","--","--ignored","--exact","pdf_native::tests::exact_published_runtime","--nocapture"],
                               cwd=ROOT,env=env,capture_output=True,timeout=180)
        if checked.returncode!=0:
            evidence=(checked.stdout+checked.stderr).decode("utf-8",errors="replace")
            print("PDF_RUNTIME_RUST_PIN_FAIL",checked.returncode,
                  "rust_codes",sorted(set(re.findall(r"error\[E[0-9]{4}\]",evidence))),
                  "test_lines",sorted(set(re.findall(r"pdf_native\.rs:[0-9]+:[0-9]+",evidence))))
        runtime.require(checked.returncode==0 and b"PDF_RUNTIME_RUST_PIN_PASS" in checked.stdout,
                        "PDF_RUNTIME_RUST_PIN_QA")
        print("PDF_RUNTIME_CANDIDATE_QA",json.dumps({
            **receipt,"source":source,"status":"PASS","rust_exact_pin":"PASS","native_execution":"NOT_RUN",
            "product_admission":"NOT_RUN"},sort_keys=True))


if __name__=="__main__":
    run()
