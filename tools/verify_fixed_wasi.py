# Dosya Yolu: REPO_ROOT/tools/verify_fixed_wasi.py
# Amac: Pinli Wasmtime C API sabit WASI izolasyon QA, urun calistiricisi degil
# Modul - Python Test | BURAK DEV STANDARD
"""Only the repository's fixed native/guest fixtures; no arbitrary code or guest paths."""
import argparse
import hashlib
import json
import os
from pathlib import Path, PurePosixPath
import platform
import re
import shutil
import stat
import subprocess
import sys
import tarfile
import tempfile
import zipfile

VERSION = "52.0.1"
PINS = {
    "Linux": ("wasmtime-v52.0.1-x86_64-linux-c-api.tar.xz",
              "a700878350b2bd6ac51396504acb7c5ef89817dd8e72f9e8a7be5888396c65e2",
              ("lib/libwasmtime.so",)),
    "Windows": ("wasmtime-v52.0.1-x86_64-windows-c-api.zip",
                "18fea985003c81a45cbd63d705d0009f53ec01675dce560dc8701db0ff020c02",
                ("lib/wasmtime.dll", "lib/wasmtime.dll.lib")),
}
ROOT = Path(__file__).resolve().parent
C_FIXTURE = ROOT / "fixtures" / "fixed_wasi_probe.c"
MAX_ARCHIVE = 40 * 1024**2
MAX_SELECTED = 48 * 1024**2
EXPECTED = ("WASI_QA_FILES_ENV_PASS", "WASI_QA_MEMORY_PASS", "WASI_QA_FUEL_PASS",
            "WASI_QA_OUTPUT_PASS", "WASI_QA_NETWORK_IMPORT_ABSENT")


def require(ok, code):
    if not ok:
        raise RuntimeError(code)


def checked_pin(system):
    require(system in PINS, "WASI_QA_UNSUPPORTED_OS")
    return PINS[system]


def verify_archive(archive, system):
    _, expected, _ = checked_pin(system)
    require(archive.is_file() and not archive.is_symlink() and
            0 < archive.stat().st_size <= MAX_ARCHIVE, "WASI_QA_ARCHIVE_SIZE")
    with archive.open("rb") as stream:
        actual = hashlib.file_digest(stream, "sha256").hexdigest()
    require(actual == expected, "WASI_QA_ARCHIVE_HASH")
    return actual


def copy_pinned_archive(source, root, system):
    name, expected, _ = checked_pin(system)
    require(source.is_file() and not source.is_symlink(), "WASI_QA_ARCHIVE_PATH")
    with source.open("rb") as stream:
        data = stream.read(MAX_ARCHIVE + 1)
    require(0 < len(data) <= MAX_ARCHIVE and hashlib.sha256(data).hexdigest() == expected,
            "WASI_QA_ARCHIVE_HASH")
    target = root / name
    with target.open("xb") as stream:
        stream.write(data)
    return target


def download(root, system):
    name, _, _ = checked_pin(system)
    target = root / name
    curl = shutil.which("curl.exe" if system == "Windows" else "curl")
    require(curl is not None, "WASI_QA_CURL_REQUIRED")
    url = f"https://github.com/bytecodealliance/wasmtime/releases/download/v{VERSION}/{name}"
    result = subprocess.run([curl, "-q", "--fail", "--silent", "--show-error", "--location",
                             "--proto", "=https", "--proto-redir", "=https", "--max-time", "90",
                             "--max-filesize", str(MAX_ARCHIVE), "--output", str(target), url],
                            capture_output=True, timeout=100, check=False)
    require(result.returncode == 0, "WASI_QA_DOWNLOAD_FAILED")
    verify_archive(target, system)
    return target


def archive_path(name, prefix):
    # No traversal, alternate separators, drive names, ADS, nonportable
    # aliases, or ambiguous Unicode. Selected SDK paths are ASCII canonical.
    if not re.fullmatch(r"[A-Za-z0-9_./+-]+", name):
        raise RuntimeError("WASI_QA_ARCHIVE_PATH")
    raw = name.rstrip("/")
    pieces = raw.split("/")
    require(all(p not in ("", ".", "..") for p in pieces) and pieces[0] == prefix,
            "WASI_QA_ARCHIVE_PATH")
    return PurePosixPath(*pieces[1:])


def selected_path(path, libraries):
    value = path.as_posix()
    return (value.startswith("include/") and path.suffix in (".h", ".hh")) or value in (
        *libraries, "LICENSE", "README.md")


