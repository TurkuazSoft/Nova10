# Dosya Yolu: REPO_ROOT/controllers/memory_web_controller.py
# Amac: Mevcut Control Plane uzerinde web hafiza onayi
# Modul - Python Controller
# Version: 0.1.0
# Aciklama: Kesin route ve form alanlari; service kararini HTML view'a aktarir
# Bagimli Oldugu Katman: Service | View

from dataclasses import dataclass, field
from http.cookies import SimpleCookie
from urllib.parse import parse_qs

from services.project_memory_web_review import DECISION_PATH, REVIEW_PATH, WebMemoryReview
from views.memory_consent_view import (decision_page, denied_page, landing,
                                      normalize_theme, preview_page, THEMES)

MAX_FORM_BYTES = 512
THEME_COOKIE = 'nova10_review_theme'


@dataclass(frozen=True)
class WebReviewResponse:
    status: int
    body: bytes = field(repr=False)
    theme_cookie: str | None = None


def _theme_cookie(header):
    try:
        cookie = SimpleCookie()
        cookie.load(header or '')
        return normalize_theme(cookie[THEME_COOKIE].value if THEME_COOKIE in cookie else None)
    except Exception:
        return 'auto'


class MemoryWebController:
    def __init__(self, review: WebMemoryReview):
        self.review = review

    def handle(self, method, path, headers, body, *, origin):
        theme = _theme_cookie(headers.get('Cookie'))
        denied = lambda status=403: WebReviewResponse(status, denied_page(theme))
        if headers.get('Host') != origin.removeprefix('http://'):
            return denied()
        if path not in (REVIEW_PATH, DECISION_PATH):
            return denied(404)
        if method == 'GET' and path == REVIEW_PATH and not body:
            return WebReviewResponse(200, landing(theme))
        if (method != 'POST' or headers.get('Origin') != origin
                or headers.get('Content-Type') != 'application/x-www-form-urlencoded'
                or not 0 < len(body) <= MAX_FORM_BYTES):
            return denied()
        try:
            form = parse_qs(body.decode('ascii'), keep_blank_values=True, strict_parsing=True,
                            errors='strict', max_num_fields=4)
            if any(len(values) != 1 for values in form.values()):
                return denied()
            data = {key: values[0] for key, values in form.items()}
        except (ValueError, UnicodeError):
            return denied(400)
        if path == REVIEW_PATH:
            if set(data) != {'code', 'theme'} or data['theme'] not in THEMES:
                return denied(400)
            claimed = self.review.claim(data['code'])
            if claimed is None:
                return denied()
            preview, ticket = claimed
            theme = data['theme']
            return WebReviewResponse(200, preview_page(preview, ticket, theme), theme)
        if set(data) not in ({'ticket', 'decision'}, {'ticket', 'decision', 'confirm'}):
            return denied(400)
        approved = data['decision'] == 'approve'
        if data['decision'] not in ('approve', 'reject') or (
                approved and data.get('confirm') != 'yes'):
            return denied(400)
        if not self.review.decide(data['ticket'], approved):
            return denied()
        return WebReviewResponse(200, decision_page(approved, theme))
