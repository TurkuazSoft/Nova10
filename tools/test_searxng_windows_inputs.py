# Dosya Yolu: REPO_ROOT/tools/test_searxng_windows_inputs.py
# Amac: SearXNG portable input staging contract, no provider or runtime launch.
# Modul - Python Test | BURAK DEV STANDARD
import base64
import csv
import hashlib
import io
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch
import zipfile

from tools import verify_searxng_windows_inputs as stage


class WindowsInputs(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.root = Path(self.temp.name).resolve()

    def test_exact_lock_and_patch(self):
        rows = stage.inputs()
        self.assertEqual(len(rows), 36)
        self.assertEqual(sum(x["bytes"] for x in rows), 24543942)
        self.assertEqual(len({x["name"] for x in rows}), 36)
        self.assertTrue(all(x["license_file_paths"] for x in rows))
        self.assertEqual(next(r for r in rows if r["name"]=="colorama")["version"],"0.4.6")
        self.assertEqual(stage.sha((stage.ROOT/"windows-valkey-diagnostics.patch").read_bytes()),stage.PATCH_SHA)

    def test_frozen_metadata_is_only_literal_identity(self):
        import ast
        raw=(stage.ROOT/"windows-version-frozen.py").read_bytes()
        self.assertEqual(stage.sha(raw),stage.FROZEN_SHA)
        tree=ast.parse(raw)
        self.assertEqual(len(tree.body),5)
        self.assertTrue(all(isinstance(node,ast.Assign) and isinstance(node.value,ast.Constant)
                            and isinstance(node.value.value,str) for node in tree.body))
        values={node.targets[0].id:node.value.value for node in tree.body}
        self.assertEqual(values["GIT_BRANCH"],stage.SOURCE)
        self.assertIn("66aa12c6f+dirty",values["VERSION_STRING"])

    def wheel(self, *, missing=False, bad_hash=False, hook=False, notice=True):
        dist = "fixture-1.0.dist-info/"
        license_path = dist+"licenses/LICENSE"
        entries = {"fixture.py":b"pass\n", dist+"METADATA":b"Name: fixture\nVersion: 1.0\nLicense-Expression: MIT\n\n"}
        if notice:entries[license_path]=b"LICENSE"
        if hook:entries["malicious.pth"]=b"import fixture"
        record = io.StringIO(newline="")
        writer = csv.writer(record)
        for path, raw in entries.items():
            if missing and path=="fixture.py":continue
            digest=base64.urlsafe_b64encode(hashlib.sha256(raw).digest()).rstrip(b"=").decode()
            if bad_hash and path=="fixture.py":digest="0"*43
            writer.writerow((path,"sha256="+digest,len(raw)))
        writer.writerow((dist+"RECORD","",""))
        entries[dist+"RECORD"]=record.getvalue().encode()
        archive=self.root/"fixture-1.0-py3-none-any.whl"
        with zipfile.ZipFile(archive,"w") as z:
            for path,raw in entries.items():z.writestr(path,raw)
        row={"name":"fixture","version":"1.0","sha256":stage.qa.digest(archive),
             "bytes":archive.stat().st_size,"license_expression":"MIT","license_file_paths":[license_path]}
        return archive,row

    def test_record_closure_and_notice(self):
        self.assertEqual(stage.validate_wheel(*self.wheel()),3)
        for kwargs,code in (({"missing":True},"RECORD_CLOSURE"),({"bad_hash":True},"RECORD_HASH"),
                            ({"hook":True},"WHEEL_PATH"),({"notice":False},"WHEEL_NOTICE")):
            with self.subTest(kwargs=kwargs), self.assertRaisesRegex(RuntimeError,code):
                stage.validate_wheel(*self.wheel(**kwargs))

    def test_wrong_input_pin(self):
        archive,row=self.wheel()
        row["sha256"]="0"*64
        with self.assertRaisesRegex(RuntimeError,"INPUT_PIN"):stage.validate_wheel(archive,row)

    def test_inventory_bounded_and_case_safe(self):
        (self.root/"a").write_bytes(b"1234")
        self.assertEqual(stage.inventory(self.root)["a"]["sha256"],stage.sha(b"1234"))
        with patch.object(stage,"MAX_BYTES",3), self.assertRaisesRegex(RuntimeError,"INVENTORY"):
            stage.inventory(self.root)
        # Windows cannot create both names on case-insensitive filesystems.
        if not (self.root/"A").exists():
            (self.root/"A").write_bytes(b"same")
            with self.assertRaisesRegex(RuntimeError,"INVENTORY"):stage.inventory(self.root)

    def test_wrong_patch_preimage_no_mutation(self):
        target=self.root/"valkeydb.py"
        raw=b"import pwd\n"
        target.write_bytes(raw)
        with self.assertRaisesRegex(RuntimeError,"INPUT_PIN"):stage.patch_valkey(target)
        self.assertEqual(target.read_bytes(),raw)


if __name__=="__main__":
    unittest.main()
