# Dosya Yolu: REPO_ROOT/tools/test_python_wasi_probe.py
# Amac: Sabit Python WASI QA paketi, pin ve manifest sinirlari
import hashlib
import json
from pathlib import Path
import tempfile
import unittest
import zipfile

from tools import verify_python_wasi as qa


class FixedPythonArchiveTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.root = Path(self.temp.name)
        src = self.root / "source"
        enc = src / "Lib/encodings"
        enc.mkdir(parents=True)
        (enc / "__init__.py").write_text("# synthetic only\n")
        (src / "Lib/os.py").write_text("# synthetic only\n")
        (src / "LICENSE").write_text("synthetic")
        self.wasm = self.root / "python.wasm"
        self.wasm.write_bytes(b"\x00asm\x01\x00\x00\x00" + bytes(1024))
        self.sha = "a" * 40
        self.zip = self.root / "source.zip"
        self.receipt = qa.package_runtime(src, self.wasm, self.zip, self.sha)

    def mutate(self, rewrite):
        with zipfile.ZipFile(self.zip) as z:
            values = [(i.filename, z.read(i.filename)) for i in z.infolist()]
        dest = self.root / "changed.zip"
        with zipfile.ZipFile(dest, "w") as z:
            for name, data in rewrite(values):
                qa.zip_write(z, name, data)
        return dest, qa.sha_file(dest)

    def test_exact_archive_and_pin(self):
        dest = self.root / "unpacked"
        manifest = qa.verify_and_extract(self.zip, self.receipt["archive_sha256"], self.sha, dest)
        self.assertEqual(manifest["payloads"][qa.WASM_PATH]["sha256"], qa.sha_file(self.wasm))
        self.assertEqual((dest / qa.WASM_PATH).read_bytes(), self.wasm.read_bytes())
        self.assertFalse(manifest["product_authority"])
        with self.assertRaisesRegex(RuntimeError, "PYTHON_WASI_QA_ARCHIVE_HASH"):
            qa.verify_and_extract(self.zip, "0" * 64, self.sha, self.root / "wrong")

    def test_exact_source_and_manifest_pins(self):
        with self.assertRaisesRegex(RuntimeError, "PYTHON_WASI_QA_MANIFEST"):
            qa.verify_and_extract(self.zip, self.receipt["archive_sha256"], "b"*40, self.root / "wrong-source")
        def rewrite(values):
            for name,data in values:
                if name == "manifest.json":
                    doc=json.loads(data);doc["inputs"]["wasi_sdk"]["sha256"]="0"*64
                    data=json.dumps(doc).encode()
                yield name,data
        archive, sha = self.mutate(rewrite)
        with self.assertRaisesRegex(RuntimeError, "PYTHON_WASI_QA_MANIFEST"):
            qa.verify_and_extract(archive,sha,self.sha,self.root/"wrong-pin")

    def test_payload_tampering_even_with_new_outer_hash(self):
        archive, sha = self.mutate(lambda values: [
            (name, b"0" * len(data) if name == qa.WASM_PATH else data) for name,data in values])
        with self.assertRaisesRegex(RuntimeError, "PYTHON_WASI_QA_PAYLOAD_HASH"):
            qa.verify_and_extract(archive,sha,self.sha,self.root/"tamper")

    def test_traversal_and_casefold_duplicate_refused(self):
        for name in ("runtime/lib/python3.14/../escape.py", "runtime/lib/python3.14/CON.py",
                     "runtime/lib/python3.14/x. ", "runtime/lib/python3.14/a:ads",
                     "runtime/lib/python3.14/a\\b.py","runtime/lib/python3.14/test/a.py"):
            self.assertFalse(qa.valid_payload_path(name),name)
        archive, sha = self.mutate(lambda values: [*values,("runtime/lib/python3.14/OS.py",b"duplicate")])
        with self.assertRaisesRegex(RuntimeError, "PYTHON_WASI_QA_ARCHIVE_COUNT"):
            qa.verify_and_extract(archive,sha,self.sha,self.root/"case")

    def test_no_product_runner_and_fixed_ci_binding(self):
        text=(Path(qa.__file__).parent/"fixtures/fixed_python_wasi_probe.c").read_text()
        self.assertIn("int main(void)",text)
        self.assertIn('wasi_config_preopen_dir(wasi, "fixture/runtime", "/runtime", false)',text)
        self.assertNotIn("wasi_config_inherit",text)
        self.assertNotIn("wasi_config_allow_ip_name_lookup",text)
        workflow=(Path(qa.__file__).parent.parent/".github/workflows/python-wasi-qa.yml").read_text()
        self.assertIn("contains(github.event.head_commit.message, '[python-wasi-qa]')",workflow)
        self.assertIn("EXPECTED_ARCHIVE_SHA256: ${{ needs.build-fixed-guest.outputs.archive_sha256 }}",workflow)
        self.assertIn("digest-mismatch: error",workflow)
        self.assertNotIn("release",workflow.replace("never a release",""))
