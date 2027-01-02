# Dosya Yolu: REPO_ROOT/tools/test_web_workspace.py
# Amac: WebUI esleme, oturum ve gercek loopback HTTP sinirlarini test etmek
# Modul - Python Test
# Version: 0.6.1
# Aciklama: Sentetik credentials, gecici asset, native authority yok
# Bagimli Oldugu Katman: Test | Tool | Service

import http.client
import json
import sys
import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import Mock

from controllers.web_workspace_controller import WebWorkspaceController
from services.web_workspace_session import WorkspaceSession, PAIR_SECONDS, SESSION_SECONDS
from tools.control_plane_http_server import ControlPlaneHttpServer
from tools.webui_assets import load_webui_assets
from repositories.sqlite_project_memory import SQLiteProjectMemory
from repositories.sqlite_workspace import SQLiteWorkspace
from services.web_workspace_data import WorkspaceData
from services.project_memory import Evidence, Kind, MemoryDraft, ProjectMemory
from services.project_memory_management import ManagementScope, MemoryManagement, Operation
from services.web_workspace_memory import WorkspaceMemoryReader
from services.web_workspace_memory_access import WorkspaceMemoryAccess, WorkspaceMemoryGrant
from services.project_memory_membership import MemoryMembershipGuard, MemoryProjectMembership
from services.project_memory_session import WindowsAccountObservation, WindowsMemoryAccount, WindowsMemorySession
from repositories.sqlite_principal_repository import SqlitePrincipalRepository
from services.contracts import Principal, PrincipalStatus
from datetime import datetime, timezone
from dataclasses import replace
from io import StringIO
from tools.workspace_memory_handoff import parse_memory_grant, confirm_memory_grant


class SessionTests(unittest.TestCase):
    def setUp(self):
        self.now = 100
        self.session = WorkspaceSession(clock=lambda: self.now)
        self.session.start()

    def test_bound_read_expiry_suppresses_result(self):
        token, proof = self.session.login(self.session.issue())
        def read(binding):
            self.assertIsNotNone(binding)
            self.now += SESSION_SECONDS
            return "not disclosed"
        with self.assertRaises(PermissionError):
            self.session.run_bound(token, proof, read)
        self.assertIsNone(self.session.current_binding())

    def test_timed_admission_rejects_and_cancels_on_clock_failure(self):
        token, proof = self.session.login(self.session.issue())
        admitted = object()
        rejected = Mock()
        def admit(binding, deadline):
            self.assertIsNotNone(binding)
            self.assertGreater(deadline,0)
            self.now -= 1
            return admitted
        with self.assertRaises(PermissionError):
            self.session.run_bound_timed(token,proof,admit,on_reject=rejected)
        rejected.assert_called_once_with(admitted)
        self.assertIsNone(self.session.current_binding())

    def test_native_timed_admission_keeps_exact_monotonic_expiry(self):
        session=WorkspaceSession()
        session.start()
        token, proof=session.login(session.issue())
        deadline=session.run_bound_timed(token,proof,lambda binding,expiry:expiry,
                                         on_reject=Mock())
        self.assertEqual(deadline,session._session_until)

    def test_single_use_and_revocation(self):
        code = self.session.issue()
        token, proof = self.session.login(code)
        self.assertIsNotNone(token)
        self.assertIsNone(self.session.login(code))
        status = self.session.status(token, proof)
        self.assertFalse(self.session.status(token)['authenticated'])
        self.assertTrue(status['authenticated'])
        self.assertEqual(status['permissions'], [])
        self.assertFalse(status['workspace_ready'])
        self.assertFalse(self.session.logout(token, 'x' * 43))
        self.assertTrue(self.session.logout(token, status['csrf']))
        self.assertFalse(self.session.status(token, proof)['authenticated'])

    def test_expiry_and_clock_rollback(self):
        code = self.session.issue()
        self.now += PAIR_SECONDS
        self.assertIsNone(self.session.login(code))
        token, proof = self.session.login(self.session.issue())
        self.now += SESSION_SECONDS
        self.assertFalse(self.session.status(token, proof)['authenticated'])
        token, proof = self.session.login(self.session.issue())
        self.now -= 1
        self.assertFalse(self.session.status(token, proof)['authenticated'])
        with self.assertRaises(PermissionError):
            self.session.issue()

    def test_attempt_cap_and_restart(self):
        code = self.session.issue()
        for _ in range(8):
            self.assertIsNone(self.session.login('x' * 43))
        self.assertIsNone(self.session.login(code))
        token, proof = self.session.login(self.session.issue())
        self.session.stop()
        self.session.start()
        self.assertFalse(self.session.status(token, proof)['authenticated'])

    def test_issue_replaces_existing_session(self):
        token, proof = self.session.login(self.session.issue())
        self.session.issue()
        self.assertFalse(self.session.status(token, proof)['authenticated'])


