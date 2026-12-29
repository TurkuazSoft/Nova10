# Dosya Yolu: REPO_ROOT/tools/test_portable_ollama.py
# Amac: Portable Ollama paket dogrulama ve atomik kurulum regresyonu
# Modul - Python Test
# Version: 0.1.0
# Aciklama: Izole sentetik ZIP; gercek vendor runtime veya model degil
# Bagimli Oldugu Katman: Tool | Test

import hashlib
import json
import tempfile
import unittest
import zipfile
from pathlib import Path
from threading import Event

from tools.portable_ollama import Asset, PortableOllamaInstaller, PortableOllamaError, _payload_digest, _asset_url, STAGING_MARKER


class PortableOllamaInstallTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.app = Path(self.tmp.name).resolve() / "app"
        self.app.mkdir()
        self.archive = self.app.parent / "asset.zip"

    def make_asset(self, files, *, wrong_hash=False):
        with zipfile.ZipFile(self.archive, "w", compression=zipfile.ZIP_DEFLATED) as z:
            for name, data in files:
                z.writestr(name, data)
        contents = self.archive.read_bytes()
        asset = Asset("0.0.0-test", len(contents),
                      "0" * 64 if wrong_hash else hashlib.sha256(contents).hexdigest())
        calls = []
        def fetch(path, _asset, progress, cancel):
            calls.append(path)
            path.write_bytes(contents)
            progress("downloading", len(contents), len(contents))
        installer = PortableOllamaInstaller(self.app, asset=asset, fetch=fetch, minimum_free=0)
        return installer, calls

    def test_atomic_install_then_reuse_no_model_download(self):
        install, calls = self.make_asset([("ollama.exe", b"MZfixture"), ("lib/runner.dll", b"data")])
        stages = []
        exe = install.prepare(lambda *args: stages.append(args), Event())
        self.assertEqual(exe.read_bytes(), b"MZfixture")
        self.assertEqual((exe.parent / "lib" / "runner.dll").read_bytes(), b"data")
        self.assertEqual(len(calls), 1)
        self.assertEqual(install.prepare(lambda *a: None, Event()), exe)
        self.assertEqual(len(calls), 1)
        self.assertFalse((self.app / "runtime" / "ollama" / "models").exists())
        self.assertFalse(list((self.app / "runtime" / "ollama").glob(".prepare-*")))
        self.assertIn("verifying", [s[0] for s in stages])

    def test_legacy_layout_preserved_without_duplicate_download(self):
        install, calls = self.make_asset([("ollama.exe", b"MZfixture")])
        legacy = self.app / "ollama"
        legacy.mkdir()
        (legacy / "saved-model").write_bytes(b"preserve")
        with self.assertRaisesRegex(PortableOllamaError, "OLLAMA_LEGACY_LAYOUT"):
            install.prepare(lambda *a: None, Event())
        self.assertEqual((legacy / "saved-model").read_bytes(), b"preserve")
        self.assertFalse(install.base.exists())
        self.assertEqual(calls, [])
        # An empty new folder is not enough to duplicate the old download.
        install.base.mkdir()
        with self.assertRaisesRegex(PortableOllamaError, "OLLAMA_LEGACY_LAYOUT"):
            install.prepare(lambda *a: None, Event())
        self.assertEqual(calls, [])

    def test_bad_hash_never_publishes_payload(self):
        install, _ = self.make_asset([("ollama.exe", b"MZfixture")], wrong_hash=True)
        with self.assertRaisesRegex(PortableOllamaError, "OLLAMA_ARCHIVE_HASH"):
            install.prepare(lambda *a: None, Event())
        self.assertFalse(install.install_dir.exists())
        self.assertFalse(list((self.app / "runtime" / "ollama").glob(".prepare-*")))

    def test_existing_invalid_payload_preserved(self):
        install, calls = self.make_asset([("ollama.exe", b"MZfixture")])
        exe = install.prepare(lambda *a: None, Event())
        exe.write_bytes(b"changed")
        with self.assertRaisesRegex(PortableOllamaError, "OLLAMA_EXISTING_INVALID"):
            install.prepare(lambda *a: None, Event())
        self.assertEqual(exe.read_bytes(), b"changed")
        self.assertEqual(len(calls), 1)

    def test_pinned_payload_denies_modified_marker_and_binary(self):
        from dataclasses import replace
        install, calls = self.make_asset([("ollama.exe", b"MZfixture")])
        install.asset = replace(install.asset, payload_sha256=_payload_digest({
            "ollama.exe":hashlib.sha256(b"MZfixture").hexdigest()}))
        exe=install.prepare(lambda *a: None,Event())
        marker=exe.parent/".nova10-ollama-install.json"
        data=json.loads(marker.read_text())
        exe.write_bytes(b"changed")
        data["files"]["ollama.exe"]=hashlib.sha256(b"changed").hexdigest()
        marker.write_text(json.dumps(data))
        with self.assertRaisesRegex(PortableOllamaError,"OLLAMA_EXISTING_INVALID"):
            install.prepare(lambda *a: None,Event())
        self.assertEqual(len(calls),1)

    def test_download_host_and_protocol_allowlist(self):
        for target in ("https://release-assets.githubusercontent.com/example",
                       "https://github.com/ollama/ollama/releases/download/v0.40.26/a.zip"):
            self.assertTrue(_asset_url(target))
        for target in ("http://github.com/a", "https://github.com.evil.invalid/a",
                       "https://evil.invalid/a", "https://user:secret@github.com/a",
                       "https://github.com:1234/a", "https://github.com/a#fragment"):
            self.assertFalse(_asset_url(target))

    def test_dangerous_names_rejected(self):
        for name in ("../escape.exe", "/abs.exe", "C:/bad.exe", "lib/../../escape", "lib\\bad.dll",
                     "NUL.txt", "lib/a:stream", "lib/trailing.", "lib/COM1.dll", "lib/ trailing "):
            with self.subTest(name=name):
                install, _ = self.make_asset([("ollama.exe", b"MZfixture"), (name, b"bad")])
                with self.assertRaises(PortableOllamaError):
                    install.prepare(lambda *a: None, Event())
                self.assertFalse(install.install_dir.exists())
        self.assertFalse((self.app.parent/"escape.exe").exists())

    def test_case_and_file_directory_collisions(self):
        for files in ([("Lib/a.dll", b"1"), ("lib/A.dll", b"2")],
                      [("lib", b"1"), ("lib/a.dll", b"2")]):
            install, _ = self.make_asset([("ollama.exe", b"MZfixture"), *files])
            with self.assertRaises(PortableOllamaError):
                install.prepare(lambda *a: None, Event())
            self.assertFalse(install.install_dir.exists())

    def test_interrupted_known_partial_recovered_unknown_preserved(self):
        install, calls=self.make_asset([("ollama.exe",b"MZfixture")])
        owned=install.base/".prepare-interrupted"
        unknown=install.base/".prepare-unknown"
        owned.mkdir(parents=True)
        unknown.mkdir()
        (owned/STAGING_MARKER).write_text(json.dumps({
            "archive_sha256":install.asset.sha256,"stage":owned.name}))
        (owned/"asset.zip").write_bytes(b"partial")
        (unknown/"keep").write_bytes(b"do not delete")
        install.prepare(lambda *a: None,Event())
        self.assertFalse(owned.exists())
        self.assertEqual((unknown/"keep").read_bytes(),b"do not delete")
        self.assertEqual(len(calls),1)

    def test_cancelled_before_install_and_existing_models_untouched(self):
        store = self.app / "runtime" / "ollama" / "models"
        store.mkdir(parents=True)
        (store / "existing").write_bytes(b"keep")
        install, calls = self.make_asset([("ollama.exe", b"MZfixture")])
        cancel = Event()
        cancel.set()
        with self.assertRaisesRegex(PortableOllamaError, "OLLAMA_PREPARE_CANCELLED"):
            install.prepare(lambda *a: None, cancel)
        self.assertEqual(calls, [])
        self.assertEqual((store / "existing").read_bytes(), b"keep")


if __name__ == "__main__":
    unittest.main()
