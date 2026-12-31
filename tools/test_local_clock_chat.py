# Dosya Yolu: REPO_ROOT/tools/test_local_clock_chat.py
# Amac: Modellerden bagimsiz, yetkilendirilmis ve kalici saat/konum sohbeti regresyonu
# Modul - Python Test
import json
import re
import sqlite3
import unittest
from contextlib import closing
from pathlib import Path
from unittest.mock import Mock
from repositories.sqlite_workspace import SQLiteWorkspace
from services.time_context import LOCAL_CLOCK_QUERIES, LOCAL_CONTEXT_MODEL, direct_clock_answer, is_local_clock_question
from services.workspace_backup import export_bundle,parse_bundle,_json
from tools import test_workspace_local_chat as harness

class ModelFreeClockTests(unittest.TestCase):
    selectable=True
    setUp=harness.LocalChatTests.setUp
    request=harness.LocalChatTests.request
    login=harness.LocalChatTests.login
    call=harness.LocalChatTests.call
    fields=harness.LocalChatTests.fields
    wait_result=harness.LocalChatTests.wait_result

    def clock_fields(self, key="a"*32, question="Saat kaç?"):
        return {**self.fields(key,question),"model":LOCAL_CONTEXT_MODEL}

    def test_no_model_no_implicit_provider_and_replay_restart_backup(self):
        self.chat._selection_guard=Mock(side_effect=RuntimeError("must not prepare engine"))
        f=self.clock_fields()
        self.assertEqual(self.call("GET","/api/models")[0],404)
        self.assertEqual(self.call("POST","/api/chat",f)[0],202)
        answer=self.wait_result(f["request_id"])
        self.assertEqual(answer["provider"],"local-time-context")
        self.assertIn("doğrulanamadı",answer["answer"])
        self.assertEqual(self.call("POST","/api/chat",f)[0],202)
        self.assertEqual(self.wait_result(f["request_id"]),answer)
        self.assertEqual(len(self.repo.read_conversation(self.cid)[1]),2)
        self.assertEqual(self.ollama.tag_reads,0)
        self.assertEqual(self.ollama.requests,[])
        self.chat._selection_guard.assert_not_called()
        reopened=SQLiteWorkspace(self.path);reopened.initialize()
        self.assertEqual(reopened.read_chat_job(f["request_id"])["answer_source"],"local-time-context")
        bundle=export_bundle(reopened.backup_snapshot())
        restored=SQLiteWorkspace(self.path.with_name("restored.db"));restored.initialize()
        restored.restore_backup(parse_bundle(bundle)[0])
        self.assertEqual(restored.read_chat_job(f["request_id"])["answer_source"],"local-time-context")

    def test_local_clock_signed_context_and_separate_places(self):
        from services.signed_time_session import SIGNED_SOURCE
        ctx={"configured":True,"source":SIGNED_SOURCE,"uncertainty_seconds":10,
             "user":{"location":"İstanbul","local_time":"2026-12-29T22:30:00+03:00","date_uncertain":False},
             "machine":{"location":"Frankfurt","local_time":"2026-12-29T20:30:00+01:00","date_uncertain":False}}
        context=Mock();context.context_for_turn.return_value=ctx
        self.chat._time_context=context
        for key,q,expected in [("a","Saat kaç?","22:30:00"),("b","Sunucuda saat kaç?","20:30:00"),
                               ("c","Neredeyim?","İstanbul"),("d","Sunucu nerede?","Frankfurt")]:
            f=self.clock_fields(key*32,q)
            self.assertEqual(self.call("POST","/api/chat",f)[0],202)
            result=self.wait_result(key*32)
            self.assertEqual(result["provider"],"local-time-context")
            self.assertIn(expected,result["answer"])
        self.assertEqual(context.context_for_turn.call_count,4)
        self.assertEqual(self.ollama.requests,[])
        self.assertEqual(self.ollama.tag_reads,0)

    def test_sentinel_only_exact_local_and_authenticated(self):
        f=self.clock_fields()
        self.assertEqual(self.request("POST","/api/chat",f,headers={"Origin":self.origin})[0],403)
        for variant in [
            self.clock_fields(question="Python saat kaç uygulaması yaz"),
            {**f,"mode":"Work"},{**f,"mode":"Reason"},
            {**f,"generation_options":{"temperature":0.1}},
            {**f,"file_refs":[]},{**f,"note_refs":[]},
            {**f,"file_refs":[{"id":"x"*32,"sha256":"b"*64}]}]:
            with self.subTest(variant=variant):
                self.assertEqual(self.call("POST","/api/chat",variant)[0],400)
        self.assertEqual(self.call("POST","/api/chat",self.fields())[0],403)
        self.assertEqual(self.repo.read_conversation(self.cid)[1],[])
        self.assertEqual(self.ollama.tag_reads,0)
        self.assertEqual(self.ollama.requests,[])

    def test_schema11_migration_and_backup_legacy_default(self):
        key="a"*32
        self.repo.reserve_chat_job(self.cid,key,"b"*64,"existing ordinary message")
        self.repo.finish_chat_job(key,"old model answer","2026-12-29T20:00:00Z")
        data=json.loads(export_bundle(self.repo.backup_snapshot()))
        for row in data["data"]["chat_jobs"]:del row["answer_source"]
        import hashlib
        for row in data["data"]["messages"]:del row["knowledge_citation_json"];del row["completion_status"]
        data["manifest"]["schema"]=11
        data["manifest"]["payload_sha256"]=hashlib.sha256(_json(data["data"])).hexdigest()
        rows,_,_=parse_bundle(_json(data))
        self.assertEqual(rows["chat_jobs"][0]["answer_source"],"ollama-local")
        with closing(sqlite3.connect(self.path)) as db,db:
            db.execute("ALTER TABLE chat_jobs DROP COLUMN answer_source")
            db.execute("ALTER TABLE messages DROP COLUMN completion_status")
            db.execute("ALTER TABLE messages DROP COLUMN knowledge_citation_json")
            db.execute("PRAGMA user_version=11")
        reopened=SQLiteWorkspace(self.path);reopened.initialize();reopened.initialize()
        self.assertEqual(reopened.read_chat_job(key)["answer_source"],"ollama-local")
        self.assertEqual(reopened.read_chat_job(key)["answer"],"old model answer")

    def test_frontend_inventory_matches_server_exact_queries(self):
        ts=(Path(__file__).resolve().parents[1]/"webui/src/localClock.ts").read_text("utf-8")
        match=re.search(r"LOCAL_CLOCK_QUERIES = (\[.*?\]) as const",ts,re.S)
        self.assertEqual(set(json.loads(match[1])),LOCAL_CLOCK_QUERIES)
        for query in LOCAL_CLOCK_QUERIES:
            self.assertTrue(is_local_clock_question(query+"?"))
            self.assertIsNotNone(direct_clock_answer(query,None))
        for query in ("  ŞİMDİ SAAT KAÇ?  ","Bugün ayın kaçı?","  WHAT TIME IS IT?!"):
            self.assertTrue(is_local_clock_question(query))
