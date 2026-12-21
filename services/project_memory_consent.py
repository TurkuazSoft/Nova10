# Dosya Yolu: REPO_ROOT/services/project_memory_consent.py
# Amac: Acik hafiza paylasim onayini kesin aktarim kapsaminda kaydetmek
# Modul - Python Service | Repository Port
# Version: 0.4.0
# Aciklama: Onay kaniti, replay mezar tasi; native gonderim yetkisi degil
# Bagimli Oldugu Katman: Domain | Host | Repository

import hashlib
import json
import re
from collections.abc import Callable
from dataclasses import dataclass, field
from typing import Protocol
from urllib.parse import urlsplit

from services.project_memory import MemoryConflict, validate_id, validate_revision
from services.project_memory_host import NativeDisclosureCandidate
from services.project_memory_retrieval import MAX_CONTEXT_BYTES, MAX_HITS

MAX_CONSENT_SECONDS = 300
MAX_CONSENT_TIME = 2**63 - 1
CONSENT_ERROR = 'PROJECT_MEMORY_CONSENT_DENIED'


def _digest(value):
    if type(value) is not str or re.fullmatch(r'[0-9a-f]{64}', value) is None:
        raise ValueError(CONSENT_ERROR)


def _time(value):
    if type(value) is not int or not 0 <= value <= MAX_CONSENT_TIME - MAX_CONSENT_SECONDS:
        raise ValueError(CONSENT_ERROR)


def candidate_digest(candidate: NativeDisclosureCandidate) -> str:
    """Metadata-only canonical digest; does not prove identity or consent."""
    if not isinstance(candidate, NativeDisclosureCandidate):
        raise ValueError(CONSENT_ERROR)
    for value in (candidate.principal_id, candidate.project_id, candidate.session_id,
                  candidate.request_id, candidate.goal_id):
        validate_id(value)
    validate_revision(candidate.membership_revision)
    _digest(candidate.target_sha256)
    _digest(candidate.payload_sha256)
    if type(candidate.records) is not tuple or not 1 <= len(candidate.records) <= MAX_HITS:
        raise ValueError(CONSENT_ERROR)
    seen = set()
    for reference in candidate.records:
        if type(reference) is not tuple or len(reference) != 3:
            raise ValueError(CONSENT_ERROR)
        record_id, revision, digest = reference
        validate_id(record_id)
        validate_revision(revision)
        _digest(digest)
        if record_id in seen:
            raise ValueError(CONSENT_ERROR)
        seen.add(record_id)
    material = ['nova10-memory-consent-v1', candidate.principal_id, candidate.project_id,
                candidate.session_id, candidate.request_id, candidate.goal_id,
                candidate.membership_revision, candidate.target_sha256,
                candidate.payload_sha256, candidate.records]
    return hashlib.sha256(json.dumps(material, ensure_ascii=True,
                                    separators=(',', ':')).encode('ascii')).hexdigest()


def nemotron_target_digest(endpoint: str, model: str) -> str:
    """Single target identity used by host preparation, consent and transport."""
    if (type(endpoint) is not str or type(model) is not str or not endpoint or not model
            or len(endpoint) > 2048 or len(model) > 256
            or any(ord(c) < 32 for c in endpoint + model)):
        raise ValueError(CONSENT_ERROR)
    return hashlib.sha256(json.dumps(
        ['nemotron', endpoint, model], ensure_ascii=True,
        separators=(',', ':')).encode('ascii')).hexdigest()


@dataclass(frozen=True)
class MemoryConsentPreview:
    """Exact user-visible payload and destination; never log or persist text."""
    candidate: NativeDisclosureCandidate = field(repr=False)
    payload: str = field(repr=False)
    endpoint: str = field(repr=False)
    model: str = field(repr=False)

    def __post_init__(self):
        candidate_digest(self.candidate)
        if (type(self.payload) is not str
                or len(self.payload.encode('utf-8')) > MAX_CONTEXT_BYTES
                or hashlib.sha256(self.payload.encode('utf-8')).hexdigest()
                    != self.candidate.payload_sha256
                or type(self.endpoint) is not str or type(self.model) is not str
                or not self.endpoint or not self.model
                or len(self.endpoint) > 2048 or len(self.model) > 256
                or any(ord(c) < 32 for c in self.endpoint + self.model)):
            raise ValueError(CONSENT_ERROR)
        destination = urlsplit(self.endpoint)
        if (destination.scheme not in ('http', 'https') or not destination.hostname
                or destination.username is not None or destination.password is not None
                or destination.path != '/v1/chat/completions' or destination.query
                or destination.fragment or not self.endpoint.isascii()
                or any(c.isspace() for c in self.endpoint)
                or (destination.scheme == 'http' and destination.hostname not in ('127.0.0.1', '::1'))):
            raise ValueError(CONSENT_ERROR)
        target = nemotron_target_digest(self.endpoint, self.model)
        if target != self.candidate.target_sha256:
            raise ValueError(CONSENT_ERROR)


