# Dosya Yolu: REPO_ROOT/tools/test_workspace_tasks.py
# Amac: Native Task read scope and payload isolation regressions
# Modul - Python Test | Version: 0.1.0
from datetime import datetime, timezone
from types import SimpleNamespace as NS
import unittest
from unittest.mock import Mock
from services.contracts import PrincipalStatus
from services.goal_contracts import GoalState
from services.action_contracts import ActionState
from services.project_memory_session import WindowsMemoryAccount, WindowsAccountObservation, WindowsMemorySession
from services.web_workspace_tasks import TaskReadGrant, WorkspaceTaskAccess
from services.web_workspace_session import WorkspaceSession

class TaskReadTests(unittest.TestCase):
    def setUp(self):
        self.principals=Mock()
        self.principals.get_principal.return_value=NS(status=PrincipalStatus.ACTIVE)
        self.principals.get_memory_windows_account.return_value=WindowsMemoryAccount("owner","a"*64,1,True)
        self.observation=WindowsAccountObservation("a"*64,(1,2),3)
        self.goals=Mock(); self.actions=Mock(); self.assignments=Mock(); self.scheduler=Mock()
        now=datetime.now(timezone.utc)
        self.goals.get_goal.side_effect=lambda key:NS(goal_id=key,principal_id="owner" if key=="one" else "other",
                                      title="QA",state=GoalState.RUNNING,updated_at=now,last_error_code=None)
        self.actions.list_by_goal.return_value=[NS(goal_id="one",sequence=1,state=ActionState.SUCCEEDED,
            attempt_count=1,last_error_code=None,updated_at=now,payload_json="SECRET",result_json="SECRET")]
        self.assignments.get_active_for_goal.return_value=NS(goal_id="one",worker_id="worker",scheduler_request_id="schedule")
        self.scheduler.get_request.return_value=NS(worker_id="other",state=GoalState.RUNNING,updated_at=now,last_error_code=None)
        self.access=WorkspaceTaskAccess(self.principals,self.goals,self.actions,self.assignments,self.scheduler,
            open_windows=lambda key:WindowsMemorySession(self.principals,key,observe=lambda:self.observation))
        self.session=WorkspaceSession(); self.session.start()
        self.grant=TaskReadGrant("owner",frozenset({"one"}))
    def pair(self):
        code=self.access.issue_pairing(self.session,self.grant,approve=lambda _:True)
        token,proof=self.session.login(code)
        return token,proof
    def test_scope_and_projection(self):
        token,proof=self.pair()
        detail=self.session.run_bound(token,proof,lambda b:self.access.detail(b,"one"))
        self.assertEqual(detail["registered_actions"],1)
        self.assertEqual(detail["succeeded_actions"],1)
        self.assertIsNone(detail["scheduler"])
        self.assertNotIn("SECRET",repr(detail))
        with self.assertRaises(PermissionError):
            self.session.run_bound(token,proof,lambda b:self.access.detail(b,"two"))
        self.scheduler.get_request.return_value.worker_id="worker"
        detail=self.session.run_bound(token,proof,lambda b:self.access.detail(b,"one"))
        self.assertEqual(detail["scheduler"]["state"],"RUNNING")
        self.access.revoke()
        with self.assertRaises(PermissionError):
            self.session.run_bound(token,proof,self.access.list)
    def test_approval_wrong_owner_and_live_identity(self):
        with self.assertRaises(PermissionError):
            self.access.issue_pairing(self.session,self.grant,approve=lambda _:False)
        with self.assertRaises(PermissionError):
            self.access.issue_pairing(self.session,TaskReadGrant("owner",frozenset({"two"})),approve=lambda _:True)
        token,proof=self.pair()
        self.observation=WindowsAccountObservation("b"*64,(1,2),3)
        with self.assertRaises(PermissionError):
            self.session.run_bound(token,proof,self.access.list)
        self.observation=WindowsAccountObservation("a"*64,(1,2),3)
        with self.assertRaises(PermissionError):
            self.session.run_bound(token,proof,self.access.list)
    def test_ordinary_pair_and_principal_revocation(self):
        token,proof=self.session.login(self.session.issue())
        with self.assertRaises(PermissionError):
            self.session.run_bound(token,proof,self.access.list)
        token,proof=self.pair()
        self.principals.get_principal.return_value=NS(status=PrincipalStatus.REVOKED)
        with self.assertRaises(PermissionError):
            self.session.run_bound(token,proof,self.access.list)

    def test_real_loopback_and_sqlite_scope(self):
        import tempfile, json
        from pathlib import Path
        from repositories.sqlite_principal_repository import SqlitePrincipalRepository
        from repositories.sqlite_goal_registry_repository import SqliteGoalRegistryRepository
        from repositories.sqlite_action_ledger_repository import SqliteActionLedgerRepository
        from repositories.sqlite_goal_assignment_repository import SqliteGoalAssignmentRepository
        from repositories.sqlite_scheduler_repository import SqliteSchedulerRepository
        from repositories.sqlite_workspace import SQLiteWorkspace
        from services.goal_contracts import GoalRecord
        from services.contracts import Principal
        from services.web_workspace_data import WorkspaceData
        from controllers.web_workspace_controller import WebWorkspaceController
        from tools.control_plane_http_server import ControlPlaneHttpServer
        from tools.test_web_workspace import HttpTests
        with tempfile.TemporaryDirectory() as tmp:
            path=str(Path(tmp)/"native.db")
            p,g,a,ga,s=(cls(path,1000) for cls in (SqlitePrincipalRepository,SqliteGoalRegistryRepository,
                      SqliteActionLedgerRepository,SqliteGoalAssignmentRepository,SqliteSchedulerRepository))
            for repo in (p,g,a,ga,s):repo.initialize()
            now=datetime.now(timezone.utc)
            p.upsert_principal(Principal("owner",PrincipalStatus.ACTIVE,"profile",now))
            p.set_memory_windows_account(WindowsMemoryAccount("owner","a"*64,1,True),None)
            for key,principal in (("one","owner"),("two","other")):
                g.insert_goal(GoalRecord(key,principal,key,GoalState.READY,None,now,now,None,1,0,None))
            workspace=SQLiteWorkspace(Path(tmp)/"workspace.db"); workspace.initialize()
            access=WorkspaceTaskAccess(p,g,a,ga,s,open_windows=lambda key:WindowsMemorySession(
                p,key,observe=lambda:self.observation))
            session=WorkspaceSession()
            native=Mock()
            native.handle.return_value=NS(status_code=401,body={"ok":False},request_id="fixture")
            server=ControlPlaneHttpServer(native,"127.0.0.1",0,2,16384,
                web_workspace=WebWorkspaceController(session,{},WorkspaceData(workspace),task_access=access),
                workspace_task_access=access)
            self.host,self.port=server.start()
            try:
                self.origin,self.code=server.issue_workspace_pairing(task_grant=self.grant,approve_tasks=lambda _:True)
                self.origin=self.origin.rstrip("/")
                cookie=HttpTests.login(self)
                headers={"Cookie":cookie,"X-Nova10-CSRF":self.proof,"Origin":self.origin}
                status,_,body=self.request("GET","/api/tasks/native",headers=headers)
                self.assertEqual(status,200)
                self.assertEqual([x["id"] for x in json.loads(body)["goals"]],["one"])
                status,_,body=self.request("GET","/api/tasks/native/one",headers=headers)
                self.assertEqual(status,200)
                self.assertEqual(json.loads(body)["goal"]["registered_actions"],0)
                self.assertEqual(self.request("GET","/api/tasks/native/two",headers=headers)[0],403)
                import hashlib
                status,_,body=self.request("GET","/api/tasks/native/one/export",headers=headers)
                self.assertEqual(status,200)
                report=json.loads(body);raw=report["artifact_json"].encode();artifact=json.loads(raw)
                self.assertEqual(report["sha256"],hashlib.sha256(raw).hexdigest())
                self.assertEqual(artifact["kind"],"native-task-observation")
                self.assertEqual(artifact["goal"]["id"],"one")
                self.assertTrue(artifact["observed_registry_only"])
                self.assertFalse(artifact["execution_allowed"])
                self.assertFalse(artifact["execution_verified"])
                self.assertNotIn("principal_id",artifact["goal"])
                self.assertEqual(self.request("GET","/api/tasks/native/two/export",headers=headers)[0],403)

                self.assertEqual(self.request("POST","/api/tasks/native",{"goal_id":"two"},headers)[0],404)
                self.assertEqual(self.request("GET","/api/tasks/native",headers={"Cookie":cookie})[0],403)
                server.revoke_workspace_tasks()
                self.assertEqual(self.request("GET","/api/tasks/native/one/export",headers=headers)[0],403)
                self.assertEqual(self.request("GET","/api/tasks/native",headers=headers)[0],403)
                self.assertEqual(g.get_goal("one").state,GoalState.READY)
            finally:
                server.stop()

    def request(self,*args,**kwargs):
        from tools.test_web_workspace import HttpTests
        return HttpTests.request(self,*args,**kwargs)

    def test_host_intent_requires_tty_and_confirmation(self):
        from io import StringIO
        from tools.workspace_task_handoff import parse_task_grant, confirm_task_grant
        grant=parse_task_grant('{"principal_id":"owner","goal_ids":["one"]}')
        self.assertEqual(grant,self.grant)
        for raw in ('{"principal_id":"owner","goal_ids":["one","one"]}',
                    '{"principal_id":"owner","goal_ids":[]}',
                    '{"principal_id":"owner","goal_ids":["one"],"allow_execution":true}'):
            with self.assertRaises(ValueError):parse_task_grant(raw)
        self.assertFalse(confirm_task_grant(grant,source=StringIO("EVET"),output=StringIO()))
        class Terminal(StringIO):
            def isatty(self):return True
        out=Terminal()
        self.assertTrue(confirm_task_grant(grant,source=Terminal("EVET"),output=out))
        self.assertIn("one",out.getvalue())
        self.assertFalse(confirm_task_grant(grant,source=Terminal("HAYIR"),output=out))
