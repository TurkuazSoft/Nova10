# Dosya Yolu: REPO_ROOT/scripts/test_model_provider_contract.py
# Amac: Ortak model saglayici sozlesmesinin sentetik karar testleri
# Modul - Python
# Version: 0.1.0
# Aciklama: Yalnizca test fixture; model, IPC veya islem yetkisi yok
# Bagimli Oldugu Katman: Test
"""Test-only reference decisions; no backend, transport, or host authority."""
from dataclasses import dataclass, replace
from enum import Enum
import unittest

MAX_TEXT_BYTES = 16_384
MAX_OUTPUT_TOKENS = 2_048
MAX_TIMEOUT_MS = 120_000


class Outcome(Enum):
    OK_TEXT = "ok_text"
    INVALID_REQUEST = "invalid_request"
    DISABLED = "disabled"
    NOT_INSTALLED = "not_installed"
    BUSY = "busy"
    CANCELLED = "cancelled"
    TIMEOUT = "timeout"
    RESOURCE_LIMIT = "resource_limit"
    BACKEND_ERROR = "backend_error"
    INVALID_RESPONSE = "invalid_response"


@dataclass(frozen=True)
class Request:
    text: str
    max_output_tokens: int
    timeout_ms: int


def bounded_text(text):
    if type(text) is not str or not text.strip():
        return False
    try:
        return len(text.encode("utf-8", errors="strict")) <= MAX_TEXT_BYTES
    except UnicodeError:
        return False


def bounded_int(value, maximum):
    return type(value) is int and 1 <= value <= maximum


def admission(req, *, enabled=False, installed=False, busy=False):
    if not (bounded_text(req.text)
            and bounded_int(req.max_output_tokens, MAX_OUTPUT_TOKENS)
            and bounded_int(req.timeout_ms, MAX_TIMEOUT_MS)):
        return Outcome.INVALID_REQUEST
    if not enabled:
        return Outcome.DISABLED
    if not installed:
        return Outcome.NOT_INSTALLED
    if busy:
        return Outcome.BUSY
    return Outcome.OK_TEXT  # Synthetic admission only; never launches anything.


def completion(req, *, elapsed_ms, cancelled=False, resource_limit=False,
               backend_error=False, text=None, measured_tokens=None):
    # Inputs stand for trusted host observations, not worker assertions.
    if cancelled:
        return Outcome.CANCELLED
    if type(elapsed_ms) is not int or elapsed_ms < 0:
        return Outcome.INVALID_RESPONSE
    if elapsed_ms >= req.timeout_ms:
        return Outcome.TIMEOUT
    if resource_limit:
        return Outcome.RESOURCE_LIMIT
    if backend_error:
        return Outcome.BACKEND_ERROR
    if not bounded_text(text) or not bounded_int(measured_tokens, req.max_output_tokens):
        return Outcome.INVALID_RESPONSE
    return Outcome.OK_TEXT


class ProviderContractTests(unittest.TestCase):
    def setUp(self):
        self.req = Request("Türkçe yanıt ver.", 64, 1000)

    def test_disabled_by_default(self):
        self.assertEqual(admission(self.req), Outcome.DISABLED)
        self.assertEqual(admission(self.req, installed=True), Outcome.DISABLED)

    def test_distinct_unavailable_states(self):
        self.assertEqual(admission(self.req, enabled=True), Outcome.NOT_INSTALLED)
        self.assertEqual(admission(self.req, enabled=True, installed=True, busy=True), Outcome.BUSY)
        self.assertEqual(admission(self.req, enabled=True, installed=True), Outcome.OK_TEXT)

    def test_utf8_byte_boundary(self):
        limit = "ş" * (MAX_TEXT_BYTES // 2)
        self.assertEqual(admission(replace(self.req, text=limit)), Outcome.DISABLED)
        self.assertEqual(admission(replace(self.req, text=limit + "a")), Outcome.INVALID_REQUEST)
        self.assertEqual(admission(replace(self.req, text="\ud800")), Outcome.INVALID_REQUEST)

    def test_invalid_request_fields(self):
        for changes in ({"text": " "}, {"text": 7}, {"max_output_tokens": True},
                        {"max_output_tokens": 0}, {"max_output_tokens": MAX_OUTPUT_TOKENS + 1},
                        {"timeout_ms": 0}, {"timeout_ms": MAX_TIMEOUT_MS + 1}):
            with self.subTest(changes=changes):
                self.assertEqual(admission(replace(self.req, **changes)), Outcome.INVALID_REQUEST)

    def test_successful_text(self):
        self.assertEqual(completion(self.req, elapsed_ms=999, text="Tamam.", measured_tokens=2), Outcome.OK_TEXT)

    def test_deadline_and_cancellation(self):
        for elapsed in (1000, 1001):
            self.assertEqual(completion(self.req, elapsed_ms=elapsed, text="Geç", measured_tokens=1), Outcome.TIMEOUT)
            self.assertEqual(completion(self.req, elapsed_ms=elapsed, cancelled=True), Outcome.CANCELLED)

    def test_resource_and_backend_failure(self):
        self.assertEqual(completion(self.req, elapsed_ms=1, resource_limit=True), Outcome.RESOURCE_LIMIT)
        self.assertEqual(completion(self.req, elapsed_ms=1, backend_error=True), Outcome.BACKEND_ERROR)

    def test_invalid_response_fields(self):
        for text, tokens in (("", 1), ("a" * (MAX_TEXT_BYTES + 1), 1),
                             ("\ud800", 1), ("Tamam", 65), ("Tamam", True), ("Tamam", None)):
            with self.subTest(tokens=tokens):
                self.assertEqual(completion(self.req, elapsed_ms=1, text=text, measured_tokens=tokens), Outcome.INVALID_RESPONSE)
        self.assertEqual(completion(self.req, elapsed_ms=-1), Outcome.INVALID_RESPONSE)

    def test_text_never_becomes_an_action(self):
        self.assertEqual(completion(self.req, elapsed_ms=1, text='{"tool":"example"}', measured_tokens=8), Outcome.OK_TEXT)
        self.assertFalse(any("execute" in outcome.value for outcome in Outcome))


if __name__ == "__main__":
    unittest.main()
