# Dosya Yolu: REPO_ROOT/tools/test_postgresql_local_workspace.py
# Amac: Yerel PG workspace capability ve native API deny.
# Modul - Python Test | BURAK DEV STANDARD
import io
import json
import unittest
from unittest.mock import Mock
from controllers.postgresql_workspace_controller import PostgreSQLWorkspaceController
from services.web_workspace_session import WorkspaceSession
from tools.postgresql_local_workspace import _NoControlPlane, run_local_workspace
from services.control_plane_contracts import ControlPlaneRequest
from tools.portable_postgresql import PortablePostgreSQLError

class LocalWorkspaceTests(unittest.TestCase):
    def test_noninteractive_refused(self):
        with self.assertRaises(PortablePostgreSQLError):
            run_local_workspace(source=io.StringIO("EVET\n"),output=io.StringIO())

    def test_no_control_plane(self):
        result=_NoControlPlane().handle(ControlPlaneRequest(
            method="GET",path="/v1/runtime/status",headers={},body=b"",request_id="test"))
        self.assertEqual(result.status_code,401)

    def test_scoped_status_and_revocation(self):
        session=WorkspaceSession()
        session.start()
        admission=Mock()
        c=PostgreSQLWorkspaceController(session,Mock(),RuntimeError,backup=Mock(),local_admission=admission)
        token,proof=session.login(session.issue())
        hdr={"Host":"127.0.0.1:12345","Origin":"http://127.0.0.1:12345",
             "Cookie":"nova10_workspace_session="+token,"X-Nova10-CSRF":proof}
        def call(path,headers=hdr):
            return c.handle("GET",path,headers,b"",origin="http://127.0.0.1:12345")
        raw=json.loads(call("/api/auth/me").body)
        self.assertTrue(raw["workspace_ready"])
        self.assertIn("workspace.backup.export",raw["permissions"])
        self.assertNotIn("workspace.backup",raw["permissions"])
        self.assertNotIn("admin.panel.view",raw["permissions"])
        self.assertEqual(call("/api/models").status,404)
        admission.current_owner.side_effect=PermissionError()
        self.assertEqual(call("/api/auth/me").status,403)
        self.assertEqual(call("/api/models").status,403)

if __name__=="__main__": unittest.main()
