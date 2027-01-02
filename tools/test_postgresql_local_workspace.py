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
        keys=("research_native_peer_http_fixture","research_owner_browser_fixture","research_native_peer_browser_fixture","research_page_preview_http","research_page_preview_browser_fixture","dataset_local_preview_browser","dataset_local_builder_browser","dataset_local_backup_browser","parts_intake_local_browser","calendar_repository_parity","calendar_owner_scope","calendar_durable_reopen","calendar_signed_due_and_dst","calendar_revoke_rollback","calendar_backup_roundtrip","calendar_backup_scope","calendar_backup_digest","calendar_backup_restore_role","calendar_backup_rollback","calendar_owner_tasks_browser","calendar_owner_backup_browser","calendar_owner_signed_time_browser","calendar_product_schema_host_fixture","calendar_product_independent_restore_fixture","calendar_product_export_browser","calendar_owner_notice_browser","calendar_repeat_repository_parity","calendar_owner_repeat_browser","calendar_series_repository_v2_parity","calendar_product_series_schema_fixture","calendar_product_series_http_fixture","calendar_product_series_browser","maintenance_owner_probe_fixture","maintenance_owner_http_fixture","maintenance_owner_browser_fixture","maintenance_advice_owner_http_fixture","maintenance_advice_owner_browser_fixture","maintenance_telemetry_repository_fixture","maintenance_telemetry_role_scope_fixture","maintenance_scheduler_role_vault_fixture","maintenance_scheduler_role_acl_fixture","maintenance_scheduler_owner_http_fixture","maintenance_scheduler_owner_browser_fixture")
        receipt=expected_preferences_receipt()
        validate_preferences_receipt(receipt)
        for key in keys:
            self.assertEqual(receipt[key],"PASS")
            missing=dict(receipt);del missing[key]
            for invalid in (missing,dict(receipt,**{key:"NOT_RUN"}),dict(receipt,unexpected="PASS")):
                with self.assertRaisesRegex(RuntimeError,"PG_QA_PREFERENCES_RECEIPT"):
                    validate_preferences_receipt(invalid)

    def test_calendar_foreground_consent_is_independent_and_rechecked(self):
        from tools.postgresql_local_workspace import select_owner_calendar
        from services.project_memory_session import WindowsAccountObservation
        owner=WindowsAccountObservation("a"*64,(1,2),1)
        other=WindowsAccountObservation("b"*64,(3,4),2)
        args=dict(before=owner,source=Mock(),output=Mock())
        with patch("tools.postgresql_local_workspace.read_windows_account",return_value=owner) as observe, \
                patch("tools.postgresql_local_workspace._confirm",return_value=False) as confirm:
            self.assertEqual(select_owner_calendar(**args),(False,False))
            confirm.assert_called_once()
            confirm.reset_mock();confirm.side_effect=[True,False]
            self.assertEqual(select_owner_calendar(**args),(True,False));self.assertEqual(confirm.call_count,2)
            confirm.reset_mock();confirm.side_effect=[True,True]
            self.assertEqual(select_owner_calendar(**args),(True,True))
            self.assertIn("sohbet geri yükleme izni verilmez",confirm.call_args.args[2])
            observe.side_effect=[owner,other]
            confirm.side_effect=[True]
            with self.assertRaises(PortablePostgreSQLError):select_owner_calendar(**args)
            observe.side_effect=[owner,owner,other]
            confirm.side_effect=[True,True]
            with self.assertRaises(PortablePostgreSQLError):select_owner_calendar(**args)

    def test_calendar_series_foreground_is_separately_opted_in(self):
        from tools.postgresql_local_workspace import select_owner_calendar_series
        from services.project_memory_session import WindowsAccountObservation
        owner=WindowsAccountObservation("a"*64,(1,2),1)
        other=WindowsAccountObservation("b"*64,(3,4),2)
        args=dict(before=owner,source=Mock(),output=Mock())
        with patch("tools.postgresql_local_workspace.read_windows_account",return_value=owner) as observe, \
                patch("tools.postgresql_local_workspace._confirm",return_value=False) as confirm:
            self.assertFalse(select_owner_calendar_series(**args,calendar_enabled=False))
            confirm.assert_not_called()
            self.assertFalse(select_owner_calendar_series(**args,calendar_enabled=True))
            confirm.assert_called_once()
            confirm.reset_mock();confirm.return_value=True
            self.assertTrue(select_owner_calendar_series(**args,calendar_enabled=True))
            confirm.assert_called_once()
            self.assertIn("eski modda",confirm.call_args.args[2])
            observe.side_effect=[owner,other]
            with self.assertRaises(PortablePostgreSQLError):
                select_owner_calendar_series(**args,calendar_enabled=True)

    def test_maintenance_foreground_independent_and_rechecked(self):
        from tools.postgresql_local_workspace import select_owner_maintenance
        from services.project_memory_session import WindowsAccountObservation
        owner=WindowsAccountObservation("a"*64,(1,2),1)
        other=WindowsAccountObservation("b"*64,(3,4),2)
        args=dict(before=owner,source=Mock(),output=Mock())
        with patch("tools.postgresql_local_workspace.read_windows_account",return_value=owner) as observe, \
                patch("tools.postgresql_local_workspace._confirm",return_value=False) as confirm:
            self.assertFalse(select_owner_maintenance(**args))
            confirm.assert_called_once()
            confirm.return_value=True
            self.assertTrue(select_owner_maintenance(**args))
            self.assertIn("dış gönderim yok",confirm.call_args.args[2])
            observe.side_effect=[owner,other]
            with self.assertRaises(PortablePostgreSQLError):select_owner_maintenance(**args)

    def test_maintenance_history_separate_native_consent(self):
        from tools.postgresql_local_workspace import select_owner_maintenance_history
        from services.project_memory_session import WindowsAccountObservation
        owner=WindowsAccountObservation("a"*64,(1,2),1)
        other=WindowsAccountObservation("b"*64,(3,4),2)
        args=dict(before=owner,source=Mock(),output=Mock())
        with patch("tools.postgresql_local_workspace.read_windows_account",return_value=owner) as observe, \
                patch("tools.postgresql_local_workspace._confirm",return_value=False) as confirm:
            self.assertFalse(select_owner_maintenance_history(**args,maintenance_enabled=False))
            confirm.assert_not_called()
            self.assertFalse(select_owner_maintenance_history(**args,maintenance_enabled=True))
            confirm.return_value=True
            self.assertTrue(select_owner_maintenance_history(**args,maintenance_enabled=True))
            observe.side_effect=[owner,other]
            with self.assertRaises(PortablePostgreSQLError):
                select_owner_maintenance_history(**args,maintenance_enabled=True)

    def test_scheduler_foreground_consent_requires_history_and_clock(self):
        from tools.postgresql_local_workspace import select_owner_maintenance_scheduler
        from services.project_memory_session import WindowsAccountObservation
        owner=WindowsAccountObservation("a"*64,(1,2),1)
        other=WindowsAccountObservation("b"*64,(3,4),2)
        args=dict(before=owner,source=Mock(),output=Mock())
        with patch("tools.postgresql_local_workspace.read_windows_account",return_value=owner) as observe,patch("tools.postgresql_local_workspace._confirm",return_value=False) as confirm:
            for h,c in ((False,False),(True,False),(False,True)):
                self.assertFalse(select_owner_maintenance_scheduler(**args,history_enabled=h,calendar_enabled=c))
            confirm.assert_not_called()
            self.assertFalse(select_owner_maintenance_scheduler(**args,history_enabled=True,calendar_enabled=True))
            confirm.return_value=True
            self.assertTrue(select_owner_maintenance_scheduler(**args,history_enabled=True,calendar_enabled=True))
            observe.side_effect=[owner,other]
            with self.assertRaises(PortablePostgreSQLError):
                select_owner_maintenance_scheduler(**args,history_enabled=True,calendar_enabled=True)

    def test_system_run_requires_separate_native_and_network_consent(self):
        from tools.postgresql_local_workspace import select_owner_maintenance_system_run
        from services.project_memory_session import WindowsAccountObservation
        owner=WindowsAccountObservation("a"*64,(1,2),1)
        other=WindowsAccountObservation("b"*64,(3,4),2)
        args=dict(before=owner,source=Mock(),output=Mock())
        with patch("tools.postgresql_local_workspace.read_windows_account",return_value=owner) as observe,patch("tools.postgresql_local_workspace._confirm",return_value=False) as confirm:
            self.assertEqual(select_owner_maintenance_system_run(**args,scheduler_enabled=False),(False,False))
            confirm.assert_not_called()
            self.assertEqual(select_owner_maintenance_system_run(**args,scheduler_enabled=True),(False,False))
            confirm.side_effect=[True,False]
            self.assertEqual(select_owner_maintenance_system_run(**args,scheduler_enabled=True),(False,False))
            confirm.side_effect=[True,True]
            self.assertEqual(select_owner_maintenance_system_run(**args,scheduler_enabled=True),(True,True))
            confirm.side_effect=[True,True];observe.side_effect=[owner,owner,other]
            with self.assertRaises(PortablePostgreSQLError):select_owner_maintenance_system_run(**args,scheduler_enabled=True)

    def test_foreground_tick_rate_and_enter_stop(self):
        from tools.postgresql_local_workspace import foreground_maintenance_loop
        host=Mock();now=[0.];keys=iter([None,None,None,None,"\r"])
        def sleep(seconds):
            self.assertEqual(seconds,.2);now[0]+=15
        foreground_maintenance_loop(host,read_key=lambda:next(keys),monotonic=lambda:now[0],sleep=sleep)
        self.assertEqual(host.maintenance_schedule_tick.call_count,2)
        host.reset_mock()
        foreground_maintenance_loop(host,read_key=lambda:"\r",monotonic=lambda:0.,sleep=Mock())
        host.maintenance_schedule_tick.assert_not_called()

    def test_tray_open_requires_fresh_consent_and_preserves_original_enrollment(self):
        from threading import Event
        from tools.postgresql_local_workspace import foreground_tray_loop
        host=Mock();owner=object();snapshot=object()
        host.tray_owner_snapshot.return_value=(True,snapshot)
        host._issue_pairing.return_value="one-use"
        for consent in (False,True):
            host.reset_mock();stop=Event();reopen=Event();reopen.set()
            keys=iter([None,"\r"]);handoff=Mock(return_value=True)
            foreground_tray_loop(host,before=owner,enrollment=snapshot,url="http://127.0.0.1:1234/",
                stop=stop,reopen=reopen,maintenance_enabled=False,read_key=lambda:next(keys),monotonic=lambda:0.,
                sleep=Mock(),confirm=lambda _:consent,open_handoff=handoff)
            self.assertTrue(stop.is_set())
            host.maintenance_schedule_tick.assert_not_called()
            if consent:
                self.assertIs(host._issue_pairing.call_args.kwargs["expected_observation"],owner)
                self.assertIs(host._issue_pairing.call_args.kwargs["expected_enrollment"],snapshot)
                handoff.assert_called_once_with("http://127.0.0.1:1234/","one-use")
            else:
                host._issue_pairing.assert_not_called();handoff.assert_not_called()

    def test_tray_revocation_or_exit_while_modal_never_issues(self):
        from threading import Event
        from tools.postgresql_local_workspace import foreground_tray_loop
        host=Mock();owner=object();snapshot=object()
        for revoke in (True,False):
            host.reset_mock()
            host.tray_owner_snapshot.side_effect=[(True,snapshot),(True,snapshot),(True,object())]
            stop=Event();reopen=Event();reopen.set();handoff=Mock()
            def consent(_):
                if not revoke:stop.set()
                return True
            args=dict(before=owner,enrollment=snapshot,url="http://127.0.0.1:1234/",stop=stop,
                reopen=reopen,maintenance_enabled=True,read_key=lambda:None,monotonic=lambda:0.,sleep=Mock(),
                confirm=consent,open_handoff=handoff)
            if revoke:
                with self.assertRaises(PermissionError):foreground_tray_loop(host,**args)
            else:
                foreground_tray_loop(host,**args)
            host._issue_pairing.assert_not_called()
            host.maintenance_schedule_tick.assert_not_called()
            handoff.assert_not_called()

    def test_tray_owner_probe_busy_expires_without_pair_or_measurement(self):
        from threading import Event
        from tools.postgresql_local_workspace import foreground_tray_loop
        host=Mock();owner=object();snapshot=object()
        host.tray_owner_snapshot.return_value=(False,None)
        stop=Event();reopen=Event();reopen.set();now=[0.];confirm=Mock();handoff=Mock()
        def sleep(_):now[0]+=2.
        foreground_tray_loop(host,before=owner,enrollment=snapshot,url="http://127.0.0.1:1234/",
            stop=stop,reopen=reopen,maintenance_enabled=True,read_key=lambda:None,monotonic=lambda:now[0],
            sleep=sleep,confirm=confirm,open_handoff=handoff)
        self.assertTrue(stop.is_set())
        self.assertEqual(now[0],8.)
        confirm.assert_not_called();handoff.assert_not_called();host._issue_pairing.assert_not_called()
        host.maintenance_schedule_tick.assert_not_called()

    def test_tray_existing_foreground_tick_and_no_reopen_without_click(self):
        from threading import Event
        from tools.postgresql_local_workspace import foreground_tray_loop
        host=Mock();owner=object();snapshot=object()
        host.tray_owner_snapshot.return_value=(True,snapshot)
        stop=Event();reopen=Event();now=[0.];confirm=Mock();handoff=Mock()
        keys=iter([None,None,None,None,"\r"])
        def sleep(_):now[0]+=15.
        foreground_tray_loop(host,before=owner,enrollment=snapshot,url="http://127.0.0.1:1234/",
            stop=stop,reopen=reopen,maintenance_enabled=True,read_key=lambda:next(keys),monotonic=lambda:now[0],
            sleep=sleep,confirm=confirm,open_handoff=handoff)
        self.assertEqual(host.maintenance_schedule_tick.call_count,2)
        confirm.assert_not_called();handoff.assert_not_called();host._issue_pairing.assert_not_called()

    def test_tray_registration_failure_keeps_original_console(self):
        from types import SimpleNamespace
        from tools.postgresql_local_workspace import run_workspace_tray
        host,source,output=Mock(),Mock(),Mock()
        source.isatty.return_value=True;output.isatty.return_value=True
        tray=Mock();tray.start.side_effect=RuntimeError("unavailable")
        with patch("tools.postgresql_local_workspace.os",SimpleNamespace(name="nt")), \
             patch.dict("sys.modules",{"msvcrt":Mock()}), \
             patch("tools.windows_tray.WindowsTray",return_value=tray), \
             patch("tools.windows_tray.hide_owned_console") as hide, \
             patch("tools.postgresql_local_workspace.foreground_tray_loop") as loop:
            self.assertFalse(run_workspace_tray(host,before=object(),enrollment=object(),
                url="http://127.0.0.1:1234/",maintenance_enabled=False,source=source,output=output))
        tray.close.assert_called_once_with();hide.assert_not_called();loop.assert_not_called()

    def test_tray_lifetime_hides_then_closes_and_restores_on_failed_diagnostic(self):
        from types import SimpleNamespace
        from tools.postgresql_local_workspace import run_workspace_tray
        host,source,output=Mock(),Mock(),Mock()
        source.isatty.return_value=True;output.isatty.return_value=True
        for failure in (None,PermissionError("revoked"),RuntimeError("failure")):
            tray=Mock();ops=Mock()
            with patch("tools.postgresql_local_workspace.os",SimpleNamespace(name="nt")), \
                 patch.dict("sys.modules",{"msvcrt":Mock()}), \
                 patch("tools.windows_tray.WindowsTray",return_value=tray), \
                 patch("tools.windows_tray.hide_owned_console",return_value=True) as hide, \
                 patch("tools.windows_tray.show_owned_console") as show, \
                 patch("tools.postgresql_local_workspace.foreground_tray_loop",side_effect=failure) as loop:
                ops.attach_mock(tray.start,"start");ops.attach_mock(hide,"hide")
                ops.attach_mock(tray.mark_startup_complete,"marker");ops.attach_mock(loop,"loop")
                ops.attach_mock(tray.close,"close")
                args=dict(before=object(),enrollment=object(),url="http://127.0.0.1:1234/",
                          maintenance_enabled=False,source=source,output=output)
                if isinstance(failure,RuntimeError):
                    with self.assertRaises(RuntimeError):run_workspace_tray(host,**args)
                    show.assert_called_once_with()
                else:
                    self.assertTrue(run_workspace_tray(host,**args));show.assert_not_called()
                self.assertEqual([c[0] for c in ops.mock_calls],["start","hide","marker","loop","close"])
                self.assertTrue(loop.call_args.kwargs["stop"].is_set())

    def test_pg_modal_pre_cancel_never_opens_native_dialog(self):
        from threading import Event
        from tools.windows_tray import _confirm_pg_reopen_dialog
        stop=Event();stop.set()
        self.assertEqual(_confirm_pg_reopen_dialog(stop),(False,False))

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