@dataclass(frozen=True)
class MemoryConsentReceipt:
    session_id: str = field(repr=False)
    request_id: str
    binding_sha256: str = field(repr=False)
    issued_at: int
    expires_at: int
    state: str

    def __post_init__(self):
        validate_id(self.session_id)
        validate_id(self.request_id)
        _digest(self.binding_sha256)
        _time(self.issued_at)
        if (type(self.expires_at) is not int
                or not self.issued_at < self.expires_at <= self.issued_at + MAX_CONSENT_SECONDS
                or self.state not in ('approved', 'spent', 'finished', 'revoked')):
            raise ValueError(CONSENT_ERROR)


@dataclass(frozen=True)
class MemoryConsentPolicy:
    authenticate: Callable[[str, str], bool] = field(repr=False)
    approve: Callable[[MemoryConsentPreview], bool] = field(repr=False)

    def __post_init__(self):
        if not callable(self.authenticate) or not callable(self.approve):
            raise ValueError(CONSENT_ERROR)


class MemoryConsentRepository(Protocol):
    def save_memory_consent(self, receipt: MemoryConsentReceipt) -> None: ...
    def get_memory_consent(self, session_id: str, request_id: str) -> MemoryConsentReceipt | None: ...
    def transition_memory_consent(self, receipt: MemoryConsentReceipt, state: str) -> bool: ...
    def revoke_memory_consent(self, receipt: MemoryConsentReceipt) -> None: ...


class MemoryConsentService:
    """Trusted host calls only; independent session proof and native gate remain required."""
    def __init__(self, repository: MemoryConsentRepository, *,
                 authenticate: Callable[[str, str], bool],
                 approve: Callable[[MemoryConsentPreview], bool],
                 now: Callable[[], int]):
        self._repository = repository
        self._authenticate, self._approve, self._now = authenticate, approve, now

    def authenticate_session(self, principal_id: str, session_id: str) -> bool:
        validate_id(principal_id)
        validate_id(session_id)
        return self._authenticate(principal_id, session_id) is True

    def _current(self, candidate, state):
        digest = candidate_digest(candidate)
        if self._authenticate(candidate.principal_id, candidate.session_id) is not True:
            return None
        receipt = self._repository.get_memory_consent(candidate.session_id, candidate.request_id)
        now = self._now()
        _time(now)
        if (not isinstance(receipt, MemoryConsentReceipt) or receipt.state != state
                or receipt.binding_sha256 != digest
                or (receipt.session_id, receipt.request_id) != (candidate.session_id, candidate.request_id)
                or not receipt.issued_at <= now < receipt.expires_at):
            return None
        return receipt

    # @dev-id NOVA10-PROJECTMEM-340
    # @purpose Record exact independently approved preview without retaining its contents.
    # @contract No implicit approval; independent authenticated session is mandatory.
    def confirm(self, preview: MemoryConsentPreview, *,
                revalidate: Callable[[], bool] | None = None) -> MemoryConsentReceipt:
        if not isinstance(preview, MemoryConsentPreview):
            raise PermissionError(CONSENT_ERROR)
        candidate = preview.candidate
        started = self._now()
        _time(started)
        if self._authenticate(candidate.principal_id, candidate.session_id) is not True:
            raise PermissionError(CONSENT_ERROR)
        if self._repository.get_memory_consent(candidate.session_id, candidate.request_id) is not None:
            raise MemoryConflict("PROJECT_MEMORY_CONSENT_CONFLICT")
        if (self._approve(preview) is not True
                or self._authenticate(candidate.principal_id, candidate.session_id) is not True
                or (revalidate is not None and revalidate() is not True)
                or self._authenticate(candidate.principal_id, candidate.session_id) is not True):
            raise PermissionError(CONSENT_ERROR)
        now = self._now()
        _time(now)
        if not started <= now < started + MAX_CONSENT_SECONDS:
            raise PermissionError(CONSENT_ERROR)
        receipt = MemoryConsentReceipt(candidate.session_id, candidate.request_id,
            candidate_digest(candidate), now, started + MAX_CONSENT_SECONDS, 'approved')
        self._repository.save_memory_consent(receipt)
        return receipt

    def preflight(self, candidate: NativeDisclosureCandidate) -> bool:
        return self._current(candidate, 'approved') is not None

    def begin(self, candidate: NativeDisclosureCandidate) -> bool:
        receipt = self._current(candidate, 'approved')
        return receipt is not None and self._repository.transition_memory_consent(receipt, 'spent')

    def spent_current(self, candidate: NativeDisclosureCandidate) -> bool:
        # Read-only check for the native custody port; no send or grant.
        return self._current(candidate, 'spent') is not None

    def finish(self, candidate: NativeDisclosureCandidate) -> bool:
        receipt = self._current(candidate, 'spent')
        return receipt is not None and self._repository.transition_memory_consent(receipt, 'finished')

    def revoke(self, candidate: NativeDisclosureCandidate) -> None:
        digest = candidate_digest(candidate)
        # Trusted cancellation may run after session/consent expiry.
        now = self._now()
        _time(now)
        self._repository.revoke_memory_consent(MemoryConsentReceipt(
            candidate.session_id, candidate.request_id, digest, now,
            now + MAX_CONSENT_SECONDS, 'revoked'))
