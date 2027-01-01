# Dosya Yolu: REPO_ROOT/tools/test_postgresql_local_setup.py
# Amac: Açık yerel PostgreSQL kurulumu ve hesap kaydı sınırları.
# Modul - Python Test | BURAK DEV STANDARD
import io
from pathlib import Path
import unittest
from contextlib import contextmanager
from unittest.mock import Mock, patch

from services.project_memory_session import WindowsAccountObservation
from tools import postgresql_local_setup as setup
from tools.postgresql_cluster_layout import PreparedCluster
from tools.portable_postgresql import PortablePostgreSQLError


class Terminal(io.StringIO):
    def isatty(self):
        return True


class LocalSetupTests(unittest.TestCase):
    def setUp(self):
        self.a = WindowsAccountObservation("a"*64,(1,2),1)
        self.b = WindowsAccountObservation("b"*64,(3,4),2)
        self.job = object.__new__(setup.WindowsPostgresJob)
        self.job.port = 54321
        self.job.assert_workspace_target = Mock(return_value=Path("bin"))
        self.prepared = PreparedCluster(Path("isolated"),"id",(), "c"*64,"nova10_bootstrap")
        self.con = Mock()
        self.lookup = self.con.execute.return_value
        self.readbacks = []

    def test_confirmation_rejects_pipe_and_non_exact_approval(self):
        with self.assertRaises(PortablePostgreSQLError):
            setup._confirm(io.StringIO("EVET\n"), Terminal(), "setup")
        for reply in ("","evet\n","EVET","EVET extra\n","hayır\n"):
            self.assertFalse(setup._confirm(Terminal(reply),Terminal(),"setup"))
        self.assertTrue(setup._confirm(Terminal("EVET\n"),Terminal(),"setup"))

    def ensure(self, approval, *, rows, observe=None):
        self.lookup.fetchone.side_effect=rows
        @contextmanager
        def connect(*args):
            yield self.con
        with patch.object(setup,"_connect_fixed",side_effect=connect) as connections, \
                patch.object(setup,"require_loaded_driver"), \
                patch.object(setup,"read_role_password",return_value="c"*64), \
                patch.object(setup,"enroll_new_owner") as enroll:
            result=setup._ensure_owner(self.job,self.prepared,"a"*64,
                observe_now=observe or (lambda:self.a),before=self.a,approve=approval)
            self.readbacks=[len(connections.call_args_list),enroll.call_count]
            return result

    def test_existing_active_never_prompts_or_reenrolls(self):
        approval=Mock(side_effect=AssertionError)
        self.assertEqual(self.ensure(approval,rows=[("id",True),(1,),(1,),(1,)]),"existing")
        approval.assert_not_called()
        self.assertEqual(self.readbacks,[7,0])

    def test_existing_without_all_guards_refused(self):
        with self.assertRaises(PortablePostgreSQLError):
            self.ensure(Mock(),rows=[("id",True),(1,),(0,)])

    def test_cancelled_enrollment_no_write(self):
        self.assertEqual(self.ensure(lambda:False,rows=[None]),"cancelled")
        self.assertEqual(self.readbacks,[7,0])

    def test_approved_new_account_once(self):
        self.assertEqual(self.ensure(lambda:True,rows=[None,None,("id",True),(1,),(1,),(1,)]),"created")
        self.assertEqual(self.readbacks,[7,1])

    def test_changed_account_never_enrolls(self):
        current=[self.a]
        def drift():
            current[0]=self.b
            return True
        with self.assertRaisesRegex(PortablePostgreSQLError,setup.REFUSED):
            self.ensure(drift,rows=[None],observe=lambda:current[0])

    def test_inactive_and_fixture_role_refused(self):
        with self.assertRaises(PortablePostgreSQLError):
            self.ensure(Mock(),rows=[("id",False)])
        self.prepared=PreparedCluster(Path("isolated"),"id",(),"c"*64,"nova10_qa_bootstrap")
        with self.assertRaises(PortablePostgreSQLError):
            self.ensure(Mock(),rows=[])

    def test_no_platform_no_writes(self):
        if setup.os.name!="nt":
            with patch.object(setup,"PortablePostgreSQLInstaller") as installer:
                with self.assertRaises(PortablePostgreSQLError):
                    setup.run_local_setup(source=Terminal("EVET\n"),output=Terminal())
                installer.assert_not_called()

if __name__=="__main__":
    unittest.main()
