# Dosya Yolu: REPO_ROOT/tools/test_postgresql_cluster_layout.py
# Amac: Ayri PGDATA, yeni cluster ve degistirilmis config reddi.
# Modul - Python Test | BURAK DEV STANDARD
from pathlib import Path
from unittest import TestCase
from tempfile import TemporaryDirectory
import os

from tools.postgresql_cluster_layout import prepare_fresh_cluster, open_prepared_cluster, PortablePostgreSQLError, CONFIGS, HBA, BOOTSTRAP_VAULT


class ClusterLayoutTests(TestCase):
    def setUp(self):
        self.tmp=TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.parent=Path(self.tmp.name).resolve()
        self.root=self.parent/"data"
        self.root.mkdir(mode=0o700)
        self.share=self.parent/"share"
        self.share.mkdir()
        self.calls=0

    def init(self,args,target):
        # Synthetic preparation seam only; actual initdb lives in native QA.
        self.calls+=1
        self.assertEqual(args[0],"initdb")
        self.assertEqual(args[args.index("-D")+1],str(target))
        self.assertEqual(args[args.index("-L")+1],str(self.share))
        self.assertEqual(args[args.index("-A")+1],"scram-sha-256")
        secret=Path(args[args.index("--pwfile")+1])
        self.assertEqual(secret.read_text("ascii"),"a"*64+"\n")
        self.assertNotIn("a"*64,args)
        target.mkdir()
        (target/"PG_VERSION").write_text("17\n",encoding="ascii")
        for name in ("base","global","pg_wal","pg_tblspc"):
            (target/name).mkdir()
        for name in CONFIGS:
            (target/name).write_bytes(b"# initdb fixture\n")

    def prepare(self,**kw):
        options={"bootstrap_role":"nova10_qa_bootstrap","password":"a"*64,
                 "windows":os.name=="nt","run_init":self.init}
        options.update(kw)
        return prepare_fresh_cluster(self.root,self.share,**options)

    def test_provision_no_plaintext_or_overlap(self):
        cluster=self.prepare()
        self.assertEqual(cluster.pgdata,self.root/"db")
        self.assertEqual((cluster.pgdata/"pg_hba.conf").read_bytes(),HBA)
        self.assertFalse(any(self.root.glob(".cluster-stage-*")))
        self.assertEqual(cluster.verify_stopped(),cluster)
        self.assertIn("listen_addresses=127.0.0.1",cluster.start_args(49234,windows=os.name=="nt")[-3])
        with self.assertRaisesRegex(PortablePostgreSQLError,"EXISTING"):
            self.prepare()
        self.assertEqual(self.calls,1)

    def test_failure_keeps_no_partial_or_secret(self):
        def fail(args,target):
            self.init(args,target)
            raise RuntimeError("SYNTHETIC_INIT_FAILURE")
        with self.assertRaisesRegex(RuntimeError,"SYNTHETIC_INIT_FAILURE"):
            self.prepare(run_init=fail)
        self.assertEqual(list(self.root.iterdir()),[])

    def test_existing_unknown_root_preserved(self):
        path=self.root/"existing";path.write_bytes(b"preserve")
        with self.assertRaisesRegex(PortablePostgreSQLError,"EXISTING"):
            self.prepare()
        self.assertEqual(path.read_bytes(),b"preserve")
        self.assertEqual(self.calls,0)

    def test_invalid_secret_and_unsafe_role(self):
        for options in ({"password":"bad\nvalue"},{"bootstrap_role":"postgres"}):
            with self.assertRaisesRegex(PortablePostgreSQLError,"BOOTSTRAP"):
                self.prepare(**options)
        self.assertEqual(self.calls,0)

    def test_live_or_stale_pid_and_config_tamper_refused(self):
        c=self.prepare()
        f=c.pgdata/"postmaster.pid";f.write_text("123\n",encoding="ascii")
        with self.assertRaisesRegex(PortablePostgreSQLError,"NOT_STOPPED"):
            c.start_args(24567,windows=os.name=="nt")
        self.assertTrue(f.exists());f.unlink()
        cfg=c.pgdata/"postgresql.conf";cfg.write_bytes(b"listen_addresses='*'\n")
        with self.assertRaisesRegex(PortablePostgreSQLError,"CONFIG_CHANGED"):
            c.start_args(24567,windows=os.name=="nt")
        self.assertEqual(cfg.read_bytes(),b"listen_addresses='*'\n")

    def test_tablespace_and_port_refusal(self):
        c=self.prepare()
        with self.assertRaisesRegex(PortablePostgreSQLError,"PORT"):
            c.start_args(0,windows=os.name=="nt")
        (c.pgdata/"pg_tblspc"/"unknown").mkdir()
        with self.assertRaisesRegex(PortablePostgreSQLError,"EXTERNAL_TABLESPACE"):
            c.verify_stopped()

    def test_reopen_existing_and_missing_vault_fail_closed(self):
        cluster=self.prepare()
        self.assertEqual(open_prepared_cluster(self.root),cluster)
        with self.assertRaisesRegex(PortablePostgreSQLError,"VAULT_REQUIRED"):
            cluster.read_bootstrap()
        (cluster.pgdata/BOOTSTRAP_VAULT).write_bytes(b"unbound")
        with self.assertRaisesRegex(PortablePostgreSQLError,"VAULT_UNBOUND"):
            open_prepared_cluster(self.root)
        self.assertEqual((cluster.pgdata/BOOTSTRAP_VAULT).read_bytes(),b"unbound")

    def test_vault_platform_guard_before_init(self):
        if os.name!="nt":
            with self.assertRaisesRegex(PortablePostgreSQLError,"VAULT_PLATFORM"):
                self.prepare(protect_bootstrap=True)
            self.assertEqual(self.calls,0)

    def test_bound_vault_reopen_tamper_and_marker_downgrade(self):
        import hashlib
        import json
        from unittest.mock import patch
        from tools.postgresql_cluster_layout import MARKER
        from tools.postgresql_bootstrap_vault import MAGIC
        cluster=self.prepare()
        marker=cluster.pgdata/MARKER
        original=json.loads(marker.read_text("utf-8"))
        raw=MAGIC+b"synthetic-cipher"
        vault=cluster.pgdata/BOOTSTRAP_VAULT
        vault.write_bytes(raw)
        record={**original,"credential_sha256":hashlib.sha256(raw).hexdigest(),
                "bootstrap_role":"nova10_qa_bootstrap"}
        marker.write_text(json.dumps(record),"utf-8")
        reopened=open_prepared_cluster(self.root)
        with patch("tools.postgresql_bootstrap_vault.unseal_bootstrap",return_value="b"*64) as native:
            self.assertEqual(reopened.read_bootstrap(),"b"*64)
            native.assert_called_once_with(cluster.cluster_id,"nova10_qa_bootstrap",raw)
            vault.write_bytes(raw+b"extra")
            with self.assertRaisesRegex(PortablePostgreSQLError,"VAULT_CHANGED"):
                reopened.read_bootstrap()
            marker.write_text(json.dumps(original),"utf-8")
            with self.assertRaisesRegex(PortablePostgreSQLError,"VAULT_UNBOUND"):
                open_prepared_cluster(self.root)
            marker.write_text(json.dumps(record),"utf-8")
            vault.unlink()
            with self.assertRaises(PortablePostgreSQLError):
                open_prepared_cluster(self.root)
            self.assertEqual(native.call_count,1)
