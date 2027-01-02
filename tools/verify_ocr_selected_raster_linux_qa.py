# Dosya Yolu: REPO_ROOT/tools/verify_ocr_selected_raster_linux_qa.py
# Amac: Gercek sabit cok sayfali PDFium -> OCR ve release gate QA.
# Modul - Python QA | BURAK DEV STANDARD
"""Developer-only synthetic Linux proof; not user-file custody or product authority."""
import argparse
import hashlib
import importlib.metadata
import json
import os
from pathlib import Path
import selectors
import subprocess
import sys
import time

from services import ocr_raster_contract as contract
from services.ocr_preview_contract import digest
from tools.test_ocr_raster_selection import mixed_pdf

ROOT = Path(__file__).resolve().parents[1]
LIB_SHA = "4c90e31276e9a7121ebe4c2a36b24d24cc18fea30ea1012e42e4e07ba138a2b0"
ENGINE_SHA = "74b76a5b994adcc18be362bf64ed5118082b2401d5d9a35242e92fc4c62e2b4b"
MODELS = {"eng":"7d4322bd2a7749724879683fc3912cb542f19906c83bcc1a52132556427170b2",
          "tur":"7393381111e1152420fc4092cb44eef4237580d21b92bf30d7d221aad192c6b7"}
# Reuse previously accepted fixed offline kernel probes in a developer-only
# guest. No runtime dependency between OCR and the search provider.
LAUNCH = """
import resource,sys,runpy
sys.path.insert(0,sys.argv[1])
sys.path.insert(0,sys.argv[1]+'/tools/searxng-qa')
sys.path.insert(0,sys.argv[1]+'/tools/ocr-qa')
from tools.searxng_fixed_daemon_guest import deny_new_connections
from fixed_stdio_guest import deny_exec
resource.setrlimit(resource.RLIMIT_AS,(256*1024**2,256*1024**2))
resource.setrlimit(resource.RLIMIT_CPU,(15,15))
deny_new_connections()
deny_exec()
sys.argv=[sys.argv[1]+'/tools/ocr-qa/selected_raster_guest.py']
runpy.run_path(sys.argv[0],run_name='__main__')
"""


def need(condition, code):
    if not condition:
        raise RuntimeError(code)


def read_bytes(pipe, cap, deadline, *, exact=False):
    data = bytearray()
    with selectors.DefaultSelector() as selector:
        selector.register(pipe, selectors.EVENT_READ)
        while True:
            left = deadline-time.monotonic()
            need(left > 0 and selector.select(left),"RASTER_QA_DEADLINE")
            amount = min(65536, cap-len(data)) if exact else min(65536, cap+1-len(data))
            if amount == 0:
                break
            chunk=os.read(pipe.fileno(),amount)
            if not chunk:
                break
            data.extend(chunk)
            need(len(data)<=cap,"RASTER_QA_OUTPUT_LIMIT")
            if exact and len(data)==cap:
                break
        need(not exact or len(data)==cap,"RASTER_QA_FRAME")
    return bytes(data)


def write_bytes(pipe, raw, deadline):
    fd=pipe.fileno()
    os.set_blocking(fd,False)
    view=memoryview(raw)
    with selectors.DefaultSelector() as selector:
        selector.register(pipe,selectors.EVENT_WRITE)
        while view:
            left=deadline-time.monotonic()
            need(left>0 and selector.select(left),"RASTER_QA_INPUT_DEADLINE")
            try:
                written=os.write(fd,view[:65536])
            except BlockingIOError:
                continue
            need(written>0,"RASTER_QA_INPUT")
            view=view[written:]


def attempt(frame, selection, release):
    # Host owns both pipes and the exact request bytes. No source path or
    # caller command reaches the renderer. Only fixed fixture in this proof.
    proc=subprocess.Popen([sys.executable,"-I","-B","-c",LAUNCH,str(ROOT)],
                          stdin=subprocess.PIPE,stdout=subprocess.PIPE,stderr=subprocess.PIPE,
                          cwd=ROOT,env={"PATH":"/usr/bin:/bin","LANG":"C.UTF-8"})
    deadline=time.monotonic()+25
    try:
        write_bytes(proc.stdin,frame,deadline)
        header=read_bytes(proc.stdout,contract.READY.size,deadline,exact=True)
        ready=contract.verify_ready(selection,header)
        with selectors.DefaultSelector() as selector:
            selector.register(proc.stdout,selectors.EVENT_READ)
            need(not selector.select(0.2) and proc.poll() is None,"RASTER_QA_EARLY_IMAGE")
        write_bytes(proc.stdin,release,deadline);proc.stdin.close()
        raw=read_bytes(proc.stdout,contract.MAX_IMAGE,deadline)
        err=read_bytes(proc.stderr,4096,deadline)
        status=proc.wait(timeout=max(0.1,deadline-time.monotonic()))
        if release==b"G":
            need(status==0 and not err,"RASTER_QA_RELEASE")
            contract.verify_raster(ready,raw)
        else:
            need(status==64 and raw==b"" and err.strip()==b"QA_SELECTED_RASTER_REJECTED",
                 "RASTER_QA_CANCEL")
        return ready,raw
    finally:
        if proc.poll() is None:
            proc.kill();proc.wait(timeout=5)
        for pipe in (proc.stdin,proc.stdout,proc.stderr):
            pipe.close()


