# Dosya Yolu: REPO_ROOT/tools/postgresql_ocr_browser_inputs.py
# Amac: Windows OCR tarayici QA icin sabit, dagitim disi bagimliliklar.
# Modul - Python QA | BURAK DEV STANDARD
"""Isolated fixed wheels, never packaged or installed globally."""
from pathlib import Path
from tools.windows_qa_package import extract_verified_zip

BASE="https://files.pythonhosted.org/packages/"
WHEELS=(
    ("2b/a9/4160c1033c07af98bf841ad079457dd78408a5ee0dd56cbfe50b8b6a1c22/playwright-1.62.0-py3-none-win_amd64.whl",
     "92c0d98ed04eb35af557b709875edba415b1f548bdb22ddb5bb3e1e6c835c2f1",38164458),
    ("7c/9a/9030e6f9aa8fd7808e9c31ba4c38f87c4f8ec324ee67431d181fe396d705/greenlet-3.3.0-cp314-cp314-win_amd64.whl",
     "73f51dd0e0bdb596fb0417e475fa3c5e32d4c83638296e560086b8d7da7c4170",305387),
    ("9b/4d/b9add7c84060d4c1906abe9a7e5359f2a60f7a9a4f67268b2766673427d8/pyee-13.0.0-py3-none-any.whl",
     "48195a3cddb3b1515ce0695ed76036b5ccc2ef3a9f963ff9f77aec0139845498",15730),
    ("49/d3/b8441a820a491ddfc024b0b0cf0393375b75ea13866d9c66727e54c2fc80/typing_extensions-4.16.0-py3-none-any.whl",
     "481caa481374e813c1b176ada14e97f1f67a4539ce9cfeb3f350d78d6370c2e8",45571),
)

def stage(root:Path,fetch):
    """Reuse verified ZIP path checks; no scripts, pip or .pth execution.
    Greenlet's pinned wheel has a single inert C header in .data; it stays
    in the isolated browser directory instead of running a wheel installer.
    """
    target=root/"browser-site"
    downloads=root/"browser-download"
    if target.exists() or downloads.exists():raise RuntimeError("PG_OCR_BROWSER_STAGE")
    downloads.mkdir()
    target.mkdir()
    for uri,sha,size in WHEELS:
        archive=downloads/uri.rsplit("/",1)[-1]
        fetch(BASE+uri,sha,size,archive)
        extract_verified_zip(archive,target,wheel="greenlet-" not in uri)
    if not (target/"playwright"/"driver"/"node.exe").is_file():
        raise RuntimeError("PG_OCR_BROWSER_DRIVER")
    return target
