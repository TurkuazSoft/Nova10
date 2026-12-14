# Dosya Yolu: REPO_ROOT/scripts/package-alpha-windows.py
# Amac: Windows x64 CLI QA ZIP paketi ve relocation smoke testi
# Modul - Python
# Version: 0.1.0
# Aciklama: Unsigned test artifact; no install or production release
# Bagimli Oldugu Katman: Tool | Test

import argparse
import hashlib
import json
import os
import re
import struct
import sys
import subprocess
import tempfile
import zipfile
from pathlib import Path

MAX_BINARY = 64 * 1024 * 1024
CHANNEL = "alpha-qa"
ARCH = "x86_64-pc-windows-msvc"
EXE = "nova10.exe"
MANIFEST = "manifest.json"
GUIDE = "TEST-README.txt"
LIVE_PROBE = "ollama_live_probe.py"


def require(condition, message):
    if not condition:
        raise RuntimeError(message)


def sha256(data):
    return hashlib.sha256(data).hexdigest()


def verify_pe(data):
    require(64 <= len(data) <= MAX_BINARY and data[:2] == b"MZ", "Invalid PE")
    offset = struct.unpack_from("<I", data, 60)[0]
    require(offset + 6 <= len(data), "Truncated PE header")
    require(data[offset:offset + 4] == b"PE\0\0", "Invalid PE signature")
    require(struct.unpack_from("<H", data, offset + 4)[0] == 0x8664, "Not x64")


def smoke(binary, version, cwd):
    def run(args, input_data=b"", code=0, timeout=15):
        result = subprocess.run(
            [str(binary), *args], cwd=cwd, input=input_data,
            capture_output=True, timeout=timeout, check=False,
        )
        if result.returncode != code:
            # Only known diagnostic identifiers, never raw child output.
            reasons = ("UnsupportedPlatform", "InvalidPython", "UnsupportedPythonVersion",
                       "TkUnavailable", "InvalidPreferences", "CurrentExecutable",
                       "Launch", "SourceDelivery", "ChildFailure")
            reason = next((item for item in reasons
                           if ("başlatılamadı: " + item + "\n").encode("utf-8")
                           in result.stderr.replace(b"\r\n", b"\n")), "UNKNOWN")
            raise RuntimeError(
                f"CLI {args[0]} returned {result.returncode}; expected {code}; reason={reason}"
            )
        return result.stdout.decode("utf-8").strip()

    require(run(["--version"]) == f"NOVA10 {version}", "Version mismatch")
    require("Usage: nova10" in run(["--help"]), "Help mismatch")
    result = run(["chat", "--provider", "fixture"], "Merhaba Türkiye\n".encode())
    require(result == "[FIXTURE - AI MODELİ DEĞİL] Girdi alındı: 16 UTF-8 bayt.", "Fixture mismatch")
    run(["execute"], code=2)
    require(run(["gui", "--python", sys.executable, "--smoke"], timeout=40)
            == "[PASS] Windows Tk fixture window, reply and reset", "GUI smoke mismatch")


