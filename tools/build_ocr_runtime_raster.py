# Dosya Yolu: REPO_ROOT/tools/build_ocr_runtime_raster.py
# Amac: Pinli CPython/PDFium raster QA runtime arsivi ve tam dosya butunlugu.
# Modul - Python Build | BURAK DEV STANDARD
"""Isolated renderer dependency package; no product installation or authority."""
import io
from pathlib import Path
import re
import stat
import zipfile

from tools.build_ocr_runtime import canonical, digest, read_plain
from tools.verify_ocr_candidate import need
from tools.windows_qa_package import clean_relative, plain

SCHEMA = "nova10.ocr-raster-runtime-candidate.v1"
MANIFEST = "runtime-manifest.json"
LIMIT = 64 * 1024**2
COUNT = 128
NOTICE_COUNT = 38
# Derived from the two exact official archives below, the intentionally
# isolated _pth, and the source-pinned fixed renderer guest. Includes a
# legitimate zero-byte Python __init__.py and all upstream license files.
INVENTORY_SHA = "844bc5d7b2eb7839dc646fd609544368a5655309bfa494233772adc189c35d1a"
CPYTHON_SHA = "52b9775fe08eb7344068fb2ea161482cd78fdccbbe921603271cd60aaaec5964"
PDFIUM_WHEEL_SHA = "90e3484ee3eec10daddf2d1509e7d7bd06e845437b76941e870720633df13391"
PDFIUM_DLL_SHA = "8ce04d95762c702e1ca4ad22dc32cb3fbc196db80d77dfc9b5682059cb127eaa"


def metadata(payload, source, tree):
    need(all(type(x) is str and re.fullmatch(r"[a-f0-9]{40}", x) for x in (source, tree)),
         "OCR_RASTER_SOURCE_PIN")
    need(len(payload) == COUNT and sum(map(len, payload.values())) <= LIMIT,
         "OCR_RASTER_FILE_SET")
    for name in payload:
        need(clean_relative(name).as_posix() == name and name != MANIFEST,
             "OCR_RASTER_MEMBER_PATH")
    files = {n: {"sha256": digest(v), "size": len(v)} for n, v in sorted(payload.items())}
    need(digest(canonical(files)) == INVENTORY_SHA, "OCR_RASTER_INVENTORY_PIN")
    need(sum("license" in n.lower() for n in files) == NOTICE_COUNT,
         "OCR_RASTER_NOTICE_SET")
    return {"schema": SCHEMA, "platform": "windows-x64", "source_commit": source,
            "source_tree": tree, "cpython_archive_sha256": CPYTHON_SHA,
            "pdfium_wheel_sha256": PDFIUM_WHEEL_SHA, "pdfium_dll_sha256": PDFIUM_DLL_SHA,
            "runtime_inventory_sha256": INVENTORY_SHA, "qa_only": True,
            "distribution_ready": False, "product_authority": False, "files": files}


def verify_archive(path, expected_sha, source, tree):
    raw = read_plain(path, LIMIT)
    need(digest(raw) == expected_sha, "OCR_RASTER_ARCHIVE_PIN")
    with zipfile.ZipFile(io.BytesIO(raw)) as z:
        infos = z.infolist()
        names = [i.filename for i in infos]
        need(len(infos) == COUNT + 1 and len({n.casefold() for n in names}) == len(names)
             and MANIFEST in names, "OCR_RASTER_ARCHIVE_FILES")
        need(sum(i.file_size for i in infos) <= LIMIT and all(
            0 <= i.file_size <= LIMIT and not i.is_dir()
            and stat.S_IFMT(i.external_attr >> 16) in (0, stat.S_IFREG)
            and not i.flag_bits & 1 for i in infos), "OCR_RASTER_ARCHIVE_ENTRY")
        for name in names:
            need(clean_relative(name).as_posix() == name, "OCR_RASTER_MEMBER_PATH")
        payload = {name: z.read(name) for name in names if name != MANIFEST}
        manifest = metadata(payload, source, tree)
        need(z.read(MANIFEST) == canonical(manifest), "OCR_RASTER_MANIFEST")
    return manifest, payload


def build(root: Path, output: Path, source, tree):
    """Only exact bytes from the locked, separately acquired QA runtime."""
    need(root.is_absolute() and plain(root) and root.resolve() == root and root.is_dir(),
         "OCR_RASTER_RUNTIME_PATH")
    payload, total = {}, 0
    for p in sorted(root.rglob("*")):
        need(plain(p) and p.resolve() == p, "OCR_RASTER_RUNTIME_PATH")
        if p.is_dir():
            continue
        need(p.is_file() and len(payload) < COUNT, "OCR_RASTER_FILE_SET")
        size = p.stat().st_size
        total += size
        need(total <= LIMIT, "OCR_RASTER_FILE_LIMIT")
        with p.open("rb") as stream:
            data = stream.read(size + 1)
        need(len(data) == size, "OCR_RASTER_FILE_CHANGED")
        payload[p.relative_to(root).as_posix()] = data
    manifest = metadata(payload, source, tree)
    with zipfile.ZipFile(output, "x", compression=zipfile.ZIP_DEFLATED) as z:
        for name, data in sorted({**payload, MANIFEST: canonical(manifest)}.items()):
            info = zipfile.ZipInfo(name, (1980, 1, 1, 0, 0, 0))
            info.create_system = 3
            info.external_attr = 0o100644 << 16
            z.writestr(info, data, compress_type=zipfile.ZIP_DEFLATED)
    archive_sha = digest(read_plain(output, LIMIT))
    checked, _ = verify_archive(output, archive_sha, source, tree)
    return {"archive_sha256": archive_sha, "manifest_sha256": digest(canonical(checked)),
            "runtime_inventory_sha256": INVENTORY_SHA, "file_count": COUNT,
            "notice_file_count": NOTICE_COUNT, "archive_bytes": output.stat().st_size}


def extract_verified(path, expected_sha, source, tree, dest: Path):
    """Verify before creating a fresh target; never replace an existing runtime."""
    manifest, payload = verify_archive(path, expected_sha, source, tree)
    need(dest.is_absolute() and dest.resolve() == dest and plain(dest.parent)
         and dest.parent.is_dir(), "OCR_RASTER_DEST")
    dest.mkdir()
    for name, data in sorted(payload.items()):
        target = dest.joinpath(*clean_relative(name).parts)
        target.parent.mkdir(parents=True, exist_ok=True)
        need(target.parent.resolve() == target.parent and plain(target.parent), "OCR_RASTER_DEST")
        with target.open("xb") as stream:
            stream.write(data)
    return manifest
