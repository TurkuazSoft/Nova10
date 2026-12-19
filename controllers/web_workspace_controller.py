# Dosya Yolu: REPO_ROOT/controllers/web_workspace_controller.py
# Amac: Same-origin WebUI oturum ve statik asset route'lari
# Modul - Python Controller
# Version: 0.1.0
# Aciklama: Session cookie native bearer degildir; diger API'ler default deny
# Bagimli Oldugu Katman: Service | View

import json
import re
from dataclasses import dataclass, field
from services.web_workspace_session import SESSION_SECONDS, WorkspaceSession

COOKIE = 'nova10_workspace_session'
CSRF_HEADER = 'X-Nova10-CSRF'
MAX_BODY = 256
ME = '/api/auth/me'
LOGIN = '/api/auth/login'
LOGOUT = '/api/auth/logout'


@dataclass(frozen=True)
class WorkspaceResponse:
    status: int
    content_type: str
    body: bytes = field(repr=False)
    cookie: str | None = field(default=None, repr=False)


def _json(status, body, cookie=None):
    return WorkspaceResponse(status, 'application/json; charset=utf-8',
                             json.dumps(body, ensure_ascii=True, separators=(',', ':')).encode(), cookie)


def denied(status=403):
    return _json(status, {'ok': False, 'product': 'nova10', 'error': 'WEB_WORKSPACE_DENIED'})


def _cookie(token, age):
    return f'{COOKIE}={token}; Path=/api/; Max-Age={age}; HttpOnly; SameSite=Strict'


def _read_cookie(header):
    matches = [part.strip().split('=', 1)[1] for part in (header or '').split(';')
               if part.strip().startswith(COOKIE + '=')]
    return matches[0] if len(matches) == 1 and re.fullmatch(r'[A-Za-z0-9_-]{43}', matches[0]) else None


class WebWorkspaceController:
    def __init__(self, session: WorkspaceSession, assets):
        self.session = session
        self._assets = dict(assets)

    def handle(self, method, path, headers, body, *, origin):
        if (headers.get('Host') != origin.removeprefix('http://')
                or headers.get('Origin', origin) != origin
                or headers.get('Sec-Fetch-Site', 'none') not in ('none', 'same-origin')
                or 'Authorization' in headers):
            return denied()
        if method == 'GET' and not body and path in self._assets:
            content_type, data = self._assets[path]
            return WorkspaceResponse(200, content_type, data)
        token = _read_cookie(headers.get('Cookie'))
        if method == 'GET' and path == ME and not body:
            return _json(200, self.session.status(token))
        if method != 'POST' or headers.get('Origin') != origin:
            return denied()
        if path == LOGIN and headers.get('Content-Type') == 'application/json':
            try:
                fields = json.loads(body.decode('utf-8'), object_pairs_hook=lambda pairs: pairs)
                if (type(fields) is not list or len(fields) != 1
                        or type(fields[0]) is not tuple or fields[0][0] != 'code'
                        or type(fields[0][1]) is not str):
                    return denied(400)
                new_token = self.session.login(fields[0][1])
            except (ValueError, UnicodeError):
                return denied(400)
            if new_token is None:
                return denied()
            return _json(200, {'ok': True, 'product': 'nova10'},
                         _cookie(new_token, SESSION_SECONDS))
        if path == LOGOUT and not body:
            if self.session.logout(token, headers.get(CSRF_HEADER)):
                return _json(200, {'ok': True, 'product': 'nova10'}, _cookie('', 0))
            return denied()
        return denied(404)
