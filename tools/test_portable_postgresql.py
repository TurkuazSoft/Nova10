# Dosya Yolu: REPO_ROOT/tools/test_portable_postgresql.py
# Amac: Portable PostgreSQL yerel payload guvenligi ve yeniden kullanimi.
# Modul - Python Test | BURAK DEV STANDARD
import hashlib
import os
import tempfile
import unittest
from pathlib import Path
from threading import Event
from unittest.mock import patch

from tools import portable_postgresql as pg


class PortablePostgreSQLTests(unittest.TestCase):
    def setUp(self):
        self.tmp=tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.base=Path(self.tmp.name).resolve()
        self.app=self.base/"app"
        self.app.mkdir()
        self.ins=pg.PortablePostgreSQLInstaller(self.app)

    def test_stage_cleanup_unique_and_keeps_existing(self):
        previous=self.app/".prepare-existing"
        previous.mkdir();(previous/"keep").write_bytes(b"existing")
        with pg.owned_stage(self.app,".prepare-") as stage:
            self.assertEqual(stage.parent,self.app)
            self.assertNotEqual(stage,previous)
            (stage/"temporary").write_bytes(b"test")
        self.assertFalse(stage.exists())
        self.assertEqual((previous/"keep").read_bytes(),b"existing")
        with self.assertRaisesRegex(pg.PortablePostgreSQLError,"STAGE_PREFIX"):
            with pg.owned_stage(self.app,"other-"):
                pass
        with self.assertRaisesRegex(RuntimeError,"fixture"):
            with pg.owned_stage(self.app,".prepare-") as failed:
                raise RuntimeError("fixture")
        self.assertFalse(failed.exists())

    def test_no_implicit_download(self):
        with patch.object(pg,"fetch_official") as fetch:
            with self.assertRaisesRegex(pg.PortablePostgreSQLError,"ACQUISITION_REQUIRED"):
                self.ins.prepare()
            fetch.assert_not_called()
        self.assertFalse(self.ins.install_dir.exists())

    def test_unknown_install_preserved(self):
        self.ins.install_dir.mkdir(parents=True)
        value=self.ins.install_dir/"existing.txt"
        value.write_bytes(b"existing")
        with self.assertRaises(pg.PortablePostgreSQLError):
            self.ins.prepare(allow_download=True)
        self.assertEqual(value.read_bytes(),b"existing")

    def test_bad_archive_not_published(self):
        archive=self.base/"wrong.zip"
        archive.write_bytes(b"wrong")
        with self.assertRaisesRegex(pg.PortablePostgreSQLError,"ARCHIVE_SIZE"):
            self.ins.prepare(archive=archive)
        self.assertFalse(self.ins.install_dir.exists())
        self.assertEqual(archive.read_bytes(),b"wrong")
        self.assertEqual(list(self.ins.base.glob(".prepare-*")),[])

    def test_cancel_prevents_writes(self):
        cancel=Event();cancel.set()
        with self.assertRaisesRegex(pg.PortablePostgreSQLError,"CANCELLED"):
            self.ins.prepare(cancel=cancel,allow_download=True)
        self.assertFalse(self.ins.base.exists())

    def test_exact_manifest_cannot_authorize_extra_bytes(self):
        # Test-only pins; official full archive is exercised by Windows native gate.
        files={"pgsql/share/sample":b"demo"}
        inventory={k:hashlib.sha256(v).hexdigest() for k,v in files.items()}
        with patch.multiple(pg,INVENTORY_COUNT=1,INVENTORY_SHA=pg.inventory_digest(inventory),
                           PINS={},BIN_DLLS=set(),NOTICES=set()):
            if os.name=="nt":
                self.ins._base()
            self.ins.install_dir.mkdir(parents=True)
            import json
            marker={"version":pg.VERSION,"archive_sha256":pg.PG_SHA,"inventory_sha256":pg.INVENTORY_SHA,"count":1}
            (self.ins.install_dir/pg.MARKER).write_text(json.dumps(marker),encoding="utf-8")
            for name,data in files.items():
                p=self.ins.install_dir/name;p.parent.mkdir(parents=True);p.write_bytes(data)
            self.assertEqual(self.ins.prepare().file_count,1)
            (self.ins.install_dir/"unknown.txt").write_bytes(b"keep")
            with self.assertRaisesRegex(pg.PortablePostgreSQLError,"INVENTORY_PIN"):
                self.ins.prepare()
            self.assertEqual((self.ins.install_dir/"unknown.txt").read_bytes(),b"keep")
            (self.ins.install_dir/"unknown.txt").unlink()
            (self.ins.install_dir/"pgsql/share/sample").write_bytes(b"other")
            with self.assertRaisesRegex(pg.PortablePostgreSQLError,"INVENTORY_PIN"):
                self.ins.prepare()
            self.assertEqual((self.ins.install_dir/"pgsql/share/sample").read_bytes(),b"other")

    def test_redirected_runtime_rejected(self):
        target=self.base/"other";target.mkdir()
        try:
            (self.app/"runtime").symlink_to(target,target_is_directory=True)
        except OSError:
            self.skipTest("OS symlink creation not allowed")
        with self.assertRaisesRegex(pg.PortablePostgreSQLError,"PATH_REDIRECTED"):
            self.ins.prepare(allow_download=True)
        self.assertEqual(list(target.iterdir()),[])

    def test_archive_paths_and_vendor_scope(self):
        for name in ("../x","/x","pgsql/../x","pgsql/CON.txt","pgsql/a:ads","pgsql/x. ","pgsql\\x"):
            with self.subTest(name=name), self.assertRaises(pg.PortablePostgreSQLError):
                pg.clean_relative(name)
        self.assertTrue(pg.approved_url(pg.PG_URL))
        for url in ("https://get.enterprisedb.com.evil.example/x","file:///x",pg.PG_URL+"?x=1",pg.PG_URL.replace("https:","http:")):
            self.assertFalse(pg.approved_url(url))


if __name__=="__main__":
    unittest.main()
