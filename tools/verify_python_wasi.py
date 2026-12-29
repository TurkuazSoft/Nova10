# Dosya Yolu: REPO_ROOT/tools/verify_python_wasi.py
# Amac: Pinli CPython WASI derleme ve sabit konuk QA; urun calistiricisi degil
# Modul - Python Tool | BURAK DEV STANDARD
"""Build a trusted CPython guest on Linux and run the fixed fixture; not a user code runner."""
import argparse
import hashlib
import json
import os
from pathlib import Path, PurePosixPath
import platform
import re
import shutil
import signal
import stat
import subprocess
import sys
import tarfile
import tempfile
import zipfile

from tools import verify_fixed_wasi as native

VERSION = "3.14.11"
FORMAT = "nova10-python-wasi-qa-v1"
INPUTS = {
    "cpython": (
        "Python-3.14.11.tar.xz",
        "https://www.python.org/ftp/python/3.14.11/Python-3.14.11.tar.xz",
        "700b6544c39dab58dcde2d9358e77a3408995aa1bf9fa6eb51105432fe4e6335", "publisher_sha256"),
    "wasi_sdk": (
        "wasi-sdk-24.0-x86_64-linux.tar.gz",
        "https://github.com/WebAssembly/wasi-sdk/releases/download/wasi-sdk-24/wasi-sdk-24.0-x86_64-linux.tar.gz",
        "c6c38aab56e5de88adf6c1ebc9c3ae8da72f88ec2b656fb024eda8d4167a0bc5", "recorded_official_https_sha256"),
    "wasmtime_cli": (
        "wasmtime-v52.0.1-x86_64-linux.tar.xz",
        "https://github.com/bytecodealliance/wasmtime/releases/download/v52.0.1/wasmtime-v52.0.1-x86_64-linux.tar.xz",
        "d9ba28a44c5eef07c6ca9290264433087895a601aef48ba7ea37d92922fdca9b", "publisher_sha256"),
}
MAX_INPUT = 150 * 1024**2
MAX_EXTRACT = 1200 * 1024**2
MAX_ARCHIVE = 64 * 1024**2
MAX_PAYLOAD = 128 * 1024**2
MAX_FILE = 64 * 1024**2
FUEL_LIMIT = 500_000_000
LIB_PREFIX = "runtime/lib/python3.14/"
WASM_PATH = "runtime/python.wasm"
LICENSE_PATH = "runtime/LICENSE.cpython"
SKIPPED_DIRS = frozenset({"test", "tests", "__pycache__"})


def check(ok, code):
    if not ok:
        raise RuntimeError(code)


def hex_sha(value, n=64):
    return isinstance(value, str) and re.fullmatch(r"[0-9a-f]{%d}" % n, value) is not None


def sha_file(path):
    with path.open("rb") as stream:
        return hashlib.file_digest(stream, "sha256").hexdigest()


def input_receipt():
    return {key: {"file": name, "sha256": sha, "pin_kind": kind}
            for key, (name, _, sha, kind) in INPUTS.items()}


def verify_input(path, key):
    check(path.is_file() and not path.is_symlink() and 0 < path.stat().st_size <= MAX_INPUT,
          "PYTHON_WASI_QA_INPUT_SIZE")
    check(sha_file(path) == INPUTS[key][2], "PYTHON_WASI_QA_INPUT_HASH")


def fetch_input(root, key):
    name, url, _, _ = INPUTS[key]
    path = root / name
    check(not path.exists(), "PYTHON_WASI_QA_INPUT_EXISTS")
    curl = shutil.which("curl")
    check(curl is not None, "PYTHON_WASI_QA_CURL")
    result = subprocess.run([curl, "-q", "--fail", "--silent", "--show-error", "--location",
                             "--proto", "=https", "--proto-redir", "=https",
                             "--max-time", "180", "--max-filesize", str(MAX_INPUT),
                             "--output", str(path), url], capture_output=True, timeout=190)
    check(result.returncode == 0, "PYTHON_WASI_QA_DOWNLOAD")
    verify_input(path, key)
    return path


