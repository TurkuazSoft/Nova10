# Dosya Yolu: REPO_ROOT/tools/test_knowledge_owner.py
# Amac: PDF yerel admin scope, async commit, logout/expiry/cancel tests.
# Modul - Python Test | BURAK DEV STANDARD
import hashlib
import json
from pathlib import Path
import tempfile
import threading
import unittest

from repositories.sqlite_knowledge import SQLiteKnowledge
from services.knowledge_owner import KnowledgeOwner
from services.web_workspace_session import WorkspaceSession,SESSION_SECONDS
from tools.test_pdf_document_contract import SOURCE,fixture


class FixtureBridge:
    def __init__(self,block=False):
        self.entered=threading.Event()
        self.release=threading.Event()
        self.calls=0
        if not block:self.release.set()

    def extract(self,source,cancel,allowed):
        self.calls+=1
        self.entered.set()
        if not self.release.wait(5):raise RuntimeError("fixture stalled")
        # Deliberately return even after revocation: the final commit guard
        # must reject it rather than relying only on cooperative cancellation.
        return json.dumps(fixture()).encode()


class KnowledgeOwnerTests(unittest.TestCase):
    def setUp(self):
        self.tmp=tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.repo=SQLiteKnowledge(Path(self.tmp.name)/"knowledge.db")
        self.repo.initialize()
        self.now=0
        self.session=WorkspaceSession(clock=lambda:self.now)
        self.session.start()
        self.token,self.csrf=self.session.login(self.session.issue())
        self.binding=self.session.current_binding()
        self.bridge=FixtureBridge(block=True)
        self.owner=KnowledgeOwner(self.repo,self.bridge,self.session)
        self.addCleanup(self.finish)
        self.collection=self.write(lambda b:self.owner.create_collection(b,{"label":"Parts","confirm":True}))["id"]
        self.fields={"collection":self.collection,"name":"catalog.pdf",
                     "source_sha256":hashlib.sha256(SOURCE).hexdigest(),"confirm":True}

    def finish(self):
        self.bridge.release.set()
        if self.owner._thread is not None:self.owner._thread.join(6)

    def write(self,operation):
        return self.session.run_bound_write(self.token,self.csrf,operation)

    def start(self):
        job=self.write(lambda b:self.owner.start(b,self.fields,SOURCE))
        self.assertTrue(self.bridge.entered.wait(2))
        return job

    def test_commit_bound_source_and_dedup(self):
        job=self.start()
        self.bridge.release.set();self.owner._thread.join(6)
        status=self.write(self.owner.status)["job"]
        self.assertEqual(status["job_id"],job["job_id"])
        self.assertEqual(status["phase"],"completed")
        self.assertEqual(status["result"]["text_pages"],2)
        self.assertEqual(self.repo.search(self.collection,"9807289880")[0]["page"],1)
        status["result"]["name"]="fake"
        self.assertEqual(self.write(self.owner.status)["job"]["result"]["name"],"catalog.pdf")
        self.write(lambda b:self.owner.start(b,self.fields,SOURCE))
        self.owner._thread.join(6)
        self.assertTrue(self.write(self.owner.status)["job"]["result"]["deduplicated"])
        self.assertEqual(len(self.repo.list_documents(self.collection)),1)

    def test_logout_wins_before_final_commit(self):
        self.start()
        self.assertTrue(self.session.logout(self.token,self.csrf,revoke=self.owner.revoke))
        self.bridge.release.set();self.owner._thread.join(6)
        self.assertEqual(self.repo.list_documents(self.collection),())
        new=self.session.login(self.session.issue())
        self.assertIsNone(self.session.run_bound(new[0],new[1],self.owner.status)["job"])
        with self.assertRaises(PermissionError):
            self.session.run_current_binding_write(self.binding,lambda b:None)

    def test_expired_binding_refuses_late_commit(self):
        self.start()
        self.now=SESSION_SECONDS+1
        self.bridge.release.set();self.owner._thread.join(6)
        self.assertEqual(self.repo.list_documents(self.collection),())
        self.assertIsNone(self.session.current_binding())

    def test_cancel_after_admission_prevents_commit(self):
        job=self.start()
        self.assertTrue(self.write(lambda b:self.owner.cancel(b,job["job_id"]))["cancelled"])
        self.bridge.release.set();self.owner._thread.join(6)
        self.assertEqual(self.write(self.owner.status)["job"]["phase"],"cancelled")
        self.assertEqual(self.repo.list_documents(self.collection),())

    def test_restore_revocation_blocks_late_commit(self):
        source_collection=self.write(lambda b:self.owner.create_collection(b,{"label":"Original","confirm":True}))["id"]
        original=self.repo.add_document(source_collection,"catalog.pdf",SOURCE,json.dumps(fixture()).encode())
        sha=original["sha256"]
        wire=self.repo.export_document(source_collection,sha)
        fields={"collection":self.collection,"backup_sha256":hashlib.sha256(wire).hexdigest(),"confirm":True}
        self.write(lambda b:self.owner.start_restore(b,fields,wire))
        self.assertTrue(self.bridge.entered.wait(2))
        self.assertTrue(self.session.logout(self.token,self.csrf,revoke=self.owner.revoke))
        self.bridge.release.set();self.owner._thread.join(6)
        self.assertEqual(self.repo.list_documents(self.collection),())
        self.assertEqual(self.repo.export_document(source_collection,sha),wire)

    def test_busy_invalid_source_and_confirm_denied(self):
        for update in ({"confirm":False},{"source_sha256":"0"*64},{"collection":"0"*32}):
            with self.assertRaises(ValueError):
                self.write(lambda b:self.owner.start(b,{**self.fields,**update},SOURCE))
        self.assertEqual(self.bridge.calls,0)
        self.start()
        with self.assertRaisesRegex(PermissionError,"BUSY"):
            self.write(lambda b:self.owner.start(b,self.fields,SOURCE))
        self.assertEqual(self.bridge.calls,1)


if __name__=="__main__":
    unittest.main()
