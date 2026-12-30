# Dosya Yolu: REPO_ROOT/tools/pdf_qa/pdf_windows_guest.py
# Amac: Sabit sentetik belge ile native AppContainer sınır testi.
# Modul - Python QA | BURAK DEV STANDARD
"""Trusted synthetic fixture only. No user path, command, or arbitrary document."""
import hashlib
import json
import os
from pathlib import Path
import socket
import subprocess
import sys

# Embeddable CPython uses the exact staged local _pth file; no site packages.
ROOT = Path(__file__).resolve().parent
if sys.version_info[:3] != (3, 14, 11) or sys.platform != "win32":
    raise SystemExit(10)
# Verify the actual isolated startup import roots before adding the pinned wheel.
def normalized(path):
    return os.path.normcase(os.path.abspath(path).removeprefix(chr(92)*2+"?"+chr(92)))
if (not sys.flags.isolated or not sys.flags.no_site
        or normalized(sys.executable)!=normalized(ROOT/"python.exe")
        or [normalized(p) for p in sys.path] !=
        [normalized(ROOT/"python314.zip"),normalized(ROOT)]):
    raise SystemExit(18)
sys.path.insert(0, str(ROOT / "pypdf.whl"))
sys.path.insert(0, str(ROOT))
from pdf_text_worker import extract_pdf


def denied(path, mode):
    try:
        with path.open(mode):
            pass
    except OSError:
        return True
    return False


def main():
    if len(sys.argv) != 2 or not sys.argv[1].isdigit():
        raise SystemExit(11)
    if (not denied(ROOT / "outside.txt", "rb")
            or not denied(ROOT.parent / "fixture.pdf", "rb")
            or not denied(ROOT / "pdf_text_worker.py", "rb+")):
        raise SystemExit(12)
    if not denied(ROOT / "never-created.txt", "xb"):
        raise SystemExit(13)
    # Local listener is a synthetic positive control, not a user service.
    try:
        with socket.create_connection(("127.0.0.1", int(sys.argv[1])), timeout=1):
            raise SystemExit(14)
    except OSError:
        pass
    # The single-process creation-time Job must refuse even our own fixed interpreter.
    try:
        p = subprocess.Popen([sys.executable, "-I", "-B", "-c", "pass"], close_fds=True)
    except OSError:
        pass
    else:
        p.kill()
        p.wait(timeout=5)
        raise SystemExit(15)
    # No document parsing until the fixed native negative controls above.
    data = sys.stdin.buffer.read(16*1024*1024+1)
    if hashlib.sha256(data).hexdigest() != os.environ.get("NOVA10_PDF_FIXTURE_SHA"):
        raise SystemExit(16)
    result = extract_pdf(data)
    if (result["page_count"] != 3 or result["text_pages"] != 2
            or result["pages"][0]["text"].strip() != "OEM 9807289880"
            or result["pages"][1]["text"].strip() != "OEM 1610428480"
            or result["pages"][2]["state"] != "no_extractable_text"):
        raise SystemExit(17)
    print(json.dumps({"schema":"nova10.pdf-native-windows-qa.v1","source_sha256":result["source_sha256"],
                      "pages":3,"text_pages":2,"ocr":False,"readonly":True,"outside_denied":True,
                      "socket_connect_denied":True,"descendant_denied":True,
                      "product_authority":False},sort_keys=True,separators=(",",":")))


if __name__ == "__main__":
    main()
