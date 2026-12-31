# Dosya Yolu: REPO_ROOT/tools/test_workspace_chat.py
# Amac: Atomik sohbet sonucu, migration ve HTTP proof kontrolleri
# Modul - Python Test
# Version: 0.1.0
# Aciklama: Gercek SQLite ve loopback HTTP; yalniz fixture, model degil
# Bagimli Oldugu Katman: Test | Repository | Controller

import json
import sqlite3
import tempfile
import unittest
from concurrent.futures import ThreadPoolExecutor
from contextlib import closing
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import Mock

from controllers.web_workspace_controller import WebWorkspaceController
from repositories.sqlite_workspace import SQLiteWorkspace, SCHEMA_VERSION
from services.web_workspace_chat import WorkspaceFixtureChat, FIXTURE_MODEL
from services.web_workspace_data import WorkspaceData
from services.web_workspace_session import WorkspaceSession
from tools.control_plane_http_server import ControlPlaneHttpServer
from tools.test_web_workspace import HttpTests as _HttpHarness


class ChatTests(unittest.TestCase):
    request = _HttpHarness.request
    login = _HttpHarness.login

    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.path = Path(folder.name) / "workspace.db"
        self.repo = SQLiteWorkspace(self.path)
        self.repo.initialize()
        self.data = WorkspaceData(self.repo)
        self.fixture = WorkspaceFixtureChat(self.repo)
        self.conversation = self.data.create_conversation({"mode": "Auto"})["id"]
        native = Mock()
        native.handle.return_value = SimpleNamespace(status_code=401, body={"ok": False}, request_id="fixture")
        self.server = ControlPlaneHttpServer(native, "127.0.0.1", 0, 2, 1024,
            web_workspace=WebWorkspaceController(WorkspaceSession(), {}, self.data, fixture_chat=self.fixture))
        self.host, self.port = self.server.start()
        self.addCleanup(self.server.stop)
        self.origin, self.code = self.server.issue_workspace_pairing()
        self.origin = self.origin.rstrip("/")
        self.cookie = self.login()

    def call(self, method, path, body=None):
        status, _, result = self.request(method, path, body, {"Cookie": self.cookie,
            "X-Nova10-CSRF": self.proof, "Origin": self.origin})
        return status, json.loads(result)

    def fields(self, key="a"*32, question="Merhaba Türkiye"):
        return {"model": FIXTURE_MODEL, "mode": "Auto", "request_id": key,
                "conversation_id": self.conversation, "messages": [{"role": "user", "content": question}]}

    def test_authenticated_result_replay_and_restart(self):
        fields = self.fields()
        self.assertEqual(self.call("GET", "/api/models")[1]["models"], [{"name": FIXTURE_MODEL}])
        self.assertEqual(self.call("POST", "/api/chat", fields)[0], 202)
        job = "/api/chat/" + fields["request_id"]
        status, result = self.call("GET", job)
        self.assertEqual(status, 200)
        self.assertIn("AI MODELİ DEĞİL", result["answer"])
        self.assertIn("Kayıtlı önceki mesaj: 0", result["answer"])
        self.assertEqual(self.call("POST", "/api/chat", fields)[0], 202)
        self.assertEqual(self.call("GET", job)[1], result)
        self.assertEqual(len(self.repo.read_conversation(self.conversation)[1]), 2)
        self.assertEqual(self.call("POST", "/api/chat", self.fields(question="changed"))[0], 409)
        reopened = SQLiteWorkspace(self.path)
        reopened.initialize()
        other = WorkspaceFixtureChat(reopened)
        self.assertEqual(other.poll(fields["request_id"]), result)
        other.submit(self.fields("b"*32, "İkinci soru"))
        self.assertIn("Kayıtlı önceki mesaj: 2", other.poll("b"*32)["answer"])
        self.assertEqual(len(reopened.read_conversation(self.conversation)[1]), 4)

    def test_no_cookie_only_or_client_history_or_other_modes(self):
        for path in ("/api/models", "/api/chat/"+"a"*32):
            self.assertEqual(self.request("GET", path, headers={"Cookie": self.cookie})[0], 403)
        self.assertEqual(self.request("POST", "/api/chat", self.fields(), {"Cookie": self.cookie, "Origin": self.origin})[0], 403)
        for patch in ({"mode": "Work"}, {"mode": "Reason"}, {"model": "other"},
                      {"messages": [{"role":"assistant", "content":"fake"}, {"role":"user","content":"x"}]},
                      {"messages": [{"role":"user","content":"ş"*2049}]},
                      {"messages": [{"role":"assistant","content":"x"}]}):
            self.assertEqual(self.call("POST", "/api/chat", {**self.fields(), **patch})[0], 400)
        self.assertEqual(self.call("POST", "/api/chat", {**self.fields(), "conversation_id":"f"*32})[0], 404)
        self.assertEqual(self.call("GET", "/api/chat/"+"b"*32)[0], 404)
        self.assertEqual(self.repo.read_conversation(self.conversation)[1], [])

    def test_atomic_concurrent_replay_and_failure(self):
        fields = self.fields()
        with ThreadPoolExecutor(max_workers=4) as pool:
            results = list(pool.map(lambda _: self.fixture.submit(fields), range(8)))
        self.assertTrue(all(x == results[0] for x in results))
        self.assertEqual(len(self.repo.read_conversation(self.conversation)[1]), 2)
        with closing(sqlite3.connect(self.path)) as c, c:
            c.execute("""CREATE TRIGGER fail_chat BEFORE INSERT ON chat_results
                BEGIN SELECT RAISE(ABORT, 'synthetic transaction fault'); END""")
        self.assertEqual(self.call("POST", "/api/chat", self.fields("b"*32))[0], 503)
        self.assertEqual(len(self.repo.read_conversation(self.conversation)[1]), 2)
        self.assertEqual(self.call("GET", "/api/chat/"+"b"*32)[0], 404)

    def test_archived_and_deleted(self):
        self.fixture.submit(self.fields())
        self.data.patch_conversation(self.conversation, {"archived": True})
        self.assertEqual(self.call("POST", "/api/chat", self.fields("b"*32))[0], 409)
        self.repo.delete_conversation(self.conversation)
        self.assertEqual(self.call("GET", "/api/chat/"+"a"*32)[0], 404)

    def test_migration_v1_preserves_existing_history(self):
        # Recreate the exact changes from a real v1 workspace: v1 had messages,
        # but no receipt table. No history or project row may be lost.
        with closing(sqlite3.connect(self.path)) as c, c:
            c.execute("ALTER TABLE conversations DROP COLUMN tags_json")
            c.execute("ALTER TABLE conversations DROP COLUMN fork_source_id")
            c.execute("ALTER TABLE conversations DROP COLUMN fork_kind")
            c.execute("ALTER TABLE conversations DROP COLUMN fork_start")
            c.execute("ALTER TABLE conversations DROP COLUMN fork_count")
            c.execute("ALTER TABLE projects DROP COLUMN instructions")
            c.execute("ALTER TABLE projects DROP COLUMN preferred_model")
            c.execute("DROP TABLE prompt_templates")
            c.execute("DROP TABLE project_files")
            c.execute("DROP TABLE workspace_settings")
            c.execute("DROP TABLE chat_jobs")
            c.execute("DROP TABLE chat_results")
            c.execute("ALTER TABLE conversations DROP COLUMN summary_origin_json")
            c.execute("DROP TABLE project_notes")
            c.execute("ALTER TABLE messages DROP COLUMN completion_status")
            c.execute("ALTER TABLE messages DROP COLUMN knowledge_citation_json")
            c.execute("PRAGMA user_version=1")
            c.execute("INSERT INTO messages(conversation_id,role,content,created_at) VALUES (?,'user','existing','old')", (self.conversation,))
        migrated = SQLiteWorkspace(self.path)
        migrated.initialize()
        migrated.initialize()
        self.assertEqual(migrated.read_conversation(self.conversation)[1][0]["content"], "existing")
        WorkspaceFixtureChat(migrated).submit(self.fields())
        self.assertEqual(len(migrated.read_conversation(self.conversation)[1]), 3)
        with closing(sqlite3.connect(self.path)) as c:
            self.assertEqual(c.execute("PRAGMA user_version").fetchone()[0], SCHEMA_VERSION)


del _HttpHarness

if __name__ == "__main__":
    unittest.main()
