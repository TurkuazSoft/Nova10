# Dosya Yolu: REPO_ROOT/services/pdf_native_bridge.py
# Amac: Sabit Windows PDF native aday byte transport, onay ve iptal.
# Modul - Python Service | BURAK DEV STANDARD
"""Candidate transport only; no HTTP route or document/network permission.

The trusted composing service must check the current paired operator's
permission before accepting bytes and recheck before repository commit.
No caller-supplied executable, arbitrary argument, file path, model command or
external endpoint is supported.
"""
from __future__ import annotations

import hashlib
import os
from pathlib import Path
import queue
import re
import stat
import subprocess
from threading import Event, Thread
import time

from services.pdf_document_contract import MAX_PDF_BYTES,MAX_FRAME,verify_pdf_receipt

MAGIC=b"NOVA10_PDF_OWNER_V1\n"
MANIFEST="6dd3734cd81b4af6731fc3f6f97e0c6540c56faa3667468bbe30b93d92eee1d6"
INVENTORY="76afe2153ab34ff203d0ef8d730baa27578a07a0c080f3df5d03533ae3bb9b5f"
READY=re.compile(rb"NOVA10_PDF_READY_V1 sha=([a-f0-9]{64})\r?\n")
RECEIPT=re.compile(rb"NOVA10_PDF_RECEIPT_V1 sha=([a-f0-9]{64}) length=([0-9]{1,7})\r?\n")
STATUS=(f"NOVA10_PDF_RUNTIME_VERIFIED manifest={MANIFEST} inventory={INVENTORY} "
        "files=41 admission=false distribution_ready=false").encode("ascii")
MAX_STDERR=4096
TIME_LIMIT=90
CANCEL_GRACE=6


class PdfBridgeError(RuntimeError):
    pass


def need(ok,code):
    if not ok:raise PdfBridgeError(code)


def permitted_now(cancel,allowed):
    try: permitted=allowed() is True
    except Exception: permitted=False
    need(not cancel.is_set() and permitted,"PDF_NATIVE_CANCELLED")


def source_packet(source):
    need(type(source) is bytes and 5<=len(source)<=MAX_PDF_BYTES and source.startswith(b"%PDF-"),
         "PDF_NATIVE_SOURCE")
    sha=hashlib.sha256(source).hexdigest().encode("ascii")
    return MAGIC+sha+len(source).to_bytes(4,"big")+source,sha


def _task(fn,workers):
    messages=queue.Queue(maxsize=1)
    def execute():
        try: messages.put((True,fn()))
        except (OSError,ValueError,TypeError,PdfBridgeError):messages.put((False,None))
    worker=Thread(target=execute,daemon=True,name="nova10-pdf-io")
    workers.append(worker);worker.start()
    return messages


def _wait(q,cancel,allowed,end):
    while True:
        permitted_now(cancel,allowed)
        remaining=end-time.monotonic()
        need(remaining>0,"PDF_NATIVE_TIMEOUT")
        try:ok,value=q.get(timeout=min(.05,remaining))
        except queue.Empty:continue
        need(ok,"PDF_NATIVE_IO")
        return value


def _write(stream,payload):
    count=stream.write(payload)
    need(count==len(payload),"PDF_NATIVE_IO")
    stream.flush()
    return True


def _stop(proc,writer,granted):
    if proc.poll() is None:
        # A write still in progress belongs only to packet transmission, before
        # the ready/G handshake. Kill the owned CLI without racing its writer.
        if writer is not None and writer.is_alive():
            try:proc.kill()
            except OSError:pass
        else:
            try:
                if granted:_write(proc.stdin,b"C")
                proc.stdin.close()
            except (OSError,ValueError,PdfBridgeError):pass
        try:proc.wait(timeout=CANCEL_GRACE)
        except subprocess.TimeoutExpired:
            try:proc.kill()
            except OSError:pass
            proc.wait(timeout=CANCEL_GRACE)


def _decode(source,sha,raw,errors):
    need(not errors and len(raw)<=MAX_FRAME+256,"PDF_NATIVE_FRAME")
    end=raw.find(b"\n")
    need(0<end<256,"PDF_NATIVE_FRAME")
    match=RECEIPT.fullmatch(raw[:end+1])
    body=raw[end+1:]
    need(match is not None and match[1]==sha and int(match[2])==len(body)
         and 0<len(body)<=MAX_FRAME,"PDF_NATIVE_FRAME")
    verify_pdf_receipt(source,body)
    return body