def extract_input(path, key, dest):
    # Each pinned trusted source archive has its own private root. Tar data
    # filter permits SDK internal symlinks but never destinations outside.
    verify_input(path, key)
    check(not dest.exists(), "PYTHON_WASI_QA_EXTRACT_EXISTS")
    dest.mkdir()
    expected = INPUTS[key][0].removesuffix(".tar.xz").removesuffix(".tar.gz")
    with tarfile.open(path) as archive:
        members = archive.getmembers()
        check(0 < len(members) <= 60000 and sum(m.size for m in members) <= MAX_EXTRACT,
              "PYTHON_WASI_QA_INPUT_EXPANSION")
        for member in members:
            name = PurePosixPath(member.name)
            check(name.parts and name.parts[0] == expected and ".." not in name.parts
                  and member.size >= 0 and (member.isfile() or member.isdir() or member.issym() or member.islnk()),
                  "PYTHON_WASI_QA_INPUT_TYPE")
        archive.extractall(dest, members=members, filter="data")
    root = dest / expected
    check(root.is_dir() and not root.is_symlink(), "PYTHON_WASI_QA_INPUT_ROOT")
    return root


def source_sha(expected):
    check(hex_sha(expected, 40), "PYTHON_WASI_QA_SOURCE_FORMAT")
    result = subprocess.run(["git", "rev-parse", "HEAD"], capture_output=True, timeout=15)
    check(result.returncode == 0 and result.stdout.decode("ascii").strip() == expected,
          "PYTHON_WASI_QA_SOURCE_MISMATCH")


def trusted_build(root):
    check(platform.system() == "Linux" and platform.machine().lower() in ("x86_64", "amd64"),
          "PYTHON_WASI_QA_BUILD_PLATFORM")
    source, sdk, cli = (extract_input(fetch_input(root, key), key, root / key)
                        for key in ("cpython", "wasi_sdk", "wasmtime_cli"))
    check((source / "Tools/wasm/wasi/__main__.py").is_file()
          and (sdk / "bin/clang").is_file() and (cli / "wasmtime").is_file(),
          "PYTHON_WASI_QA_BUILD_INPUTS")
    home = root / "empty-home"
    home.mkdir()
    # The upstream build script uses its disposable source checkout for
    # trusted Python bootstrap. No owner files, tokens, shell profiles, or
    # arbitrary guest code are passed. Product preopens are NOT configured here.
    env = {"PATH": str(cli) + ":/usr/bin:/bin", "HOME": str(home),
           "LANG": "C.UTF-8", "TERM": "dumb", "SOURCE_DATE_EPOCH": "1796688000"}
    with (root / "trusted-build.log").open("wb") as log:
        proc = subprocess.Popen(["/usr/bin/python3", "-B", "Tools/wasm/wasi", "build",
                                 "--wasi-sdk", str(sdk)], cwd=source, env=env,
                                stdout=log, stderr=subprocess.STDOUT, start_new_session=True)
        try:
            result = proc.wait(timeout=900)
        except subprocess.TimeoutExpired:
            os.killpg(proc.pid, signal.SIGKILL)
            proc.wait()
            raise RuntimeError("PYTHON_WASI_QA_BUILD_TIMEOUT") from None
    if result:
        # Do not emit host paths or arbitrary subprocess output; stage only.
        print("PYTHON_WASI_QA_BUILD_EXIT", result, flush=True)
    check(result == 0, "PYTHON_WASI_QA_BUILD_FAILED")
    wasm = source / "cross-build/wasm32-wasip1/python.wasm"
    check(wasm.is_file() and (source / "LICENSE").is_file(), "PYTHON_WASI_QA_BUILD_OUTPUT")
    return source, wasm


def valid_payload_path(name):
    if not isinstance(name, str) or not re.fullmatch(r"[A-Za-z0-9_./+ -]+", name):
        return False
    parts = name.split("/")
    reserved = {"CON", "PRN", "AUX", "NUL", *(f"COM{i}" for i in range(1, 10)),
                *(f"LPT{i}" for i in range(1, 10))}
    if any(not p or p in (".", "..") or p[-1] in ". " or p[0] == " "
           or p.split(".")[0].upper() in reserved for p in parts):
        return False
    return name in (WASM_PATH, LICENSE_PATH) or (
        name.startswith(LIB_PREFIX) and len(parts) >= 4
        and not any(p in SKIPPED_DIRS for p in parts) and not name.endswith((".pyc", ".pyo")))


