# Dosya Yolu: REPO_ROOT/views/memory_consent_view.py
# Amac: Hafiza aktarim onayinin tam ve guvenli yerel gorunumu
# Modul - Python View
# Version: 0.1.0
# Aciklama: Kesin hedef ve payload; sayfali native diyalog; varsayilan ret
# Bagimli Oldugu Katman: Service | View Port

import json
import time
import unicodedata
from collections.abc import Callable
from dataclasses import dataclass, field
from threading import Lock

from services.project_memory_consent import MAX_CONSENT_SECONDS, MemoryConsentPreview

PAGE_CHARS = 560
LINE_CHARS = 56
MAX_PAGES = 128
DIALOG_TITLE = 'NOVA10 — Hafıza paylaşımı'
REVIEW_SECONDS = MAX_CONSENT_SECONDS - 5


@dataclass(frozen=True)
class MemoryReviewPage:
    heading: str
    content: str = field(repr=False)
    action: str


def _printable_json(value):
    # Preserve exact string semantics, expose controls and invisible/bidi
    # characters as JSON escapes, and never allow native markup or mnemonics.
    raw = json.dumps(value, ensure_ascii=False, separators=(',', ':'))
    parts = []
    for char in raw:
        if (32 <= ord(char) < 127 and char not in '<>&') or (
                char.isprintable() and unicodedata.category(char).startswith('L')
                and unicodedata.name(char, '').startswith('LATIN ')):
            parts.append(char)
        else:
            parts.append(json.dumps(char, ensure_ascii=True)[1:-1]
                         if ord(char) > 127 else f'\\u{ord(char):04x}')
    return ''.join(parts)


def review_document(preview: MemoryConsentPreview) -> str:
    if not isinstance(preview, MemoryConsentPreview):
        raise ValueError('PROJECT_MEMORY_REVIEW_INVALID')
    candidate = preview.candidate
    return _printable_json({
        'project': candidate.project_id,
        'goal': candidate.goal_id,
        'request': candidate.request_id,
        'endpoint': preview.endpoint,
        'model': preview.model,
        'payload': preview.payload,
    })


def review_pages(preview: MemoryConsentPreview) -> tuple[MemoryReviewPage, ...]:
    document = review_document(preview)
    chunks = tuple(document[i:i + PAGE_CHARS] for i in range(0, len(document), PAGE_CHARS))
    if not chunks or len(chunks) > MAX_PAGES:
        raise ValueError('PROJECT_MEMORY_REVIEW_TOO_LARGE')
    pages = [
        MemoryReviewPage(
            f'Gönderilecek veri — {index}/{len(chunks)}',
            '\n'.join(chunk[i:i + LINE_CHARS] for i in range(0, len(chunk), LINE_CHARS)),
            'Sonraki',
        )
        for index, chunk in enumerate(chunks, start=1)
    ]
    pages.append(MemoryReviewPage(
        'Tek seferlik paylaşım onayı',
        'İncelediğiniz hafıza içeriği belirtilen model hedefine gönderilebilir. '
        'Gönderilen veri geri alınamaz. Bu onay başka isteklerde kullanılamaz. '
        'Onay yalnızca paylaşım iznidir; aktarım ayrıca güvenlik denetiminden geçer.',
        'Bu isteği onayla',
    ))
    return tuple(pages)


class MemoryConsentView:
    """The UI only reports a decision; it does not persist or grant native authority."""
    def __init__(self, *, authenticate: Callable[[str, str], bool],
                 show: Callable[[MemoryReviewPage, Callable[[], bool]], bool],
                 monotonic_ns: Callable[[], int] = time.monotonic_ns):
        self._authenticate, self._show, self._clock = authenticate, show, monotonic_ns
        self._lock = Lock()

    # @dev-id NOVA10-PROJECTMEM-370
    # @purpose Require a fresh explicit decision after all exact preview pages.
    # @contract Fail closed on reentrancy, lost session, cancellation and timeout.
    def approve(self, preview: MemoryConsentPreview) -> bool:
        if not self._lock.acquire(blocking=False):
            return False
        try:
            if not isinstance(preview, MemoryConsentPreview):
                return False
            candidate = preview.candidate
            start = last = self._clock()
            if type(start) is not int or start < 0:
                return False
            invalid = False

            def current():
                nonlocal last, invalid
                if invalid:
                    return False
                try:
                    now = self._clock()
                    if (type(now) is not int or not last <= now < start + REVIEW_SECONDS * 1_000_000_000
                            or self._authenticate(candidate.principal_id, candidate.session_id) is not True):
                        invalid = True
                        return False
                    finished = self._clock()
                    if type(finished) is not int or not now <= finished < start + REVIEW_SECONDS * 1_000_000_000:
                        invalid = True
                        return False
                    last = finished
                    return True
                except Exception:
                    invalid = True
                    return False

            if not current():
                return False
            for page in review_pages(preview):
                if not current() or self._show(page, current) is not True or not current():
                    return False
            return current()
        except Exception:
            # Never expose the preview in an exception or log.
            return False
        finally:
            self._lock.release()
