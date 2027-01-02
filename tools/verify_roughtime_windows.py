# Dosya Yolu: REPO_ROOT/tools/verify_roughtime_windows.py
# Amac: Disposable Windows CPython QA ile hash pinli imza dogrulamasi
# Modul - Python QA
# Version: 0.1.0
# Aciklama: Uygulama runtime ve paketini degistirmez
# Bagimli Oldugu Katman: Test

from __future__ import annotations

import argparse
import hashlib
import json
import os
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile

from tools.windows_qa_package import extract_verified_zip, wheel_metadata

# Official PyPI exact wheel SHA256. No default package index, sdist,
# dependency resolution, install hooks, or writes to the product folder.
WHEELS = (
    ("cryptography", "51.0.1", "cryptography-51.0.1-cp311-abi3-win_amd64.whl",
     "4cff43c6fde29acf0466adca952a9be5832e08fc4486d2e2bc500578b15c4854", "cp311-abi3-win_amd64"),
    ("cffi", "2.1.1", "cffi-2.1.1-cp314-cp314-win_amd64.whl",
     "3222ba5d678f80a030e6afbcc33dc1ae5cb45facabb61cee2c7016b8432fde48", "cp314-cp314-win_amd64"),
    ("pycparser", "3.12", "pycparser-3.12-py3-none-any.whl",
     "a076f3f489b39b43ed13563a1dafe42447445bec2e294154ec5c57fcdda4c85e", "py3-none-any"),
)


def run(embedded, destination, *, chain_mode=False):
    if os.name != "nt":
        raise RuntimeError("WINDOWS_REQUIRED")
    if not (embedded / "python.exe").is_file() or not (embedded / "python314.zip").is_file():
        raise RuntimeError("EMBEDDED_PYTHON_REQUIRED")
    root = Path(__file__).resolve().parents[1]
    with tempfile.TemporaryDirectory(prefix="nova10-roughtime-", dir=destination) as tmp:
        work = Path(tmp).resolve()
        downloads = work / "download"
        downloads.mkdir()
        lock = work / "requirements.txt"
        lock.write_text("".join(f"{name}=={version} --hash=sha256:{sha}\n"
                               for name, version, _, sha, _ in WHEELS), encoding="ascii")
        command = [sys.executable, "-m", "pip", "--isolated", "--disable-pip-version-check",
                   "download", "--index-url", "https://pypi.org/simple", "--no-cache-dir",
                   "--only-binary=:all:", "--no-deps", "--require-hashes", "--platform",
                   "win_amd64", "--python-version", "3.14", "--implementation", "cp",
                   "--abi", "cp314", "--dest", str(downloads), "-r", str(lock)]
        result = subprocess.run(command, capture_output=True, timeout=120, check=False)
        if result.returncode:
            raise RuntimeError("WHEEL_DOWNLOAD_FAILED")
        if {x.name for x in downloads.iterdir()} != {x[2] for x in WHEELS}:
            raise RuntimeError("WHEEL_SET_MISMATCH")
        clone = work / "python"
        # Copy only the package interpreter root files, no product site packages
        # or app state. _pth is overwritten in this disposable clone alone.
        clone.mkdir()
        for path in embedded.iterdir():
            if path.is_file() and not path.is_symlink():
                shutil.copyfile(path, clone / path.name)
        site = clone / "site"
        site.mkdir()
        for _, _, filename, expected, tag in WHEELS:
            wheel = downloads / filename
            if hashlib.sha256(wheel.read_bytes()).hexdigest() != expected:
                raise RuntimeError("WHEEL_HASH_MISMATCH")
            wheel_metadata(wheel, tag)
            extract_verified_zip(wheel, site, wheel=True)
        (clone / "python314._pth").write_text("python314.zip\n.\nsite\n" + str(root) + "\n",
                                              encoding="utf-8")
        exe = clone / "python.exe"
        # No inherited Python config or user-site; verify exact locked versions
        # inside this interpreter, not merely a wheel filename.
        version_code = ("import importlib.metadata as m,sys;"
                        "assert sys.version_info[:2]==(3,14);"
                        f"assert {{k:m.version(k) for k in {tuple(v[0] for v in WHEELS)!r}}}"
                        f"=={dict((v[0],v[1]) for v in WHEELS)!r}")
        suites = ["tools.test_roughtime"]
        if chain_mode:
            suites.append("tools.test_roughtime_chain")
        for args, deadline, code in (
            (["-B", "-c", version_code], 20, "WHEEL_IMPORT_VERSION"),
            (["-B", "-m", "unittest", "-v", *suites], 30, "SIGNED_OFFLINE_TEST"),
        ):
            result = subprocess.run([str(exe), *args], cwd=root, capture_output=True,
                                    text=True, timeout=deadline, check=False)
            if result.returncode or "skipped=" in result.stderr:
                raise RuntimeError(code)
        live = subprocess.run([str(exe), "-B", "-m", "tools.verify_roughtime_live",
                               "--measure-fixed-chain" if chain_mode else "--probe-fixed-sources"],
                              cwd=root, capture_output=True, text=True,
                              timeout=60 if chain_mode else 30, check=False)
        if live.returncode:
            raise RuntimeError("LIVE_PROBE_HARNESS")
        receipt = json.loads(live.stdout)
        receipt["offline_windows_ed25519"] = "PASS"
        receipt["versions"] = {x[0]: x[1] for x in WHEELS}
        return receipt


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--embedded-python", required=True, type=Path)
    parser.add_argument("--temporary-root", required=True, type=Path)
    parser.add_argument("--chain", action="store_true")
    args = parser.parse_args()
    receipt = run(args.embedded_python.resolve(strict=True), args.temporary_root.resolve(strict=True),
                  chain_mode=args.chain)
    print(json.dumps(receipt, sort_keys=True))


if __name__ == "__main__":
    main()
