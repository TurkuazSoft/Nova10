# Dosya Yolu: REPO_ROOT/tools/verify_pdf_runtime_candidate.py
# Amac: Sabit resmî PDF bağımlılıklarının Windows portable aday kabulü.
# Modul - Python QA | BURAK DEV STANDARD
"""Exact vendor artifact proof; does not execute a Windows binary on Linux."""
import json
import os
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
        print("PDF_RUNTIME_CANDIDATE_QA",json.dumps({
            **receipt,"source":source,"status":"PASS","native_execution":"NOT_RUN",
            "product_admission":"NOT_RUN"},sort_keys=True))


if __name__=="__main__":
    run()
