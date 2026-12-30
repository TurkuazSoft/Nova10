# Dosya Yolu: REPO_ROOT/tools/verify_pdf_linux_cage.py
# Amac: Linux sabit sentetik PDF ve gerçek kernel sınırları aday testi.
# Modul - Python QA | BURAK DEV STANDARD
"""No user documents, no product permission. Explicit native CI only."""
import ctypes
import json
import os
from pathlib import Path
import platform
import re
import subprocess
import sys
import tempfile

from tools.verify_pdf_text_qa import fetch_wheel,validate_wheel,pdf_fixture,digest,require

ROOT=Path(__file__).resolve().parents[1]
EXPECTED="f2c5aadf2b53ee2a80758bc79982eaf4bc3b7b43340dfefded425103d205172b"


def run():
    require(sys.platform=="linux" and platform.machine()=="x86_64" and os.geteuid()!=0,
            "PDF_NATIVE_QA_PLATFORM")
    sha=subprocess.check_output(["git","rev-parse","HEAD"],cwd=ROOT,text=True).strip()
    require(os.environ.get("GITHUB_ACTIONS")=="true" and os.environ.get("GITHUB_REPOSITORY")=="TurkuazSoft/Nova10"
            and os.environ.get("EXPECTED_PDF_SOURCE")==sha,"PDF_NATIVE_QA_EXACT_SOURCE")
    require(not subprocess.check_output(["git","status","--porcelain","-z"],cwd=ROOT),"PDF_NATIVE_QA_DIRTY")
    libc=ctypes.CDLL(None,use_errno=True)
    abi=libc.syscall(444,0,0,1)
    # This test is a required native gate; unsupported ABI is not a PASS.
    require(abi>=4,"PDF_NATIVE_QA_LANDLOCK_NOT_RUN")
    with tempfile.TemporaryDirectory(prefix="nova10-pdf-native-") as tmp:
        root=Path(tmp); runtime=root/"runtime";runtime.mkdir()
        wheel=fetch_wheel();license_sha=validate_wheel(wheel)
        (runtime/"pypdf.whl").write_bytes(wheel)
        for name in ("pdf_text_worker.py","pdf_linux_guest.py"):
            (runtime/name).write_bytes((ROOT/"tools/pdf_qa"/name).read_bytes())
        (runtime/"outside.txt").write_bytes(b"synthetic host sentinel")
        sample=pdf_fixture(["OEM 9807289880","OEM 1610428480",None])
        require(digest(sample)==EXPECTED,"PDF_NATIVE_QA_FIXTURE")
        (root/"fixture.pdf").write_bytes(sample)
        before={p.name:digest(p.read_bytes()) for p in runtime.iterdir()}
        result=subprocess.run([sys.executable,"-I","-B",str(runtime/"pdf_linux_guest.py")],
                              input=sample,cwd=runtime,env={},stdout=subprocess.PIPE,
                              stderr=subprocess.PIPE,timeout=20,check=False)
        if result.returncode!=0:
            print("PDF_NATIVE_LINUX_QA_FAILED",result.returncode)
            raise RuntimeError("PDF_NATIVE_QA_CUSTODY")
        if result.stderr:
            # This process only sees a fixed synthetic fixture. Report bounded
            # diagnostic categories/lines, never host paths or PDF content.
            diagnostic=result.stderr[:4096].decode("utf-8",errors="replace")
            safe=[]
            for line in diagnostic.splitlines()[:12]:
                line=re.sub(r'(?:"[^"]*"|/[^\s,:]+)', "<redacted>", line)
                if re.search(r"Warning|Error|Exception ignored|Traceback|Errno|syscall|denied|seccomp|fatal",line,re.I):
                    safe.append(line[:200])
            print("PDF_NATIVE_LINUX_QA_STDERR",json.dumps(
                {"bytes":len(result.stderr),"stdout_bytes":len(result.stdout),"categories":safe},ensure_ascii=True))
        require(not result.stderr and 0<len(result.stdout)<=4*1024*1024,"PDF_NATIVE_QA_FRAME")
        expected={"schema":"nova10.pdf-native-linux-qa.v1","source_sha256":EXPECTED,
                  "pages":3,"text_pages":2,"ocr":False,"readonly":True,"outside_denied":True,
                  "socket_denied":True,"descendant_denied":True,"landlock_abi":abi,"product_authority":False}
        require(json.loads(result.stdout)==expected,"PDF_NATIVE_QA_RECEIPT")
        require({p.name:digest(p.read_bytes()) for p in runtime.iterdir()}==before
                and (root/"fixture.pdf").read_bytes()==sample,"PDF_NATIVE_QA_MUTATION")
    print("PDF_NATIVE_LINUX_QA",json.dumps({"source":sha,"status":"PASS","receipt":expected,
                                         "license_sha256":license_sha,"user_pdf":"NOT_RUN"},sort_keys=True))


if __name__=="__main__":
    run()