class HttpTests(unittest.TestCase):
    def setUp(self):
        self.native = Mock()
        self.native.handle.return_value = SimpleNamespace(status_code=401, body={'ok': False}, request_id='test')
        self.session = WorkspaceSession()
        self.web = WebWorkspaceController(self.session, {'/': ('text/html', b'<html>fixture</html>')})
        self.server = ControlPlaneHttpServer(self.native, '127.0.0.1', 0, 2, 1024, web_workspace=self.web)
        self.host, self.port = self.server.start()
        self.addCleanup(self.server.stop)
        self.origin, self.code = self.server.issue_workspace_pairing()
        self.origin = self.origin.rstrip('/')

    def request(self, method, path, body=None, headers=None):
        conn = http.client.HTTPConnection(self.host, self.port, timeout=3)
        try:
            if isinstance(body, dict):
                body = json.dumps(body)
                headers = {'Content-Type': 'application/json', **(headers or {})}
            conn.request(method, path, body=body, headers=headers or {})
            result = conn.getresponse()
            return result.status, dict(result.getheaders()), result.read()
        finally:
            conn.close()

    def login(self):
        status, headers, body = self.request('POST', '/api/auth/login', {'code': self.code}, {'Origin': self.origin})
        self.assertEqual(status, 200)
        self.proof = json.loads(body)['csrf']
        cookie = headers['Set-Cookie']
        self.assertIn('HttpOnly', cookie)
        self.assertIn('SameSite=Strict', cookie)
        self.assertIn('Path=/api/', cookie)
        return cookie.split(';')[0]

    def test_static_and_auth_lifecycle(self):
        status, headers, data = self.request('GET', '/')
        self.assertEqual(status, 200)
        self.assertIn('fixture', data.decode())
        self.assertIn("frame-ancestors 'none'", headers['Content-Security-Policy'])
        self.assertEqual(self.request('GET', '/assets/../index.html')[0], 403)
        self.assertFalse(json.loads(self.request('GET', '/api/auth/me')[2])['authenticated'])
        cookie = self.login()
        self.assertEqual(self.request('POST', '/api/auth/login', {'code': self.code}, {'Origin': self.origin})[0], 403)
        auth = json.loads(self.request('GET', '/api/auth/me', headers={'Cookie': cookie, 'X-Nova10-CSRF': self.proof})[2])
        self.assertTrue(auth['authenticated'])
        self.assertFalse(auth['workspace_ready'])
        self.assertEqual(self.request('POST', '/api/auth/logout', b'', {'Cookie': cookie, 'Origin': self.origin})[0], 403)
        self.assertEqual(self.request('POST', '/api/auth/logout', b'', {'Cookie': cookie, 'Origin': self.origin, 'X-Nova10-CSRF': auth['csrf']})[0], 200)
        self.assertFalse(json.loads(self.request('GET', '/api/auth/me', headers={'Cookie': cookie})[2])['authenticated'])

    def test_cross_origin_host_auth_and_oversize(self):
        for headers in ({'Origin': 'http://evil.test'}, {'Host': 'evil.test', 'Origin': self.origin},
                        {'Origin': self.origin, 'Sec-Fetch-Site': 'cross-site'},
                        {'Origin': self.origin, 'Authorization': 'Bearer fixture'}):
            self.assertEqual(self.request('POST', '/api/auth/login', {'code': self.code}, headers)[0], 403)
        self.assertEqual(self.request('POST', '/api/auth/login', {'code': self.code})[0], 403)
        self.assertEqual(self.request('POST', '/api/auth/login', {'code': 'x' * 300}, {'Origin': self.origin})[0], 403)
        self.assertEqual(self.request('OPTIONS', '/api/auth/login', headers={'Origin': self.origin})[0], 403)
        self.login()

    def test_strict_login_payload_and_duplicate_headers(self):
        for body in ('{"code":"x","code":"y"}', '[[ "code", "x" ]]', '{"password":"x"}'):
            self.assertEqual(self.request('POST', '/api/auth/login', body,
                             {'Origin': self.origin, 'Content-Type': 'application/json'})[0], 400)
        conn = http.client.HTTPConnection(self.host, self.port, timeout=3)
        try:
            conn.putrequest('GET', '/api/auth/me')
            conn.putheader('Host', f'{self.host}:{self.port}')
            conn.endheaders()
            result = conn.getresponse()
            self.assertEqual(result.status, 403)
            result.read()
        finally:
            conn.close()
        self.login()

    def test_default_disabled_and_stop(self):
        inactive = ControlPlaneHttpServer(self.native, '127.0.0.1', 0, 2, 1024)
        with self.assertRaises(RuntimeError):
            inactive.issue_workspace_pairing()
        host, port = inactive.start()
        try:
            conn = http.client.HTTPConnection(host, port, timeout=3)
            try:
                conn.request('GET', '/api/auth/me')
                result = conn.getresponse()
                self.assertEqual(result.status, 401)
                result.read()
            finally:
                conn.close()
        finally:
            inactive.stop()
        cookie = self.login().split('=', 1)[1]
        self.server.stop()
        self.assertFalse(self.session.status(cookie,self.proof)['authenticated'])

    @unittest.skipUnless(sys.platform.startswith("linux"), "Linux restart semantics")
    def test_restart_same_port_after_real_http_and_reject_parallel_listener(self):
        self.request("GET", "/")
        second = ControlPlaneHttpServer(self.native, "127.0.0.1", self.port, 2, 1024)
        with self.assertRaises(OSError):
            second.start()
        self.server.stop()
        try:
            self.assertEqual(second.start(), (self.host, self.port))
        finally:
            second.stop()

    def test_native_and_unimplemented_apis_denied(self):
        cookie = self.login()
        self.assertEqual(self.request('GET', '/api/memories', headers={'Cookie': cookie})[0], 403)
        self.native.handle.assert_not_called()
        self.assertEqual(self.request('GET', '/v1/runtime/status', headers={'Cookie': cookie})[0], 401)
        request = self.native.handle.call_args.args[0]
        self.assertNotIn('Cookie', request.headers)
        self.assertNotIn('Authorization', request.headers)

    def test_duplicate_cookie_rejected(self):
        cookie = self.login()
        status = json.loads(self.request('GET', '/api/auth/me', headers={'Cookie': cookie + '; ' + cookie, 'X-Nova10-CSRF': self.proof})[2])
        self.assertFalse(status['authenticated'])