def extract_sdk(archive, system, dest):
    name, _, libraries = checked_pin(system)
    verify_archive(archive, system)
    prefix = name.removesuffix(".tar.xz").removesuffix(".zip")
    dest.mkdir()
    seen = set()
    total = 0

    def copy(name, size, directory, regular, stream):
        nonlocal total
        path = archive_path(name, prefix)
        key = path.as_posix().casefold()
        require(key not in seen, "WASI_QA_ARCHIVE_DUPLICATE")
        seen.add(key)
        require(len(seen) <= 2048 and (directory or regular), "WASI_QA_ARCHIVE_TYPE")
        if directory or not selected_path(path, libraries):
            return
        require(0 < size <= MAX_SELECTED and total + size <= MAX_SELECTED, "WASI_QA_EXTRACT_SIZE")
        target = dest.joinpath(*path.parts)
        target.parent.mkdir(parents=True, exist_ok=True)
        data = stream.read(size + 1)
        require(len(data) == size, "WASI_QA_EXTRACT_BYTES")
        with target.open("xb") as output:
            output.write(data)
        total += size

    if system == "Linux":
        with tarfile.open(archive, "r:xz") as src:
            for member in src:
                # Never accept links, devices, unknown types; do not call extractall.
                path = archive_path(member.name, prefix)
                stream = src.extractfile(member) if member.isfile() and selected_path(path, libraries) else None
                try:
                    copy(member.name, member.size, member.isdir(), member.isfile(), stream)
                finally:
                    if stream is not None:
                        stream.close()
    else:
        with zipfile.ZipFile(archive) as src:
            for member in src.infolist():
                path = archive_path(member.filename, prefix)
                mode = (member.external_attr >> 16) & 0xFFFF
                regular = not member.is_dir() and stat.S_IFMT(mode) in (0, stat.S_IFREG)
                require(not (member.flag_bits & 1), "WASI_QA_ARCHIVE_ENCRYPTED")
                stream = src.open(member) if regular and selected_path(path, libraries) else None
                try:
                    copy(member.filename, member.file_size, member.is_dir(), regular, stream)
                finally:
                    if stream is not None:
                        stream.close()
    require((dest / "include/wasmtime.h").is_file() and (dest / "include/wasi.h").is_file()
            and all((dest / lib).is_file() for lib in libraries) and (dest / "LICENSE").is_file(),
            "WASI_QA_SDK_INCOMPLETE")


def msvc_layout(installation, kits, original):
    """Resolve x64 tools/headers/libs without executing vcvars shell scripts."""
    version_file = installation / "VC/Auxiliary/Build/Microsoft.VCToolsVersion.default.txt"
    require(version_file.is_file(), "WASI_QA_MSVC_VERSION_FILE")
    version = version_file.read_text("utf-8-sig").strip()
    require(bool(re.fullmatch(r"\d+\.\d+\.\d+", version)), "WASI_QA_MSVC_VERSION")
    tools = installation / "VC/Tools/MSVC" / version
    bin_dir = tools / "bin/Hostx64/x64"
    compiler = bin_dir / "cl.exe"
    require(compiler.is_file() and (bin_dir / "link.exe").is_file()
            and (tools / "include").is_dir() and (tools / "lib/x64").is_dir(),
            "WASI_QA_MSVC_LAYOUT")
    include_root, lib_root = kits / "Include", kits / "Lib"
    require(include_root.is_dir() and lib_root.is_dir(), "WASI_QA_SDK_LAYOUT")
    candidates=[]
    for directory in include_root.iterdir():
        if not directory.is_dir() or not re.fullmatch(r"\d+\.\d+\.\d+\.\d+",directory.name):
            continue
        lib=lib_root/directory.name
        if all((directory/x).is_dir() for x in ("ucrt","shared","um")) and all((lib/x).is_dir() for x in ("ucrt/x64","um/x64")):
            candidates.append(directory)
    require(bool(candidates), "WASI_QA_SDK_X64")
    include=max(candidates,key=lambda d:tuple(map(int,d.name.split("."))))
    lib=lib_root/include.name
    env=dict(original)
    # Only these child-process values change. No global PATH, no batch
    # shell or shell output/quoting ambiguity, no external compiler install.
    env.update(PATH=os.pathsep.join([str(bin_dir),str(kits/"bin"/include.name/"x64"),original.get("PATH","")]),
               INCLUDE=";".join(map(str,(tools/"include",include/"ucrt",include/"shared",include/"um"))),
               LIB=";".join(map(str,(tools/"lib/x64",lib/"ucrt/x64",lib/"um/x64"))))
    return str(compiler), env