class CalendarContractTests(unittest.TestCase):
    def test_calendar_repeat_is_local_bounded_and_receipt_one_use(self):
        from services.scheduler_calendar import prepare_repeat
        from services.calendar_repeat import CalendarRepeatCandidate
        from repositories.workspace_repository import WorkspaceConflict
        row=prepare_repeat("Weekly","2027-03-07T10:00","America/New_York","weekly",3,series_id="1"*32)
        self.assertEqual([r.local_at for r in row],["2027-03-07T10:00","2027-03-14T10:00","2027-03-21T10:00"])
        self.assertEqual(row[1].due_utc-row[0].due_utc,7*86400-3600)
        self.assertEqual(row,prepare_repeat("Weekly","2027-03-07T10:00","America/New_York","weekly",3,series_id="1"*32))
        self.assertEqual(len({r.id for r in row}),3)
        for start in ("2027-03-13T02:30","2027-11-06T01:30"):
            with self.assertRaises(ValueError):prepare_repeat("DST",start,"America/New_York","daily",2)
        for count in (True,1,31,"2"):
            with self.assertRaises(ValueError):prepare_repeat("Bound","2027-01-05T10:00","UTC","daily",count)
        repo=Mock();repo.create_reminders.side_effect=lambda binding,rows:rows
        tick=[100.0];candidate=CalendarRepeatCandidate(repo,monotonic=lambda:tick[0]);binding=object()
        fields={"title":"Example","local_at":"2027-01-05T10:00","zone":"Europe/Istanbul","frequency":"weekly","count":3}
        preview=candidate.inspect(binding,fields)
        repo.create_reminders.assert_not_called()
        with self.assertRaises(WorkspaceConflict):candidate.apply(object(),{"receipt":preview["receipt"],"confirm":True})
        preview=candidate.inspect(binding,fields);tick[0]+=301
        with self.assertRaises(WorkspaceConflict):candidate.apply(binding,{"receipt":preview["receipt"],"confirm":True})
        preview=candidate.inspect(binding,fields)
        self.assertEqual(candidate.apply(binding,{"receipt":preview["receipt"],"confirm":True}),{"created":3})
        with self.assertRaises(WorkspaceConflict):candidate.apply(binding,{"receipt":preview["receipt"],"confirm":True})
        repo.create_reminders.assert_called_once()

    def test_calendar_notice_only_count_resamples_and_skips_unverified_read(self):
        from repositories.postgresql_calendar_repository import PostgreSQLCalendarRepository
        from repositories.postgresql_workspace_preferences import PostgreSQLWorkspacePreferences
        from services.web_workspace_calendar import WorkspaceCalendar
        from services.time_context import TimeContext
        from services.scheduler_calendar import prepare_reminder
        repo=PostgreSQLCalendarRepository(PostgreSQLWorkspacePreferences(Mock(),Mock()))
        clock=TimeContext()
        calendar=WorkspaceCalendar(repo,session=WorkspaceSession(),clock=clock)
        row=prepare_reminder("Private title","2027-01-04T10:00","Europe/Istanbul")
        due=("verified",(row.due_utc,row.due_utc+2),1)
        stale=("verified",(row.due_utc,row.due_utc+2),301)
        binding=object()
        with patch.object(repo,"list_reminders",return_value=[row]) as read, \
                patch.object(clock,"calendar_signed_sample",side_effect=[None,due,stale,due,due]) as sample:
            self.assertEqual(calendar.due_notice(binding),{"clock_status":"unverified","due_count":0})
            read.assert_not_called()
            self.assertEqual(calendar.due_notice(binding),{"clock_status":"unverified","due_count":0})
            self.assertEqual(calendar.due_notice(binding),{"clock_status":"verified","due_count":1})
            self.assertEqual(read.call_count,2)
            self.assertTrue(all(c.args==(binding,) for c in sample.call_args_list))
    def test_calendar_clock_sample_is_bound_signed_fresh_and_read_only(self):
        from services.time_context import TimeContext
        from services.roughtime_chain import Assertion,Measurement
        from services.roughtime_transport import CHAIN_SOURCES
        from services.roughtime_wire import SignedSample
        from services.scheduler_calendar import signed_lower_bound
        now=[100.0];utc=1799046000;binding=object()
        signer=Mock(side_effect=lambda _:Measurement(tuple(
            Assertion(provider,SignedSample(utc,3,now[0],now[0])) for provider in CHAIN_SOURCES*2),now[0]))
        ntp=Mock(side_effect=lambda _: (utc,now[0]))
        context=TimeContext(ntp,lambda:now[0],signed_sampler=signer)
        self.assertIsNone(context.calendar_signed_sample(binding))
        context.configure(binding,{"location":"İstanbul","offset_minutes":180,"confirm":True})
        self.assertIsNone(context.calendar_signed_sample(binding))
        context.sync(binding,{"confirm":True,"mode":"ntp"})
        self.assertIsNone(context.calendar_signed_sample(binding))
        self.assertEqual(ntp.call_count,2);signer.assert_not_called()
        with patch("time.time",side_effect=AssertionError("wall time forbidden")):
            context.sync(binding,{"confirm":True,"mode":"signed"})
            context._signed._worker.join(2)
            self.assertEqual(signed_lower_bound(context.calendar_signed_sample(binding)),utc-3)
            self.assertIsNone(context.calendar_signed_sample(object()))
            now[0]+=5
            self.assertGreaterEqual(signed_lower_bound(context.calendar_signed_sample(binding)),utc)
            now[0]+=301
            self.assertIsNone(signed_lower_bound(context.calendar_signed_sample(binding)))
            context.revoke()
            self.assertIsNone(context.calendar_signed_sample(binding))
        signer.assert_called_once()
        self.assertEqual(ntp.call_count,2)

    def test_calendar_conservative_due_and_idempotent_transition(self):
        from datetime import timezone,timedelta
        from services.scheduler_calendar import prepare_reminder,calendar_due,transition_reminder
        # Real pinned IANA and DST tested in PG fixed QA (Windows and Linux).
        with patch("services.scheduler_calendar.iana_zone",return_value=timezone(timedelta(hours=3))):
            r=prepare_reminder("Hatırlatma","2027-01-02T10:00","Europe/Istanbul",identifier="f"*32)
            self.assertEqual(r.due_utc,1798873200)
            for sample in (None,("stale",(r.due_utc,r.due_utc+1),1),("verified",(r.due_utc-1,r.due_utc+1),1),
                           ("verified",(r.due_utc,r.due_utc+1),301),("verified",(r.due_utc,r.due_utc+121),1),
                           ("verified",(r.due_utc,r.due_utc+1),float("nan"))):
                self.assertFalse(calendar_due(r,sample))
                with self.assertRaises(ValueError):transition_reminder(r,"acknowledge",1,signed_sample=sample)
            sample=("verified",(r.due_utc,r.due_utc+1),1)
            self.assertTrue(calendar_due(r,sample))
            ack=transition_reminder(r,"acknowledge",1,signed_sample=sample)
            self.assertEqual(transition_reminder(ack,"acknowledge",1),ack)
            with self.assertRaises(ValueError):transition_reminder(ack,"cancel",1)
            self.assertFalse(calendar_due(ack,sample))

    def test_calendar_input_and_no_authority(self):
        from datetime import timezone
        from services.scheduler_calendar import prepare_reminder,transition_reminder
        with patch("services.scheduler_calendar.iana_zone",return_value=timezone.utc):
            for title,stamp in (("", "2027-01-02T00:00"),("ş"*121,"2027-01-02T00:00"),
                                ("test\n","2027-01-02T00:00"),("test","2027-01-02T00:00:00"),
                                ("test","2027-02-30T00:00"),("test","2100-01-01T00:00")):
                with self.assertRaises(ValueError):prepare_reminder(title,stamp,"UTC")
            r=prepare_reminder("Hatırlatma","2027-01-02T00:00","UTC")
            with self.assertRaises(ValueError):transition_reminder(r,"execute",1)
            with self.assertRaises(ValueError):transition_reminder(r,"cancel",True)
            self.assertEqual(transition_reminder(r,"cancel",1).state,"cancelled")

    def test_calendar_series_descriptor_snapshot_and_pause(self):
        from datetime import timezone
        from dataclasses import replace
        from services.calendar_series import prepare_series,validate_snapshot,transition_series,series_due,CalendarSeries
        from services.scheduler_calendar import prepare_reminder,transition_reminder
        with patch("services.scheduler_calendar.iana_zone",return_value=timezone.utc):
            group=prepare_series("Durable test","2027-01-02T09:00","UTC","daily",3,identifier="a"*32)
            rows=group.occurrences()
            other=prepare_reminder(group.title,group.local_at,group.zone,identifier="b"*32)
            self.assertEqual(len(validate_snapshot((*rows,other),(group,)).reminders),4)
            first=rows[0];sample=("verified",(first.due_utc,first.due_utc+1),1)
            self.assertEqual(set(series_due(validate_snapshot((*rows,other),(group,)),sample)),{first,other})
            pause=transition_series(group,"pause",1)
            self.assertEqual(series_due(validate_snapshot((*rows,other),(pause,)),sample),(other,))
            resume=transition_series(pause,"resume",2)
            self.assertEqual(resume.revision,3)
            with self.assertRaises(ValueError):transition_series(resume,"pause",1)
            with self.assertRaises(ValueError):transition_series(resume,"execute",3)
            cancelled=transition_series(resume,"cancel",3)
            for invalid in ((rows[:-1],(group,)),(rows,(group,group)),(rows,(cancelled,)),
                            ((replace(first,title="wrong"),*rows[1:]),(group,))):
                with self.assertRaises(ValueError):validate_snapshot(*invalid)
            terminal=tuple(transition_reminder(r,"cancel",1) for r in rows)
            self.assertEqual(validate_snapshot(terminal,(cancelled,)).series,(cancelled,))
            with self.assertRaises(ValueError):transition_series(cancelled,"resume",4)
            with self.assertRaises(ValueError):CalendarSeries(None,"title","2027-01-02T09:00","UTC","daily",2)
            with self.assertRaises(ValueError):replace(group,revision=True)
            with self.assertRaises(ValueError):replace(group,state="paused")
            with self.assertRaises(ValueError):replace(group,revision=2)
            with self.assertRaises(ValueError):replace(group,state="paused",revision=3)

    def test_calendar_series_v2_backup_strict_legacy_unchanged(self):
        from datetime import timezone
        from services.calendar_series import (prepare_series,validate_snapshot,transition_series,
                                                export_series_calendar,parse_series_calendar)
        from services.calendar_backup import export_calendar,parse_calendar,MAX_BYTES
        with patch("services.scheduler_calendar.iana_zone",return_value=timezone.utc):
            group=prepare_series("Türkçe seri","2027-01-02T09:00","UTC","weekly",2,identifier="e"*32)
            snapshot=validate_snapshot(group.occurrences(),(transition_series(group,"pause",1),))
            raw=export_series_calendar(snapshot)
            parsed,digest=parse_series_calendar(raw)
            self.assertEqual(parsed,snapshot)
            self.assertEqual(export_series_calendar(parsed),raw)
            self.assertEqual(len(digest),64)
            self.assertNotIn(b"owner_id",raw)
            from hashlib import sha256
            from services.calendar_backup import _json
            body=json.loads(raw);body.pop("sha256")
            body["reminders"].pop()
            forged=_json({**body,"sha256":sha256(_json(body)).hexdigest()})+b"\n"
            with self.assertRaises(ValueError):parse_series_calendar(forged)
            legacy=export_calendar(snapshot.reminders)
            self.assertEqual(export_calendar(parse_calendar(legacy)[0]),legacy)
            with self.assertRaises(ValueError):parse_calendar(raw)
            for bad in (legacy,raw+b" ",raw.replace(b'"version":2',b'"version":2,"version":2'),
                        raw.replace(b'"state":"paused"',b'"state":"active"'),
                        raw.replace(b'"count":2',b'"count":true'),b"x"*(MAX_BYTES+1)):
                with self.assertRaises(ValueError):parse_series_calendar(bad)