class AssetsTests(unittest.TestCase):
    def test_exact_assets_and_missing_file(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory).resolve()
            (root / 'assets').mkdir()
            (root / 'index.html').write_text('<script src="/assets/index-a.js"></script><link href="/assets/index-b.css">')
            (root / 'assets/index-a.js').write_text('fixture')
            (root / 'assets/index-b.css').write_text('fixture')
            self.assertEqual(set(load_webui_assets(root)), {'/', '/assets/index-a.js', '/assets/index-b.css'})
            (root / 'assets/index-b.css').unlink()
            with self.assertRaises(ValueError):
                load_webui_assets(root)


class BrandAssetsTests(unittest.TestCase):
    def test_only_fixed_logo_is_added_to_allowlist(self):
        with tempfile.TemporaryDirectory() as directory:
            root=Path(directory).resolve()
            assets=root/"assets";assets.mkdir()
            (root/"index.html").write_text('<script src="/assets/index-a.js"></script><link href="/assets/index-b.css"><link rel="icon" href="/assets/nova10.svg">')
            (assets/"index-a.js").write_text("fixture")
            (assets/"index-b.css").write_text("fixture")
            logo=assets/"nova10.svg";logo.write_text('<svg xmlns="http://www.w3.org/2000/svg"/>')
            (assets/"unrelated.svg").write_text("<svg/>")
            result=load_webui_assets(root)
            self.assertEqual(set(result),{"/","/assets/index-a.js","/assets/index-b.css","/assets/nova10.svg"})
            self.assertEqual(result["/assets/nova10.svg"][0],"image/svg+xml")
            logo.unlink()
            with self.assertRaises(ValueError):load_webui_assets(root)


class WorkspaceMemoryTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        repo = SQLiteProjectMemory(Path(tmp.name) / "memory.db")
        repo.initialize()
        memory = ProjectMemory(repo, "project-a")
        draft = MemoryDraft(Kind.RULE, "test-only content", "fixture", Evidence.USER_APPROVED)
        self.row = memory.remember(draft)
        self.other = ProjectMemory(repo, "project-b").remember(draft)
        self.scope = ManagementScope("project-a", "host-session",
            frozenset({self.row.record_id}), principal_id="local-principal")
        self.auth = Mock(return_value=True)
        self.approve = Mock(return_value=True)
        service = MemoryManagement(repo, authorize=self.auth,
            approve_mutation=self.approve, authorize_storage=self.approve, enabled=True)
        self.session = WorkspaceSession()
        self.session.start()
        self.token, self.proof = self.session.login(self.session.issue())
        self.binding = self.session.current_binding()
        self.reader = WorkspaceMemoryReader(service, resolve_scope=lambda binding:
            self.scope if binding is self.binding else None)
        self.controller = WebWorkspaceController(self.session, {}, memory=self.reader)

    def call(self, action, fields, *, method="POST", proof=True, origin="http://127.0.0.1:6789"):
        response = self.controller.handle(method, "/api/memories/" + action,
            {"Host": "127.0.0.1:6789", "Origin": origin, "Content-Type": "application/json",
             "Cookie": "nova10_workspace_session=" + self.token,
             **({"X-Nova10-CSRF": self.proof} if proof else {})},
            json.dumps(fields).encode(), origin="http://127.0.0.1:6789")
        return response.status, json.loads(response.body)

    def test_metadata_and_independently_authorized_detail(self):
        status, result = self.call("list", {})
        self.assertEqual(status, 200)
        self.assertEqual(result["project_id"], "project-a")
        self.assertEqual(result["rows"][0]["revision"], "1")
        self.assertNotIn("text", result["rows"][0])
        self.assertNotIn("source", result["rows"][0])
        self.auth.side_effect = lambda scope, operation, rid: operation == Operation.LIST
        self.assertEqual(self.call("detail", {"record_id": self.row.record_id})[0], 403)
        self.auth.side_effect = None
        self.assertEqual(self.call("detail", {"record_id": self.row.record_id})[1]["record"]["text"],
                         "test-only content")
        self.assertEqual(self.call("list", {"after": self.row.record_id})[1]["rows"], [])

    def test_scope_forgery_and_other_project(self):
        self.assertEqual(self.call("list", {"project_id": "project-b"})[0], 400)
        self.assertEqual(self.call("detail", {"record_id": self.row.record_id,
                                               "principal_id": "local-principal"})[0], 400)
        self.assertEqual(self.call("detail", {"record_id": self.other.record_id})[0], 403)
        self.assertEqual(self.call("list", {"after": None})[0], 400)
        self.assertEqual(self.call("list", {}, proof=False)[0], 403)
        self.assertEqual(self.call("list", {}, origin="http://other.test")[0], 403)
        self.assertEqual(self.call("list", {}, method="GET")[0], 403)
        self.assertEqual(self.call("forget", {"record_id": self.row.record_id})[0], 403)
        self.approve.assert_not_called()

    def test_new_login_does_not_inherit_memory_access(self):
        self.assertTrue(self.session.logout(self.token, self.proof))
        self.assertIsNone(self.session.current_binding())
        self.assertEqual(self.call("list", {})[0], 403)
        self.token, self.proof = self.session.login(self.session.issue())
        self.assertIsNot(self.session.current_binding(), self.binding)
        self.assertEqual(self.call("list", {})[0], 403)

    def test_default_and_revoked_scope_fail_closed(self):
        self.auth.return_value = False
        self.assertEqual(self.call("list", {})[0], 403)
        self.auth.return_value = True
        self.scope = None
        self.assertEqual(self.call("list", {})[0], 403)
        self.controller = WebWorkspaceController(self.session, {})
        self.assertEqual(self.call("list", {})[0], 403)

    def test_revocation_during_read_suppresses_result(self):
        def revoke(scope, operation, rid):
            self.scope = None
            return True
        self.auth.side_effect = revoke
        status, result = self.call("list", {})
        self.assertEqual(status, 403)
        self.assertNotIn("rows", result)