def windows_compiler():
    # Hosted Windows has Visual Studio; use its existing x64 toolchain.
    installed = Path(os.environ.get("ProgramFiles(x86)", r"C:\Program Files (x86)"))
    vswhere = installed / "Microsoft Visual Studio/Installer/vswhere.exe"
    require(vswhere.is_file(), "WASI_QA_VSWHERE_MISSING")
    result = subprocess.run([str(vswhere), "-latest", "-products", "*", "-requires",
                             "Microsoft.VisualStudio.Component.VC.Tools.x86.x64",
                             "-property", "installationPath"], capture_output=True, timeout=15)
    require(result.returncode == 0, "WASI_QA_VSWHERE")
    location = result.stdout.decode("utf-8", errors="strict").strip()
    require(bool(location) and "\n" not in location and '"' not in location, "WASI_QA_MSVC_PATH")
    return msvc_layout(Path(location),installed/"Windows Kits/10",os.environ)


def compile_fixed(root, sdk, system, *, python_guest=False, readonly_guest=False, linux_cage=False, landlock=False, windows_cage=False, rust_cage=False, approved_source=False, exec_report=False):
    # Only the three checked-in static QA fixtures. No caller-selected C source.
    require(not (python_guest and readonly_guest) and
            (not linux_cage or (readonly_guest and system=="Linux")) and
            (not landlock or linux_cage) and
            (not windows_cage or (readonly_guest and system=="Windows" and not linux_cage)) and
            (not rust_cage or (readonly_guest and (windows_cage or linux_cage))) and
            (not approved_source or rust_cage) and (not exec_report or approved_source), "WASI_QA_C_FIXTURE_MODE")
    if readonly_guest:
        fixture = ROOT / "fixtures" / "fixed_python_readonly_probe.c"
    else:
        fixture = ROOT / "fixtures" / "fixed_python_wasi_probe.c" if python_guest else C_FIXTURE
    require(fixture.is_file(), "WASI_QA_C_FIXTURE_MISSING")
    if system == "Linux":
        compiler = shutil.which("cc")
        require(compiler is not None, "WASI_QA_CC_MISSING")
        exe = root / "fixed-wasi-probe"
        flags = ["-D_GNU_SOURCE","-DNOVA10_QA_LINUX_CAGE","-pthread"] if linux_cage else []
        if landlock:flags.append("-DNOVA10_QA_LINUX_LANDLOCK")
        if approved_source:flags.append("-DNOVA10_QA_APPROVED_SOURCE")
        if exec_report:flags.append("-DNOVA10_QA_EXEC_REPORT")
        if rust_cage:
            shutil.copyfile(sdk/"lib/libwasmtime.so",root/"libwasmtime.so")
        rpath="$ORIGIN" if rust_cage else str(sdk/"lib")
        command = [compiler, "-std=c11", "-Wall", "-Wextra", "-Werror", *flags,
                   "-I" + str(sdk / "include"), str(fixture), "-L" + str(sdk / "lib"),
                   "-lwasmtime", "-Wl,-rpath," + rpath, "-o", str(exe)]
        env = None
    else:
        compiler, env = windows_compiler()
        exe = root / "fixed-wasi-probe.exe"
        shutil.copyfile(sdk / "lib/wasmtime.dll", root / "wasmtime.dll")
        flags = ["/DNOVA10_QA_WINDOWS_CAGE"] if windows_cage else []
        libs = ["Ws2_32.lib"] if windows_cage else []
        if rust_cage:
            flags.append("/DNOVA10_QA_RUST_CAGE")
            libs.append("Advapi32.lib")
        if approved_source:flags.append("/DNOVA10_QA_APPROVED_SOURCE")
        if exec_report:flags.append("/DNOVA10_QA_EXEC_REPORT")
        command = [compiler, "/nologo", "/std:c11", "/W4", "/WX", *flags,
                   "/I" + str(sdk / "include"), str(fixture), str(sdk / "lib/wasmtime.dll.lib"),
                   "/Fe:" + str(exe), *libs]
    result = subprocess.run(command, cwd=root, env=env, capture_output=True, timeout=90)
    if result.returncode != 0:
        # Sanitize build diagnostics: stage and line/error code only, no host env/paths.
        raw = (result.stdout + result.stderr).decode("utf-8", errors="replace")
        codes = sorted(set(re.findall(r"\b(?:C\d{4}|LNK\d{4})\b", raw)))
        print("WASI_QA_BUILD_DIAGNOSTIC", json.dumps(codes), flush=True)
        locations = re.findall(r"([A-Za-z0-9_.-]+\.(?:h|c))\((\d+)\)\s*:\s*(?:fatal )?error (C\d{4})",raw)
        print("WASI_QA_BUILD_LOCATIONS",json.dumps(sorted(set(locations))[:20]),flush=True)
    require(result.returncode == 0 and exe.is_file(), "WASI_QA_BUILD_FAILED")
    return exe


