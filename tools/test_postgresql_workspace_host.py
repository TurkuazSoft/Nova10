# Dosya Yolu: REPO_ROOT/tools/test_postgresql_workspace_host.py
# Amac: Sabit bağlantı, kısmi açılış ve native kullanıcı onay sınırı.
# Modul - Python Test | BURAK DEV STANDARD
import io
import unittest
from unittest.mock import Mock, patch

from services.project_memory_session import WindowsAccountObservation
from services.workspace_owner_admission import WorkspaceOwnerEnrollment
from tools.postgresql_workspace_host import (
    PostgreSQLWorkspaceHost, _connect_fixed, _open_workspace_roles, WORKSPACE_ROLES)


class WorkspaceHostContracts(unittest.TestCase):
    def test_bad_role_port_or_ambient_libpq_denied_before_connection(self):
        for port,role in ((5432,"postgres"),(False,"nova10_data"),(65536,"nova10_data")):
            with self.subTest(port=port,role=role), self.assertRaises(PermissionError):
                _connect_fixed(port,role,"a"*64,Mock())
        with patch.dict("os.environ",{"PGSERVICE":"foreign"}), self.assertRaises(PermissionError):
            _connect_fixed(5432,"nova10_data","a"*64,Mock())

    def test_maintenance_database_only_for_fixed_bootstrap(self):
        for role,database in (("nova10_data","postgres"),("nova10_restore","postgres"),
                              ("nova10_bootstrap","template1"),("nova10_qa_bootstrap","foreign")):
            with self.subTest(role=role,database=database),self.assertRaises(PermissionError):
                _connect_fixed(5432,role,"a"*64,Mock(),database=database)

    def test_partial_login_closes_owned_connection_and_never_returns_graph(self):
        first=Mock()
        with patch("tools.postgresql_workspace_host._connect_fixed",side_effect=[first,PermissionError()]) as connect:
            with self.assertRaises(PermissionError):
                with _open_workspace_roles(5432,lambda role:"a"*64,observe=Mock(),custody=Mock()):
                    self.fail("partial graph exposed")
            first.close.assert_called_once_with()
            self.assertEqual([arg.args[1] for arg in connect.call_args_list], list(WORKSPACE_ROLES[:2]))

    def test_success_scope_always_closes_graph(self):
        con=[Mock() for _ in WORKSPACE_ROLES]
        graph=Mock()
        with patch("tools.postgresql_workspace_host._connect_fixed",side_effect=con), \
                patch("tools.postgresql_workspace_host.PostgreSQLWorkspaceHost",return_value=graph):
            with self.assertRaises(RuntimeError):
                with _open_workspace_roles(5432,lambda role:"a"*64,observe=Mock(),custody=Mock()) as opened:
                    self.assertIs(opened,graph)
                    raise RuntimeError("worker stopped")
        graph.close.assert_called_once_with()

    def test_ocr_composition_requires_local_pdf_and_exact_verified_candidate(self):
        from pathlib import Path
        from tempfile import TemporaryDirectory
        from threading import Lock
        from types import SimpleNamespace
        from services.pdf_native_bridge import InstalledPdfCandidate
        from services.ocr_native_bridge import InstalledOcrCandidate
        from services.ocr_raster_native_bridge import InstalledRasterCandidate
        def host():
            h=PostgreSQLWorkspaceHost.__new__(PostgreSQLWorkspaceHost)
            h._lock=Lock();h._closed=False;h._controller=None;h._maintenance_factory=None;h._maintenance_history_factory=None;h._maintenance_scheduler_factory=None;h._maintenance_system_run=None;h._maintenance_system_status="idle"
            h._custody=Mock();h.knowledge=Mock();h.session=Mock();h.repository=Mock()
            h.backup=Mock();h.admission=Mock();h.restore=Mock();h.calendar=None
            return h
        with TemporaryDirectory() as td, patch.dict("sys.modules",{"psycopg":SimpleNamespace(Error=RuntimeError)}):
            root=Path(td).resolve()
            pdf=InstalledPdfCandidate(root)
            ocr=InstalledOcrCandidate(root)
            with patch.object(InstalledPdfCandidate,"status",return_value=True), \
                 patch.object(InstalledOcrCandidate,"status",return_value=False), \
                 patch("services.knowledge_owner.KnowledgeOwner") as owner:
                for options in ({"ocr_bridge":ocr},
                                {"local_data_only":True,"ocr_bridge":ocr},
                                {"local_data_only":True,"pdf_bridge":pdf,"ocr_bridge":Mock()},
                                {"local_data_only":True,"pdf_bridge":pdf,"ocr_bridge":ocr}):
                    with self.subTest(options=options),self.assertRaises(PermissionError):
                        host().controller(None,**options)
                owner.assert_not_called()
            with patch.object(InstalledPdfCandidate,"status",return_value=True), \
                 patch.object(InstalledOcrCandidate,"status",return_value=True), \
                 patch("services.knowledge_owner.KnowledgeOwner") as owner, \
                 patch("controllers.postgresql_workspace_controller.PostgreSQLWorkspaceController") as controller:
                h=host()
                self.assertIs(h.controller(None,local_data_only=True,pdf_bridge=pdf,ocr_bridge=ocr),controller.return_value)
                owner.assert_called_once_with(h.knowledge,pdf,h.session,ocr_bridge=ocr,raster_bridge=None)
                self.assertIs(controller.call_args.kwargs["knowledge_owner"],owner.return_value)
                self.assertIsNone(controller.call_args.kwargs["calendar_access"])

            raster=InstalledRasterCandidate(root)
            wrong=InstalledRasterCandidate(root.parent)
            with patch.object(InstalledPdfCandidate,"status",return_value=True), \
                 patch.object(InstalledOcrCandidate,"status",return_value=True), \
                 patch.object(InstalledRasterCandidate,"status",return_value=True), \
                 patch("services.knowledge_owner.KnowledgeOwner") as owner, \
                 patch("controllers.postgresql_workspace_controller.PostgreSQLWorkspaceController") as controller:
                for options in ({"pdf_bridge":pdf,"raster_bridge":raster},
                                {"pdf_bridge":pdf,"ocr_bridge":ocr,"raster_bridge":wrong},
                                {"pdf_bridge":pdf,"ocr_bridge":ocr,"raster_bridge":Mock()}):
                    with self.assertRaises(PermissionError):
                        host().controller(None,local_data_only=True,**options)
                owner.assert_not_called()
                h=host()
                self.assertIs(h.controller(None,local_data_only=True,pdf_bridge=pdf,ocr_bridge=ocr,
                                           raster_bridge=raster),controller.return_value)
                owner.assert_called_once_with(h.knowledge,pdf,h.session,ocr_bridge=ocr,raster_bridge=raster)
            with patch.object(InstalledPdfCandidate,"status",return_value=True), \
                 patch.object(InstalledOcrCandidate,"status",return_value=True), \
                 patch.object(InstalledRasterCandidate,"status",return_value=False):
                with self.assertRaises(PermissionError):
                    host().controller(None,local_data_only=True,pdf_bridge=pdf,ocr_bridge=ocr,raster_bridge=raster)

    def test_owner_research_only_exact_foreground_model_host(self):
        from pathlib import Path
        from tempfile import TemporaryDirectory
        from threading import Lock
        from types import SimpleNamespace
        from services.portable_ollama_runtime import PortableOllamaRuntime
        from tools.windows_research_listener import WindowsResearchListener
        def host():
            h=PostgreSQLWorkspaceHost.__new__(PostgreSQLWorkspaceHost)
            h._lock=Lock();h._closed=False;h._controller=None;h._maintenance_factory=None;h._maintenance_history_factory=None;h._maintenance_scheduler_factory=None;h._maintenance_system_run=None;h._maintenance_system_status="idle"
            h._custody=Mock();h.chat_jobs=Mock();h.knowledge=Mock()
            h.session=Mock();h.repository=Mock();h.backup=Mock();h.admission=Mock();h.restore=None;h.calendar=None
            h._observe=Mock(return_value=owner)
            return h
        owner=WindowsAccountObservation("a"*64,(1,2),1)
        peer=WindowsResearchListener.__new__(WindowsResearchListener)
        peer.port=9182;peer._before=owner
        with TemporaryDirectory() as td, patch.dict("sys.modules",{"psycopg":SimpleNamespace(Error=RuntimeError)}), \
             patch("controllers.postgresql_workspace_controller.PostgreSQLWorkspaceController") as build, \
             patch.object(WindowsResearchListener,"check_listener") as admit:
            runtime=PortableOllamaRuntime(Path(td))
            for opts in ({"research_peer":peer},
                         {"research_peer":peer,"local_data_only":True},
                         {"research_peer":9182,"local_data_only":True,"portable_runtime":runtime}):
                with self.assertRaises(PermissionError):
                    host().controller(None,**opts)
            other=host();other._observe.return_value=WindowsAccountObservation("b"*64,(3,4),2)
            with self.assertRaises(PermissionError):
                other.controller(None,local_data_only=True,portable_runtime=runtime,research_peer=peer)
            admit.assert_not_called()
            build.assert_not_called()
            host().controller(None,local_data_only=True,portable_runtime=runtime,research_peer=peer)
            admit.assert_called_once()
            service=build.call_args.kwargs["research_access"]
            self.assertTrue(service.local_only)
            self.assertEqual(service.status(object())["available_providers"],["searxng-local"])
            self.assertFalse(service.status(object())["configured"])
            with self.assertRaises(ValueError):
                service.configure(object(),{"api_key":"not-a-real-api-key","confirm":True})

    def test_maintenance_factory_only_local_host_admission(self):
        from threading import Lock
        from types import SimpleNamespace
        def host(factory,history=None):
            h=PostgreSQLWorkspaceHost.__new__(PostgreSQLWorkspaceHost)
            h._lock=Lock();h._closed=False;h._controller=None;h._maintenance_factory=factory;h._maintenance_history_factory=history;h._maintenance_scheduler_factory=None;h._maintenance_system_run=None;h._maintenance_system_status="idle"
            h._custody=Mock();h.session=Mock();h.repository=Mock();h.backup=Mock()
            h.admission=Mock();h.restore=None;h.calendar=None
            return h
        with patch.dict("sys.modules",{"psycopg":SimpleNamespace(Error=RuntimeError)}), \
                patch("controllers.postgresql_workspace_controller.PostgreSQLWorkspaceController") as build:
            host(None).controller({},local_data_only=True)
            self.assertIsNone(build.call_args.kwargs["maintenance_access"])
            factory=Mock()
            host(factory).controller({})
            factory.assert_not_called()
            self.assertIsNone(build.call_args.kwargs["maintenance_access"])
            host(factory).controller({},local_data_only=True)
            factory.assert_called_once_with(None)
            self.assertIs(build.call_args.kwargs["maintenance_access"],factory.return_value)
            self.assertIsNone(build.call_args.kwargs["maintenance_history_factory"])
            history=Mock()
            host(factory,history).controller({})
            self.assertIsNone(build.call_args.kwargs["maintenance_history_factory"])
            host(factory,history).controller({},local_data_only=True)
            self.assertIs(build.call_args.kwargs["maintenance_history_factory"],history)


    def test_local_pairing_rejects_nonterminal_and_cancelled_prompt(self):
        host=PostgreSQLWorkspaceHost.__new__(PostgreSQLWorkspaceHost)
        host._issue_pairing=Mock(side_effect=lambda *,approve:approve())
        with self.assertRaises(PermissionError):
            host.issue_local_pairing(source=io.StringIO("EVET\n"),output=io.StringIO())
        host._issue_pairing.assert_not_called()
        class Terminal(io.StringIO):
            def isatty(self):return True
        for raw in ("Hayır\n","EVET","EVET fazla\n",""):
            self.assertFalse(host.issue_local_pairing(source=Terminal(raw),output=Terminal()))
        self.assertTrue(host.issue_local_pairing(source=Terminal("EVET\n"),output=Terminal()))

    def test_changed_native_account_after_approval_never_issues_pairing(self):
        from threading import Lock
        host=PostgreSQLWorkspaceHost.__new__(PostgreSQLWorkspaceHost)
        host._lock=Lock();host._closed=False
        host._custody=Mock();host._reader=Mock();host.session=Mock()
        a=WindowsAccountObservation("a"*64,(1,2),1)
        host._observe=Mock(side_effect=[a,WindowsAccountObservation("b"*64,(2,3),2)])
        host._reader.lookup.return_value=WorkspaceOwnerEnrollment("10000000-0000-4000-8000-000000000000","a"*64,1,True)
        with self.assertRaises(PermissionError):
            host._issue_pairing(approve=lambda:True)
        host.session.issue.assert_not_called()


    def test_tray_expected_enrollment_cannot_be_replaced_before_pairing(self):
        from threading import Lock
        host=PostgreSQLWorkspaceHost.__new__(PostgreSQLWorkspaceHost)
        host._lock=Lock();host._closed=False;host._custody=Mock();host._reader=Mock();host.session=Mock()
        a=WindowsAccountObservation("a"*64,(1,2),1)
        original=WorkspaceOwnerEnrollment("10000000-0000-4000-8000-000000000000","a"*64,1,True)
        host._observe=Mock(return_value=a)
        host._reader.lookup.return_value=WorkspaceOwnerEnrollment(original.owner_id,original.sid_sha256,2,True)
        approve=Mock(return_value=True)
        with self.assertRaises(PermissionError):
            host._issue_pairing(approve=approve,expected_observation=a,expected_enrollment=original)
        approve.assert_not_called();host.session.issue.assert_not_called()

    def test_tray_owner_snapshot_distinguishes_busy_and_revoke(self):
        from threading import Lock
        host=PostgreSQLWorkspaceHost.__new__(PostgreSQLWorkspaceHost)
        host._lock=Lock();host._closed=False;host._custody=Mock();host._reader=Mock()
        a=WindowsAccountObservation("a"*64,(1,2),1)
        host._observe=Mock(return_value=a);host._reader.try_lookup.return_value=(False,None)
        self.assertEqual(host.tray_owner_snapshot(a),(False,None))
        host._reader.try_lookup.return_value=(True,None)
        with self.assertRaises(PermissionError):host.tray_owner_snapshot(a)
        original=WorkspaceOwnerEnrollment("10000000-0000-4000-8000-000000000000","a"*64,1,True)
        host._reader.try_lookup.return_value=(True,original)
        self.assertEqual(host.tray_owner_snapshot(a),(True,original))

    def test_system_runner_terminal_never_falls_back_to_browser_tick(self):
        from tools.postgresql_workspace_host import PostgreSQLWorkspaceHost
        host=PostgreSQLWorkspaceHost.__new__(PostgreSQLWorkspaceHost)
        host._closed=False;host._controller=Mock();host._maintenance_scheduler_factory=Mock()
        host._maintenance_system_run=Mock();host._maintenance_system_run.tick.return_value="stopped"
        self.assertEqual(host.maintenance_schedule_tick(),"stopped")
        host._controller.maintenance_schedule_tick.assert_not_called()
        host._closed=True
        self.assertIsNone(host.maintenance_schedule_tick())
        host._maintenance_system_run.tick.assert_called_once()


if __name__=="__main__":
    unittest.main()
