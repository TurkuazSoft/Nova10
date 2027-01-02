# Dosya Yolu: REPO_ROOT/tools/verify_pdf_packaged_bridge.py
# Amac: Windows paketten sabit PDF byte transport ve iptal onay testi.
# Modul - Python QA | BURAK DEV STANDARD
"""Fixed generated documents only. No user data or WebUI admission."""
import argparse
import hashlib
import json
import os
from pathlib import Path
import queue
import re
import subprocess
import threading
from threading import Event

from services.pdf_document_contract import verify_pdf_receipt,find_exact_oem
from services.pdf_native_bridge import InstalledPdfCandidate,PdfBridgeError
from tools import build_pdf_runtime as runtime
from tools.verify_pdf_runtime_candidate import EXPECTED_MANIFEST,EXPECTED_INVENTORY
from tools.verify_pdf_text_qa import pdf_fixture

MAGIC=b"NOVA10_PDF_OWNER_V1\n"
LIMIT=4*1024*1024
READY=re.compile(rb"NOVA10_PDF_READY_V1 sha=([a-f0-9]{64})\r?\n")
RECEIPT=re.compile(rb"NOVA10_PDF_RECEIPT_V1 sha=([a-f0-9]{64}) length=([0-9]{1,7})\r?\n")


def packet(data):
    return MAGIC+hashlib.sha256(data).hexdigest().encode("ascii")+len(data).to_bytes(4,"big")+data


def verify_ready(raw,expected):
    m=READY.fullmatch(raw)
    runtime.require(m is not None and m[1]==expected,"QA_PDF_BRIDGE_READY")


def decode_receipt(source,raw,errors):
    expected=hashlib.sha256(source).hexdigest().encode("ascii")
    runtime.require(not errors and len(raw)<=LIMIT+256,"QA_PDF_BRIDGE_OUTPUT")
    end=raw.find(b"\n")
    runtime.require(0<end<256,"QA_PDF_BRIDGE_FRAME")
    m=RECEIPT.fullmatch(raw[:end+1])
    frame=raw[end+1:]
    runtime.require(m is not None and m[1]==expected and int(m[2])==len(frame)
                    and 0<len(frame)<=LIMIT,"QA_PDF_BRIDGE_FRAME")
    return verify_pdf_receipt(source,frame)


def read_in_thread(stream,read):
    result=queue.Queue(maxsize=1)
    def run():
        try:
            result.put((True,read(stream)))
        except (OSError,ValueError):
            result.put((False,b""))
    thread=threading.Thread(target=run,daemon=True)
    thread.start()
    return result,thread


def obtain(result,timeout):
    try: ok,value=result.get(timeout=timeout)
    except queue.Empty: raise RuntimeError("QA_PDF_BRIDGE_PIPE_TIMEOUT") from None
    runtime.require(ok,"QA_PDF_BRIDGE_PIPE")
    return value


def stop(proc):
    if proc.poll() is None:
        try:
            proc.stdin.close()
        except (OSError,ValueError):pass
        try:proc.wait(timeout=6)
        except subprocess.TimeoutExpired:
            proc.kill()
            proc.wait(timeout=6)


def exchange(exe,data,gate):
    # Fixed tiny fixtures (<4 KiB), no general user upload in this harness.
    runtime.require(len(data)<4096 and gate in (b"G",b"C"),"QA_PDF_BRIDGE_FIXTURE")
    proc=subprocess.Popen([str(exe),"--pdf-read-stdio-qa"],cwd=exe.parent,
                          stdin=subprocess.PIPE,stdout=subprocess.PIPE,stderr=subprocess.PIPE,
                          creationflags=subprocess.CREATE_NO_WINDOW)
    try:
        expected=hashlib.sha256(data).hexdigest().encode("ascii")
        stderr,err_thread=read_in_thread(proc.stderr,lambda s:s.read(4097))
        ready,ready_thread=read_in_thread(proc.stdout,lambda s:s.readline(256))
        proc.stdin.write(packet(data));proc.stdin.flush()
        verify_ready(obtain(ready,45),expected)
        ready_thread.join(timeout=2)
        proc.stdin.write(gate);proc.stdin.flush()
        out,out_thread=read_in_thread(proc.stdout,lambda s:s.read(LIMIT+257))
        try:code=proc.wait(timeout=60)
        except subprocess.TimeoutExpired:raise RuntimeError("QA_PDF_BRIDGE_NATIVE_TIMEOUT") from None
        raw=obtain(out,3);errors=obtain(stderr,3)
        out_thread.join(timeout=2);err_thread.join(timeout=2)
        if gate==b"C":
            runtime.require(code!=0 and raw==b"" and
                            errors.rstrip(b"\r\n")==b"NOVA10_PDF_BRIDGE_REFUSED CANCELLED",
                            "QA_PDF_BRIDGE_PRE_CANCEL")
            return None
        if code!=0:
            # Do not expose raw child output. The expected malformed test is
            # one known error code only.
            runtime.require(raw==b"" and errors.rstrip(b"\r\n")==
                            b"NOVA10_PDF_BRIDGE_REFUSED HOST_ParserRejected",
                            "QA_PDF_BRIDGE_NATIVE_REFUSED")
            return None
        return decode_receipt(data,raw,errors)
    finally:
        stop(proc)
        for stream in (proc.stdin,proc.stdout,proc.stderr):
            try:stream.close()
            except (OSError,ValueError):pass


