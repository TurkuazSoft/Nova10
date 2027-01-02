# Dosya Yolu: REPO_ROOT/tools/test_postgresql_local_restore.py
# Amac: PG restore capability ve sabit role/binding kontratları.
# Modul - Python Test | BURAK DEV STANDARD
import unittest,json
from unittest.mock import Mock,patch
from repositories.postgresql_workspace_restore_candidate import PostgreSQLWorkspaceRestoreCandidate
from repositories.postgresql_restore_grants import _columns
from services.web_workspace_session import WorkspaceSession
from controllers.postgresql_workspace_controller import PostgreSQLWorkspaceController

class RestoreScopeTests(unittest.TestCase):
    def setUp(self):
        self.session=WorkspaceSession();self.session.start()
        self.admission=Mock()
        self.restore=PostgreSQLWorkspaceRestoreCandidate(self.session,Mock(),self.admission,
                                                        role="nova10_restore")
        token,proof=self.session.login(self.session.issue())
        self.h={"Host":"127.0.0.1:12345","Origin":"http://127.0.0.1:12345","Content-Type":"application/json",
                "Cookie":"nova10_workspace_session="+token,"X-Nova10-CSRF":proof}
        self.origin="http://127.0.0.1:12345"

    def controller(self,restore):
        return PostgreSQLWorkspaceController(self.session,Mock(),RuntimeError,backup=Mock(),
            local_admission=self.admission,restore=restore)

    def test_exact_owner_and_session_only(self):
        for wrong in (PostgreSQLWorkspaceRestoreCandidate(self.session,Mock(),self.admission),
                      PostgreSQLWorkspaceRestoreCandidate(WorkspaceSession(),Mock(),self.admission,role="nova10_restore"),
                      PostgreSQLWorkspaceRestoreCandidate(self.session,Mock(),Mock(),role="nova10_restore")):
            with self.assertRaises(ValueError):self.controller(wrong)

    def test_opt_in_and_prebody_revocation(self):
        c=self.controller(self.restore)
        me=json.loads(c.handle("GET","/api/auth/me",self.h,b"",origin=self.origin).body)
        self.assertIn("workspace.backup",me["permissions"])
        self.assertNotIn("admin.panel.view",me["permissions"])
        self.assertTrue(c.backup_upload_admitted(self.h,self.origin))
        self.assertFalse(c.backup_upload_admitted({**self.h,"X-Nova10-CSRF":"bad"},self.origin))
        self.admission.current_owner.side_effect=PermissionError()
        self.assertFalse(c.backup_upload_admitted(self.h,self.origin))
        self.assertFalse(self.controller(None).backup_upload_admitted(self.h,self.origin))

    def test_disabled_restore_keeps_export_only(self):
        c=self.controller(None)
        me=json.loads(c.handle("GET","/api/auth/me",self.h,b"",origin=self.origin).body)
        self.assertEqual(c.handle("POST","/api/workspace/backup/inspect",self.h,b"{}",origin=self.origin).status,404)
        self.assertIn("workspace.backup.export",me["permissions"])
        self.assertNotIn("workspace.backup",me["permissions"])

    def test_column_grants_never_include_authority_or_broad_writes(self):
        grants=_columns()
        self.assertTrue(grants)
        self.assertTrue(all(row[0]=="data" and row[-1] is False for row in grants))
        self.assertFalse(any("knowledge_" in row[1] or row[2] in ("generation","job_generation","answer_role") for row in grants))
        self.assertTrue(all(row[1]=="preference_candidate_settings" and row[2] not in ("owner_id","id")
                            for row in grants if row[-2]=="UPDATE"))

if __name__=="__main__":unittest.main()
