# Dosya Yolu: REPO_ROOT/tools/verify_pdf_text_qa.py
# Amac: Pinli PDF parser, gerçek sentetik PDF ve kaynak/sayfa doğrulaması.
# Modul - Python QA | BURAK DEV STANDARD
"""Developer-only PDF extraction proof, never a product parser or admission gate.

Only fixed generated PDFs. No document path or arbitrary worker passed by a caller.
The native OS cage and authenticated document admission are separate required gates.
"""
import argparse
import hashlib
import io
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import urllib.request
import zipfile
import zlib

URL = "https://files.pythonhosted.org/packages/22/9e/d1dfa9f3fe72390050fff365c34137aab93f9d46771046fdd33ba0281ada/pypdf-7.4.2-py3-none-any.whl"
SHA = "50c057d2928b337757944aff50d9da4f72666381f9f94f3684f490f1380bd3f7"
SIZE = 441183
ROOT = Path(__file__).resolve().parent
WORKER = ROOT / "pdf_qa" / "pdf_text_worker.py"
MAX_FRAME = 4 * 1024 * 1024
LAUNCH = "import sys,runpy;sys.path.insert(0,sys.argv[1]);runpy.run_path(sys.argv[2],run_name='__main__')"


def require(ok, code):
    if not ok:
        raise RuntimeError(code)


def digest(data):
    return hashlib.sha256(data).hexdigest()


def validate_wheel(data):
    require(len(data) == SIZE and digest(data) == SHA, "PDF_QA_WHEEL_HASH")
    with zipfile.ZipFile(io.BytesIO(data)) as wheel:
        license_bytes = wheel.read("pypdf-7.4.2.dist-info/licenses/LICENSE")
        require(b"Redistribution" in license_bytes, "PDF_QA_LICENSE")
        metadata = wheel.read("pypdf-7.4.2.dist-info/METADATA")
        require(b"Version: 7.4.2\n" in metadata and b"Name: pypdf\n" in metadata,
                "PDF_QA_METADATA")
    return digest(license_bytes)


def fetch_wheel():
    # Exact official immutable URL, public wheel, no credentials/cookies.
    with urllib.request.urlopen(URL, timeout=30) as response:
        require(response.geturl() == URL, "PDF_QA_REDIRECT")
        data = response.read(SIZE + 1)
    return data


def pdf_fixture(texts, *, compressed=True):
    """Make valid, deterministic classic PDF objects/xref with Flate streams."""
    count = len(texts)
    kids = " ".join(f"{4 + 2*i} 0 R" for i in range(count))
    objects = [b"<< /Type /Catalog /Pages 2 0 R >>",
               f"<< /Type /Pages /Kids [{kids}] /Count {count} >>".encode("ascii"),
               b"<< /Type /Font /Subtype /Type1 /BaseFont /Helvetica >>"]
    for i, text in enumerate(texts):
        require(text is None or all(c in "ABCDEFGHIJKLMNOPQRSTUVWXYZ0123456789 " for c in text),
                "PDF_QA_FIXTURE_TEXT")
        objects.append(f"<< /Type /Page /Parent 2 0 R /MediaBox [0 0 612 792] /Resources << /Font << /F1 3 0 R >> >> /Contents {5+2*i} 0 R >>".encode("ascii"))
        # Blank graphical page deliberately has no text; OCR is not claimed.
        stream = b"0 0 40 40 re S" if text is None else f"BT /F1 12 Tf 50 700 Td ({text}) Tj ET".encode("ascii")
        if compressed:
            stream = zlib.compress(stream)
        filter_field = " /Filter /FlateDecode" if compressed else ""
        objects.append(f"<< /Length {len(stream)}{filter_field} >>\nstream\n".encode("ascii") + stream + b"\nendstream")
    out = bytearray(b"%PDF-1.4\n%\xe2\xe3\xcf\xd3\n")
    offsets = [0]
    for i, obj in enumerate(objects, 1):
        offsets.append(len(out))
        out.extend(f"{i} 0 obj\n".encode("ascii") + obj + b"\nendobj\n")
    xref = len(out)
    out.extend(f"xref\n0 {len(offsets)}\n0000000000 65535 f \n".encode("ascii"))
    for off in offsets[1:]:
        out.extend(f"{off:010d} 00000 n \n".encode("ascii"))
    out.extend(f"trailer\n<< /Size {len(offsets)} /Root 1 0 R >>\nstartxref\n{xref}\n%%EOF\n".encode("ascii"))
    return bytes(out)


# Deliberately uncompressed so the fixed bytes/digest do not depend on the
# zlib version used by the QA builder. The fixture grammar is not relaxed.
KNOWLEDGE_MODEL_FIXTURE_SHA="33643e390a3bb99243fb8b8bb2e6ba5d5f82d36a500b53bade800849bf9347f0"


def knowledge_model_fixture():
    try:
        data=pdf_fixture(["OEM 9807289880 CODEWORD IS LANTERN"],compressed=False)
    except RuntimeError:
        raise RuntimeError("QA_DESKTOP_KNOWLEDGE_FIXTURE_INVALID") from None
    require(len(data)==615 and digest(data)==KNOWLEDGE_MODEL_FIXTURE_SHA,
            "QA_DESKTOP_KNOWLEDGE_FIXTURE_DIGEST")
    return data


