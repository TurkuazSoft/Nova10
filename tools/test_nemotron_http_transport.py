# Dosya Yolu: REPO_ROOT/tools/test_nemotron_http_transport.py
# Amac: Nemotron HTTP transport sinirlarini yerel HTTP fixture ile dogrular
# Modul - Python Test
# Version: 0.1.0
# Aciklama: Loopback ve mock TLS; gercek model veya dis servis yok
# Bagimli Oldugu Katman: Test

import json
import threading
import time
import unittest
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from unittest.mock import patch

from tools.nemotron_http_transport import (
    ERROR_CONFIG, ERROR_QUOTA, ERROR_REQUEST, ERROR_RESPONSE, ERROR_STATUS,
    ERROR_TIMEOUT, NemotronHttpTransport,
)


class Handler(BaseHTTPRequestHandler):
    def log_message(self, *args):
        pass

    def do_POST(self):
        server = self.server
        server.calls.append((self.path, json.loads(self.rfile.read(int(self.headers["Content-Length"]))),
                             self.headers.get("Authorization")))
        if server.delay:
            time.sleep(server.delay)
        self.send_response(server.status)
        self.send_header("Content-Type", server.content_type)
        if server.location:
            self.send_header("Location", server.location)
        if server.declared_length is not None:
            self.send_header("Content-Length", str(server.declared_length))
        self.end_headers()
        try:
            self.wfile.write(server.body)
        except (BrokenPipeError, ConnectionResetError):
            pass


class NemotronHttpTransportTests(unittest.TestCase):
    def setUp(self):
        self.server = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
        self.server.calls = []
        self.server.status = 200
        self.server.body = b'{"choices":[]}'
        self.server.content_type = "application/json"
        self.server.declared_length = None
        self.server.location = None
        self.server.delay = 0
        self.thread = threading.Thread(target=self.server.serve_forever, kwargs={"poll_interval": .01})
        self.thread.start()
        self.endpoint = f"http://127.0.0.1:{self.server.server_port}/v1/chat/completions"
        self.transport = NemotronHttpTransport(self.endpoint)
        self.addCleanup(self.cleanup_server)

    def cleanup_server(self):
        self.server.shutdown()
        self.server.server_close()
        self.thread.join()

    def call(self, limit=64, timeout=2):
        return self.transport({"model": "fixture", "stream": False},
                              timeout_seconds=timeout, max_response_bytes=limit)

    def test_single_post(self):
        self.assertEqual(self.call(), '{"choices":[]}')
        self.assertEqual(self.server.calls, [("/v1/chat/completions",
                          {"model": "fixture", "stream": False}, None)])

    def test_endpoint_validation(self):
        for endpoint in ("", "http://example.com/v1/chat/completions",
                         "https://user:pass@example.com/v1/chat/completions",
                         "https://example.com/v1/chat/completions?key=x",
                         "https://example.com:0/v1/chat/completions",
                         "https://example.com/other", "https://example.com/\n/v1/chat/completions"):
            with self.subTest(endpoint=endpoint), self.assertRaisesRegex(ValueError, ERROR_CONFIG):
                NemotronHttpTransport(endpoint)
        with self.assertRaisesRegex(ValueError, ERROR_CONFIG):
            NemotronHttpTransport(self.endpoint, token="fixture")
        with self.assertRaisesRegex(ValueError, ERROR_CONFIG):
            NemotronHttpTransport("https://example.com/v1/chat/completions", token="a\r\nb")
        self.assertEqual(self.server.calls, [])

    def test_https_verifies_tls_and_sends_token(self):
        with patch("tools.nemotron_http_transport.http.client.HTTPSConnection") as factory:
            connection = factory.return_value
            connection.getresponse.side_effect = TimeoutError("secret")
            transport = NemotronHttpTransport("https://example.com/v1/chat/completions", token="fixture")
            with self.assertRaisesRegex(RuntimeError, ERROR_TIMEOUT):
                transport({"stream": False}, timeout_seconds=2, max_response_bytes=64)
            context = factory.call_args.kwargs["context"]
            self.assertTrue(context.check_hostname)
            self.assertEqual(context.verify_mode, 2)
            self.assertEqual(connection.request.call_args.kwargs["headers"]["Authorization"], "Bearer fixture")
            connection.close.assert_called_once()

    def test_redirect_is_not_followed(self):
        self.server.status = 307
        self.server.location = self.endpoint
        with self.assertRaisesRegex(RuntimeError, ERROR_STATUS):
            self.call()
        self.assertEqual(len(self.server.calls), 1)

    def test_quota_no_retry(self):
        self.server.status = 429
        with self.assertRaisesRegex(RuntimeError, ERROR_QUOTA):
            self.call()
        self.assertEqual(len(self.server.calls), 1)

    def test_response_size_exact_limit_and_overflow(self):
        self.server.body = b"x" * 64
        self.assertEqual(self.call(), "x" * 64)
        self.server.body += b"x"
        with self.assertRaisesRegex(ValueError, ERROR_RESPONSE):
            self.call()

    def test_declared_size_and_truncated_body(self):
        self.server.declared_length = 100
        with self.assertRaisesRegex(ValueError, ERROR_RESPONSE):
            self.call()
        self.server.declared_length = 50
        with self.assertRaisesRegex(ValueError, ERROR_RESPONSE):
            self.call()

    def test_bad_content_and_encoding(self):
        self.server.content_type = "text/html"
        with self.assertRaisesRegex(ValueError, ERROR_RESPONSE):
            self.call()
        self.server.content_type = "application/json"
        self.server.body = b"\xff"
        with self.assertRaisesRegex(ValueError, ERROR_RESPONSE):
            self.call()

    def test_request_validation_before_connect(self):
        for request in ({"stream": True}, {"stream": False, "x": "x" * 20000},
                        {"stream": False, "x": float("nan")}):
            with self.assertRaisesRegex(ValueError, ERROR_REQUEST):
                self.transport(request, timeout_seconds=2, max_response_bytes=64)
        with self.assertRaisesRegex(ValueError, ERROR_REQUEST):
            self.call(timeout=31)
        self.assertEqual(self.server.calls, [])

    def test_socket_timeout(self):
        self.server.delay = 1.1
        with self.assertRaisesRegex(RuntimeError, ERROR_TIMEOUT):
            self.call(timeout=1)
        self.assertEqual(len(self.server.calls), 1)


if __name__ == "__main__":
    unittest.main()