def read_payload(path, name):
    check(valid_payload_path(name) and path.is_file() and not path.is_symlink(),
          "PYTHON_WASI_QA_PAYLOAD_PATH")
    with path.open("rb") as stream:
        data = stream.read(MAX_FILE + 1)
    check(len(data) <= MAX_FILE, "PYTHON_WASI_QA_PAYLOAD_SIZE")
    if name == WASM_PATH:
        check(data.startswith(b"\x00asm\x01\x00\x00\x00") and len(data) > 1024,
              "PYTHON_WASI_QA_WASM_HEADER")
    return data


def zip_write(archive, name, data):
    info = zipfile.ZipInfo(name, (1980, 1, 1, 0, 0, 0))
    info.create_system = 3
    info.external_attr = (stat.S_IFREG | 0o644) << 16
    info.compress_type = zipfile.ZIP_DEFLATED
    archive.writestr(info, data)


def package_runtime(source, wasm, target, expected):
    """Internal packaging helper for a trusted CPython source build only."""
    check(hex_sha(expected, 40) and not target.exists(), "PYTHON_WASI_QA_OUTPUT_PATH")
    paths = {WASM_PATH: wasm, LICENSE_PATH: source / "LICENSE"}
    lib = source / "Lib"
    for directory, dirs, files in os.walk(lib, followlinks=False):
        dirs[:] = sorted(d for d in dirs if d not in SKIPPED_DIRS)
        check(not any((Path(directory) / d).is_symlink() for d in dirs),
              "PYTHON_WASI_QA_STDLIB_LINK")
        for f in files:
            if f.endswith((".pyc", ".pyo")):
                continue
            path = Path(directory) / f
            paths[LIB_PREFIX + path.relative_to(lib).as_posix()] = path
    check(2 < len(paths) <= 2400 and len({p.casefold() for p in paths}) == len(paths),
          "PYTHON_WASI_QA_PAYLOAD_COUNT")
    payloads = {}
    total = 0
    with target.open("xb") as out, zipfile.ZipFile(out, "w", allowZip64=False) as archive:
        for name, path in sorted(paths.items()):
            data = read_payload(path, name)
            total += len(data)
            check(total <= MAX_PAYLOAD, "PYTHON_WASI_QA_PAYLOAD_TOTAL")
            payloads[name] = {"sha256": hashlib.sha256(data).hexdigest(), "size": len(data)}
            zip_write(archive, name, data)
        manifest = {"format": FORMAT, "version": VERSION, "source_sha": expected,
                    "inputs": input_receipt(), "payloads": payloads,
                    "purpose": "fixed_guest_qa_only", "product_authority": False}
        zip_write(archive, "manifest.json", json.dumps(manifest, sort_keys=True).encode("utf-8"))
    check(0 < target.stat().st_size <= MAX_ARCHIVE, "PYTHON_WASI_QA_ARCHIVE_SIZE")
    return {"archive_sha256": sha_file(target), "archive_bytes": target.stat().st_size,
            "payload_count": len(payloads), "wasm_sha256": payloads[WASM_PATH]["sha256"],
            "source_sha": expected, "version": VERSION, "inputs": input_receipt(),
            "product_authority": False}


def unique_json(pairs):
    result = {}
    for name, value in pairs:
        check(name not in result, "PYTHON_WASI_QA_MANIFEST_DUPLICATE")
        result[name] = value
    return result