# @dev-id NOVA10-TOOL-002
# @purpose Build edilen native CLI icin exact inventory ve tasinabilirlik kaniti.
# @contract Trusted build input, new output directory, no release/signing/install.
def package(args):
    require(os.name == "nt", "Windows runner required")
    require(args.binary.is_absolute() and args.binary.is_file(), "Trusted absolute binary required")
    require(args.output.is_absolute() and not args.output.exists(), "New absolute output required")
    require(re.fullmatch(r"[0-9a-f]{40}", args.commit), "Invalid source SHA")
    require(re.fullmatch(r"[0-9a-f]{40}", args.head), "Invalid PR head SHA")
    require(re.fullmatch(r"[0-9]+", args.run), "Invalid run ID")
    require(re.fullmatch(r"[0-9]+\.[0-9]+\.[0-9]+", args.version), "Invalid version")
    with args.binary.open("rb") as stream:
        binary = stream.read(MAX_BINARY + 1)
    verify_pe(binary)
    guide = (
        "NOVA10 unsigned Alpha QA test artifact. Not a production release.\n"
        "Extract nova10.exe; no installation is performed.\n"
        "Run nova10.exe --help or nova10.exe chat --provider fixture.\n"
        "Desktop: nova10.exe gui --python ABSOLUTE_TRUSTED_PYTHON\n"
        "Desktop requires Python with Tk installed; select fixture or Ollama.\n"
        "Fixture is not AI. Real inference requires separately configured\n"
        "trusted Python 3.10+ and a local-only Ollama server with an installed model.\n"
        "Neither dependency nor a model is bundled. Real model test: NOT RUN.\n"
        "Optional live test: start your trusted local-only Ollama and then run\n"
        "python -I -S ollama_live_probe.py --binary ABSOLUTE_EXE --model NAME:TAG\n"
        "The probe checks three exact Turkish and memory answers in one session.\n"
        "No model is downloaded; a PASS is not general quality or authenticity proof.\n"
    ).encode("utf-8")
    probe_path = Path(__file__).resolve().parents[1] / "crates" / "nova10-cli" / "tests" / LIVE_PROBE
    with probe_path.open("rb") as stream:
        live_probe = stream.read(65537)
    require(len(live_probe) <= 65536, "Oversized live probe")
    compile(live_probe, LIVE_PROBE, "exec")
    members = {EXE: binary, GUIDE: guide, LIVE_PROBE: live_probe}
    manifest = {
        "schema": 1, "product": "NOVA10", "version": args.version,
        "channel": CHANNEL, "architecture": ARCH, "source_commit": args.commit,
        "pr_head": args.head, "ci_run": args.run, "toolchain": args.toolchain,
        "builder": "scripts/package-alpha-windows.py",
        "signature": "unsigned", "real_model_test": "NOT RUN",
        "files": {name: {"bytes": len(data), "sha256": sha256(data)}
                  for name, data in members.items()},
    }
    members[MANIFEST] = (json.dumps(manifest, indent=2, sort_keys=True) + "\n").encode()
    args.output.mkdir()
    archive = args.output / "nova10-windows-x64-alpha-qa.zip"
    with zipfile.ZipFile(archive, "x", zipfile.ZIP_DEFLATED) as bundle:
        for name, data in members.items():
            bundle.writestr(name, data)
    with tempfile.TemporaryDirectory(prefix="nova10-alpha-") as temporary:
        root = Path(temporary)
        relocated = root / "Taşınabilir test alanı"
        relocated.mkdir()
        other_cwd = root / "unrelated cwd"
        other_cwd.mkdir()
        with zipfile.ZipFile(archive) as bundle:
            require(sorted(bundle.namelist()) == sorted(members), "Inventory mismatch")
            require(bundle.testzip() is None, "ZIP CRC mismatch")
            for name, expected in members.items():
                require(bundle.read(name) == expected, "ZIP member mismatch")
                (relocated / name).write_bytes(expected)
        for name, record in manifest["files"].items():
            actual = (relocated / name).read_bytes()
            require(len(actual) == record["bytes"] and sha256(actual) == record["sha256"],
                    "Extracted file integrity mismatch")
        smoke(relocated / EXE, args.version, other_cwd)
    archive_bytes = archive.read_bytes()
    record = {"file": archive.name, "bytes": len(archive_bytes),
              "sha256": sha256(archive_bytes), "source_commit": args.commit,
              "pr_head": args.head, "ci_run": args.run, "smoke": "PASS", "gui_fixture_smoke": "PASS"}
    (args.output / "artifact-verification.json").write_text(
        json.dumps(record, indent=2, sort_keys=True) + "\n", encoding="utf-8",
    )
    print("[PASS] Windows x64 ZIP inventory, SHA-256 and relocated CLI and Tk GUI fixture smoke")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--binary", type=Path, required=True)
    parser.add_argument("--output", type=Path, required=True)
    for option in ("version", "commit", "head", "run", "toolchain"):
        parser.add_argument("--" + option, required=True)
    package(parser.parse_args())


if __name__ == "__main__":
    main()
