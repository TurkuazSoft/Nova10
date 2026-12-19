# Dosya Yolu: REPO_ROOT/tools/test_web_workspace.py
# Amac: WebUI esleme, oturum ve gercek loopback HTTP sinirlarini test etmek
# Modul - Python Test
# Version: 0.2.0
# Aciklama: Sentetik credentials, gecici asset, native authority yok
# Bagimli Oldugu Katman: Test | Tool | Service

import http.client
import json
import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import Mock

from controllers.web_workspace_controller import WebWorkspaceController
from services.web_workspace_session import WorkspaceSession, PAIR_SECONDS, SESSION_SECONDS
from tools.control_plane_http_server import ControlPlaneHttpServer
from tools.webui_assets import load_webui_assets


class SessionTests(unittest.TestCase):
    def setUp(self):
        self.now = 100
        self.session = WorkspaceSession(clock=lambda: self.now)
        self.session.start()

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


if __name__ == '__main__':
    unittest.main()
