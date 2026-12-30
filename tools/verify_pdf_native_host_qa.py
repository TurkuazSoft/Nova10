# Dosya Yolu: REPO_ROOT/tools/verify_pdf_native_host_qa.py
# Amac: Sabit portable runtime ile gercek native Rust PDF host aday kabulü.
# Modul - Python QA | BURAK DEV STANDARD
"""Native Windows synthetic document proof, no user PDF or admission route."""
import json
import os
from pathlib import Path
import platform
import re
import subprocess
import tempfile

from services.pdf_document_contract import verify_pdf_receipt, find_exact_oem
from tools import build_pdf_runtime as runtime
from tools import windows_qa_package as qa
from tools.verify_pdf_text_qa import fetch_wheel,pdf_fixture
from tools.verify_pdf_runtime_candidate import EXPECTED_MANIFEST,EXPECTED_INVENTORY

ROOT=Path(__file__).resolve().parents[1]


def run():
    runtime.require(platform.system()=="Windows" and platform.machine().upper() in ("AMD64","X86_64"),
                    "PDF_NATIVE_HOST_QA_PLATFORM")
    sha=subprocess.check_output(["git","rev-parse","HEAD"],cwd=ROOT,text=True).strip()
    runtime.require(os.environ.get("GITHUB_ACTIONS")=="true"
                    and os.environ.get("GITHUB_REPOSITORY")=="TurkuazSoft/Nova10"
                    and os.environ.get("EXPECTED_PDF_SOURCE")==sha
                    and not subprocess.check_output(["git","status","--porcelain","-z"],cwd=ROOT),
                    "PDF_NATIVE_HOST_QA_SOURCE")
    with tempfile.TemporaryDirectory(prefix="nova10-pdf-host-qa-") as tmp:
        p=Path(tmp).resolve()
        row=qa.pinned_inputs(ROOT/"scripts/windows-qa-inputs.json")["cpython"]
        cpython=qa.obtain_inputs({"cpython":row},p/"inputs")["cpython"]
        wheel=p/"pypdf.whl"
        wheel.write_bytes(fetch_wheel())
        worker=p/"worker.py"
        worker.write_bytes(subprocess.check_output(
            ["git","cat-file","blob","HEAD:tools/pdf_qa/pdf_text_worker.py"],cwd=ROOT))
        receipt=runtime.build(cpython,wheel,worker,p/"pdf")
        runtime.require(receipt["manifest_sha256"]==EXPECTED_MANIFEST
                        and receipt["inventory_sha256"]==EXPECTED_INVENTORY,"PDF_NATIVE_HOST_QA_PIN")
        sample=pdf_fixture(["OEM 9807289880","OEM 1610428480",None])
        blank=pdf_fixture([None])
        (p/"catalog.pdf").write_bytes(sample)
        (p/"blank.pdf").write_bytes(blank)
        env=dict(os.environ,NOVA10_PDF_HOST_QA="fixed-only",NOVA10_PDF_HOST_QA_ROOT=str(p))
        result=subprocess.run(["cargo","test","--locked","-p","nova10-runtime","--features","pdf-native-qa",
                               "--test","pdf_native_host","--","--ignored","--exact","exact_runtime_pdf_native_host","--nocapture"],
                              cwd=ROOT,env=env,capture_output=True,timeout=240)
        if result.returncode:
            evidence=(result.stdout+result.stderr).decode("utf-8",errors="replace")
            print("PDF_NATIVE_HOST_FIXED_FAIL",result.returncode,
                  "rust_codes",sorted(set(re.findall(r"error\[E[0-9]{4}\]",evidence))),
                  "test_lines",sorted(set(re.findall(r"pdf_native_host\.rs:[0-9]+:[0-9]+",evidence))),
                  "host_codes",sorted(set(re.findall(r"fixed native PDF: ([A-Z][A-Za-z]+)",evidence))))
            raise RuntimeError("PDF_NATIVE_HOST_QA_FAILURE")
        runtime.require(b"PDF_NATIVE_HOST_FIXED_PASS" in result.stdout,"PDF_NATIVE_HOST_QA_MARKER")
        catalog=verify_pdf_receipt(sample,(p/"catalog.json").read_bytes())
        empty=verify_pdf_receipt(blank,(p/"blank.json").read_bytes())
        runtime.require(catalog.status=="partial_text" and catalog.text_pages==2
                        and find_exact_oem(catalog,"9807289880")[0].page==1
                        and find_exact_oem(catalog,"1610428480")[0].page==2
                        and not find_exact_oem(catalog,"07289880")
                        and empty.status=="no_extractable_text" and empty.text_pages==0,"PDF_NATIVE_HOST_QA_RECEIPT")
        runtime.verify(p/"pdf",EXPECTED_MANIFEST)
        print("PDF_NATIVE_HOST_QA",json.dumps({"source":sha,"status":"PASS",
              "manifest_sha256":EXPECTED_MANIFEST,"catalog_pages":3,"text_pages":2,
              "blank_no_ocr":True,"malformed_rejected":True,"invalid_rejected":True,
              "pre_cancel_refused":True,"mid_parse_cancel":"NOT_RUN",
              "user_pdf":"NOT_RUN","product_authority":False},sort_keys=True))


if __name__=="__main__":
    run()