class WorkspaceMemoryGrantHttpTests(unittest.TestCase):
    request = HttpTests.request
    login = HttpTests.login

    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        path = Path(folder.name)
        self.principals = SqlitePrincipalRepository(str(path / "principal.db"), 5000)
        self.principals.initialize()
        self.principal = Principal("fixture-principal", PrincipalStatus.ACTIVE, "fixture-profile",
                                   datetime.now(timezone.utc))
        self.principals.upsert_principal(self.principal)
        self.member = MemoryProjectMembership("fixture-project", self.principal.principal_id, 1, True)
        self.principals.set_memory_membership(self.member, None)
        self.account = WindowsMemoryAccount(self.principal.principal_id, "b" * 64, 1, True)
        self.principals.set_memory_windows_account(self.account, None)
        self.observation = WindowsAccountObservation(self.account.sid_sha256, (42, 0), 1)
        self.observe = Mock(return_value=self.observation)
        repo = SQLiteProjectMemory(path / "memory.db")
        repo.initialize()
        self.repo = repo
        memory = ProjectMemory(repo, self.member.project_id)
        draft = MemoryDraft(Kind.DECISION, "fixture detail", "fixture source", Evidence.USER_APPROVED)
        self.a = memory.remember(draft)
        self.b = memory.remember(replace(draft, text="fixture second record"))
        self.grant = WorkspaceMemoryGrant(self.principal.principal_id, self.member.project_id, 1,
            frozenset({self.a.record_id, self.b.record_id}), frozenset({self.a.record_id}))
        self.approve = Mock(return_value=True)
        self.semantic = Mock()
        self.access = WorkspaceMemoryAccess(repo, MemoryMembershipGuard(self.principals),
            semantic=self.semantic,
            open_windows=lambda principal: WindowsMemorySession(self.principals, principal,
                                                               observe=self.observe))
        self.session = WorkspaceSession()
        native = Mock()
        workspace = SQLiteWorkspace(path / "workspace.db")
        workspace.initialize()
        self.server = ControlPlaneHttpServer(native, "127.0.0.1", getattr(self, "browser_port", 0), 2, 1024,
            web_workspace=WebWorkspaceController(self.session, getattr(self, "browser_assets", {}), WorkspaceData(workspace),
                                                memory=self.access.reader),
            workspace_memory_access=self.access)
        self.host, self.port = self.server.start()
        self.addCleanup(self.server.stop)

    def pair(self, *, memory=True):
        self.origin, self.code = self.server.issue_workspace_pairing(
            **({"memory_grant": self.grant, "approve_memory": self.approve} if memory else {}))
        self.origin = self.origin.rstrip("/")
        self.cookie = self.login()

    def query(self, action, fields):
        return self.request("POST", "/api/memories/" + action, fields,
            {"Origin": self.origin, "Cookie": self.cookie, "X-Nova10-CSRF": self.proof})

    def test_live_memory_navigation_hint_is_not_a_write_or_admin_grant(self):
        def status(proof=True):
            return json.loads(self.request("GET", "/api/auth/me", headers={"Cookie": self.cookie,
                **({"X-Nova10-CSRF": self.proof} if proof else {})})[2])
        self.pair(memory=False)
        self.assertEqual(status()["permissions"], ["chat.use", "projects.view", "settings.personal", "work.plan", "files.preview", "workspace.backup"])
        self.pair()
        self.assertEqual(status()["permissions"], ["chat.use", "projects.view", "settings.personal", "work.plan", "files.preview", "workspace.backup", "memory.view"])
        self.assertNotIn("permissions", status(proof=False))
        self.assertEqual(self.query("forget", {"record_id": self.a.record_id, "revision":"1","confirm":True})[0],403)
        self.server.revoke_workspace_memory()
        self.assertEqual(status()["permissions"], ["chat.use", "projects.view", "settings.personal", "work.plan", "files.preview", "workspace.backup"])
        self.pair()
        self.principals.set_memory_membership(replace(self.member, revision=2, active=False), 1)
        self.assertEqual(status()["permissions"], ["chat.use", "projects.view", "settings.personal", "work.plan", "files.preview", "workspace.backup"])
        self.assertEqual(self.query("list", {})[0],403)

    def test_current_binding_revoke_is_one_way_and_preserves_data(self):
        self.pair(memory=False)
        self.assertEqual(self.query("revoke", {})[0], 403)
        self.pair()
        self.assertEqual(self.query("revoke", {"project_id": "other"})[0], 400)
        self.assertEqual(self.request("POST","/api/memories/revoke", {},
            {"Origin":self.origin,"Cookie":self.cookie})[0],403)
        self.assertEqual(self.query("list", {})[0],200)
        self.assertFalse(self.access.revoke_binding(object()))
        status, _, payload = self.query("revoke", {})
        self.assertEqual(status,200)
        self.assertEqual(json.loads(payload),{"ok":True,"revoked":True})
        self.assertEqual(self.query("list", {})[0],403)
        self.assertEqual(self.query("revoke", {})[0],403)
        self.assertEqual(self.query("grant", {})[0],404)
        self.assertEqual(self.repo.get(self.member.project_id,self.a.record_id),self.a)
        status = json.loads(self.request("GET","/api/auth/me",headers={"Cookie":self.cookie,
            "X-Nova10-CSRF":self.proof})[2])
        self.assertTrue(status["authenticated"])
        self.assertNotIn("memory.view",status["permissions"])

    def test_logout_closes_exact_scope_and_preserves_data(self):
        self.pair()
        binding = self.session.current_binding()
        self.assertIsNotNone(self.access.resolve_scope(binding))
        self.assertEqual(self.request("POST","/api/auth/logout",headers={
            "Origin":self.origin,"Cookie":self.cookie,"X-Nova10-CSRF":self.proof})[0],200)
        self.assertIsNone(self.access.resolve_scope(binding))
        self.assertEqual(self.repo.get(self.member.project_id,self.a.record_id),self.a)
        self.pair()
        self.assertFalse(self.access.revoke_binding(binding))
        self.assertEqual(self.query("list", {})[0],200)

    def test_explicit_grant_reads_metadata_and_independently_allowed_detail(self):
        self.pair(memory=False)
        self.assertEqual(self.query("list", {})[0], 403)
        self.pair()
        self.approve.assert_called_once_with(self.grant)
        status, headers, payload = self.query("list", {})
        self.assertEqual(status, 200)
        self.assertIn("no-store", headers["Cache-Control"])
        result = json.loads(payload)
        self.assertEqual({row["record_id"] for row in result["rows"]}, self.grant.list_ids)
        self.assertNotIn(b"fixture detail", payload)
        self.assertEqual(self.query("detail", {"record_id": self.a.record_id})[0], 200)
        self.assertEqual(self.query("detail", {"record_id": self.b.record_id})[0], 403)
        self.assertEqual(self.query("list", {"principal_id": self.grant.principal_id})[0], 400)
        self.assertEqual(self.query("forget", {"record_id": self.a.record_id, "revision": "1", "confirm": True})[0], 403)

    def test_catalog_and_guided_selection_are_local_and_owner_scoped(self):
        from services.web_workspace_memory_catalog import WorkspaceMemoryCatalog
        from services.project_memory_named import slot_identity
        from services.project_memory import MemoryRecord
        from tools.workspace_memory_handoff import select_memory_grant
        other_id, other_source = slot_identity(self.member.project_id, "foreign-principal", Kind.USER, "private")
        self.repo.create(MemoryRecord(self.member.project_id, other_id, 1,
            MemoryDraft(Kind.USER, "fixture private", other_source, Evidence.USER_APPROVED),
            datetime.now(timezone.utc).isoformat()))
        catalog = WorkspaceMemoryCatalog(self.principals, self.repo, observe=self.observe)
        self.assertEqual(catalog.projects().principal_id, self.principal.principal_id)
        rows = catalog.records(self.member)
        self.assertEqual({row.record_id for row in rows}, {self.a.record_id, self.b.record_id})
        class Terminal(StringIO):
            def isatty(self):
                return True
        output = Terminal()
        self.grant = select_memory_grant(catalog, source=Terminal("1\n1,2\n1\n1\n\nuser/tema\nEVET\n"), output=output)
        self.assertEqual(self.grant.correct_ids, frozenset({rows[0].record_id}))
        self.assertEqual(self.grant.create_slots, frozenset({"user/tema"}))
        self.assertTrue(self.grant.semantic_search)
        self.assertNotIn(other_id, output.getvalue())
        self.assertNotIn("fixture private", output.getvalue())
        self.pair(memory=False)
        self.assertEqual(self.query("list", {})[0], 403)
        self.pair()
        self.assertEqual(self.query("list", {"record_id": other_id})[0], 200)
        self.assertEqual(json.loads(self.query("list", {"record_id": other_id})[2])["rows"], [])
        self.principals.set_memory_membership(replace(self.member, revision=2, active=False), 1)
        with self.assertRaises(PermissionError):
            catalog.records(self.member)
        self.assertEqual(catalog.projects().projects, ())
        self.observe.return_value = None
        with self.assertRaises(PermissionError):
            catalog.projects()

    def test_scoped_web_metadata_filters(self):
        self.pair()
        result = json.loads(self.query("list", {"kind": "decision", "evidence": "user_approved",
                                                 "record_id": self.b.record_id})[2])
        self.assertEqual(result["principal_id"], self.principal.principal_id)
        self.assertEqual([row["record_id"] for row in result["rows"]], [self.b.record_id])
        self.assertEqual(json.loads(self.query("list", {"kind": "user"})[2])["rows"], [])
        self.assertEqual(self.query("list", {"kind": "unknown"})[0], 400)
        self.assertEqual(self.query("list", {"record_id": None})[0], 400)
        self.assertEqual(self.query("detail", {"record_id": self.b.record_id})[0], 403)

    def test_content_search_is_detail_scoped_and_model_opt_in(self):
        self.pair(memory=False)
        self.assertEqual(self.query("search", {"query": "fixture"})[0], 403)
        self.pair()
        status, _, payload = self.query("search", {"query": "fixture"})
        self.assertEqual(status, 200)
        result = json.loads(payload)
        self.assertEqual(result["search_mode"], "lexical_only")
        self.assertEqual([row["record_id"] for row in result["rows"]], [self.a.record_id])
        self.assertNotIn(b"fixture detail", payload)
        self.assertEqual(json.loads(self.query("search", {"query": "second"})[2])["rows"], [])
        self.assertEqual(self.query("search", {"query": "fixture", "semantic_search": True})[0], 400)
        self.assertEqual(self.query("search", {"query": ""})[0], 400)
        self.semantic.search.assert_not_called()

    def test_semantic_search_scope_fallback_and_stale_candidates(self):
        from services.project_memory_hybrid import SemanticCandidate, SemanticUnavailable
        from services.project_memory_named import slot_identity
        from services.project_memory import MemoryRecord
        rid, source = slot_identity(self.member.project_id, "foreign-principal", Kind.USER, "private")
        self.repo.create(MemoryRecord(self.member.project_id, rid, 1,
            MemoryDraft(Kind.USER, "private fixture", source, Evidence.USER_APPROVED),
            datetime.now(timezone.utc).isoformat()))
        self.grant = replace(self.grant, semantic_search=True,
            list_ids=self.grant.list_ids | {rid}, detail_ids=self.grant.detail_ids | {rid})
        self.pair()
        self.semantic.search.return_value = (SemanticCandidate(self.a.record_id, self.a.revision, self.a.draft.digest, 0.9),)
        status, _, payload = self.query("search", {"query": "unrelated"})
        self.assertEqual(status, 200)
        self.assertEqual(json.loads(payload)["search_mode"], "hybrid")
        self.assertEqual([row["record_id"] for row in json.loads(payload)["rows"]], [self.a.record_id])
        self.semantic.search.assert_called_once_with("unrelated", (self.a,))
        self.semantic.search.return_value = (SemanticCandidate(self.a.record_id, 99, self.a.draft.digest, 0.9),)
        self.assertEqual(json.loads(self.query("search", {"query": "unrelated"})[2])["rows"], [])
        self.semantic.search.return_value = (SemanticCandidate(self.b.record_id, 1, self.b.draft.digest, 0.9),)
        self.assertEqual(self.query("search", {"query": "fixture"})[0], 400)
        self.semantic.search.side_effect = SemanticUnavailable("offline")
        status, _, payload = self.query("search", {"query": "fixture"})
        self.assertEqual(status, 200)
        result = json.loads(payload)
        self.assertEqual(result["search_mode"], "semantic_unavailable")
        self.assertEqual([row["record_id"] for row in result["rows"]], [self.a.record_id])
        self.principals.set_memory_membership(replace(self.member, revision=2, active=False), 1)
        self.assertEqual(self.query("search", {"query": "fixture"})[0], 403)

    def test_mutations_require_independent_grant_confirm_and_current_revision(self):
        self.grant = replace(self.grant, create_slots=frozenset({"user/theme"}),
            correct_ids=frozenset({self.a.record_id}), forget_ids=frozenset({self.a.record_id}))
        self.pair()
        list_result = json.loads(self.query("list", {})[2])
        self.assertEqual(list_result["create_slots"], ["user/theme"])
        detail = json.loads(self.query("detail", {"record_id": self.a.record_id})[2])["record"]
        self.assertTrue(detail["can_correct"] and detail["can_forget"])
        create = {"slot": "user/theme", "text": "fixture preference", "confirm": True}
        self.assertEqual(self.query("create", dict(create, confirm=False))[0], 400)
        self.assertEqual(self.query("create", dict(create, project_id="foreign"))[0], 400)
        self.assertEqual(self.request("POST", "/api/memories/create", create,
            {"Origin": self.origin, "Cookie": self.cookie})[0], 403)
        self.assertEqual(self.request("POST", "/api/memories/create", create,
            {"Origin": "http://foreign.test", "Cookie": self.cookie, "X-Nova10-CSRF": self.proof})[0], 403)
        self.assertEqual(self.query("create", dict(create, slot="user/other"))[0], 403)
        status, _, result = self.query("create", create)
        self.assertEqual(status, 200)
        created_id = json.loads(result)["record_id"]
        self.assertEqual(self.repo.get(self.member.project_id, created_id).draft.text, "fixture preference")
        self.assertEqual(self.query("create", create)[0], 409)
        self.assertEqual(self.query("detail", {"record_id": created_id})[0], 200)
        correct = {"record_id": self.a.record_id, "revision": "1", "text": "fixture corrected", "confirm": True}
        self.assertEqual(self.query("correct", dict(correct, record_id=self.b.record_id))[0], 403)
        self.assertEqual(self.query("correct", dict(correct, confirm=1))[0], 400)
        self.assertEqual(self.query("correct", correct)[0], 200)
        self.assertEqual(self.query("correct", correct)[0], 409)
        row = self.repo.get(self.member.project_id, self.a.record_id)
        self.assertEqual((row.revision, row.draft.text, row.draft.source), (2, "fixture corrected", "fixture source"))
        forget = {"record_id": self.a.record_id, "revision": "2", "confirm": True}
        self.assertEqual(self.query("forget", dict(forget, revision="1"))[0], 409)
        self.assertEqual(self.query("forget", forget)[0], 200)
        self.assertIsNone(self.repo.get(self.member.project_id, self.a.record_id))
        self.assertTrue(self.repo.read_revision(self.member.project_id, self.a.record_id).deleted)
        self.assertEqual(self.query("forget", forget)[0], 409)
        self.server.revoke_workspace_memory()
        self.assertEqual(self.query("create", create)[0], 403)

    def test_named_correction_and_forget_preserve_owner(self):
        from services.project_memory_named import slot_identity
        rid, _ = slot_identity(self.member.project_id, self.principal.principal_id, Kind.USER, "theme")
        self.grant = replace(self.grant, create_slots=frozenset({"user/theme"}),
            correct_ids=frozenset({rid}), forget_ids=frozenset({rid}))
        self.pair()
        create = {"slot": "user/theme", "text": "fixture", "confirm": True}
        self.assertEqual(self.query("create", create)[0], 200)
        self.assertEqual(self.query("correct", {"record_id": rid, "revision": "1", "text": "new", "confirm": True})[0], 200)
        self.assertEqual(self.repo.get(self.member.project_id, rid).draft.text, "new")
        self.assertEqual(self.query("forget", {"record_id": rid, "revision": "2", "confirm": True})[0], 200)
        self.assertEqual(self.query("create", create)[0], 409)

    def test_plain_repairing_and_explicit_revoke_do_not_inherit_grant(self):
        self.pair()
        self.server.revoke_workspace_memory()
        self.assertEqual(self.query("list", {})[0], 403)
        self.pair()
        self.pair(memory=False)
        self.assertEqual(self.query("list", {})[0], 403)
        self.approve.assert_called_with(self.grant)

    def test_membership_revision_change_or_os_session_change_denies(self):
        self.pair()
        self.principals.set_memory_membership(replace(self.member, revision=2, active=False), 1)
        self.principals.set_memory_membership(replace(self.member, revision=3, active=True), 2)
        self.assertEqual(self.query("list", {})[0], 403)
        self.grant = replace(self.grant, membership_revision=3)
        self.pair()
        self.observe.return_value = replace(self.observation, authentication_id=(43, 0))
        self.assertEqual(self.query("detail", {"record_id": self.a.record_id})[0], 403)
        self.observe.return_value = self.observation
        self.assertEqual(self.query("list", {})[0], 403)

    def test_rejected_or_stale_approval_cannot_issue_code(self):
        self.approve.return_value = False
        with self.assertRaises(PermissionError):
            self.pair()
        self.approve.return_value = True
        self.approve.side_effect = lambda request: (self.server.revoke_workspace_memory() or True)
        with self.assertRaises(PermissionError):
            self.pair()
        self.approve.side_effect = None
        self.grant = replace(self.grant, membership_revision=2)
        with self.assertRaises(PermissionError):
            self.pair()
        self.pair(memory=False)
        self.assertEqual(self.query("list", {})[0], 403)

    def test_inactive_enrollment_and_invalid_detail_scope(self):
        with self.assertRaises(ValueError):
            replace(self.grant, detail_ids=frozenset({"unlisted"}))
        self.principals.set_memory_windows_account(replace(self.account, revision=2, active=False), 1)
        with self.assertRaises(PermissionError):
            self.pair()
        self.approve.assert_not_called()