def verify(root):
    runtime.require(os.name=="nt","QA_PDF_BRIDGE_PLATFORM")
    root=root.resolve(strict=True)
    exe=root/"nova10.exe"
    runtime.require(exe.is_file() and exe.resolve()==exe,"QA_PDF_BRIDGE_EXE")
    runtime.verify(root/"runtime/pdf",EXPECTED_MANIFEST)
    status=subprocess.run([str(exe),"--pdf-runtime-status-qa"],cwd=root,
                          input=b"",capture_output=True,timeout=50,creationflags=subprocess.CREATE_NO_WINDOW)
    expected=(f"NOVA10_PDF_RUNTIME_VERIFIED manifest={EXPECTED_MANIFEST} inventory={EXPECTED_INVENTORY} "
              "files=41 admission=false distribution_ready=false").encode("ascii")
    runtime.require(status.returncode==0 and not status.stderr and
                    status.stdout.rstrip(b"\r\n")==expected,"QA_PDF_BRIDGE_STATUS")
    source=pdf_fixture(["OEM 9807289880","OEM 1610428480",None])
    blank=pdf_fixture([None])
    catalog=exchange(exe,source,b"G")
    empty=exchange(exe,blank,b"G")
    runtime.require(catalog is not None and catalog.status=="partial_text" and catalog.text_pages==2
                    and find_exact_oem(catalog,"9807289880")[0].page==1
                    and find_exact_oem(catalog,"1610428480")[0].page==2
                    and not find_exact_oem(catalog,"07289880")
                    and empty is not None and empty.status=="no_extractable_text",
                    "QA_PDF_BRIDGE_RECEIPT")
    runtime.require(exchange(exe,source,b"C") is None,"QA_PDF_BRIDGE_PRE_CANCEL")
    runtime.require(exchange(exe,b"%PDF-1.4\ninvalid",b"G") is None,"QA_PDF_BRIDGE_MALFORMED")
    bad=bytearray(packet(source));bad[len(MAGIC)]=ord("G")
    refused=subprocess.run([str(exe),"--pdf-read-stdio-qa"],cwd=root,input=bytes(bad),
                           capture_output=True,timeout=15,creationflags=subprocess.CREATE_NO_WINDOW)
    runtime.require(refused.returncode!=0 and not refused.stdout and refused.stderr.rstrip(b"\r\n")==
                    b"NOVA10_PDF_BRIDGE_REFUSED PACKET_DIGEST","QA_PDF_BRIDGE_DIGEST")
    bridge=InstalledPdfCandidate(root)
    runtime.require(bridge.status(),"QA_PDF_SERVICE_STATUS")
    actual=verify_pdf_receipt(source,bridge.extract(source,Event(),lambda:True))
    runtime.require(find_exact_oem(actual,"9807289880")[0].page==1,"QA_PDF_SERVICE_NATIVE")
    try:bridge.extract(source,Event(),lambda:False)
    except PdfBridgeError as exc:runtime.require(str(exc)=="PDF_NATIVE_CANCELLED","QA_PDF_SERVICE_DENIED")
    else:raise RuntimeError("QA_PDF_SERVICE_DENIED")
    runtime.verify(root/"runtime/pdf",EXPECTED_MANIFEST)
    return {"status":"PASS","runtime_manifest_sha256":EXPECTED_MANIFEST,"candidate_service_transport":"PASS","source_and_pages":"PASS",
            "explicit_gate_cancel":"PASS","malformed_denied":"PASS","bad_sha_denied":"PASS",
            "blank_no_ocr":"PASS","mid_parse_cancel":"NOT_RUN","product_admission":"NOT_RUN",
            "user_pdf":"NOT_RUN","product_authority":False}


if __name__=="__main__":
    parser=argparse.ArgumentParser()
    parser.add_argument("--package",type=Path,required=True)
    args=parser.parse_args()
    print("QA_PDF_PACKAGED_BRIDGE_PASS",json.dumps(verify(args.package),sort_keys=True))