def sha_file(path):
    with path.open("rb") as stream:
        return hashlib.file_digest(stream,"sha256").hexdigest()


def main(models, receipt):
    need(sys.platform=="linux" and importlib.metadata.version("pypdfium2")=="5.16.1"
         and importlib.metadata.version("pypdf")=="7.4.2","RASTER_QA_ENV")
    import pypdfium2_raw
    lib=Path(pypdfium2_raw.__file__).parent/"libpdfium.so"
    engine=Path("/usr/bin/tesseract")
    need(sha_file(lib)==LIB_SHA and sha_file(engine)==ENGINE_SHA
         and all(sha_file(models/(lang+".traineddata"))==sha for lang,sha in MODELS.items()),
         "RASTER_QA_NATIVE_PIN")
    data=mixed_pdf()
    source_sha=digest(data)
    selection,frame=contract.request_frame(data,source_sha,2)
    cancelled,_=attempt(frame,selection,b"C")
    ready,png=attempt(frame,selection,b"G")
    need(cancelled==ready and ready.page_count==3 and ready.dpi==200,"RASTER_QA_STABILITY")
    # Distinct fixed local OCR process. No product filesystem/network
    # custody is claimed for the selected-page chain on Linux.
    result=subprocess.run([str(engine),"stdin","stdout","--tessdata-dir",str(models),
                           "-l","tur+eng","--psm","6"],input=png,capture_output=True,
                          timeout=25,env={"PATH":"/usr/bin:/bin","LANG":"C.UTF-8","OMP_THREAD_LIMIT":"1"})
    need(result.returncode==0 and len(result.stdout)<=8192,"RASTER_QA_OCR")
    text=result.stdout.decode("utf-8")
    need(digest(result.stdout)=="94f5fc5b21f72e74482bef3b879dce7953022635552f2b736292e410adbd470f"
         and text.splitlines()==["OEM 9807289880","Türkçe: Ön kapı sağ çıtası",
                                 "İngilizce: FRONT RIGHT DOOR TRIM"], "RASTER_QA_OCR_CONTENT")
    wire=json.dumps({"schema":"nova10.ocr-preview.v1","source_sha256":digest(png),
                     "engine_sha256":ENGINE_SHA,"width":ready.png.width,"height":ready.png.height,
                     "text":text}).encode()
    preview=contract.verify_raster_preview(ready,png,wire,ENGINE_SHA,LIB_SHA)
    need(preview["page"]==2 and preview["source_sha256"]==source_sha
         and not preview["verified"] and not preview["persisted"]
         and digest(data)==source_sha,"RASTER_QA_PROVENANCE")
    value={"schema":"nova10.ocr-selected-raster-linux-qa.v1","source_sha256":source_sha,
           "page":preview["page"],"page_count":ready.page_count,"dpi":ready.dpi,
           "png_sha256":ready.png.sha256,"png_size":ready.size,
           "dimensions":[ready.png.width,ready.png.height],"renderer_sha256":LIB_SHA,
           "engine_sha256":ENGINE_SHA,"text_sha256":preview["text_sha256"],"models":MODELS,
           "native_pdfium":"PASS","socket_connect_exec_denial":"PASS",
           "pre_release_image_absent":"PASS","cancel_without_image":"PASS","fixed_ocr":"PASS",
           "source_unchanged":True,"native_windows":"NOT_RUN","product_authority":False,
           "persisted":False}
    raw=(json.dumps(value,sort_keys=True,separators=(",",":"))+"\n").encode()
    with receipt.open("xb") as f:f.write(raw)
    print(raw.decode().strip())


if __name__=="__main__":
    parser=argparse.ArgumentParser()
    parser.add_argument("--tessdata",required=True,type=Path)
    parser.add_argument("--receipt",required=True,type=Path)
    args=parser.parse_args()
    main(args.tessdata.resolve(),args.receipt.resolve())