class MemoryHandoffTests(unittest.TestCase):
    def test_strict_grant_parse_and_explicit_terminal_confirmation(self):
        raw = '{"principal_id":"fixture-user","project_id":"fixture-project","membership_revision":1,"list_ids":["a","b"],"detail_ids":["a"]}'
        grant = parse_memory_grant(raw)
        self.assertEqual(grant.detail_ids, frozenset({"a"}))
        self.assertFalse(grant.semantic_search)
        self.assertTrue(parse_memory_grant(raw[:-1] + ', "semantic_search":true}').semantic_search)
        with self.assertRaises(ValueError):
            parse_memory_grant(raw[:-1] + ', "semantic_search":"true"}')
        writable = parse_memory_grant(raw[:-1] + ',"create_slots":["user/theme"],"correct_ids":["a"],"forget_ids":["a"]}')
        self.assertEqual(writable.create_slots, frozenset({"user/theme"}))
        self.assertEqual(writable.correct_ids, frozenset({"a"}))
        self.assertEqual(writable.forget_ids, frozenset({"a"}))
        for invalid in (raw.replace('"a","b"', '"a","a"'),
                        raw.replace('"detail_ids":["a"]', '"detail_ids":["other"]'),
                        raw.replace('"membership_revision":1', '"membership_revision":true'),
                        raw.replace('"principal_id":', '"project_id":"other","principal_id":')):
            with self.assertRaises(ValueError):
                parse_memory_grant(invalid)
        class Terminal(StringIO):
            def isatty(self):
                return True
        output = Terminal()
        self.assertFalse(confirm_memory_grant(grant, source=StringIO("EVET\n"), output=output))
        self.assertFalse(confirm_memory_grant(grant, source=Terminal("hayir\n"), output=output))
        self.assertTrue(confirm_memory_grant(grant, source=Terminal("EVET\n"), output=output))
        self.assertIn("fixture-project", output.getvalue())
        self.assertIn("Detay izni: a", output.getvalue())


if __name__ == '__main__':
    unittest.main()
