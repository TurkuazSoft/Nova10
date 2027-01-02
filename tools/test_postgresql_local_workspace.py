# Dosya Yolu: REPO_ROOT/tools/test_postgresql_local_workspace.py
# Amac: Yerel PG workspace capability ve native API deny.
# Modul - Python Test | BURAK DEV STANDARD
import io
import json
import unittest
from unittest.mock import Mock,patch
from controllers.postgresql_workspace_controller import PostgreSQLWorkspaceController
from services.web_workspace_session import WorkspaceSession
from tools.postgresql_local_workspace import _NoControlPlane, run_local_workspace, select_installed_ocr, select_installed_raster, workspace_listener
from services.control_plane_contracts import ControlPlaneRequest
from tools.portable_postgresql import PortablePostgreSQLError

class LocalWorkspaceTests(unittest.TestCase):
    def test_native_research_receipt_requires_exact_peer_result(self):
        from tools.verify_postgresql_windows_qa import expected_preferences_receipt, validate_preferences_receipt
        keys=("research_native_peer_http_fixture","research_owner_browser_fixture","research_native_peer_browser_fixture","research_page_preview_http","research_page_preview_browser_fixture","dataset_local_preview_browser")
        receipt=expected_preferences_receipt()
        validate_preferences_receipt(receipt)
        for key in keys:
            self.assertEqual(receipt[key],"PASS")
            missing=dict(receipt);del missing[key]
            for invalid in (missing,dict(receipt,**{key:"NOT_RUN"}),dict(receipt,unexpected="PASS")):
                with self.assertRaisesRegex(RuntimeError,"PG_QA_PREFERENCES_RECEIPT"):
                    validate_preferences_receipt(invalid)

    def test_noninteractive_refused(self):
        with self.assertRaises(PortablePostgreSQLError):
            run_local_workspace(source=io.StringIO("EVET\n"),output=io.StringIO())

    def test_ocr_opt_in_only_verified_installed_and_same_owner(self):
        from services.project_memory_session import WindowsAccountObservation
        owner=WindowsAccountObservation("a"*64,(1,2),1)
        other=WindowsAccountObservation("b"*64,(3,4),2)
        candidate=Mock()
        args=dict(app_root="test-root",pdf_bridge=Mock(),before=owner,source=Mock(),output=Mock())
        with patch("services.ocr_native_bridge.InstalledOcrCandidate",return_value=candidate) as build, \
                patch("tools.postgresql_local_workspace.read_windows_account",return_value=owner) as observation, \
                patch("tools.postgresql_local_workspace._confirm",return_value=True) as confirm:
            self.assertIsNone(select_installed_ocr(**{**args,"pdf_bridge":None}))
            build.assert_not_called()
            candidate.status.return_value=False
            self.assertIsNone(select_installed_ocr(**args))
            confirm.assert_not_called()
            candidate.status.return_value=True
            confirm.return_value=False
            self.assertIsNone(select_installed_ocr(**args))
            confirm.return_value=True
            self.assertIs(select_installed_ocr(**args),candidate)
            observation.side_effect=[owner,other]
            with self.assertRaises(PortablePostgreSQLError):
                select_installed_ocr(**args)
            observation.side_effect=[other]
            with self.assertRaises(PortablePostgreSQLError):
                select_installed_ocr(**args)

    def test_listener_forwards_only_host_bound_ocr(self):
        host=Mock()
        pdf,ocr=Mock(),Mock()
        with patch("tools.postgresql_local_workspace.ControlPlaneHttpServer") as server:
            server.return_value.start.return_value=("127.0.0.1",12345)
            with workspace_listener(host,{},pdf_bridge=pdf,ocr_bridge=ocr,raster_bridge=None) as url:
                self.assertEqual(url,"http://127.0.0.1:12345/")
                host.controller.assert_called_once_with({},local_data_only=True,portable_runtime=None,
                                                       pdf_bridge=pdf,ocr_bridge=ocr,raster_bridge=None)
            server.return_value.stop.assert_called_once()

    def test_pdf_raster_requires_separate_consent_and_owner(self):
        from services.project_memory_session import WindowsAccountObservation
        owner=WindowsAccountObservation("a"*64,(1,2),1)
        other=WindowsAccountObservation("b"*64,(3,4),2)
        candidate=Mock()
        args=dict(app_root="test-root",ocr_bridge=Mock(),before=owner,source=Mock(),output=Mock())
        with patch("services.ocr_raster_native_bridge.InstalledRasterCandidate",return_value=candidate) as build, \
                patch("tools.postgresql_local_workspace.read_windows_account",return_value=owner) as observation, \
                patch("tools.postgresql_local_workspace._confirm",return_value=True) as confirm:
            self.assertIsNone(select_installed_raster(**{**args,"ocr_bridge":None}))
            build.assert_not_called()
            candidate.status.return_value=False
            self.assertIsNone(select_installed_raster(**args))
            confirm.assert_not_called()
            candidate.status.return_value=True
            confirm.return_value=False
            self.assertIsNone(select_installed_raster(**args))
            confirm.return_value=True
            self.assertIs(select_installed_raster(**args),candidate)
            observation.side_effect=[owner,other]
            with self.assertRaises(PortablePostgreSQLError):
                select_installed_raster(**args)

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
        self.assertIn("dataset.preview.local",raw["permissions"])
        self.assertEqual(call("/api/models").status,404)
        admission.current_owner.side_effect=PermissionError()
        self.assertEqual(call("/api/auth/me").status,403)
        self.assertEqual(call("/api/models").status,403)

if __name__=="__main__": unittest.main()
