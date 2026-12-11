# Dosya Yolu: REPO_ROOT/crates/nova10-runtime/tests/fixtures/tpm_discovery_probe.py
# Amac: Windows ve Linux salt okunur TPM surum tanilamasi
# Modul - Python
# Version: 0.1.0
# Aciklama: TBS device info, sysfs ABI ve sinirli fixture testleri
# Bagimli Oldugu Katman: Test | OS

"""Diagnostic fixture only; never enroll, authorize, extend, or qualify a TPM."""

import argparse
import ctypes
import sys
import tempfile
import unittest
from pathlib import Path

TPM_VERSION_12 = 1
TPM_VERSION_20 = 2
TBS_SUCCESS = 0
TBS_E_TPM_NOT_FOUND = 0x8028400F
LOAD_LIBRARY_SEARCH_SYSTEM32 = 0x00000800
MAX_VERSION_BYTES = 16
LINUX_VERSION = Path("/sys/class/tpm/tpm0/tpm_version_major")


class DeviceInfo(ctypes.Structure):
    _fields_ = [
        ("struct_version", ctypes.c_uint32),
        ("tpm_version", ctypes.c_uint32),
        ("interface_type", ctypes.c_uint32),
        ("implementation_revision", ctypes.c_uint32),
    ]


def classify(version):
    if version == TPM_VERSION_20:
        return "TPM_2_0_REPORTED"
    if version == TPM_VERSION_12:
        return "TPM_1_2_REPORTED"
    return "UNKNOWN_VERSION"


def classify_windows(result, version):
    if result == TBS_E_TPM_NOT_FOUND:
        return "NOT_FOUND"
    if result != TBS_SUCCESS:
        return "UNAVAILABLE"
    return classify(version)


# @dev-id NOVA10-TOOL-TPM-001
# @purpose Yalniz OS tarafindan bildirilen TPM surumunu sorgular.
# @contract Test-only; no TBS context, raw command, provisioning or admission.
def windows_probe():
    try:
        library = ctypes.WinDLL("tbs.dll", winmode=LOAD_LIBRARY_SEARCH_SYSTEM32)
        query = library.Tbsi_GetDeviceInfo
        query.argtypes = [ctypes.c_uint32, ctypes.POINTER(DeviceInfo)]
        query.restype = ctypes.c_uint32
        info = DeviceInfo()
        info.struct_version = TPM_VERSION_20
        result = query(ctypes.sizeof(info), ctypes.byref(info))
        return classify_windows(result, info.tpm_version)
    except (OSError, AttributeError):
        return "UNAVAILABLE"


def parse_linux_version(raw):
    # The kernel ABI provides a decimal major version followed by LF.
    if raw == b"2\n":
        return classify(TPM_VERSION_20)
    if raw == b"1\n":
        return classify(TPM_VERSION_12)
    return "UNKNOWN_VERSION"


# @dev-id NOVA10-TOOL-TPM-002
# @purpose Kernel sysfs uzerinden tpm0 major version alanini sinirli okur.
# @contract No device-node open, raw TPM commands, identity or qualification.
def linux_probe(path=LINUX_VERSION):
    try:
        with path.open("rb") as stream:
            raw = stream.read(MAX_VERSION_BYTES + 1)
    except FileNotFoundError:
        return "VERSION_ENTRY_NOT_FOUND"
    except OSError:
        return "UNAVAILABLE"
    if len(raw) > MAX_VERSION_BYTES:
        return "UNKNOWN_VERSION"
    return parse_linux_version(raw)


class DiscoveryTests(unittest.TestCase):
    def test_windows_layout_and_results(self):
        self.assertEqual(ctypes.sizeof(DeviceInfo), 16)
        self.assertEqual(classify_windows(0, 2), "TPM_2_0_REPORTED")
        self.assertEqual(classify_windows(0, 1), "TPM_1_2_REPORTED")
        self.assertEqual(classify_windows(0, 0), "UNKNOWN_VERSION")
        self.assertEqual(classify_windows(TBS_E_TPM_NOT_FOUND, 2), "NOT_FOUND")
        self.assertEqual(classify_windows(0x80284002, 2), "UNAVAILABLE")

    def test_linux_exact_version(self):
        self.assertEqual(parse_linux_version(b"2\n"), "TPM_2_0_REPORTED")
        self.assertEqual(parse_linux_version(b"1\n"), "TPM_1_2_REPORTED")
        for raw in (b"", b"2", b"02\n", b"2\n1\n", b"\xff", b"3\n"):
            self.assertEqual(parse_linux_version(raw), "UNKNOWN_VERSION")

    def test_linux_file_boundary(self):
        with tempfile.TemporaryDirectory() as root:
            path = Path(root) / "version"
            self.assertEqual(linux_probe(path), "VERSION_ENTRY_NOT_FOUND")
            path.write_bytes(b"2\n")
            self.assertEqual(linux_probe(path), "TPM_2_0_REPORTED")
            path.write_bytes(b"2\n" + b"x" * MAX_VERSION_BYTES)
            self.assertEqual(linux_probe(path), "UNKNOWN_VERSION")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--probe", action="store_true")
    args = parser.parse_args()
    suite = unittest.defaultTestLoader.loadTestsFromTestCase(DiscoveryTests)
    if not unittest.TextTestRunner(verbosity=2).run(suite).wasSuccessful():
        return 1
    if args.probe:
        if sys.platform == "win32":
            status = windows_probe()
        elif sys.platform == "linux":
            status = linux_probe()
        else:
            status = "UNSUPPORTED_PLATFORM"
        print("[DIAGNOSTIC] TPM discovery: " + status)
    else:
        print("[NOT RUN] OS TPM discovery")
    print("[NOT QUALIFIED] TPM identity, NV transport, durability and rollback resistance")
    return 0


if __name__ == "__main__":
    sys.exit(main())
