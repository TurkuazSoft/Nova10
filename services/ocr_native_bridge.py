# Dosya Yolu: REPO_ROOT/services/ocr_native_bridge.py
# Amac: Pinli native OCR byte tasima ve secili kaynak sonuc baglama.
# Modul - Python Service | BURAK DEV STANDARD
"""Trusted Windows candidate transport. No caller paths, command or authority."""
import json
from pathlib import Path
import re
import subprocess

from services.ocr_preview_contract import (digest, verify_png, verify_preview,
                                          MAX_PNG_BYTES, MAX_TEXT_BYTES, OcrPreviewError)
from services.pdf_native_bridge import (PdfBridgeError, _exchange_process,
                                        _portable_native_environment, permitted_now)

# Independently verified, exact accepted Windows OCR QA artifact.
ENGINE = "dab894446102df441dffe186cd2b7abc7bbbda07fb4d77de26cd7cba4fe15c1e"
MANIFEST = "0dd609da0f1f96403175125de1aa28a7264088b300b32f565e62838382765331"
MAGIC = b"NOVA10_OCR_OWNER_V1\n"
READY = re.compile(rb"NOVA10_OCR_READY_V1 sha=([a-f0-9]{64})\r?\n")
FRAME = re.compile(rb"NOVA10_OCR_RECEIPT_V1 sha=([a-f0-9]{64}) engine=([a-f0-9]{64}) "
                   rb"width=([0-9]{1,4}) height=([0-9]{1,4}) length=([0-9]{1,4})\r?\n")
STATUS = (f"NOVA10_OCR_RUNTIME_VERIFIED engine={ENGINE} manifest={MANIFEST} "
          "admission=false distribution_ready=false").encode("ascii")


class OcrBridgeError(RuntimeError):
    pass


def need(ok,code):
    if not ok:
        raise OcrBridgeError(code)


def source_packet(source):
    need(type(source) is bytes and 0<len(source)<=MAX_PNG_BYTES,"OCR_NATIVE_SOURCE")
    try:
        info = verify_png(source,digest(source))
    except (TypeError,OcrPreviewError):
        raise OcrBridgeError("OCR_NATIVE_SOURCE") from None
    sha = info.sha256.encode("ascii")
    return MAGIC+sha+len(source).to_bytes(4,"big")+source,sha


def decode(source,sha,raw,errors):
    need(not errors and len(raw)<=MAX_TEXT_BYTES+256,"OCR_NATIVE_FRAME")
    end=raw.find(b"\n")
    need(0<end<256,"OCR_NATIVE_FRAME")
    match=FRAME.fullmatch(raw[:end+1])
    body=raw[end+1:]
    need(match is not None and match[1]==sha and match[2]==ENGINE.encode("ascii")
         and int(match[5])==len(body) and len(body)<=MAX_TEXT_BYTES,"OCR_NATIVE_FRAME")
    try:
        info=verify_png(source,sha.decode("ascii"))
        wire=json.dumps({"schema":"nova10.ocr-preview.v1","source_sha256":info.sha256,
                         "engine_sha256":ENGINE,"width":int(match[3]),
                         "height":int(match[4]),"text":body.decode("utf-8")},
                        ensure_ascii=False,separators=(",",":")).encode("utf-8")
        verify_preview(info,wire,ENGINE)
    except (OcrPreviewError,UnicodeError):
        raise OcrBridgeError("OCR_NATIVE_RECEIPT") from None
    return wire


def exchange(proc,source,cancel,allowed,*,deadline=45):
    try:
        return _exchange_process(proc,source,cancel,allowed,deadline=deadline,
                         packet=source_packet,ready_pattern=READY,decode=decode,
                         frame_limit=MAX_TEXT_BYTES)
    except PdfBridgeError as exc:
        raise OcrBridgeError(str(exc).replace("PDF_NATIVE","OCR_NATIVE")) from None


class InstalledOcrCandidate:
    """No automatic installation. The trusted owner service alone composes it."""
    engine_sha256=ENGINE

    def __init__(self,package_root):
        self.root=Path(package_root).resolve(strict=True)
        self.exe=self.root/"nova10.exe"

    def status(self):
        try:
            env=_portable_native_environment(self.root,self.exe)
            reply=subprocess.run([str(self.exe),"--ocr-runtime-status-qa"],
                   cwd=self.root,env=env,input=b"",capture_output=True,timeout=20,
                   creationflags=subprocess.CREATE_NO_WINDOW)
            return reply.returncode==0 and not reply.stderr and reply.stdout.rstrip(b"\r\n")==STATUS
        except (OSError,PdfBridgeError,subprocess.SubprocessError):
            return False

    def recognize(self,source,cancel,allowed):
        try:
            permitted_now(cancel,allowed)
            source_packet(source)
            env=_portable_native_environment(self.root,self.exe)
            permitted_now(cancel,allowed)
            proc=subprocess.Popen([str(self.exe),"--ocr-read-stdio-qa"],cwd=self.root,
                    env=env,stdin=subprocess.PIPE,stdout=subprocess.PIPE,stderr=subprocess.PIPE,
                    creationflags=subprocess.CREATE_NO_WINDOW)
        except (OSError,subprocess.SubprocessError):
            raise OcrBridgeError("OCR_NATIVE_UNAVAILABLE") from None
        except PdfBridgeError as exc:
            raise OcrBridgeError(str(exc).replace("PDF_NATIVE","OCR_NATIVE")) from None
        return exchange(proc,source,cancel,allowed)
