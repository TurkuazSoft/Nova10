# Dosya Yolu: REPO_ROOT/tools/test_coding_notices.py
# Amac: Pinli upstream notice kapsami ve fail-closed arsiv kontrolleri
import hashlib
import json
from pathlib import Path
import tempfile
import unittest
import zipfile
from tools import collect_coding_notices as qa

class CodingNoticesTests(unittest.TestCase):
    def test_target_closure_and_source_pins(self):
        raw=qa.LOCK.read_bytes()
        self.assertEqual(raw,qa.canonical(json.loads(raw)))
        lock=json.loads(raw)
        cargo=qa.LOCK.parents[1]/"Cargo.lock"
        self.assertEqual(qa.sha_file(cargo),lock["nova10_host"]["cargo_lock_sha256"])
        rows=lock["packages"]
        self.assertEqual(len(rows),239)
        self.assertEqual(sum("crate_sha256" in p for p in rows),200)
        self.assertEqual(sum("linux" in p["targets"] for p in rows),232)
        self.assertEqual(sum("windows" in p["targets"] for p in rows),236)
        self.assertEqual(len(lock["fixed_notices"]),18)
        self.assertEqual(len(lock["nova10_host"]["packages"]),14)
        for p in rows:
            if p["name"] in ("ittapi","ittapi-sys"):
                self.assertEqual(p["selected_license"],"BSD-3-Clause")
            if p["name"]=="option-ext":
                self.assertTrue(p["include_source_archive"])
        self.assertEqual(lock["wasmtime"]["sdk_linux_sha256"],"a700878350b2bd6ac51396504acb7c5ef89817dd8e72f9e8a7be5888396c65e2")

    def test_bad_outer_sha_and_noncanonical_index_refused(self):
        with tempfile.TemporaryDirectory() as temp:
            output=Path(temp)/"bad.zip"
            with zipfile.ZipFile(output,"w") as archive:
                archive.writestr("NOTICE-INDEX.json",b'{"schema":"x"}')
            with self.assertRaisesRegex(RuntimeError,"NOTICE_ARCHIVE_SHA"):
                qa.verify(output,"0"*64)
            with self.assertRaisesRegex(RuntimeError,"NOTICE_INDEX_CANONICAL"):
                qa.verify(output,hashlib.sha256(output.read_bytes()).hexdigest())
