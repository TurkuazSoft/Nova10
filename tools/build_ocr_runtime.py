# Dosya Yolu: REPO_ROOT/tools/build_ocr_runtime.py
# Amac: Pinli Windows OCR motoru icin ayri portable QA paket butunlugu.
# Modul - Python Build | BURAK DEV STANDARD
"""No installation, product authority, arbitrary OCR, or release admission."""
import hashlib
import json
import re
from pathlib import Path
import stat
import zipfile

from tools.verify_ocr_candidate import MODELS, need
from tools.windows_qa_package import plain

SCHEMA = "nova10.ocr-runtime-candidate.v1"
MANIFEST = "runtime-manifest.json"
VCPKG_PIN = "76722a1eb383175d39e3e55a12ed675a64d3eb41"
MODEL_PIN = "65727574dfcd264acbb0c3e07860e4e9e9b22185"
LICENSE_SHA = "cfc7749b96f63bd31c3c42b5c471bf756814053e847c10f3eb003417bc523d30"
LICENSE_INPUT = {"filename": "tessdata-LICENSE",
                 "url": f"https://raw.githubusercontent.com/tesseract-ocr/tessdata_fast/{MODEL_PIN}/LICENSE",
                 "size": 11358, "sha256": LICENSE_SHA}
NOTICES = {
    "giflib": "ed5d90cb4a041bddad679470a071302ab05ae5d0ec2cf8f9c97ad7b2708751e6",
    "leptonica": "87829abb5bbb00b55a107365da89e9a33f86c4250169e5a1e5588505be7d5806",
    "libjpeg-turbo": "8fd3986af67df1394c1cacce78de076953eadf12e38c732316476efdded7efde",
    "liblzma": "616a3ad264ce29b8f1cb97e53037b139d406899ca8d1f799651e17bfa09830b8",
    "libpng": "bdb0a645ea18c60507d0368379b1ac5474b92255fcc2d115e07486a7672ba526",
    "libwebp": "050b5ba2c8eb0bd3b996e12ef79312a1c62237f2de1b3c609843f00bb74744f3",
    "openjpeg": "a6af136f3e15038a666b61f376612a07d9a4e48cb7c01adbf3e33b3f14ab49b6",
    "tesseract": LICENSE_SHA,
    "tiff": "0e27c2382d7b8147972bbb746e04059a1152c8d0fda9d03ef1399d1a433c4ade",
    "zlib": "e32ff4e00d9d94930537635291da39e7e612703334bf6fde8c7f1686fe8a45a2",
}
PINS = {**{f"tessdata/{name}": sha for name, sha in MODELS.items()},
        **{f"notices/{name}/copyright": sha for name, sha in NOTICES.items()},
        "notices/tessdata/LICENSE": LICENSE_SHA}
FILES = frozenset(PINS) | {"tesseract.exe", "vcpkg-package-status.txt"}
LIMIT = 96 * 1024**2


def digest(raw):
    return hashlib.sha256(raw).hexdigest()


def canonical(value):
    return json.dumps(value, sort_keys=True, separators=(",", ":"), ensure_ascii=True).encode("ascii") + b"\n"


def read_plain(path, maximum):
    need(path.is_file() and plain(path) and path.resolve() == path, "OCR_RUNTIME_INPUT_PATH")
    need(0 < path.stat().st_size <= maximum, "OCR_RUNTIME_INPUT_SIZE")
    with path.open("rb") as stream:
        data = stream.read(maximum + 1)
    need(0 < len(data) <= maximum, "OCR_RUNTIME_INPUT_SIZE")
    return data


def check_status(data):
    """Exact target-installed package names, excluding independent host build tools."""
    target = set()
    for record in data.decode("utf-8-sig").replace("\r\n", "\n").split("\n\n"):
        fields = dict(line.split(": ", 1) for line in record.splitlines() if ": " in line and not line.startswith(" "))
        if fields.get("Architecture") != "x64-windows-static" or "Feature" in fields:
            continue
        package = fields.get("Package")
        need(package not in target and fields.get("Status") == "install ok installed",
             "OCR_RUNTIME_DEPENDENCY_STATUS")
        target.add(package)
    need(target == set(NOTICES), "OCR_RUNTIME_DEPENDENCY_CLOSURE")


