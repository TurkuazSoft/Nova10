# Dosya Yolu: REPO_ROOT/tools/test_workspace_skills.py
# Amac: Gercek SQLite registry, sabit referans, scope ve red testleri.
# Modul - Python Test | Version: 0.1.0
from dataclasses import replace
from datetime import datetime, timezone, timedelta
from pathlib import Path
import json
import shutil
import tempfile
import unittest
from unittest.mock import Mock
from types import SimpleNamespace as NS
from io import StringIO

from repositories.sqlite_plugin_repository import SqlitePluginRepository
from repositories.sqlite_principal_repository import SqlitePrincipalRepository
from repositories.sqlite_worker_repository import SqliteWorkerRepository
from repositories.sqlite_workspace import SQLiteWorkspace
from services.plugin_contracts import PluginRecord,PluginVersionRecord,PluginState,PluginRuntimeMode
from services.plugin_query_service import PluginQueryService
from services.runtime_contracts import WorkerRecord,WorkerState,DesiredWorkerState,RestartPolicy
from services.contracts import Principal,PrincipalStatus
from services.project_memory_session import WindowsMemoryAccount,WindowsAccountObservation,WindowsMemorySession
from services.web_workspace_skills import WorkspaceSkills,SkillScopeGrant,AURA_PLUGIN,AURA_CAP,REFERENCES,OWNER_PROFILE
from services.web_workspace_session import WorkspaceSession
from services.web_workspace_data import WorkspaceData
from controllers.web_workspace_controller import WebWorkspaceController
from tools.control_plane_http_server import ControlPlaneHttpServer
from tools.plugin_manifest_loader import PluginManifestLoader
from tools.action_adapter_registry import ActionAdapterRegistry
from tools.test_web_workspace import HttpTests as Harness

ROOT=Path(__file__).resolve().parents[1]

class SkillFixture:
    """Native status fixture only: no workers, AURA binary or external effects."""
    def __init__(self,tmp,*,installed=True):
        self.path=Path(tmp)/"native.db";self.now=datetime.now(timezone.utc)
        self.p=SqlitePrincipalRepository(str(self.path),1000)
        self.repo=SqlitePluginRepository(str(self.path),1000)
        self.workers=SqliteWorkerRepository(str(self.path),1000)
        for r in (self.p,self.repo,self.workers):r.initialize()
        self.p.upsert_principal(Principal("owner",PrincipalStatus.ACTIVE,OWNER_PROFILE,self.now))
        self.p.upsert_principal(Principal("other",PrincipalStatus.ACTIVE,"owner-default",self.now))
        self.p.set_memory_windows_account(WindowsMemoryAccount("owner","a"*64,1,True),None)
        self.p.set_memory_windows_account(WindowsMemoryAccount("other","b"*64,1,True),None)
        self.observation=WindowsAccountObservation("a"*64,(1,2),3)
        self.config=Path(tmp)/"config";shutil.copytree(ROOT/"config/plugins",self.config/"plugins")
        self.loader=PluginManifestLoader();self.adapters=ActionAdapterRegistry();self.adapter=Mock()
        self.access=WorkspaceSkills(self.config,PluginQueryService(self.repo,self.loader),self.repo,self.loader,
            self.adapters,self.workers,self.p,open_windows=lambda key:WindowsMemorySession(self.p,key,observe=lambda:self.observation),
            now=lambda:self.now)
        self.workspace=SQLiteWorkspace(Path(tmp)/"workspace.db");self.workspace.initialize()
        self.session=WorkspaceSession()
        self.native=Mock();self.native.handle.return_value=NS(status_code=401,body={"ok":False},request_id="fixture")
        self.controller=WebWorkspaceController(self.session,{},WorkspaceData(self.workspace),skills_access=self.access)
        if installed:self.install()
    def install(self):
        _,digest=REFERENCES["aura_windows.yml"]
        text=(self.config/"plugins/aura_windows.yml").read_text(encoding="utf-8")
        record=PluginRecord(AURA_PLUGIN,"SECRET untrusted label",PluginState.ENABLED,"1.0.0",None,
            PluginRuntimeMode.WORKER,"local_aura_readonly","SECRET_CONFIG","SECRET_SANDBOX","worker",digest,None,
            self.now,self.now,1)
        version=PluginVersionRecord(AURA_PLUGIN,"1.0.0","b"*64,text,self.now)
        self.repo.install_plugin(record,version)
        worker=WorkerRecord(worker_id="worker",worker_type="plugin",launcher_profile_id="plugin_worker",
            restart_policy=RestartPolicy.NEVER,desired_state=DesiredWorkerState.RUNNING,state=WorkerState.RUNNING,
            assigned_device_ids=(),execution_context_ref="SECRET_CONTEXT",current_resource_lease_id=None,
            heartbeat_interval_seconds=2,stale_after_seconds=10,pid=123,process_token="SECRET_TOKEN",
            heartbeat_at=self.now,restart_window_started_at=self.now,restart_count=0,max_restarts=0,
            restart_window_seconds=10,restart_backoff_seconds=2,next_restart_at=None,last_exit_code=None,
            last_error_code=None,created_at=self.now,updated_at=self.now,revision=1)
        self.workers.insert_worker(worker)
        self.adapters.register(AURA_PLUGIN,self.adapter)
    def server(self,port=0,assets=None):
        if assets is not None:self.controller._assets=dict(assets)
        return ControlPlaneHttpServer(self.native,"127.0.0.1",port,2,16384,web_workspace=self.controller,
                                      workspace_skills_access=self.access)