def verify_and_extract(bundle, digest, expected, dest):
    check(hex_sha(digest) and hex_sha(expected, 40) and bundle.is_file()
          and not bundle.is_symlink() and 0 < bundle.stat().st_size <= MAX_ARCHIVE,
          "PYTHON_WASI_QA_ARCHIVE_SIZE")
    # Hash the exact immutable bytes that ZipFile will parse.
    with bundle.open("rb") as f:
        data = f.read(MAX_ARCHIVE + 1)
    check(len(data) <= MAX_ARCHIVE and hashlib.sha256(data).hexdigest() == digest,
          "PYTHON_WASI_QA_ARCHIVE_HASH")
    import io
    with zipfile.ZipFile(io.BytesIO(data)) as archive:
        infos = archive.infolist()
        names = [i.filename for i in infos]
        check(3 < len(names) <= 2401 and len(set(names)) == len(names)
              and len({name.casefold() for name in names}) == len(names)
              and "manifest.json" in names, "PYTHON_WASI_QA_ARCHIVE_COUNT")
        total = 0
        for info in infos:
            mode = (info.external_attr >> 16) & 0xFFFF
            check((info.filename == "manifest.json" or valid_payload_path(info.filename))
                  and not info.is_dir() and not (info.flag_bits & 1)
                  and stat.S_IFMT(mode) in (0, stat.S_IFREG)
                  and 0 <= info.file_size <= MAX_FILE,
                  "PYTHON_WASI_QA_ARCHIVE_MEMBER")
            total += info.file_size
        check(total <= MAX_PAYLOAD + 2 * 1024**2
              and archive.getinfo("manifest.json").file_size <= 2 * 1024**2,
              "PYTHON_WASI_QA_ARCHIVE_EXPANSION")
        manifest = json.loads(archive.read("manifest.json"), object_pairs_hook=unique_json)
        check(isinstance(manifest, dict) and set(manifest) == {
            "format", "version", "source_sha", "inputs", "payloads", "purpose", "product_authority"}
            and manifest["format"] == FORMAT and manifest["version"] == VERSION
            and manifest["source_sha"] == expected and manifest["inputs"] == input_receipt()
            and manifest["purpose"] == "fixed_guest_qa_only" and manifest["product_authority"] is False
            and isinstance(manifest["payloads"], dict), "PYTHON_WASI_QA_MANIFEST")
        payloads = manifest["payloads"]
        check(set(payloads) == set(names) - {"manifest.json"} and {WASM_PATH, LICENSE_PATH} <= set(payloads)
              and LIB_PREFIX + "os.py" in payloads and LIB_PREFIX + "encodings/__init__.py" in payloads,
              "PYTHON_WASI_QA_MANIFEST_FILES")
        # Only a fresh private destination, with exclusively created files.
        dest.mkdir()
        for name, meta in sorted(payloads.items()):
            check(valid_payload_path(name) and isinstance(meta, dict) and set(meta) == {"sha256", "size"}
                  and type(meta["size"]) is int and meta["size"] == archive.getinfo(name).file_size
                  and hex_sha(meta["sha256"]), "PYTHON_WASI_QA_MANIFEST_ENTRY")
            content = archive.read(name)
            check(len(content) == meta["size"] and hashlib.sha256(content).hexdigest() == meta["sha256"],
                  "PYTHON_WASI_QA_PAYLOAD_HASH")
            if name == WASM_PATH:
                check(content.startswith(b"\x00asm\x01\x00\x00\x00") and len(content) > 1024,
                      "PYTHON_WASI_QA_WASM_HEADER")
            path = dest.joinpath(*PurePosixPath(name).parts)
            path.parent.mkdir(parents=True, exist_ok=True)
            with path.open("xb") as out:
                out.write(content)
    return manifest


