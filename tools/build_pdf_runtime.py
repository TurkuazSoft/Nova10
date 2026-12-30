# Dosya Yolu: REPO_ROOT/tools/build_pdf_runtime.py
# Amac: Ayrı Windows x64 PDF runtime adayı, sabit girdiler ve tam bütünlük.
# Modul - Python Build | BURAK DEV STANDARD
"""Developer candidate builder/verification only, never document admission.

The intended installed location is runtime/pdf/. This module does not launch
the parser or install into an existing application. Product custody, OS-specific
launch and authenticated permission are separate gates.
"""
from __future__ import annotations

import hashlib
import json
from pathlib import Path
import re
import shutil
import tempfile
import zipfile
from tools import windows_qa_package as qa
from tools.verify_pdf_text_qa import SHA as WHEEL_SHA, SIZE as WHEEL_SIZE, validate_wheel

SCHEMA = "nova10.pdf-runtime-candidate.v1"
CPYTHON_SHA = "52b9775fe08eb7344068fb2ea161482cd78fdccbbe921603271cd60aaaec5964"
CPYTHON_SIZE = 12663205
CPYTHON_LICENSE_SHA = "935cf13e19f8c31b497d20b05d73623431a226b230c3599bc30fa3348979bc68"
PYPDF_LICENSE_SHA = "a97ac230e5f33ef10a5367a850eb01f91f1a0b064e34742c7794d2294557f524"
WORKER_SHA = "dc46e555113fe26d8997725c73e6796671b7ee878eb552b9c89eb6c1c4827cc0"
MANIFEST = "runtime-manifest.json"
INVENTORY = "runtime-inventory.tsv"
PTH = b"python314.zip\n.\npypdf.whl\n"
MAX_BYTES = 100 * 1024**2
MAX_FILES = 64
NAME = re.compile(r"[A-Za-z0-9_][A-Za-z0-9._-]{0,127}")
HEX = re.compile(r"[a-f0-9]{64}")
FIXED = {
    "python.exe", "python314.dll", "python314.zip", "python314._pth",
    "pypdf.whl", "pdf_text_worker.py", "LICENSE.txt", "LICENSE.pypdf.txt",
    "NOTICE-PDF-QA.txt",
}


def require(ok, code):
    if not ok:
        raise RuntimeError(code)


def hash_bytes(data):
    return hashlib.sha256(data).hexdigest()


def canonical(value):
    return json.dumps(value, sort_keys=True, separators=(",", ":"), ensure_ascii=True).encode("ascii")+b"\n"


def unique(pairs):
    out = {}
    for key, value in pairs:
        require(key not in out, "PDF_RUNTIME_MANIFEST_DUPLICATE")
        out[key] = value
    return out


def clean_name(name):
    require(type(name) is str and NAME.fullmatch(name) is not None and
            not name.endswith(".") and name.split(".")[0].upper() not in qa.RESERVED,
            "PDF_RUNTIME_PATH")
    return name


def inventory(root):
    require(root.is_dir() and qa.plain(root) and root.resolve() == root, "PDF_RUNTIME_ROOT")
    files = {}
    folded = set()
    total = 0
    for path in sorted(root.iterdir()):
        name = clean_name(path.name)
        require(path.is_file() and qa.plain(path) and name.casefold() not in folded,
                "PDF_RUNTIME_NONPLAIN")
        folded.add(name.casefold())
        size = path.stat().st_size
        require(size <= 32*1024**2 and len(folded) <= MAX_FILES, "PDF_RUNTIME_LIMIT")
        total += size
        require(total <= MAX_BYTES, "PDF_RUNTIME_LIMIT")
        if name not in (MANIFEST, INVENTORY):
            files[name] = {"size":size, "sha256":qa.digest(path)}
    require(FIXED <= set(files), "PDF_RUNTIME_REQUIRED")
    return files


def rows(files):
    return "".join(f"{m['sha256']}\t{p}\n" for p,m in sorted(files.items())).encode("ascii")