def _exchange_process(proc,source,cancel,allowed,*,deadline=TIME_LIMIT,
                      packet=source_packet,ready_pattern=READY,decode=_decode,frame_limit=MAX_FRAME):
    """Owned fixed CLI transport; separate from native process selection.

    Used by the Windows candidate and deterministic local protocol tests.
    A source packet is never replayed. READY is not a permission grant.
    """
    workers=[];writer=None;granted=False
    try:
        payload,sha=packet(source)
        end=time.monotonic()+deadline
        permitted_now(cancel,allowed)
        ready=_task(lambda:proc.stdout.readline(256),workers)
        errors=_task(lambda:proc.stderr.read(MAX_STDERR+1),workers)
        sent=_task(lambda:_write(proc.stdin,payload),workers)
        writer=workers[-1]
        _wait(sent,cancel,allowed,end)
        writer.join(timeout=1)
        need(not writer.is_alive(),"PDF_NATIVE_IO")
        header=_wait(ready,cancel,allowed,end)
        match=ready_pattern.fullmatch(header)
        need(match is not None and match[1]==sha,"PDF_NATIVE_READY")
        permitted_now(cancel,allowed)
        _write(proc.stdin,b"G")
        granted=True
        outcome=_task(lambda:proc.stdout.read(frame_limit+257),workers)
        while proc.poll() is None:
            permitted_now(cancel,allowed)
            need(time.monotonic()<end,"PDF_NATIVE_TIMEOUT")
            time.sleep(.05)
        raw=_wait(outcome,cancel,allowed,end)
        err=_wait(errors,cancel,allowed,end)
        need(proc.returncode==0,"PDF_NATIVE_REJECTED")
        wire=decode(source,sha,raw,err)
        permitted_now(cancel,allowed)
        return wire
    finally:
        try:_stop(proc,writer,granted)
        finally:
            for worker in workers:worker.join(timeout=2)
            need(not any(w.is_alive() for w in workers),"PDF_NATIVE_IO_CLEANUP")
            for stream in (proc.stdin,proc.stdout,proc.stderr):
                if stream is not None:
                    try:stream.close()
                    except (OSError,ValueError):pass


def _portable_native_environment(root,exe):
    need(os.name=="nt","PDF_NATIVE_PLATFORM")
    info=exe.lstat()
    need(stat.S_ISREG(info.st_mode) and exe.resolve()==exe
         and not getattr(info,"st_file_attributes",0)&0x400,"PDF_NATIVE_EXE")
    env={k:v for k,v in os.environ.items() if k.upper() in
         {"SYSTEMROOT","WINDIR","SYSTEMDRIVE","LOCALAPPDATA","APPDATA","TEMP","TMP",
          "USERPROFILE","OS","PROCESSOR_ARCHITECTURE","NUMBER_OF_PROCESSORS"}}
    systemroot=env.get("SystemRoot") or env.get("SYSTEMROOT")
    need(bool(systemroot),"PDF_NATIVE_WINDOWS_ROOT")
    env["PATH"]=os.pathsep.join(map(str,(Path(systemroot)/"System32",Path(systemroot),root)))
    return env


class InstalledPdfCandidate:
    """Fixed portable Windows QA bridge, unavailable by default on other OSes."""
    def __init__(self,package_root):
        self.root=Path(package_root).resolve(strict=True)
        self.exe=self.root/"nova10.exe"

    def _preflight(self):
        return _portable_native_environment(self.root,self.exe)

    def status(self):
        """Status does not grant access or open any document."""
        try:
            env=self._preflight()
            response=subprocess.run([str(self.exe),"--pdf-runtime-status-qa"],cwd=self.root,
                       env=env,input=b"",capture_output=True,timeout=45,
                       creationflags=subprocess.CREATE_NO_WINDOW)
            return response.returncode==0 and not response.stderr and response.stdout.rstrip(b"\r\n")==STATUS
        except (OSError,PdfBridgeError,subprocess.SubprocessError):
            return False

    def extract(self,source,cancel:Event,allowed):
        """Only the trusted service may supply selected bytes and live permission."""
        permitted_now(cancel,allowed)
        source_packet(source)
        try:
            env=self._preflight()
            permitted_now(cancel,allowed)
            proc=subprocess.Popen([str(self.exe),"--pdf-read-stdio-qa"],cwd=self.root,env=env,
                 stdin=subprocess.PIPE,stdout=subprocess.PIPE,stderr=subprocess.PIPE,
                 creationflags=subprocess.CREATE_NO_WINDOW)
        except (OSError,subprocess.SubprocessError):
            raise PdfBridgeError("PDF_NATIVE_UNAVAILABLE") from None
        return _exchange_process(proc,source,cancel,allowed)
