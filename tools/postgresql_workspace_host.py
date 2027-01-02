# Dosya Yolu: REPO_ROOT/tools/postgresql_workspace_host.py
# Amac: Yerel PostgreSQL job gözetiminde sabit rol ve kullanıcı servis bileşimi.
# Modul - Python Host | BURAK DEV STANDARD
"""Host-owned connection and repository composition, not an HTTP authority.

The native supervisor must admit the exact prepared cluster. A separately
approved native owner must issue a binding; a web operator cannot select
PostgreSQL, enroll an owner, request a password or open a connection. The
bootstrap connection is closed before the workspace is returned.
"""
from contextlib import ExitStack, contextmanager
import os
import re
from threading import Lock

from repositories.postgresql_product_identity import DATABASE, LOGIN_ROLES
from repositories.postgresql_owner_enrollment import PostgreSQLWorkspaceEnrollmentReader
from repositories.postgresql_workspace_preferences import PostgreSQLWorkspacePreferences
from repositories.postgresql_workspace_backup_port import PostgreSQLWorkspaceBackupPort
from repositories.postgresql_workspace_chat_port import PostgreSQLChatJobPort
from repositories.postgresql_knowledge import PostgreSQLKnowledgeStore
from services.project_memory_session import WindowsAccountObservation
from services.workspace_owner_admission import WorkspaceOwnerAdmission, WorkspaceOwnerEnrollment
from services.web_workspace_session import WorkspaceSession
from tools.postgresql_role_vault import read_role_password

DENIED = "PG_WORKSPACE_HOST_REFUSED"
WORKSPACE_ROLES = ("nova10_workspace_auth", "nova10_data", "nova10_knowledge")
BOOTSTRAP_ROLES = ("nova10_bootstrap", "nova10_qa_bootstrap")


def _require(condition):
    if not condition:
        raise PermissionError(DENIED)


def _connect_fixed(port, role, password, custody, *, database=DATABASE, maintenance_candidate=False,scheduler_candidate=False):
    """Exact loopback, SCRAM, known role; no ambient libpq config or passwords."""
    _require(type(port) is int and 1024 <= port <= 65535
             and type(maintenance_candidate) is bool and type(scheduler_candidate) is bool
             and not (maintenance_candidate and scheduler_candidate)
             and ((role=="nova10_maintenance" and database==DATABASE) if maintenance_candidate
                  else (role=="nova10_maintenance_scheduler" and database==DATABASE) if scheduler_candidate
                  else role in (*LOGIN_ROLES, *BOOTSTRAP_ROLES))
             and (database==DATABASE or database=="postgres" and role in BOOTSTRAP_ROLES)
             and type(password) is str and re.fullmatch(r"[0-9a-f]{64}", password)
             and not any(key.upper().startswith("PG") for key in os.environ))
    import psycopg
    from psycopg.pq import TransactionStatus

    connection = None
    try:
        custody()
        connection = psycopg.connect(
            host="127.0.0.1", hostaddr="127.0.0.1", port=port, dbname=database,
            user=role, password=password, sslmode="disable", gssencmode="disable",
            require_auth="scram-sha-256", connect_timeout=3, autocommit=True,
            client_encoding="UTF8", options="-c search_path=pg_catalog -c statement_timeout=10000",
            application_name="Nova10Workspace")
        custody()
        _require(connection.info.transaction_status == TransactionStatus.IDLE)
        expected_super = role in BOOTSTRAP_ROLES
        row = connection.execute("""SELECT current_database(),current_user,session_user,
            host(inet_server_addr()),inet_server_port(),rolcanlogin,rolsuper,rolinherit,
            rolcreaterole,rolcreatedb,rolreplication,rolbypassrls
            FROM pg_catalog.pg_roles WHERE rolname=current_user""").fetchone()
        _require(row[:7] == (database,role,role,"127.0.0.1",port,True,expected_super))
        if not expected_super:
            _require(row[7:] == (False,False,False,False,False))
            _require(connection.execute("""SELECT count(*) FROM pg_catalog.pg_auth_members m
                JOIN pg_catalog.pg_roles r ON r.oid=m.member OR r.oid=m.roleid
                WHERE r.rolname=current_user""").fetchone() == (0,))
        _require(connection.execute("SELECT NULLIF(current_setting('nova10.owner_id',true),'')").fetchone() == (None,))
        custody()
        return connection
    except BaseException as exc:
        if connection is not None:
            connection.close()
        if not isinstance(exc,Exception):
            raise
        # libpq diagnostics can contain sensitive parameters/paths.
        raise PermissionError(DENIED) from None