class CalendarBackupContractTests(unittest.TestCase):
    def test_calendar_series_backup_v1_v2_one_use_bound_receipt(self):
        from datetime import timezone
        from types import SimpleNamespace
        from services.calendar_series import prepare_series,validate_snapshot,export_series_calendar,transition_series
        from services.calendar_backup import CalendarSeriesBackupCandidate,export_calendar
        from repositories.workspace_repository import WorkspaceConflict
        with patch("services.scheduler_calendar.iana_zone",return_value=timezone.utc):
            group=prepare_series("Backup","2027-01-02T09:00","UTC","daily",2,identifier="a"*32)
            snapshot=validate_snapshot(group.occurrences(),(transition_series(group,"pause",1),))
            empty=validate_snapshot([],[])
            state=[empty];bound=[object()];clock=[0.]
            session=SimpleNamespace(run_bound=lambda t,p,fn:fn(bound[0]),run_bound_write=lambda t,p,fn:fn(bound[0]))
            repository=Mock();repository.read_snapshot.side_effect=lambda b:state[0]
            def restore(b,value):
                if state[0]!=empty:raise WorkspaceConflict("CALENDAR_TARGET_NOT_EMPTY")
                state[0]=value;return len(value.reminders),len(value.series)
            backup=CalendarSeriesBackupCandidate(session,repository,restore,monotonic=lambda:clock[0])
            raw=export_series_calendar(snapshot);p=backup.prepare("token","proof",raw)
            self.assertEqual((p["count"],p["series_count"],p["backup_version"]),(2,1,2))
            self.assertTrue(backup.restore_admitted("token","proof",p["receipt"]))
            bound[0]=object()
            with self.assertRaises(WorkspaceConflict):backup.apply("token","proof",raw,p["receipt"],confirm=True)
            p=backup.prepare("token","proof",raw);clock[0]+=301
            with self.assertRaises(WorkspaceConflict):backup.apply("token","proof",raw,p["receipt"],confirm=True)
            p=backup.prepare("token","proof",raw)
            self.assertEqual(backup.apply("token","proof",raw,p["receipt"],confirm=True),(2,1))
            self.assertEqual(backup.export("token","proof"),raw)
            self.assertFalse(backup.prepare("token","proof",raw)["restore_ready"])
            state[0]=empty;legacy=export_calendar(snapshot.reminders);p=backup.prepare("token","proof",legacy)
            self.assertEqual((p["series_count"],p["backup_version"]),(0,1))
            self.assertEqual(backup.apply("token","proof",legacy,p["receipt"],confirm=True),(2,0))
            self.assertFalse(state[0].series)

    def test_calendar_backup_http_is_separately_bounded_and_default_denied(self):
        from controllers.web_workspace_controller import (WebWorkspaceController,workspace_body_limit,
            CALENDAR_BACKUP_UPLOAD_PATHS,BACKUP_UPLOAD_PATHS,MAX_BODY)
        from services.calendar_backup import MAX_BYTES
        controller=WebWorkspaceController(WorkspaceSession(),{})
        for path in CALENDAR_BACKUP_UPLOAD_PATHS:
            self.assertEqual(workspace_body_limit("POST",path),MAX_BYTES)
            self.assertEqual(workspace_body_limit("GET",path),MAX_BODY)
            self.assertFalse(controller.calendar_backup_upload_admitted({},None,path))
        self.assertGreater(workspace_body_limit("POST",BACKUP_UPLOAD_PATHS[0]),MAX_BYTES)
        self.assertEqual(workspace_body_limit("POST","/api/calendar/reminders"),MAX_BODY)

    def test_calendar_backup_strict_canonical_owner_free_format(self):
        from datetime import timezone
        from services.scheduler_calendar import prepare_reminder,transition_reminder
        from services.calendar_backup import export_calendar,parse_calendar,MAX_BYTES
        with patch("services.scheduler_calendar.iana_zone",return_value=timezone.utc):
            a=prepare_reminder("Türkçe","2027-01-02T09:00","UTC",identifier="a"*32)
            b=transition_reminder(prepare_reminder("İptal","2027-01-01T09:00","UTC",identifier="b"*32),"cancel",1)
            raw=export_calendar([a,b])
            records,digest=parse_calendar(raw)
            self.assertEqual(records,(b,a))
            self.assertEqual(export_calendar(records),raw)
            self.assertEqual(len(digest),64)
            self.assertNotIn(b"owner_id",raw)
            for bad in (raw+b" ",raw.replace(b'"version":1',b'"version":1,"version":1'),
                        raw.replace(b'"revision":2',b'"revision":1'),raw.replace(b'"zone_rules":"2026.6"',b'"zone_rules":"wrong"'),
                        raw.replace(b'"format":',b'"owner_id":"other","format":'),b"\xef\xbb\xbf"+raw,
                        b"x"*(MAX_BYTES+1),b'{"schema":14}',b""):
                with self.assertRaises(ValueError):parse_calendar(bad)
            with self.assertRaises(ValueError):export_calendar([a,a])

if __name__=="__main__": unittest.main()