class SkillsTests(unittest.TestCase):
    request=Harness.request
    login=Harness.login
    def setUp(self):
        self.tmp=tempfile.TemporaryDirectory();self.addCleanup(self.tmp.cleanup)
        self.f=SkillFixture(self.tmp.name)
        self.server=self.f.server();self.host,self.port=self.server.start();self.addCleanup(self.server.stop)
        self.pair()
    def pair(self,owner=False):
        kwargs={"skill_grant":SkillScopeGrant("owner",AURA_CAP),"approve_skills":lambda _:True} if owner else {}
        self.origin,self.code=self.server.issue_workspace_pairing(**kwargs)
        self.origin=self.origin.rstrip("/");self.cookie=self.login()
    def call(self,method,path,body=None):
        status,_,raw=self.request(method,path,body,{"Cookie":self.cookie,"X-Nova10-CSRF":self.proof,"Origin":self.origin})
        return status,json.loads(raw)
    def catalog(self):
        return self.call("GET","/api/skills")[1]
    def select(self,selected,cap=AURA_CAP,confirm=True):
        return self.call("POST","/api/skills/scope",{"capability_id":cap,"selected":selected,"confirm":confirm})

    def test_ordinary_fixed_reference_actual_status_and_no_secrets(self):
        data=self.catalog();self.assertEqual(len(data["skills"]),5)
        self.assertEqual(sum(len(r["capabilities"]) for r in data["skills"]),9)
        aura=data["skills"][0]
        self.assertEqual(aura["registry_state"],"ENABLED")
        self.assertTrue(aura["worker_ready"])
        self.assertTrue(all(x["reference_verified"] for x in data["skills"]))
        self.assertEqual([s["registry_state"] for s in data["skills"][1:]],["NOT_REGISTERED"]*4)
        self.assertNotIn("SECRET",json.dumps(data))
        self.assertFalse(data["scope"]["owner_approved"]);self.assertFalse(data["scope"]["execution_allowed"])
        self.assertEqual(self.select(True)[0],403)
        self.assertEqual(self.request("GET","/api/skills",headers={"Cookie":self.cookie})[0],403)
        self.assertEqual(self.request("GET","/api/skills",headers={"Cookie":self.cookie,"X-Nova10-CSRF":self.proof,"Origin":"http://evil.test"})[0],403)
        self.assertEqual(self.call("POST","/api/skills/install",{"path":"evil"})[0],404)
        self.f.adapter.assert_not_called();self.f.adapter.execute.assert_not_called()

    def test_controlled_execution_preview_never_grants(self):
        def preview():
            status,data=self.call("GET","/api/tasks")
            self.assertEqual(status,200)
            p=data["controlled_execution"]
            self.assertEqual((p["capability"],p["resource"],p["payload"],p["effect"],p["risk_level"]),
                             ("windows.list","aura:desktop:local",{},"READ_ONLY",1))
            self.assertEqual(p["status"],"BLOCKED")
            self.assertFalse(p["execution_allowed"]);self.assertFalse(p["approval_available"])
            self.assertNotIn("SECRET",json.dumps(p))
            return p
        self.assertTrue(preview()["provider_record_ready"])
        self.assertFalse(preview()["owner_scope_selected"])
        self.pair(True);self.assertTrue(self.select(True)[1]["scope"]["selected"])
        self.assertTrue(preview()["owner_scope_selected"])
        self.assertEqual(self.call("POST","/api/tasks/execute",
                                   {"capability":"windows.list","resource":"aura:desktop:local","payload":{},"confirm":True})[0],404)
        self.assertEqual(self.call("POST","/api/tasks/approve",{"confirm":True})[0],404)
        self.assertEqual(self.request("GET","/api/tasks",headers={"Cookie":self.cookie})[0],403)
        self.f.now+=timedelta(seconds=11)
        self.assertFalse(preview()["provider_record_ready"])
        self.assertFalse(preview()["owner_scope_selected"])
        self.f.adapter.execute.assert_not_called()

    def test_owner_exact_scope_toggle_and_repairing(self):
        before=self.f.repo.get_plugin(AURA_PLUGIN)
        self.pair(True)
        scope=self.catalog()["scope"];self.assertTrue(scope["eligible_ready"]);self.assertFalse(scope["selected"])
        self.assertEqual(self.select(True,cap="git.commit")[0],400)
        self.assertEqual(self.select(True,confirm=False)[0],400)
        self.assertTrue(self.select(True)[1]["scope"]["selected"])
        self.assertFalse(self.select(False)[1]["scope"]["selected"])
        self.assertTrue(self.select(True)[1]["scope"]["selected"])
        self.assertEqual(self.f.repo.get_plugin(AURA_PLUGIN),before)
        self.f.adapter.execute.assert_not_called()
        self.pair()
        self.assertFalse(self.catalog()["scope"]["selected"]);self.assertEqual(self.select(True)[0],403)

    def test_identity_and_worker_revocation(self):
        self.pair(True);self.assertTrue(self.select(True)[1]["scope"]["selected"])
        self.f.now+=timedelta(seconds=11)
        scope=self.catalog()["scope"];self.assertFalse(scope["eligible_ready"]);self.assertFalse(scope["selected"])
        self.assertEqual(self.select(True)[0],403)
        self.f.now-=timedelta(seconds=11)
        self.assertTrue(self.catalog()["scope"]["eligible_ready"])
        self.assertFalse(self.catalog()["scope"]["selected"])
        self.assertTrue(self.select(True)[1]["scope"]["selected"])
        self.f.observation=WindowsAccountObservation("b"*64,(1,2),3)
        self.assertFalse(self.catalog()["scope"]["owner_approved"])
        self.f.observation=WindowsAccountObservation("a"*64,(1,2),3)
        self.assertEqual(self.select(True)[0],403)

    def test_host_approval_profile_and_manifest_changes(self):
        self.f.observation=WindowsAccountObservation("b"*64,(1,2),3)
        with self.assertRaises(PermissionError):
            self.server.issue_workspace_pairing(skill_grant=SkillScopeGrant("other",AURA_CAP),approve_skills=lambda _:True)
        self.f.observation=WindowsAccountObservation("a"*64,(1,2),3)
        with self.assertRaises(PermissionError):
            self.server.issue_workspace_pairing(skill_grant=SkillScopeGrant("owner",AURA_CAP),approve_skills=lambda _:False)
        self.pair(True);self.assertTrue(self.select(True)[1]["scope"]["selected"])
        file=self.f.config/"plugins/aura_windows.yml";data=file.read_bytes()
        file.write_bytes(data+b"\n# changed")
        result=self.catalog()
        self.assertFalse(result["skills"][0]["reference_verified"])
        self.assertEqual(result["skills"][0]["capabilities"],[])
        self.assertFalse(result["scope"]["selected"])
        file.write_bytes(data);self.assertFalse(self.catalog()["scope"]["selected"])
        self.f.p.upsert_principal(Principal("owner",PrincipalStatus.REVOKED,OWNER_PROFILE,self.f.now))
        self.assertFalse(self.catalog()["scope"]["owner_approved"])

    def test_live_worker_generation_change_revokes_selection(self):
        self.pair(True);self.assertTrue(self.select(True)[1]["scope"]["selected"])
        worker=self.f.workers.get_worker("worker")
        self.assertTrue(self.f.workers.update_worker(replace(worker,pid=124,process_token="new-token",revision=2),1))
        scope=self.catalog()["scope"]
        self.assertTrue(scope["eligible_ready"])
        self.assertFalse(scope["selected"])
        self.assertTrue(self.select(True)[1]["scope"]["selected"])
        self.f.adapters.register(AURA_PLUGIN,Mock())
        self.assertFalse(self.catalog()["scope"]["selected"])

    def test_registry_version_and_adapter_mismatch(self):
        self.pair(True)
        self.f.adapters.unregister(AURA_PLUGIN)
        self.assertFalse(self.catalog()["scope"]["eligible_ready"])
        self.assertEqual(self.select(True)[0],403)
        self.f.adapters.register(AURA_PLUGIN,self.f.adapter)
        old=self.f.repo.get_plugin(AURA_PLUGIN)
        self.assertTrue(self.f.repo.update_plugin(replace(old,manifest_hash="c"*64,revision=2),1))
        result=self.catalog();self.assertEqual(result["skills"][0]["status"],"MANIFEST_MISMATCH")
        self.assertFalse(result["scope"]["eligible_ready"])

    def test_strict_host_grant_and_confirmation(self):
        from tools.workspace_skill_handoff import parse_skill_grant,confirm_skill_grant
        good=parse_skill_grant('{"principal_id":"owner","capability_id":"windows.list"}')
        self.assertEqual(good,SkillScopeGrant("owner",AURA_CAP))
        for raw in ('{"principal_id":"owner","capability_id":"git.commit"}','{"principal_id":"owner","capability_id":"windows.list","admin":true}',
                    '{"principal_id":"owner","principal_id":"other","capability_id":"windows.list"}'):
            with self.assertRaises(ValueError):parse_skill_grant(raw)
        class Terminal(StringIO):
            def isatty(self):return True
        self.assertFalse(confirm_skill_grant(good,source=StringIO("EVET"),output=StringIO()))
        self.assertTrue(confirm_skill_grant(good,source=Terminal("EVET"),output=Terminal()))
        self.assertFalse(confirm_skill_grant(good,source=Terminal("HAYIR"),output=Terminal()))

del Harness
if __name__=="__main__":unittest.main()