def run(data, wheel, scratch):
    # Fixed worker, isolated interpreter import, bounded synthetic stdin. No
    # untrusted documents permitted here. Linux caps are not a full OS cage.
    env = {k: os.environ[k] for k in ("SYSTEMROOT", "WINDIR", "SystemRoot", "TEMP", "TMP") if k in os.environ}
    def limits():
        import resource
        resource.setrlimit(resource.RLIMIT_AS, (256*1024**2, 256*1024**2))
        resource.setrlimit(resource.RLIMIT_CPU, (5, 5))
        resource.setrlimit(resource.RLIMIT_NOFILE, (32, 32))
        resource.setrlimit(resource.RLIMIT_CORE, (0, 0))
    result = subprocess.run([sys.executable, "-I", "-B", "-c", LAUNCH, str(wheel), str(WORKER)],
                            input=data, stdout=subprocess.PIPE, stderr=subprocess.PIPE,
                            timeout=20, env=env, cwd=scratch, check=False,
                            preexec_fn=limits if sys.platform == "linux" else None)
    require(result.returncode in (0, 2) and not result.stderr and 0 < len(result.stdout) <= MAX_FRAME,
            "PDF_QA_WORKER_EXIT_OR_FRAME")
    obj = json.loads(result.stdout)
    require(type(obj) is dict and obj.get("ok") is (result.returncode == 0), "PDF_QA_RESULT")
    return obj


def verify(data):
    license_sha = validate_wheel(data)
    with tempfile.TemporaryDirectory(prefix="nova10-pdf-qa-") as root:
        root = Path(root)
        wheel = root / "pypdf-7.4.2-py3-none-any.whl"
        wheel.write_bytes(data)
        sample = pdf_fixture(["OEM 9807289880", "OEM 1610428480", None])
        obj = run(sample, wheel, root)
        require(obj["ok"] and obj["source_sha256"] == digest(sample)
                and obj["page_count"] == 3 and obj["text_pages"] == 2
                and obj["state"] == "partial_text" and obj["ocr_performed"] is False
                and [p["page"] for p in obj["pages"]] == [1, 2, 3]
                and obj["pages"][0]["text"].strip() == "OEM 9807289880"
                and obj["pages"][1]["text"].strip() == "OEM 1610428480"
                and obj["pages"][2]["state"] == "no_extractable_text", "PDF_QA_SOURCE_PAGE")
        for compressed in (True, False):
            obj = run(pdf_fixture(["OEM 12345"], compressed=compressed), wheel, root)
            require(obj["state"] == "text_extracted" and obj["text_pages"] == 1, "PDF_QA_TEXT")
        obj = run(pdf_fixture([None]), wheel, root)
        require(obj["state"] == "no_extractable_text" and obj["ocr_performed"] is False, "PDF_QA_NO_OCR")
        for fixture, code in ((b"x", "PDF_INPUT_INVALID"),
                              (b"%PDF-1.4\ninvalid", "PDF_PARSE_REJECTED"),
                              (pdf_fixture([None]*101), "PDF_PAGE_LIMIT"),
                              (pdf_fixture(["A"*32769]), "PDF_TEXT_LIMIT"),
                              (b"%PDF-"+b"x"*(16*1024**2), "PDF_INPUT_INVALID")):
            require(run(fixture, wheel, root)=={"ok":False,"error":code}, "PDF_QA_EXPECTED_"+code)
        # Encrypt only our synthetic fixture, in a separate trusted process.
        encrypted = root / "encrypted.pdf"
        script = ("import sys;sys.path.insert(0,sys.argv[1]);"
                  "from pypdf import PdfWriter;w=PdfWriter();w.add_blank_page(100,100);"
                  "w.encrypt('fixture-only');w.write(sys.argv[2])")
        subprocess.run([sys.executable,"-I","-B","-c",script,str(wheel),str(encrypted)],
                       cwd=root,check=True,timeout=20,capture_output=True)
        require(run(encrypted.read_bytes(),wheel,root)=={"ok":False,"error":"PDF_ENCRYPTED_UNSUPPORTED"},
                "PDF_QA_ENCRYPTED")
        require(wheel.read_bytes()==data, "PDF_QA_WHEEL_CHANGED")
    return {"schema":"nova10.pdf-qa.v1","status":"PASS","cases":10,
            "wheel_sha256":SHA,"license_sha256":license_sha,
            "fixture_sha256":digest(sample),"python":sys.version.split()[0],
            "platform":sys.platform,"native_resource_caps":"linux-only" if sys.platform=="linux" else "NOT_RUN",
            "actual_pdf":True,"ocr":False,"product_authority":False,"os_cage":"NOT_RUN"}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--wheel", type=Path, help="Developer cache; exact published SHA required")
    args = parser.parse_args()
    if args.wheel:
        with args.wheel.open("rb") as stream:
            data = stream.read(SIZE + 1)
    else:
        data = fetch_wheel()
    print("PDF_TEXT_SYNTHETIC_QA",json.dumps(verify(data),sort_keys=True))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
