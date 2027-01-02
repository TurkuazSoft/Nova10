# Dosya Yolu: REPO_ROOT/services/ocr_raster_native_bridge.py
# Amac: Pinli secili PDF raster native byte transportu.
# Modul - Python Service | BURAK DEV STANDARD
# Version: 0.1.0
# Aciklama: Trusted installed candidate, no caller path or user authority.
# Bagimli Oldugu Katman: OCR Raster Contract | Native PDF Bridge
"""Internal selected-page transport, not an automatic installer or admission."""
from pathlib import Path
import re
import subprocess

from services.ocr_raster_contract import (RasterSelection, RasterContractError,
    request_frame, verify_ready, verify_raster, READY as INNER_READY, MAX_IMAGE)
from services.pdf_native_bridge import (PdfBridgeError, _exchange_process,
    _portable_native_environment, permitted_now)

RENDERER = "8ce04d95762c702e1ca4ad22dc32cb3fbc196db80d77dfc9b5682059cb127eaa"
INVENTORY = "d585e9883c47935a106fd1c7e8e8a64d2a9cd94a959fb27f377329778552fedd"
STATUS = (f"NOVA10_RASTER_RUNTIME_VERIFIED renderer={RENDERER} inventory={INVENTORY} "
          "files=129 admission=false distribution_ready=false").encode("ascii")
READY = re.compile(rb"NOVA10_RASTER_READY_V1 sha=([a-f0-9]{64})\r?\n")


class RasterBridgeError(RuntimeError):
    pass


def need(ok, code):
    if not ok:
        raise RasterBridgeError(code)


def packet(source, selection):
    need(type(selection) is RasterSelection, "RASTER_NATIVE_SELECTION")
    try:
        bound, raw = request_frame(source, selection.source_sha256, selection.page)
        need(bound == selection, "RASTER_NATIVE_SELECTION")
        return raw, bound.source_sha256.encode("ascii")
    except (RasterContractError, TypeError, ValueError):
        raise RasterBridgeError("RASTER_NATIVE_SOURCE") from None


def decode(source, selection, sha, raw, errors):
    need(not errors and INNER_READY.size < len(raw) <= INNER_READY.size+MAX_IMAGE,
         "RASTER_NATIVE_FRAME")
    _, expected = packet(source, selection)
    need(sha == expected, "RASTER_NATIVE_FRAME")
    header, png = raw[:INNER_READY.size], raw[INNER_READY.size:]
    try:
        ready = verify_ready(selection, header)
        verify_raster(ready, png)
    except (ValueError, TypeError):
        raise RasterBridgeError("RASTER_NATIVE_RECEIPT") from None
    return header, png


def exchange(proc, source, selection, cancel, allowed, *, deadline=60):
    try:
        return _exchange_process(proc, source, cancel, allowed, deadline=deadline,
            packet=lambda data: packet(data, selection), ready_pattern=READY,
            decode=lambda data, sha, raw, errors: decode(data, selection, sha, raw, errors),
            frame_limit=INNER_READY.size+MAX_IMAGE)
    except PdfBridgeError as exc:
        raise RasterBridgeError(str(exc).replace("PDF_NATIVE", "RASTER_NATIVE")) from None


class InstalledRasterCandidate:
    """Fixed app-local Windows bridge. Owner must authorize each exact page."""
    renderer_sha256 = RENDERER

    def __init__(self, package_root):
        self.root = Path(package_root).resolve(strict=True)
        self.exe = self.root/"nova10.exe"

    def status(self):
        try:
            env = _portable_native_environment(self.root, self.exe)
            reply = subprocess.run([str(self.exe), "--ocr-raster-runtime-status-qa"],
                cwd=self.root, env=env, input=b"", capture_output=True, timeout=30,
                creationflags=subprocess.CREATE_NO_WINDOW)
            return (reply.returncode == 0 and not reply.stderr
                    and reply.stdout.rstrip(b"\r\n") == STATUS)
        except (OSError, PdfBridgeError, subprocess.SubprocessError):
            return False

    def rasterize(self, source, selection, cancel, allowed):
        try:
            permitted_now(cancel, allowed)
            packet(source, selection)
            env = _portable_native_environment(self.root, self.exe)
            permitted_now(cancel, allowed)
            proc = subprocess.Popen([str(self.exe), "--ocr-raster-read-stdio-qa"],
                cwd=self.root, env=env, stdin=subprocess.PIPE, stdout=subprocess.PIPE,
                stderr=subprocess.PIPE, creationflags=subprocess.CREATE_NO_WINDOW)
        except (OSError, subprocess.SubprocessError):
            raise RasterBridgeError("RASTER_NATIVE_UNAVAILABLE") from None
        except PdfBridgeError as exc:
            raise RasterBridgeError(str(exc).replace("PDF_NATIVE", "RASTER_NATIVE")) from None
        return exchange(proc, source, selection, cancel, allowed)