class PostgreSQLWorkspaceHost:
    """For the trusted foreground composition only, with no raw SQL surface.

    Uses one existing WorkspaceSession and separate auth/data/knowledge
    connections. Jobs and export share the same owner and transaction fences.
    Restore, admin/system writes and native identity enrollment are not
    exposed. Neither a successful role login nor construction starts a
    session or issues a code.
    """
    def __init__(self, auth, data, knowledge, *, observe, custody, restore_connection=None, calendar_enabled=False, workspace_restore=True, calendar_restore_enabled=False, calendar_series_enabled=False):
        self._resources = (auth,data,knowledge)+((restore_connection,) if restore_connection is not None else ())
        self._custody = custody
        self._observe = observe
        self._closed = False
        self._lock = Lock()
        self.session = WorkspaceSession()
        def current():
            if self._closed:
                return None
            try:
                self._custody()
            except Exception:
                return None
            return self._observe()
        self._reader = PostgreSQLWorkspaceEnrollmentReader(auth)
        self.admission = WorkspaceOwnerAdmission(self._reader, observe=current)
        self.repository = PostgreSQLWorkspacePreferences(data,self.admission)
        self.knowledge = PostgreSQLKnowledgeStore(knowledge,self.admission,role="nova10_knowledge")
        self.chat_jobs = PostgreSQLChatJobPort(self.session,self.repository)
        self.backup = PostgreSQLWorkspaceBackupPort(self.session,self.repository)
        _require(type(workspace_restore) is bool and type(calendar_enabled) is bool and type(calendar_restore_enabled) is bool and type(calendar_series_enabled) is bool
                 and (not calendar_series_enabled or calendar_enabled)
                 and (not calendar_restore_enabled or calendar_enabled and restore_connection is not None))
        self.restore=None
        if restore_connection is not None and workspace_restore:
            from repositories.postgresql_workspace_restore_candidate import PostgreSQLWorkspaceRestoreCandidate
            self.restore=PostgreSQLWorkspaceRestoreCandidate(self.session,restore_connection,
                self.admission,role="nova10_restore")
        self.calendar=None
        if calendar_enabled:
            from repositories.postgresql_calendar_schema import product_calendar_state
            self._custody()
            from repositories.postgresql_calendar_series_schema import product_calendar_series_state
            series_state=product_calendar_series_state(data)
            _require((series_state in ("data","restore") and (not calendar_restore_enabled or series_state=="restore"))
                     if calendar_series_enabled else series_state=="absent")
            schema_state=product_calendar_state(data)
            _require(schema_state in ("data","restore") and (not calendar_restore_enabled or schema_state=="restore"))
            self._custody()
            from repositories.postgresql_calendar_repository import PostgreSQLCalendarRepository,PostgreSQLCalendarRestoreCandidate
            from services.web_workspace_calendar import WorkspaceCalendar
            from services.time_context import TimeContext
            calendar_restore=(PostgreSQLCalendarRestoreCandidate(restore_connection,self.admission,role="nova10_restore")
                              if calendar_restore_enabled else None)
            calendar_repo=PostgreSQLCalendarRepository(self.repository)
            series=None
            if calendar_series_enabled:
                from repositories.calendar_series_repository import PostgreSQLCalendarSeriesCandidate
                series=PostgreSQLCalendarSeriesCandidate(calendar_repo,product_schema=True)
            self.calendar=WorkspaceCalendar(calendar_repo,session=self.session,
                                           restore=calendar_restore,clock=TimeContext(),series=series)
        self._controller = None
        self._maintenance_factory = None
        self._maintenance_history_factory = None
        self._maintenance_scheduler_factory = None
        self._maintenance_system_run = None
        self._maintenance_system_status = "idle"

    def _install_owner_maintenance(self, *, expected, instance_guard, resource_root):
        # Trusted host only; no route or client can install this grant.
        _require(self._controller is None and self._maintenance_factory is None and instance_guard() is True)
        from services.owner_maintenance import OwnerMaintenanceCandidate
        from tools.maintenance_resource_probe import capture_maintenance_metrics
        def factory(runtime):
            return OwnerMaintenanceCandidate(self.admission,expected=expected,observe=self._observe,
                instance_guard=instance_guard,approved=True,metrics_probe=lambda:capture_maintenance_metrics(resource_root),
                db_probe=self._reader.probe_connection,model_probe=runtime.maintenance_phase if runtime is not None else None)
        self._maintenance_factory=factory

    def _install_owner_maintenance_history(self,connection,*,instance_guard,fixture=False):
        # Separate native foreground grant; connection belongs to the host.
        _require(self._controller is None and self._maintenance_factory is not None
                 and self._maintenance_history_factory is None and instance_guard() is True)
        from repositories.maintenance_telemetry_repository import PostgreSQLMaintenanceTelemetry
        from services.owner_maintenance_history import OwnerMaintenanceHistory
        def repository(guard):
            return PostgreSQLMaintenanceTelemetry(connection,guard,fixture=fixture,
                role_candidate=True,owner_foreground=True)
        repository(instance_guard) # exact role qualification before advertising
        def factory(maintenance):
            clock=self.calendar.clock.calendar_signed_sample if self.calendar is not None else None
            return OwnerMaintenanceHistory(self.admission,maintenance,repository,approved=True,signed_sample=clock)
        self._resources+=(connection,)
        self._maintenance_history_factory=factory

    def _install_owner_maintenance_scheduler(self,connection,*,instance_guard,fixture=False):
        _require(self._controller is None and self._maintenance_history_factory is not None
                 and self._maintenance_scheduler_factory is None and self.calendar is not None and instance_guard() is True)
        from repositories.maintenance_schedule_repository import PostgreSQLMaintenanceSchedule
        from services.owner_maintenance_scheduler import OwnerMaintenanceScheduler
        def repository(guard):
            return PostgreSQLMaintenanceSchedule(connection,guard,fixture=fixture,role_candidate=True,owner_foreground=True)
        repository(instance_guard)
        self._maintenance_scheduler_factory=lambda maintenance:OwnerMaintenanceScheduler(
            self.admission,maintenance,repository,approved=True,signed_sample=self.calendar.clock.calendar_signed_sample)
        self._resources+=(connection,)

    def _install_owner_maintenance_system_run(self,auth,connection,*,expected,instance_guard,resource_root,
                                               approved,signed_time_approved,fixture=False):
        _require(self._controller is None and self._maintenance_scheduler_factory is not None
                 and self._maintenance_system_run is None and instance_guard() is True
                 and approved is True and signed_time_approved is True)
        from repositories.maintenance_schedule_repository import PostgreSQLMaintenanceSchedule
        from services.owner_maintenance_system_run import OwnerMaintenanceSystemRun
        from tools.maintenance_resource_probe import capture_maintenance_metrics
        reader=PostgreSQLWorkspaceEnrollmentReader(auth)
        def repository(guard):
            return PostgreSQLMaintenanceSchedule(connection,guard,fixture=fixture,role_candidate=True,owner_foreground=True)
        repository(instance_guard)
        self._maintenance_system_run=OwnerMaintenanceSystemRun(reader,expected=expected,observe=self._observe,
            instance_guard=instance_guard,metrics_probe=lambda:capture_maintenance_metrics(resource_root),
            db_probe=reader.probe_connection,repository_factory=repository,
            approved=approved,signed_time_approved=signed_time_approved)
        self._resources+=(auth,connection)

    def _system_run_status(self):
        if self._maintenance_system_run is None:raise PermissionError(DENIED)
        if self._maintenance_system_run.stopped:return "system-stopped",self._maintenance_system_run.stop_reason
        return "system-lifetime",self._maintenance_system_status

    def _stop_system_run(self):
        if self._maintenance_system_run is None:raise PermissionError(DENIED)
        self._maintenance_system_run.stop()
        self._maintenance_system_status="stopped"

    def maintenance_schedule_tick(self):
        # Called only by the existing foreground owner lifecycle, not HTTP.
        if self._closed:return None
        if self._maintenance_system_run is not None:
            # Once system consent is admitted, never fall back to paired ticks, even after Stop.
            self._maintenance_system_status=self._maintenance_system_run.tick()
            return self._maintenance_system_status
        if self._controller is not None and self._maintenance_scheduler_factory is not None:
            return self._controller.maintenance_schedule_tick()
        return None

    def controller(self, assets, *, provider=None, local_data_only=False, portable_runtime=None, pdf_bridge=None, ocr_bridge=None, raster_bridge=None, research_peer=None):
        """Share the native-tested product dispatcher; no SQLite fallback."""
        import psycopg
        from controllers.postgresql_workspace_controller import PostgreSQLWorkspaceController
        from services.web_workspace_chat import WorkspaceLocalChat
        with self._lock:
            _require(not self._closed and self._controller is None
                     and type(local_data_only) is bool and not (local_data_only and provider is not None)
                     and (portable_runtime is None or (local_data_only and provider is None))
                     and (pdf_bridge is None or local_data_only)
                     and (ocr_bridge is None or (local_data_only and pdf_bridge is not None))
                     and (raster_bridge is None or (local_data_only and ocr_bridge is not None))
                     and (research_peer is None or (local_data_only and portable_runtime is not None)))
            self._custody()
            if portable_runtime is not None:
                from services.portable_ollama_runtime import PortableOllamaRuntime
                _require(type(portable_runtime) is PortableOllamaRuntime)
                chat=WorkspaceLocalChat(None,None,job_port=self.chat_jobs,
                    selection_guard=portable_runtime.require_ready)
            else:
                chat = None if provider is None else WorkspaceLocalChat(None,provider,job_port=self.chat_jobs)
            knowledge_owner=None
            if pdf_bridge is not None:
                from services.pdf_native_bridge import InstalledPdfCandidate
                from services.knowledge_owner import KnowledgeOwner
                _require(type(pdf_bridge) is InstalledPdfCandidate and pdf_bridge.status())
                if ocr_bridge is not None:
                    from services.ocr_native_bridge import InstalledOcrCandidate
                    _require(type(ocr_bridge) is InstalledOcrCandidate and ocr_bridge.status())
                if raster_bridge is not None:
                    from services.ocr_raster_native_bridge import InstalledRasterCandidate
                    _require(type(raster_bridge) is InstalledRasterCandidate and raster_bridge.status()
                             and raster_bridge.root == ocr_bridge.root == pdf_bridge.root)
                knowledge_owner=KnowledgeOwner(self.knowledge,pdf_bridge,self.session,
                    ocr_bridge=ocr_bridge,raster_bridge=raster_bridge)
            research=None
            if research_peer is not None:
                from tools.windows_research_listener import WindowsResearchListener
                from services.web_workspace_research import WorkspaceResearch
                _require(type(research_peer) is WindowsResearchListener
                         and research_peer.matches_owner(self._observe()))
                try:
                    research_peer.check_listener()
                except PermissionError:
                    research_peer.close()
                else:
                    research=WorkspaceResearch(local_only=True,admitted_local_peer=research_peer)
            self._controller = PostgreSQLWorkspaceController(
                self.session,self.repository,psycopg.Error,assets=assets,
                local_chat=chat,backup=self.backup,
                local_admission=self.admission if local_data_only else None,
                portable_runtime=portable_runtime,knowledge_owner=knowledge_owner,
                restore=self.restore if local_data_only else None,
                research_access=research,calendar_access=self.calendar if local_data_only else None,
                maintenance_access=self._maintenance_factory(portable_runtime) if local_data_only and self._maintenance_factory is not None else None,
                maintenance_history_factory=self._maintenance_history_factory if local_data_only else None,
                maintenance_scheduler_factory=self._maintenance_scheduler_factory if local_data_only else None,
                maintenance_system_status=self._system_run_status if local_data_only and self._maintenance_system_run is not None else None,
                maintenance_system_stop=self._stop_system_run if local_data_only and self._maintenance_system_run is not None else None)
            return self._controller

    def issue_local_pairing(self, *, source, output, expected_observation=None, expected_enrollment=None):
        """Foreground console confirmation, separate from ordinary web pairing."""
        _require(source.isatty() and output.isatty())
        def approve():
            print("NOVA10 — PostgreSQL kullanıcı alanı",file=output)
            print("Yalnızca kayıtlı yerel Windows hesabının sohbet, proje ve "
                  "belgeleri açılır. Sistem ayarları veya yönetici yetkisi verilmez.",
                  file=output)
            print("Bu oturumu açmak için EVET yaz: ",end="",file=output,flush=True)
            return source.readline(16) in ("EVET\n","EVET\r\n")
        if expected_observation is None and expected_enrollment is None:
            return self._issue_pairing(approve=approve)
        return self._issue_pairing(approve=approve,expected_observation=expected_observation,expected_enrollment=expected_enrollment)

    # @dev-id NOVA10-PGTRAY-002
    # @purpose Inspect the original local owner while the tray process lives.
    # @reason The tray may remain open without a browser binding; no re-enrollment.
    def tray_owner_snapshot(self, expected):
        with self._lock:
            _require(not self._closed and isinstance(expected,WindowsAccountObservation))
            self._custody()
            _require(self._observe()==expected)
            checked,enrollment=self._reader.try_lookup(expected.sid_sha256)
            self._custody()
            _require(self._observe()==expected)
            if not checked:return False,None
            _require(isinstance(enrollment,WorkspaceOwnerEnrollment) and enrollment.active
                     and enrollment.sid_sha256==expected.sid_sha256)
            return True,enrollment

    def _issue_pairing(self, *, approve, expected_observation=None, expected_enrollment=None):
        """Trusted local confirmation; approval is not derived from pairing."""
        with self._lock:
            _require(not self._closed and ((expected_observation is None and expected_enrollment is None) or
                     (isinstance(expected_observation,WindowsAccountObservation) and isinstance(expected_enrollment,WorkspaceOwnerEnrollment))))
            self._custody()
            before = self._observe()
            _require(isinstance(before,WindowsAccountObservation))
            enrollment = self._reader.lookup(before.sid_sha256)
            _require(enrollment is not None and enrollment.active
                     and enrollment.sid_sha256 == before.sid_sha256
                     and (expected_observation is None or (before==expected_observation and enrollment==expected_enrollment)))
            _require(approve() is True and self._observe() == before)
            self._custody()
            def bind(binding):
                self.admission.bind(binding)
                if self._observe() != before or self._reader.lookup(before.sid_sha256) != enrollment:
                    self.admission.revoke(binding)
                    raise PermissionError(DENIED)
            return self.session.issue(bind=bind)

    def close(self):
        with self._lock:
            if self._closed:
                return
            self._closed = True
            try:
                if self._maintenance_system_run is not None:self._stop_system_run()
                # Invalidate the session before draining workers. They cannot
                # commit after the session stop. Never access a different DB.
                self.session.stop()
                self.admission.revoke()
                if self._controller is not None:
                    self._controller.stop_chat()
            finally:
                with ExitStack() as cleanup:
                    for connection in self._resources:
                        cleanup.callback(connection.close)


