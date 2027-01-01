# Dosya Yolu: REPO_ROOT/tools/test_postgresql_windows_provision.py
# Amac: Sabit yeni PostgreSQL cluster native initdb komut kapsami.
# Modul - Python Test | BURAK DEV STANDARD
import os
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

from tools.portable_postgresql import PortablePostgreSQLError
from tools.postgresql_windows_provision import _fixed_init_args, prepare_owned_windows_cluster


class FixedInitTests(unittest.TestCase):
    def setUp(self):
        self.temp=tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.root=Path(self.temp.name).resolve()
        self.share=self.root/"share"
        self.share.mkdir()
        self.stage=self.root/(".cluster-stage-"+"a"*32)
        self.stage.mkdir()
        self.target=self.stage/"db"
        self.pw=self.stage/"pw"
        self.pw.write_bytes(b"a"*64+b"\n")
        self.role="nova10_bootstrap"
        self.args=("initdb","-D",str(self.target),"-L",str(self.share),"-U",self.role,
                   "-A","scram-sha-256","--pwfile",str(self.pw),"--locale=C","--encoding=UTF8")

    def validate(self,args=None,target=None,role=None):
        return _fixed_init_args(self.root,self.share,role or self.role,target or self.target,
                                self.args if args is None else args)

    def test_expected_new_owned_stage(self):
        self.assertEqual(self.validate(),self.args)
        self.pw.write_bytes(b"a"*64+b"\r\n")
        self.assertEqual(self.validate(),self.args)

    def test_extra_argument_and_unsafe_auth_refused(self):
        for args in (self.args+("--no-sync",),self.args+("--show",),
                     tuple("trust" if a=="scram-sha-256" else a for a in self.args),
                     tuple("postgres" if a==self.role else a for a in self.args)):
            with self.subTest(args=args),self.assertRaisesRegex(PortablePostgreSQLError,"PG_INIT_COMMAND"):
                self.validate(args)
        with self.assertRaisesRegex(PortablePostgreSQLError,"PG_INIT_COMMAND"):
            self.validate(role="postgres")

    def test_target_and_stage_exact(self):
        for target in (self.root/"db", self.stage/"another",self.root/"other"/"db"):
            with self.assertRaisesRegex(PortablePostgreSQLError,"PG_INIT_SCOPE"):
                self.validate(target=target)
        self.target.mkdir()
        with self.assertRaisesRegex(PortablePostgreSQLError,"PG_INIT_SCOPE"):
            self.validate()
        self.target.rmdir()
        (self.stage/"unexpected").write_bytes(b"preserve")
        with self.assertRaisesRegex(PortablePostgreSQLError,"PG_INIT_SCOPE"):
            self.validate()

    def test_password_file_required(self):
        for value in (b"",b"a"*67):
            self.pw.write_bytes(value)
            with self.assertRaisesRegex(PortablePostgreSQLError,"PG_INIT_SCOPE"):
                self.validate()

    def test_non_windows_refused_before_runtime_access(self):
        if os.name!="nt":
            with patch("tools.postgresql_windows_provision.PortablePostgreSQLInstaller") as installer:
                with self.assertRaisesRegex(PortablePostgreSQLError,"PG_JOB_WINDOWS_REQUIRED"):
                    prepare_owned_windows_cluster(None,None,password="a"*64)
                installer.assert_not_called()


if __name__=="__main__":
    unittest.main()
