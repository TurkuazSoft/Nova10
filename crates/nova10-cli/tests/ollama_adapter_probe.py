# Dosya Yolu: REPO_ROOT/crates/nova10-cli/tests/ollama_adapter_probe.py
# Amac: Yerel Ollama HTTP adaptorunun deterministik regresyon testi
# Modul - Python
# Version: 0.1.0
# Aciklama: Ephemeral loopback fixture; no actual model or external network
# Bagimli Oldugu Katman: Test | Intelligence

import http.server
import json
import runpy
import threading
import unittest
from pathlib import Path

ADAPTER = Path(__file__).resolve().parents[1] / "src" / "chat" / "ollama.py"
MODULE = runpy.run_path(str(ADAPTER))
CHAT = MODULE["chat"]
CHAT_MESSAGES = MODULE["chat_messages"]
DECODE = MODULE["decode_frame"]
LIST_MODELS = MODULE["list_models"]
HEADER = MODULE["FRAME_HEADER"]
MODEL = "qwen2.5:3b"
PROMPT = "Merhaba Türkiye"


def answer(**fields):
    return {
        "model": MODEL,
        "done": True,
        "message": {"role": "assistant", "content": "Merhaba!"},
        **fields,
    }


class AdapterTests(unittest.TestCase):
    def exchange(self, payload, status=200, messages=None, inventory=False):
        requests = []

        class Handler(http.server.BaseHTTPRequestHandler):
            def do_POST(self):
                body = self.rfile.read(int(self.headers["Content-Length"]))
                requests.append((self.path, json.loads(body)))
                self.send_response(status)
                self.send_header("Content-Type", "application/json")
                self.send_header("Content-Length", str(len(payload)))
                self.end_headers()
                self.wfile.write(payload)

            def do_GET(self):
                requests.append((self.path, None))
                self.send_response(status)
                self.send_header("Content-Type", "application/json")
                self.send_header("Content-Length", str(len(payload)))
                self.end_headers()
                self.wfile.write(payload)

            def log_message(self, *args):
                pass

        with http.server.HTTPServer(("127.0.0.1", 0), Handler) as server:
            server.timeout = 5
            worker = threading.Thread(target=server.handle_request)
            worker.start()
            try:
                if inventory:
                    raw = LIST_MODELS(port=server.server_port)
                elif messages is None:
                    raw = CHAT(MODEL, PROMPT, port=server.server_port)
                else:
                    raw = CHAT_MESSAGES(MODEL, messages, port=server.server_port)
                return raw, requests
            finally:
                worker.join(6)
                if worker.is_alive():
                    self.fail("HTTP test fixture did not finish")

    def test_inventory_is_read_only_sorted_and_filtered(self):
        payload = {"models": [
            {"name": "qwen2.5:3b"}, {"name": "gemma3:4b"},
            {"name": "remote:cloud"}, {"name": "namespace/model:tag"},
        ]}
        raw, requests = self.exchange(json.dumps(payload).encode(), inventory=True)
        self.assertEqual(requests, [("/api/tags", None)])
        self.assertEqual(raw, b"NOVA10-MODELS/1\ngemma3:4b\nqwen2.5:3b\n")
        raw, _ = self.exchange(b'{"models":[]}', inventory=True)
        self.assertEqual(raw, b"NOVA10-MODELS/1\n")

    def test_inventory_rejects_invalid_schema_and_duplicates(self):
        for payload in [
            {}, {"models": {}}, {"models": [None]},
            {"models": [{"name": "a:1"}, {"name": "a:1"}]},
            {"models": [{"name": f"a:{i}"} for i in range(121)]},
        ]:
            with self.subTest(payload=payload), self.assertRaises(ValueError):
                self.exchange(json.dumps(payload).encode(), inventory=True)
        with self.assertRaises(ValueError):
            self.exchange(b"{}", status=302, inventory=True)

    def test_exact_local_text_exchange(self):
        raw, requests = self.exchange(json.dumps(answer()).encode("utf-8"))
        self.assertEqual(raw.decode("utf-8"), "Merhaba!")
        self.assertEqual(len(requests), 1)
        path, body = requests[0]
        self.assertEqual(path, "/api/chat")
        self.assertEqual(body["model"], MODEL)
        self.assertEqual(body["messages"], [{"role": "user", "content": PROMPT}])
        self.assertIs(body["stream"], False)
        self.assertNotIn("tools", body)

    def test_history_round_trip_and_implicit_roles(self):
        texts = ["Merhaba Türkiye", "Merhaba!", "Nasılsın?"]
        encoded = [value.encode("utf-8") for value in texts]
        frame = HEADER + bytes([3]) + b"".join(
            len(value).to_bytes(4, "big") + value for value in encoded
        )
        messages = DECODE(frame)
        self.assertEqual(
            messages,
            [
                {"role": "user", "content": texts[0]},
                {"role": "assistant", "content": texts[1]},
                {"role": "user", "content": texts[2]},
            ],
        )
        raw, requests = self.exchange(
            json.dumps(answer()).encode("utf-8"), messages=messages
        )
        self.assertEqual(raw.decode("utf-8"), "Merhaba!")
        self.assertEqual(requests[0][1]["messages"], messages)

    def test_invalid_conversation_frames_are_rejected(self):
        valid = HEADER + b"\x01\x00\x00\x00\x01a"
        for raw in [
            valid[:-1], valid + b"x", HEADER + b"\x00",
            HEADER + b"\x02", HEADER + b"\x10",
            HEADER + b"\x01\x00\x00\x00\x01\xff",
            HEADER + b"\x01\x00\x00\x10\x01" + b"a" * 4097,
        ]:
            with self.subTest(raw=raw[:32]), self.assertRaises(ValueError):
                DECODE(raw)

    def test_rejects_unfinished_wrong_model_and_tool_call(self):
        for payload in [
            answer(done=False),
            answer(model="other:tag"),
            answer(message={"role": "assistant", "content": "x", "tool_calls": [{}]}),
        ]:
            with self.subTest(payload=payload), self.assertRaises(ValueError):
                self.exchange(json.dumps(payload).encode("utf-8"))

    def test_rejects_redirect_duplicate_json_and_bad_status(self):
        for raw, status in [
            (b"{}", 302),
            (b"{}", 404),
            (b'{"done": true, "done": false}', 200),
        ]:
            with self.subTest(status=status), self.assertRaises(ValueError):
                self.exchange(raw, status)


if __name__ == "__main__":
    unittest.main(verbosity=2)