@contextmanager
def _open_workspace_roles(port, credential, *, observe, custody, enable_restore=False, calendar_enabled=False, calendar_restore_enabled=False, calendar_series_enabled=False):
    """Shared fixed factory; credential callback stays with the trusted host."""
    _require(type(enable_restore) is bool and type(calendar_enabled) is bool and type(calendar_restore_enabled) is bool and type(calendar_series_enabled) is bool
             and (not calendar_series_enabled or calendar_enabled) and (not calendar_restore_enabled or calendar_enabled))
    restore_login=enable_restore or calendar_restore_enabled
    with ExitStack() as stack:
        connections=[]
        roles=WORKSPACE_ROLES+(("nova10_restore",) if restore_login else ())
        for role in roles:
            connection = _connect_fixed(port,role,credential(role),custody)
            stack.callback(connection.close)
            connections.append(connection)
        workspace = PostgreSQLWorkspaceHost(*connections[:3],observe=observe,custody=custody,
                                             restore_connection=connections[3] if restore_login else None,calendar_enabled=calendar_enabled,
                                             workspace_restore=enable_restore,calendar_restore_enabled=calendar_restore_enabled,calendar_series_enabled=calendar_series_enabled)
        # On partial opening every connection was registered. On successful
        # opening let the host own the connections through its shutdown.
        stack.pop_all()
        try:
            yield workspace
        finally:
            workspace.close()