def native_fixed_test(exe, root):
    fixture = root / "fixture"
    scratch, assets = fixture / "scratch", fixture / "assets"
    scratch.mkdir(parents=True)
    assets.mkdir()
    outside, readonly = fixture / "outside.txt", assets / "read.txt"
    outside.write_bytes(b"OUTSIDE")
    readonly.write_bytes(b"RO!!")
    # Positive host controls: both files exist and the same host can mutate
    # them. Guest denial must not be caused by host-level read-only ACLs.
    require(outside.read_bytes() == b"OUTSIDE" and readonly.read_bytes() == b"RO!!",
            "WASI_QA_HOST_POSITIVE")
    for path, data in ((outside, b"OUTSIDE"), (readonly, b"RO!!")):
        with path.open("r+b") as stream:
            stream.write(data)
    env = dict(os.environ, NOVA10_WASI_QA_SYNTHETIC="must-not-be-inherited")
    result = subprocess.run([str(exe), str(scratch), str(assets)], cwd=root, env=env,
                            capture_output=True, timeout=30)
    if result.returncode != 0:
        codes = sorted(set(re.findall(rb"\bWASI_QA_[A-Z_]+\b", result.stderr)))
        print("WASI_QA_NATIVE_DIAGNOSTIC", json.dumps([x.decode("ascii") for x in codes]), flush=True)
    require(result.returncode == 0 and result.stdout.decode("ascii").splitlines() == list(EXPECTED),
            "WASI_QA_NATIVE_FAILED")
    require((scratch / "output.txt").read_bytes() == b"DATA"
            and list(scratch.iterdir()) == [scratch / "output.txt"]
            and outside.read_bytes() == b"OUTSIDE" and readonly.read_bytes() == b"RO!!"
            and list(assets.iterdir()) == [readonly], "WASI_QA_HOST_BYTES")


def run(archive=None):
    system = platform.system()
    require(platform.machine().lower() in ("x86_64", "amd64"), "WASI_QA_ARCHITECTURE")
    checked_pin(system)
    with tempfile.TemporaryDirectory(prefix="nova10-fixed-wasi-") as temporary:
        root = Path(temporary).resolve()
        archive = copy_pinned_archive(Path(archive), root, system) if archive is not None else download(root, system)
        sha = verify_archive(archive, system)
        sdk = root / "sdk"
        extract_sdk(archive, system, sdk)
        exe = compile_fixed(root, sdk, system)
        native_fixed_test(exe, root)
    require(not root.exists(), "WASI_QA_CLEANUP")
    return {"status":"PASS","os":system,"version":VERSION,"archive_sha256":sha,
            "scratch_roundtrip":"PASS","synthetic_outside_denial":"PASS","readonly_asset":"PASS",
            "env_argv_excluded":"PASS","unmapped_socket_open_import":"PASS",
            "socket_accept_on_directory_denied":"PASS","linear_memory_limit":"PASS",
            "fuel_trap":"PASS","output_cap":"PASS","cleanup":"PASS",
            "actual_network_probe":"NOT_RUN","disk_quota":"NOT_RUN","arbitrary_code":"NOT_RUN",
            "python_wasi":"NOT_RUN","product_authority":False}


def main():
    args = argparse.ArgumentParser(description=__doc__)
    args.add_argument("--archive", type=Path, help="Local exact official pinned SDK archive (optional)")
    opts = args.parse_args()
    try:
        print("WASI_QA_RECEIPT", json.dumps(run(opts.archive), sort_keys=True))
    except (RuntimeError, subprocess.TimeoutExpired, OSError, ValueError, tarfile.TarError, zipfile.BadZipFile) as exc:
        code = str(exc)
        print("WASI_QA_FAILED", code if re.fullmatch(r"WASI_QA_[A-Z_]+", code) else type(exc).__name__)
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