def run_fixed(bundle, digest, expected, sdk_archive=None):
    system = platform.system()
    check(platform.machine().lower() in ("x86_64", "amd64"), "PYTHON_WASI_QA_PLATFORM")
    native.checked_pin(system)
    with tempfile.TemporaryDirectory(prefix="nova10-python-wasi-") as temporary:
        root = Path(temporary).resolve()
        fixture = root / "fixture"
        manifest = verify_and_extract(bundle, digest, expected, fixture)
        scratch, runtime = fixture / "scratch", fixture / "runtime"
        scratch.mkdir()
        outside, readonly = fixture / "outside.txt", runtime / "readonly.txt"
        outside.write_bytes(b"OUTSIDE")
        readonly.write_bytes(b"RO!!")
        for path, data in ((outside, b"OUTSIDE"), (readonly, b"RO!!")):
            with path.open("r+b") as stream:
                stream.write(data)
        archive = native.copy_pinned_archive(Path(sdk_archive), root, system) if sdk_archive else native.download(root, system)
        sdk = root / "sdk"
        native.extract_sdk(archive, system, sdk)
        exe = native.compile_fixed(root, sdk, system, python_guest=True)
        child_env = dict(os.environ, NOVA10_WASI_QA_SYNTHETIC="must-not-be-inherited")
        result = subprocess.run([str(exe)], cwd=root, env=child_env, capture_output=True, timeout=30)
        if result.returncode:
            codes = sorted(set(re.findall(rb"\bPYTHON_WASI_QA_[A-Z_]+(?: [0-9]{1,3})?\b", result.stderr)))
            print("PYTHON_WASI_QA_NATIVE_DIAGNOSTIC", json.dumps([v.decode("ascii") for v in codes]), flush=True)
        match = re.fullmatch(rb"PYTHON_FIXED_PASS fuel_consumed=(\d+)\r?\n", result.stdout)
        check(result.returncode == 0 and match and not result.stderr, "PYTHON_WASI_QA_NATIVE_FAILURE")
        fuel = int(match[1])
        check(0 < fuel < FUEL_LIMIT and (scratch / "result.txt").read_bytes() == b"PYTHON-WASI"
              and list(scratch.iterdir()) == [scratch / "result.txt"]
              and outside.read_bytes() == b"OUTSIDE" and readonly.read_bytes() == b"RO!!"
              and not (runtime / "new.txt").exists(), "PYTHON_WASI_QA_FIXED_BYTES")
        payloads = manifest["payloads"]
        observed = {p.relative_to(fixture).as_posix() for p in runtime.rglob("*") if p.is_file()}
        check(observed == set(payloads) | {"runtime/readonly.txt"}, "PYTHON_WASI_QA_POST_COUNT")
        for name, meta in payloads.items():
            path = fixture.joinpath(*PurePosixPath(name).parts)
            check(not path.is_symlink() and path.stat().st_size == meta["size"]
                  and sha_file(path) == meta["sha256"], "PYTHON_WASI_QA_POST_HASH")
    check(not root.exists(), "PYTHON_WASI_QA_CLEANUP")
    return {"status": "PASS", "os": system, "python_version": VERSION, "source_sha": expected,
            "archive_sha256": digest, "wasm_sha256": payloads[WASM_PATH]["sha256"],
            "fuel_consumed": fuel, "fuel_limit": FUEL_LIMIT, "memory_limit_bytes": 128 * 1024**2,
            "scratch_roundtrip": "PASS", "ordinary_python_computation": "PASS",
            "synthetic_outside_denial": "PASS", "readonly_runtime": "PASS",
            "guest_env_fixed": "PASS", "payloads_unchanged": "PASS", "cleanup": "PASS",
            "actual_network_probe": "NOT_RUN", "disk_quota": "NOT_RUN",
            "arbitrary_code": "NOT_RUN", "product_authority": False}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    sub = parser.add_subparsers(dest="command", required=True)
    build = sub.add_parser("build", help="Linux pinned upstream build and fixed QA package")
    build.add_argument("--source-sha", required=True)
    build.add_argument("--output", type=Path, required=True)
    verify = sub.add_parser("verify", help="Run only the fixed guest QA from the same CI build archive")
    verify.add_argument("--source-sha", required=True)
    verify.add_argument("--archive", type=Path, required=True)
    verify.add_argument("--archive-sha256", required=True)
    args = parser.parse_args()
    try:
        source_sha(args.source_sha)
        if args.command == "build":
            with tempfile.TemporaryDirectory(prefix="nova10-python-build-") as temporary:
                source, wasm = trusted_build(Path(temporary).resolve())
                receipt = package_runtime(source, wasm, args.output.resolve(), args.source_sha)
            print("PYTHON_WASI_QA_BUILD_RECEIPT", json.dumps(receipt, sort_keys=True))
        else:
            check(os.environ.get("GITHUB_ACTIONS") == "true"
                  and os.environ.get("GITHUB_REPOSITORY") == "TurkuazSoft/Nova10"
                  and os.environ.get("GITHUB_REF") == "refs/heads/feat/nova9-revision"
                  and os.environ.get("GITHUB_SHA") == args.source_sha,
                  "PYTHON_WASI_QA_CI_SCOPE")
            receipt = run_fixed(args.archive, args.archive_sha256, args.source_sha)
            print("PYTHON_WASI_QA_RECEIPT", json.dumps(receipt, sort_keys=True))
    except (RuntimeError, subprocess.TimeoutExpired, OSError, ValueError, tarfile.TarError, zipfile.BadZipFile) as exc:
        code = str(exc)
        print("PYTHON_WASI_QA_FAILED", code if re.fullmatch(r"(?:PYTHON_)?WASI_QA_[A-Z_]+", code) else type(exc).__name__)
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