def verify(root, expected_manifest):
    """The expected manifest hash is supplied only by the trusted build/host."""
    require(type(expected_manifest) is str and HEX.fullmatch(expected_manifest), "PDF_RUNTIME_PIN")
    require(root.is_dir() and qa.plain(root) and root.resolve() == root, "PDF_RUNTIME_ROOT")
    manifest = root/MANIFEST
    require(manifest.is_file() and qa.plain(manifest) and 0<manifest.stat().st_size<=65536,
            "PDF_RUNTIME_MANIFEST")
    raw = manifest.read_bytes()
    require(hash_bytes(raw)==expected_manifest, "PDF_RUNTIME_MANIFEST_HASH")
    try:
        record = json.loads(raw,object_pairs_hook=unique)
    except (UnicodeError,ValueError,RecursionError):
        raise RuntimeError("PDF_RUNTIME_MANIFEST_JSON") from None
    expected = {
        "schema": SCHEMA, "platform": "windows-x64", "python": "3.14.11",
        "pypdf": "7.4.2", "qa_only": True, "distribution_ready": False,
        "product_authority": False, "cpython_archive_sha256": CPYTHON_SHA,
        "wheel_sha256": WHEEL_SHA, "cpython_license_sha256": CPYTHON_LICENSE_SHA,
        "pypdf_license_sha256": PYPDF_LICENSE_SHA, "worker_sha256": WORKER_SHA,
    }
    require(type(record) is dict and set(record)==set(expected)|{"files","inventory_sha256"}
            and all(type(record[k]) is type(v) and record[k]==v for k,v in expected.items())
            and canonical(record)==raw, "PDF_RUNTIME_MANIFEST_SCHEMA")
    files = inventory(root)
    require(canonical(record["files"])==canonical(files), "PDF_RUNTIME_PAYLOAD")
    table = root/INVENTORY
    require(table.is_file() and qa.plain(table) and table.stat().st_size<=32768,
            "PDF_RUNTIME_INVENTORY")
    line_bytes = table.read_bytes()
    require(line_bytes==rows(files) and hash_bytes(line_bytes)==record["inventory_sha256"],
            "PDF_RUNTIME_INVENTORY_HASH")
    require(files["LICENSE.txt"]["sha256"]==CPYTHON_LICENSE_SHA
            and files["LICENSE.pypdf.txt"]["sha256"]==PYPDF_LICENSE_SHA
            and files["pypdf.whl"]=={"size":WHEEL_SIZE,"sha256":WHEEL_SHA}
            and files["pdf_text_worker.py"]["sha256"]==WORKER_SHA
            and (root/"python314._pth").read_bytes()==PTH,
            "PDF_RUNTIME_FIXED_PAYLOAD")
    return record


def build(cpython, wheel, worker, output):
    """Trusted developer inputs only; never an HTTP- or model-provided path."""
    require(cpython.is_file() and qa.plain(cpython) and cpython.stat().st_size==CPYTHON_SIZE
            and qa.digest(cpython)==CPYTHON_SHA, "PDF_RUNTIME_CPYTHON_INPUT")
    require(wheel.is_file() and qa.plain(wheel) and wheel.stat().st_size==WHEEL_SIZE
            and qa.digest(wheel)==WHEEL_SHA, "PDF_RUNTIME_WHEEL_INPUT")
    require(worker.is_file() and qa.plain(worker) and worker.stat().st_size<=32768
            and qa.digest(worker)==WORKER_SHA, "PDF_RUNTIME_WORKER_INPUT")
    require(output.is_absolute() and output.parent.resolve()==output.parent
            and output.parent.is_dir() and qa.plain(output.parent) and not output.exists(),
            "PDF_RUNTIME_DESTINATION")
    wheel_bytes=wheel.read_bytes()
    require(validate_wheel(wheel_bytes)==PYPDF_LICENSE_SHA,"PDF_RUNTIME_WHEEL_LICENSE")
    with tempfile.TemporaryDirectory(prefix=".nova10-pdf-build-",dir=output.parent) as tmp:
        candidate=Path(tmp).resolve()/"candidate"
        qa.extract_verified_zip(cpython,candidate)
        require(qa.digest(candidate/"LICENSE.txt")==CPYTHON_LICENSE_SHA,
                "PDF_RUNTIME_CPYTHON_LICENSE")
        (candidate/"python314._pth").write_bytes(PTH)
        with (candidate/"pypdf.whl").open("xb") as stream:
            stream.write(wheel_bytes)
        with (candidate/"pdf_text_worker.py").open("xb") as stream:
            stream.write(worker.read_bytes())
        with zipfile.ZipFile(wheel) as archive:
            (candidate/"LICENSE.pypdf.txt").write_bytes(archive.read("pypdf-7.4.2.dist-info/licenses/LICENSE"))
        (candidate/"NOTICE-PDF-QA.txt").write_bytes(
            b"Nova10 PDF runtime candidate, CPython 3.14.11 and pypdf 7.4.2.\n"
            b"Vendor licenses retained. No document admission or distribution authority.\n")
        files=inventory(candidate)
        table=rows(files)
        (candidate/INVENTORY).write_bytes(table)
        record={
            "schema":SCHEMA,"platform":"windows-x64","python":"3.14.11","pypdf":"7.4.2",
            "qa_only":True,"distribution_ready":False,"product_authority":False,
            "cpython_archive_sha256":CPYTHON_SHA,"wheel_sha256":WHEEL_SHA,
            "cpython_license_sha256":CPYTHON_LICENSE_SHA,"pypdf_license_sha256":PYPDF_LICENSE_SHA,
            "worker_sha256":WORKER_SHA,"files":files,"inventory_sha256":hash_bytes(table),
        }
        raw=canonical(record)
        (candidate/MANIFEST).write_bytes(raw)
        expected=hash_bytes(raw)
        verify(candidate,expected)
        # Exclusive directory reservation on both OSes; never replace an
        # existing runtime, even an empty directory. The manifest is copied
        # last, so incomplete output cannot pass verification.
        output.mkdir(exist_ok=False)
        for name in sorted(files)+[INVENTORY,MANIFEST]:
            with (candidate/name).open("rb") as src,(output/name).open("xb") as dst:
                shutil.copyfileobj(src,dst,1024*1024)
        verify(output,expected)
    return {"schema":SCHEMA,"manifest_sha256":expected,"inventory_sha256":record["inventory_sha256"],
            "file_count":len(files),"qa_only":True,"distribution_ready":False,"product_authority":False}
