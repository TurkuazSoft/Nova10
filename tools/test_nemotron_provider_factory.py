# Dosya Yolu: REPO_ROOT/tools/test_nemotron_provider_factory.py
# Amac: Nemotron config, secret ve HTTP proposal birlesik kontrat testi
# Modul - Python Test
# Version: 0.2.0
# Aciklama: Gecici YAML, sentetik secret ve loopback HTTP; gercek model yok
# Bagimli Oldugu Katman: Test

import json
import threading
import unittest
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import Mock, patch

from services.secret_store_contracts import SecretStoreReadResult, SecretStoreReadStatus
from tools.nemotron_provider_factory import (
    CONFIG_FILE, ERROR_APPROVAL, ERROR_CONFIG, ERROR_SECRET, SECRET_NAME,
    build_nemotron_provider, read_nemotron_target,
)
from tools.yaml_config_loader import YamlConfigLoader

MODEL = "fixture-nemotron"
ENDPOINT = "https://example.com/v1/chat/completions"


class Handler(BaseHTTPRequestHandler):
    def log_message(self, *args):
        pass

    def do_POST(self):
        self.server.calls.append(json.loads(self.rfile.read(int(self.headers["Content-Length"]))))
        body = json.dumps({"model": MODEL, "choices": [{"finish_reason": "stop", "message": {
            "role": "assistant", "content": json.dumps({"steps": [{
                "capability": "windows.list", "resource": "aura:desktop:local", "payload": {}}]}),
        }}]}).encode()
        self.send_response(200)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)


class NemotronProviderFactoryTests(unittest.TestCase):
    def setUp(self):
        self.directory = TemporaryDirectory()
        self.addCleanup(self.directory.cleanup)
        self.resolve = Mock()
        self.resolve.return_value.read.return_value = SecretStoreReadResult(
            SecretStoreReadStatus.FOUND, "fixture-token")

    def config(self, *, enabled=True, endpoint=ENDPOINT, model=MODEL, extra=None):
        section = {"enabled": enabled, "endpoint": endpoint, "model": model}
        if extra:
            section.update(extra)
        (Path(self.directory.name) / CONFIG_FILE).write_text(
            json.dumps({"nemotron": section}), encoding="utf-8")

    def build(self, approved=ENDPOINT):
        return build_nemotron_provider(self.directory.name, YamlConfigLoader(), self.resolve,
                                       approved_endpoint=approved)

    def test_disabled_is_inert(self):
        self.config(enabled=False, endpoint=None, model=None)
        self.assertIsNone(self.build())
        self.resolve.assert_not_called()

    def test_approval_required_before_secret(self):
        self.config()
        for approved in (None, "https://other.example/v1/chat/completions"):
            with self.assertRaisesRegex(PermissionError, ERROR_APPROVAL):
                self.build(approved)
        self.resolve.assert_not_called()

    def test_invalid_config_before_secret(self):
        for change in ({"model": ""}, {"endpoint": "http://example.com/v1/chat/completions"},
                       {"enabled": 1}, {"extra": {"token": "fixture"}}):
            self.config(**change)
            with self.assertRaisesRegex(ValueError, ERROR_CONFIG):
                self.build()
        self.resolve.assert_not_called()

    def test_malformed_yaml_is_sanitized(self):
        (Path(self.directory.name) / CONFIG_FILE).write_text(
            "nemotron: [private-fixture", encoding="utf-8")
        with self.assertRaisesRegex(ValueError, "^" + ERROR_CONFIG + "$"):
            self.build()
        self.resolve.assert_not_called()

    def test_review_target_does_not_connect_or_read_secret(self):
        self.config()
        with patch("tools.nemotron_http_transport.http.client.HTTPSConnection") as connection:
            self.assertEqual(read_nemotron_target(
                self.directory.name, YamlConfigLoader(), approved_endpoint=ENDPOINT),
                (ENDPOINT, MODEL))
            connection.assert_not_called()
        self.resolve.assert_not_called()
        with self.assertRaises(PermissionError):
            read_nemotron_target(self.directory.name, YamlConfigLoader(), approved_endpoint=None)
        self.config(enabled=False)
        self.assertIsNone(read_nemotron_target(self.directory.name, YamlConfigLoader(),
                                                approved_endpoint=ENDPOINT))

    def test_secret_store_fixed_reference(self):
        self.config()
        with patch("tools.nemotron_http_transport.http.client.HTTPSConnection") as connection:
            provider = self.build()
            self.assertIsNotNone(provider)
            connection.assert_not_called()
        self.resolve.assert_called_once_with()
        self.resolve.return_value.read.assert_called_once_with(SECRET_NAME)

    def test_missing_unavailable_or_invalid_secret(self):
        self.config()
        for status, value in ((SecretStoreReadStatus.MISSING, None),
                              (SecretStoreReadStatus.UNAVAILABLE, None),
                              (SecretStoreReadStatus.FOUND, "bad\nsecret")):
            self.resolve.return_value.read.return_value = SecretStoreReadResult(status, value)
            with self.assertRaisesRegex(RuntimeError, "^" + ERROR_SECRET + "$"):
                self.build()

    def test_secret_exception_is_sanitized(self):
        self.config()
        self.resolve.side_effect = RuntimeError("private-fixture")
        with self.assertRaisesRegex(RuntimeError, "^" + ERROR_SECRET + "$"):
            self.build()

    def test_loopback_provider_to_goal_request(self):
        server = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
        server.calls = []
        thread = threading.Thread(target=server.serve_forever, kwargs={"poll_interval": .01})
        thread.start()
        try:
            endpoint = f"http://127.0.0.1:{server.server_port}/v1/chat/completions"
            self.config(endpoint=endpoint)
            provider = self.build(endpoint)
            result = provider.propose("host-only-id")
            self.assertEqual(result.goal_id, "host-only-id")
            self.assertEqual(result.steps[0].capability, "windows.list")
            self.assertEqual(result.steps[0].payload_json, "{}")
            self.assertEqual(len(server.calls), 1)
            self.assertNotIn("host-only-id", json.dumps(server.calls))
            self.resolve.assert_not_called()
        finally:
            server.shutdown()
            server.server_close()
            thread.join()


if __name__ == "__main__":
    unittest.main()