def metadata(payload, source, tree, engine):
    need(all(type(x) is str and re.fullmatch(r"[a-f0-9]{40}", x) for x in (source, tree))
         and type(engine) is str and re.fullmatch(r"[a-f0-9]{64}", engine), "OCR_RUNTIME_SOURCE_PIN")
    need(set(payload) == FILES and sum(map(len, payload.values())) <= LIMIT, "OCR_RUNTIME_FILE_SET")
    need(digest(payload["tesseract.exe"]) == engine, "OCR_RUNTIME_ENGINE_PIN")
    need(all(digest(payload[name]) == sha for name, sha in PINS.items()), "OCR_RUNTIME_NOTICE_MODEL_PIN")
    check_status(payload["vcpkg-package-status.txt"])
    return {"schema": SCHEMA, "platform": "windows-x64", "source_commit": source,
            "source_tree": tree, "vcpkg_commit": VCPKG_PIN, "tessdata_commit": MODEL_PIN,
            "engine_sha256": engine, "qa_only": True, "distribution_ready": False,
            "product_authority": False, "files": {
                k: {"sha256": digest(v), "size": len(v)} for k, v in sorted(payload.items())}}


def verify_archive(path, expected_sha, source, tree, engine):
    """An independent trusted artifact pin is mandatory; never self-admit a ZIP."""
    raw = read_plain(path, LIMIT)
    need(digest(raw) == expected_sha, "OCR_RUNTIME_ARCHIVE_PIN")
    import io
    with zipfile.ZipFile(io.BytesIO(raw)) as z:
        entries = z.infolist()
        need(len(entries) == len(FILES) + 1 and {i.filename for i in entries} == FILES | {MANIFEST},
             "OCR_RUNTIME_ARCHIVE_FILES")
        need(sum(i.file_size for i in entries) <= LIMIT and all(
            0 < i.file_size <= 64 * 1024**2 and not i.is_dir() and
            stat.S_IFMT(i.external_attr >> 16) in (0, stat.S_IFREG) and not i.flag_bits & 1
            for i in entries), "OCR_RUNTIME_ARCHIVE_ENTRY")
        payload = {name: z.read(name) for name in FILES}
        expected = metadata(payload, source, tree, engine)
        need(z.read(MANIFEST) == canonical(expected), "OCR_RUNTIME_MANIFEST")
    return expected, payload


def build(engine, models, share, status, model_license, output, source, tree, expected_engine):
    """Only the exact successful build may package these static dependency bytes."""
    notice_paths = {p.relative_to(share).as_posix() for p in share.rglob("copyright")}
    need(notice_paths == {f"{p}/copyright" for p in NOTICES}, "OCR_RUNTIME_NOTICE_SET")
    payload = {"tesseract.exe": read_plain(engine, 64 * 1024**2),
               "vcpkg-package-status.txt": read_plain(status, 256 * 1024),
               "notices/tessdata/LICENSE": read_plain(model_license, 64 * 1024)}
    for name in MODELS:
        payload[f"tessdata/{name}"] = read_plain(models / name, 16 * 1024**2)
    for name in NOTICES:
        payload[f"notices/{name}/copyright"] = read_plain(share / name / "copyright", 256 * 1024)
    manifest = metadata(payload, source, tree, expected_engine)
    with zipfile.ZipFile(output, "x", compression=zipfile.ZIP_DEFLATED) as z:
        for name, data in sorted({**payload, MANIFEST: canonical(manifest)}.items()):
            info = zipfile.ZipInfo(name, (1980, 1, 1, 0, 0, 0))
            info.create_system = 3
            info.external_attr = 0o100644 << 16
            z.writestr(info, data, compress_type=zipfile.ZIP_DEFLATED)
    archive_sha = digest(read_plain(output, LIMIT))
    checked, _ = verify_archive(output, archive_sha, source, tree, expected_engine)
    return {"archive_sha256": archive_sha, "manifest_sha256": digest(canonical(checked)),
            "file_count": len(FILES), "target_dependencies": len(NOTICES),
            "archive_bytes": output.stat().st_size}
