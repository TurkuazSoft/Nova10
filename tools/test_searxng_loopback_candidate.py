# Dosya Yolu: REPO_ROOT/tools/test_searxng_loopback_candidate.py
# Amac: Gercek loopback SearXNG API fixture, varsayilan yetki yok.
# Modul - Python Test | BURAK DEV STANDARD
"""Real local HTTP protocol test; not a live SearXNG upstream or product UI."""
from concurrent.futures import ThreadPoolExecutor
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import json
from threading import Event, Thread
import unittest
from urllib.parse import parse_qs
from unittest.mock import Mock, patch

from services.searxng_loopback_candidate import search_local, _RevocableRead
from services.web_workspace_research import MAX_RESPONSE, ResearchError, WorkspaceResearch, _Search

QUERY = "Türkçe OEM parça 9807289880 & ön kapı"
ROW = {"title": "OEM QA", "url": "https://example.com/part", "content": "Ön kapı", "score": 1}


class SearxngProtocolTests(unittest.TestCase):
    def setUp(self):
        self.requests = []
        self.entered, self.release = Event(), Event()
        self.status, self.headers = 200, {"Content-Type": "application/json"}
        self.raw = json.dumps({"query": QUERY, "results": [ROW], "answers": []}).encode()
        self.block = False
        fixture = self

        class Handler(BaseHTTPRequestHandler):
            def do_POST(self):
                body = self.rfile.read(int(self.headers["Content-Length"]))
                fixture.requests.append((self.path, dict(self.headers), body))
                fixture.entered.set()
                if fixture.block:
                    fixture.release.wait(5)
                try:
                    self.send_response(fixture.status)
                    for k, v in fixture.headers.items():
                        self.send_header(k, v)
                    self.end_headers()
                    self.wfile.write(fixture.raw)
                except OSError:
                    pass

            def log_message(self, *_):
                pass

        self.server = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
        self.worker = Thread(target=self.server.serve_forever, daemon=True)
        self.worker.start()
        self.port = self.server.server_address[1]
        self.addCleanup(self.server.server_close)
        self.addCleanup(self.server.shutdown)
        self.addCleanup(self.release.set)

    def search(self, query=QUERY, job=None):
        return search_local(self.port, query, job or _Search(None, None, 2))

    def test_actual_exact_post_form_and_no_context(self):
        self.assertEqual(self.search(), [{"title": "OEM QA", "url": "https://example.com/part",
                                          "snippet": "Ön kapı"}])
        [(path, headers, body)] = self.requests
        self.assertEqual(path, "/search")
        self.assertEqual(parse_qs(body.decode("ascii")), {"q": [QUERY], "format": ["json"]})
        self.assertEqual(headers["Content-Type"], "application/x-www-form-urlencoded")
        self.assertNotIn("Authorization", headers)
        self.assertNotIn("Cookie", headers)

    def test_guarded_actual_http_no_bytes_before_exact_peer_and_late_revoke(self):
        peer=Mock()
        peer.bind_peer.side_effect=PermissionError("RESEARCH_NOT_CONFIGURED")
        with self.assertRaises(PermissionError):
            search_local(self.port,QUERY,_Search(None,None,2),peer=peer)
        self.assertFalse(self.entered.is_set())
        self.assertEqual(self.requests,[])
        peer.bind_peer.side_effect=None
        peer.check.side_effect=[None,PermissionError("RESEARCH_NOT_CONFIGURED")]
        with self.assertRaises(PermissionError):
            search_local(self.port,QUERY,_Search(None,None,2),peer=peer)
        self.assertEqual(len(self.requests),1)
        peer.check.side_effect=None
        self.assertEqual(search_local(self.port,QUERY,_Search(None,None,2),peer=peer)[0]["title"],"OEM QA")
        self.assertEqual(len(self.requests),2)

    def test_exact_host_lease_result_cannot_disclose_after_peer_loss(self):
        from tools.windows_research_listener import WindowsResearchListener
        peer=WindowsResearchListener.__new__(WindowsResearchListener)
        peer.port=self.port
        binding=object()
        with patch.object(WindowsResearchListener,"check_listener"), \
             patch.object(WindowsResearchListener,"bind_peer"), \
             patch.object(WindowsResearchListener,"check") as check:
            service=WorkspaceResearch(local_only=True,admitted_local_peer=peer)
            self.assertFalse(service.status(binding)["configured"])
            service.configure(binding,{"provider":"searxng-local","confirm":True})
            job=service.admit(binding,{"query":QUERY,"confirm":True},owner_guard=lambda _:None)
            service.wait(job)
            self.assertEqual(len(self.requests),1)
            check.side_effect=PermissionError("RESEARCH_NOT_CONFIGURED")
            with self.assertRaises(PermissionError):
                service.finish(binding,job)
            self.assertEqual(service.status(binding)["available_providers"],[])
            with self.assertRaises(PermissionError):
                service.configure(binding,{"provider":"searxng-local","confirm":True})
            self.assertEqual(len(self.requests),1)

    def test_lost_peer_disappears_before_query_or_reconfiguration(self):
        from tools.windows_research_listener import WindowsResearchListener
        peer=WindowsResearchListener.__new__(WindowsResearchListener)
        peer.port=self.port
        with patch.object(WindowsResearchListener,"check_listener") as listener:
            service=WorkspaceResearch(local_only=True,admitted_local_peer=peer)
            a,b=object(),object()
            service.configure(a,{"provider":"searxng-local","confirm":True})
            listener.side_effect=PermissionError("RESEARCH_NOT_CONFIGURED")
            self.assertEqual(service.status(b)["available_providers"],[])
            self.assertFalse(service.status(a)["configured"])
            with self.assertRaises(PermissionError):
                service.configure(b,{"provider":"searxng-local","confirm":True})
            with self.assertRaises(PermissionError):
                service.admit(a,{"query":QUERY,"confirm":True},owner_guard=lambda _:None)
            self.assertEqual(self.requests,[])
            listener.side_effect=None
            self.assertEqual(service.status(a)["available_providers"],[])
            with self.assertRaises(PermissionError):
                service.configure(a,{"provider":"searxng-local","confirm":True})

    def test_public_citation_filter_dedup_limit_and_provider_metadata(self):
        rows = [
            dict(ROW, url="http://127.0.0.1/secret"),
            dict(ROW, url="https://host.internal/secret"),
            ROW, ROW, dict(ROW, url="https://example.com/2"),
            dict(ROW, url="https://example.com/3"), dict(ROW, url="https://example.com/4"),
        ]
        self.raw = json.dumps({"results": rows, "unresponsive_engines": []}).encode()
        self.assertEqual([x["url"] for x in self.search()],
                         [ROW["url"], "https://example.com/2", "https://example.com/3"])

    def test_redirect_and_http_error_no_follow(self):
        for status, code in ((302, "RESEARCH_PROVIDER_UNAVAILABLE"),
                             (403, "RESEARCH_PROVIDER_UNAVAILABLE"),
                             (429, "RESEARCH_RATE_LIMIT")):
            with self.subTest(status=status):
                self.status = status
                self.headers = {"Location": f"http://127.0.0.1:{self.port}/should-not-follow"}
                with self.assertRaisesRegex(ResearchError, code):
                    self.search()
        self.assertEqual([x[0] for x in self.requests], ["/search"] * 3)

    def test_reject_oversized_malformed_duplicate_and_non_json(self):
        for headers, raw in [
            ({"Content-Type": "application/json"}, b"x" * (MAX_RESPONSE + 1)),
            ({"Content-Type": "application/json", "Content-Length": str(MAX_RESPONSE + 1)}, b"{}"),
            ({"Content-Type": "application/json"}, b'{"results":[],"results":[]}'),
            ({"Content-Type": "application/json"}, b'{"results":null}'),
            ({"Content-Type": "application/json"}, json.dumps({"results": [ROW] * 65}).encode()),
            ({"Content-Type": "text/html"}, b"<html>not JSON</html>"),
            ({"Content-Type": "application/json", "Content-Encoding": "gzip"}, b"{}"),
        ]:
            with self.subTest(headers=headers, length=len(raw)):
                self.headers, self.raw = headers, raw
                with self.assertRaisesRegex(ResearchError, "RESEARCH_RESPONSE_INVALID"):
                    self.search()

    def test_invalid_port_and_query_do_not_contact_provider(self):
        for port in (True, "8080", "http://127.0.0.1:8080", 0, 80, 65536):
            with self.assertRaisesRegex(ValueError, "RESEARCH_CONFIGURATION_INVALID"):
                search_local(port, QUERY, _Search(None, None, 2))
        for query in ("", " ", " X", "x\n", "ü" * 257, None):
            with self.assertRaisesRegex(ValueError, "RESEARCH_QUERY_INVALID"):
                self.search(query)
        self.assertEqual(self.requests, [])

    def test_early_socket_timeout_rechecks_job_and_does_not_misclassify(self):
        sock=Mock()
        job=_Search(None,None,2)
        sock.recv_into.side_effect=[TimeoutError(),TimeoutError(),3]
        reader=_RevocableRead(sock,job)
        self.assertEqual(reader.readinto(bytearray(3)),3)
        self.assertEqual(sock.recv_into.call_count,3)
        self.assertTrue(all(0<call.args[0]<=0.1 for call in sock.settimeout.call_args_list))
        def revoke(_):
            job.cancel()
            raise TimeoutError()
        sock.recv_into.side_effect=revoke
        with self.assertRaises(PermissionError):
            reader.readinto(bytearray(3))

    def test_revocation_without_cross_thread_shutdown(self):
        self.block=True
        job=_Search(None,None,4)
        # Simulate an OS where shutdown provides no wakeup. The actual server
        # withholds headers; bounded receive polling must still release the worker.
        from unittest.mock import patch
        with patch("socket.socket.shutdown",return_value=None):
            with ThreadPoolExecutor(max_workers=1) as pool:
                future=pool.submit(self.search,QUERY,job)
                try:
                    self.assertTrue(self.entered.wait(2))
                    job.cancel()
                    with self.assertRaises(PermissionError):
                        future.result(timeout=2)
                    self.assertFalse(self.release.is_set())
                finally:self.release.set()

    def test_revocation_aborts_actual_socket_and_discards_late_response(self):
        self.block = True
        job = _Search(None, None, 4)
        with ThreadPoolExecutor(max_workers=1) as pool:
            future = pool.submit(self.search, QUERY, job)
            try:
                self.assertTrue(self.entered.wait(2))
                job.cancel()
                with self.assertRaisesRegex(PermissionError, "RESEARCH_NOT_CONFIGURED"):
                    future.result(timeout=2)
                self.assertFalse(self.release.is_set())
            finally:
                self.release.set()

    def test_deadline_aborts_actual_socket(self):
        self.block = True
        try:
            with self.assertRaisesRegex(ResearchError, "RESEARCH_TIMEOUT"):
                self.search(job=_Search(None, None, 0.6))
            self.assertTrue(self.entered.is_set())
        finally:
            self.release.set()


if __name__ == "__main__":
    unittest.main()