@contextmanager
def open_owned_vault_workspace(job, prepared, bootstrap_password, *, observe=None, fixture=False, expected_observation=None, enable_restore=False, enable_calendar=False, enable_calendar_restore=False, enable_calendar_series=False, enable_maintenance=False,enable_maintenance_history=False,enable_maintenance_scheduler=False,enable_maintenance_system_run=False,enable_maintenance_signed_time=False):
    """Open the exact native owned Windows cluster, not a remote DB.

    Existing native cluster and separate role vault only. The caller retains
    the job and has to stop it after closing the workspace. The fixture branch
    accepts only the distinct QA bootstrap layout, never a product cluster.
    No product startup is enabled here.
    """
    from tools.postgresql_windows_job import WindowsPostgresJob
    from tools.postgresql_cluster_layout import PreparedCluster
    _require(type(job) is WindowsPostgresJob and type(prepared) is PreparedCluster
             and type(fixture) is bool and type(enable_restore) is bool and type(enable_calendar) is bool
             and type(enable_calendar_restore) is bool and type(enable_calendar_series) is bool and type(enable_maintenance) is bool and type(enable_maintenance_history) is bool
             and type(enable_maintenance_scheduler) is bool and type(enable_maintenance_system_run) is bool and type(enable_maintenance_signed_time) is bool
             and (enable_maintenance_system_run==enable_maintenance_signed_time)
             and (not enable_maintenance_system_run or enable_maintenance_scheduler)
             and (not enable_maintenance_scheduler or (enable_maintenance_history and enable_calendar))
             and (not enable_maintenance_history or enable_maintenance)
             and (not enable_calendar_series or enable_calendar) and (not enable_calendar_restore or enable_calendar) and os.name=="nt")
    expected = "nova10_qa_bootstrap" if fixture else "nova10_bootstrap"
    _require(prepared.bootstrap_role == expected)
    if fixture:
        _require(callable(observe) and expected_observation is None)
    else:
        # Product observation cannot come from a request or arbitrary
        # callback. Recheck the same native account for the lifetime.
        from tools.windows_memory_account import read_windows_account
        _require(observe is None)
        original = read_windows_account()
        _require(isinstance(original,WindowsAccountObservation)
                 and (expected_observation is None or original==expected_observation))
        def observe():
            now = read_windows_account()
            return now if now == original else None

    def custody():
        job.assert_workspace_target(prepared)

    maintenance_owner=observe() if enable_maintenance else None
    def maintenance_guard():
        from hashlib import sha256
        from tools.postgresql_windows_private_root import PrivateDirectory,current_user_sid
        from tools.windows_memory_account import read_windows_account,_read_process_identity
        custody()
        _require(isinstance(maintenance_owner,WindowsAccountObservation) and observe()==maintenance_owner)
        native=_read_process_identity() if fixture else read_windows_account()
        _require(native is not None if fixture else isinstance(native,WindowsAccountObservation))
        with PrivateDirectory(prepared.root):
            digest=native[0] if fixture else native.sid_sha256
            _require(sha256(current_user_sid().encode("ascii")).hexdigest()==digest)
            _require((_read_process_identity()==native) if fixture else (read_windows_account()==native==maintenance_owner))
            custody()
        return observe()==maintenance_owner
    if enable_maintenance:
        _require(maintenance_guard() is True)
    from tools.portable_postgresql_driver import require_loaded_driver
    require_loaded_driver(job.assert_workspace_target(prepared))
    credentials = {}
    history_password=None;scheduler_password=None;system_auth_password=None;system_scheduler_password=None
    def approved_custody():
        _require(observe() is not None)
        custody()
    with _connect_fixed(job.port,expected,bootstrap_password,custody) as admin:
        if enable_calendar:
            from repositories.postgresql_calendar_schema import ensure_product_calendar_schema
            from repositories.postgresql_calendar_series_schema import product_calendar_series_state,ensure_product_calendar_series_schema
            if enable_calendar_series:
                # Both explicitly approved schema extensions roll back together if
                # final native custody is lost; do not enable at normal startup.
                with admin.transaction():
                    ensure_product_calendar_schema(admin,custody=approved_custody,restore=enable_calendar_restore)
                    ensure_product_calendar_series_schema(admin,custody=approved_custody,restore=enable_calendar_restore)
                    approved_custody()
            else:
                _require(product_calendar_series_state(admin)=="absent")
                ensure_product_calendar_schema(admin,custody=approved_custody,restore=enable_calendar_restore)
        if enable_restore:
            from repositories.postgresql_restore_grants import ensure_product_restore_grants
            ensure_product_restore_grants(admin,custody=approved_custody)
        if enable_maintenance_history:
            from tools.postgresql_maintenance_role_vault import open_foreground_password
            def history_custody():
                _require(maintenance_guard() is True)
            history_password=open_foreground_password(admin,prepared.cluster_id,custody=history_custody,
                fixture=fixture,approved=True)
        if enable_maintenance_scheduler:
            from tools.postgresql_maintenance_scheduler_vault import open_foreground_password as open_scheduler_password
            scheduler_password=open_scheduler_password(admin,prepared.cluster_id,custody=history_custody,fixture=fixture,approved=True)
        for role in WORKSPACE_ROLES+(("nova10_restore",) if enable_restore or enable_calendar_restore else ()):
            credentials[role] = read_role_password(admin,prepared.cluster_id,role,fixture=fixture)
        if enable_maintenance_system_run:
            system_auth_password=credentials["nova10_workspace_auth"]
            system_scheduler_password=scheduler_password
    bootstrap_password = None
    # Bootstrap is closed before the normal login and no plaintext is held
    # in the returned graph. Python strings cannot promise zeroization.
    def credential(role):
        return credentials.pop(role)
    try:
        with _open_workspace_roles(job.port,credential,observe=observe,custody=custody,
                                   enable_restore=enable_restore,calendar_enabled=enable_calendar,calendar_restore_enabled=enable_calendar_restore,calendar_series_enabled=enable_calendar_series) as workspace:
            if enable_maintenance:
                workspace._install_owner_maintenance(expected=maintenance_owner,instance_guard=maintenance_guard,resource_root=prepared.root)
            if enable_maintenance_history:
                _require(maintenance_guard() is True)
                connection=_connect_fixed(job.port,"nova10_maintenance",history_password,history_custody,
                    maintenance_candidate=True)
                history_password=None
                try:workspace._install_owner_maintenance_history(connection,instance_guard=maintenance_guard,fixture=fixture)
                except BaseException:
                    connection.close()
                    raise
            if enable_maintenance_scheduler:
                _require(maintenance_guard() is True)
                connection=_connect_fixed(job.port,"nova10_maintenance_scheduler",scheduler_password,history_custody,scheduler_candidate=True)
                scheduler_password=None
                try:workspace._install_owner_maintenance_scheduler(connection,instance_guard=maintenance_guard,fixture=fixture)
                except BaseException:
                    connection.close()
                    raise
            if enable_maintenance_system_run:
                _require(maintenance_guard() is True)
                with ExitStack() as system_connections:
                    auth=_connect_fixed(job.port,"nova10_workspace_auth",system_auth_password,history_custody)
                    system_connections.callback(auth.close);system_auth_password=None
                    scheduler=_connect_fixed(job.port,"nova10_maintenance_scheduler",system_scheduler_password,history_custody,scheduler_candidate=True)
                    system_connections.callback(scheduler.close);system_scheduler_password=None
                    workspace._install_owner_maintenance_system_run(auth,scheduler,expected=maintenance_owner,
                        instance_guard=maintenance_guard,resource_root=prepared.root,approved=True,signed_time_approved=True,fixture=fixture)
                    system_connections.pop_all()
            yield workspace
    finally:
        history_password=None;scheduler_password=None;system_auth_password=None;system_scheduler_password=None
        credentials.clear()
