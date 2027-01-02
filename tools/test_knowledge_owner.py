# Dosya Yolu: REPO_ROOT/tools/test_knowledge_owner.py
# Amac: PDF yerel admin scope, async commit, logout/expiry/cancel tests.
# Modul - Python Test | BURAK DEV STANDARD
import hashlib
import json
from pathlib import Path
import tempfile
import threading
import struct
import zlib
import unittest

from repositories.sqlite_knowledge import SQLiteKnowledge
from services.knowledge_owner import KnowledgeOwner
from services.web_workspace_session import WorkspaceSession,SESSION_SECONDS
from tools.test_pdf_document_contract import SOURCE,SHA,fixture
from services.ocr_raster_contract import READY

from unittest.mock import Mock,patch

from controllers.postgresql_workspace_controller import PostgreSQLWorkspaceController
from controllers.web_workspace_controller import KNOWLEDGE_OCR_PREVIEW_PATH, KNOWLEDGE_PDF_OCR_PREVIEW_PATH
from repositories.postgresql_knowledge import PostgreSQLKnowledgeStore
from services.ocr_preview_contract import verify_png, verify_preview, OcrPreviewError, digest
from tools.verify_postgresql_ocr_preview import PNG,SOURCE_SHA,TEXT,FixedOcrBridge,verify_ocr_preview_http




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


class FixtureAdmission:
    """No database in this unit fixture; signed PG runner uses real enrollment."""
    def __init__(self):
        self.obs=self.expected=self.binding=None
        self.active=True;self.revision=0;self.expected_revision=None
    def observe(self,obs):self.obs=obs
    def set_b_active(self,active):self.active=active;self.revision+=1
    def bind(self,binding):
        self.binding=binding;self.expected=self.obs;self.expected_revision=self.revision
    def current_owner(self,binding):
        if (binding is not self.binding or self.expected != self.obs or not self.active
                or self.expected_revision!=self.revision):
            raise PermissionError("FIXTURE_SCOPE")
        return self.obs


class OcrPreviewContract(unittest.TestCase):
    def test_input_and_exact_receipt(self):
        selected=verify_png(PNG,SOURCE_SHA)
        self.assertEqual((selected.width,selected.height),(2000,850))
        valid={"schema":"nova10.ocr-preview.v1","source_sha256":SOURCE_SHA,
               "width":2000,"height":850,"engine_sha256":"a"*64,"text":TEXT}
        def verify(fields):
            return verify_preview(selected,json.dumps(fields,ensure_ascii=False).encode(),"a"*64)
        result=verify(valid)
        self.assertEqual(result["text_sha256"],digest(TEXT.encode()))
        self.assertEqual(result["text"],TEXT)
        self.assertFalse(result["verified"]);self.assertFalse(result["persisted"])
        for bad in ({"source_sha256":"b"*64},{"engine_sha256":"b"*64},{"width":True},
                    {"height":849},{"text":"\0"},{"text":"x"*8193},{"verified":True},
                    {"text":"\ud800"}):
            # ensure_ascii=True represents isolated surrogate safely on the wire.
            with self.assertRaises(OcrPreviewError):
                verify_preview(selected,json.dumps({**valid,**bad}).encode(),"a"*64)
        with self.assertRaises(OcrPreviewError):
            verify_preview(selected,b'{"schema":"a","schema":"b"}',"a"*64)
        for source in (PNG+b"X",PNG[:-1],PNG[:30]+b"\x00"+PNG[31:]):
            with self.assertRaises(OcrPreviewError):verify_png(source,digest(source))
        with self.assertRaises(OcrPreviewError):verify_png(PNG,"f"*64)

    def test_no_ordinary_sqlite_or_untrusted_bridge(self):
        session=WorkspaceSession()
        with self.assertRaises(ValueError):
            KnowledgeOwner(Mock(),Mock(),session,ocr_bridge=FixedOcrBridge())
        admission=FixtureAdmission()
        store=PostgreSQLKnowledgeStore(Mock(),admission,role="nova10_knowledge")
        with self.assertRaises(ValueError):
            KnowledgeOwner(store,Mock(),session,ocr_bridge=Mock(engine_sha256="not a pin"))

    def test_actual_pg_controller_http_fixture(self):
        admission=FixtureAdmission()
        store=PostgreSQLKnowledgeStore(Mock(),admission,role="nova10_knowledge")
        with patch.object(store,"check_binding",side_effect=lambda b:bool(admission.current_owner(b))):
            result=verify_ocr_preview_http(store,admission,admission.observe,"owner-a","owner-b",admission.set_b_active)
        self.assertEqual(result,{"knowledge_ocr_preview_http_synthetic":"PASS"})

    def test_natural_expiry_withholds_late_preview(self):
        admission=FixtureAdmission();admission.observe("owner")
        store=PostgreSQLKnowledgeStore(Mock(),admission,role="nova10_knowledge")
        clock=[0.0];session=WorkspaceSession(clock=lambda:clock[0]);session.start()
        token,proof=session.login(session.issue(bind=admission.bind))
        bridge=FixedOcrBridge();bridge.arm(blocked=True)
        owner=KnowledgeOwner(store,Mock(),session,ocr_bridge=bridge)
        with patch.object(store,"check_binding",side_effect=lambda b:bool(admission.current_owner(b))):
            try:
                session.run_bound_write(token,proof,lambda b:owner.start_ocr_preview(b,
                    {"source_sha256":SOURCE_SHA,"confirm":True},PNG))
                self.assertTrue(bridge.entered.wait(2))
                clock[0]=SESSION_SECONDS+1
                bridge.release.set();owner._thread.join(6)
                self.assertFalse(owner._thread.is_alive())
                self.assertFalse(bridge.allowed_after)
                with self.assertRaises(PermissionError):
                    session.run_bound(token,proof,owner.status)
                new_token,new_proof=session.login(session.issue(bind=admission.bind))
                self.assertIsNone(session.run_bound(new_token,new_proof,owner.status)["job"])
                self.assertNotIn("result",owner._job)
            finally:
                bridge.release.set();owner.stop()

    def test_unconfigured_bridge_denied_prebody_and_direct(self):
        admission=FixtureAdmission();admission.observe("owner")
        store=PostgreSQLKnowledgeStore(Mock(),admission,role="nova10_knowledge")
        session=WorkspaceSession();session.start()
        token,proof=session.login(session.issue(bind=admission.bind))
        owner=KnowledgeOwner(store,Mock(),session)
        controller=PostgreSQLWorkspaceController(session,Mock(),RuntimeError,backup=Mock(),
                                                  local_admission=admission,knowledge_owner=owner)
        origin="http://127.0.0.1:12345"
        h={"Origin":origin,"Host":"127.0.0.1:12345","Cookie":"nova10_workspace_session="+token,
           "X-Nova10-CSRF":proof,"Content-Type":"application/json"}
        with patch.object(store,"check_binding",return_value=True):
            me=json.loads(controller.handle("GET","/api/auth/me",h,b"",origin=origin).body)
            self.assertNotIn("knowledge.ocr.preview",me["permissions"])
            self.assertFalse(controller.knowledge_upload_admitted(h,origin,KNOWLEDGE_OCR_PREVIEW_PATH))
            self.assertEqual(controller.handle("POST",KNOWLEDGE_OCR_PREVIEW_PATH,h,b"{}",origin=origin).status,403)


def selected_fixture_png():
    def chunk(kind,data):
        body=kind+data
        return struct.pack(">I",len(data))+body+struct.pack(">I",zlib.crc32(body))
    return (b"\x89PNG\r\n\x1a\n"+chunk(b"IHDR",struct.pack(">IIBBBBB",1,1,8,2,0,0,0))
            +chunk(b"IDAT",zlib.compress(b"\x00\xff\xff\xff"))+chunk(b"IEND",b""))


SELECTED_PNG=selected_fixture_png()
SELECTED_SHA=digest(SELECTED_PNG)


class SelectedOcrBridge(FixedOcrBridge):
    def recognize(self,source,cancel,allowed):
        if source!=SELECTED_PNG or not allowed():
            raise ValueError("FIXTURE_OCR_BINDING")
        self.calls+=1;self.entered.set()
        if not self.release.wait(5):raise RuntimeError("fixture stalled")
        self.allowed_after=allowed()
        return json.dumps({"schema":"nova10.ocr-preview.v1","source_sha256":SELECTED_SHA,
                           "width":1,"height":1,"engine_sha256":self.engine_sha256,
                           "text":TEXT},ensure_ascii=False).encode()


class SelectedRasterBridge:
    """Fixed test transport; deliberately uncooperative after cancellation."""
    renderer_sha256="b"*64
    def __init__(self):
        self.entered=threading.Event()
        self.release=threading.Event()
        self.calls=0
        self.page_count=3
        self.png=SELECTED_PNG
        self.release.set()

    def rasterize(self,source,selection,cancel,allowed):
        if not (source==SOURCE and selection.source_sha256==SHA and selection.page==3 and allowed()):
            raise ValueError("FIXTURE_RASTER_BINDING")
        self.calls+=1
        self.entered.set()
        if not self.release.wait(5):raise RuntimeError("fixture stalled")
        header=READY.pack(b"N10P1",bytes.fromhex(SHA),3,self.page_count,1,1,200,
                          len(SELECTED_PNG),bytes.fromhex(SELECTED_SHA))
        return header,self.png


class SelectedPdfOcrOwnerTests(unittest.TestCase):
    def setUp(self):
        # Real disposable SQLite data for selection/revision tests, scoped
        # PostgreSQL admission mocked only here. Native and PG gates separate.
        tmp=tempfile.TemporaryDirectory();self.addCleanup(tmp.cleanup)
        self.repo=SQLiteKnowledge(Path(tmp.name)/"fixture.db");self.repo.initialize()
        self.collection="a"*32
        self.repo.create_collection(self.collection,"Scan")
        self.repo.add_document(self.collection,"scan.pdf",SOURCE,json.dumps(fixture()).encode())
        self.before=self.repo.export_document(self.collection,SHA)
        page=self.repo.preview_page(self.collection,SHA,3)
        self.fields={"collection":self.collection,"sha256":SHA,"page":3,
                     "expected_sha256":page["text_sha"],"expected_revision":0,"confirm":True}
        self.admission=FixtureAdmission();self.admission.observe("owner")
        self.store=PostgreSQLKnowledgeStore(Mock(),self.admission,role="nova10_knowledge")
        check=patch.object(self.store,"check_binding",side_effect=lambda b:bool(self.admission.current_owner(b)))
        bind=patch.object(self.store,"bind",side_effect=lambda b:self.repo if self.admission.current_owner(b) else None)
        check.start();bind.start();self.addCleanup(check.stop);self.addCleanup(bind.stop)
        self.session=WorkspaceSession();self.session.start()
        self.token,self.proof=self.session.login(self.session.issue(bind=self.admission.bind))
        self.raster=SelectedRasterBridge();self.ocr=SelectedOcrBridge();self.ocr.arm()
        self.owner=KnowledgeOwner(self.store,Mock(),self.session,ocr_bridge=self.ocr,raster_bridge=self.raster)
        self.addCleanup(self.finish)

    def write(self,fn):
        return self.session.run_bound_write(self.token,self.proof,fn)

    def start(self):
        return self.write(lambda b:self.owner.start_pdf_ocr_preview(b,self.fields))

    def status(self):
        return self.write(self.owner.status)["job"]

    def finish(self):
        self.raster.release.set();self.ocr.release.set()
        if self.owner._thread is not None:self.owner._thread.join(6)

    def test_selected_page_provenance_no_source_or_write(self):
        job=self.start();self.finish()
        result=self.status()["result"]
        self.assertEqual(job["operation"],"ocr_pdf_preview")
        self.assertEqual((result["source_sha256"],result["page"],result["page_count"]),(SHA,3,3))
        self.assertEqual(result["raster"]["sha256"],SELECTED_SHA)
        self.assertEqual(result["raster"]["renderer_sha256"],self.raster.renderer_sha256)
        self.assertEqual(result["text"],TEXT)
        self.assertEqual(result["text_revision"],0)
        self.assertFalse(result["verified"] or result["persisted"])
        self.assertNotIn("source",result)
        self.assertEqual(self.repo.export_document(self.collection,SHA),self.before)
        self.write(lambda b:self.owner.cancel(b,job["job_id"]))
        self.assertNotIn("result",self.status())

    def test_wrong_count_or_png_never_reaches_ocr(self):
        self.raster.page_count=2
        self.start();self.finish();self.assertEqual(self.status()["phase"],"failed")
        self.raster.page_count=3;self.raster.png=SELECTED_PNG+b"x"
        self.start();self.finish();self.assertEqual(self.status()["phase"],"failed")
        self.assertEqual(self.ocr.calls,0)

    def test_correction_during_render_or_after_completion_withholds_preview(self):
        self.raster.release.clear();self.start()
        self.assertTrue(self.raster.entered.wait(2))
        corrected=self.write(lambda b:self.owner.correct_page(b,{"collection":self.collection,
            "sha256":SHA,"page":3,"text":"OEM 123456789","expected_sha256":self.fields["expected_sha256"],"confirm":True}))
        self.finish()
        self.assertEqual(self.status()["phase"],"cancelled")
        self.assertEqual(self.ocr.calls,0)
        self.fields.update(expected_sha256=corrected["text_sha"],expected_revision=1)
        self.start();self.finish()
        self.assertEqual(self.status()["result"]["text_revision"],1)
        self.repo.correct_page(self.collection,SHA,3,"OEM 987654321",corrected["text_sha"])
        self.assertEqual(self.status()["phase"],"cancelled")
        self.assertNotIn("result",self.status())

    def test_revoke_mid_ocr_never_publishes(self):
        self.ocr.arm(blocked=True);self.start()
        self.assertTrue(self.ocr.entered.wait(2))
        self.admission.observe("other-owner")
        self.finish()
        with self.assertRaises(PermissionError):self.status()
        self.assertIsNone(self.owner._job)
        self.assertEqual(self.repo.export_document(self.collection,SHA),self.before)

    def test_selected_pdf_route_cancel_in_each_stage(self):
        origin="http://127.0.0.1:12345"
        h={"Origin":origin,"Host":"127.0.0.1:12345","Cookie":"nova10_workspace_session="+self.token,
           "X-Nova10-CSRF":self.proof,"Content-Type":"application/json"}
        controller=PostgreSQLWorkspaceController(self.session,Mock(),RuntimeError,backup=Mock(),
                                                  local_admission=self.admission,knowledge_owner=self.owner)
        def call(method,path,body=None,headers=h,code=200):
            result=controller.handle(method,path,headers,b"" if body is None else json.dumps(body).encode(),origin=origin)
            self.assertEqual(result.status,code)
            return json.loads(result.body)
        self.assertIn("knowledge.ocr.pdf_preview",call("GET","/api/auth/me")["permissions"])
        for stage in ("raster","ocr"):
            self.raster.entered.clear();self.raster.release.set();self.ocr.arm()
            current=self.raster if stage=="raster" else self.ocr
            current.release.clear()
            started=call("POST",KNOWLEDGE_PDF_OCR_PREVIEW_PATH,self.fields,code=202)
            self.assertTrue(current.entered.wait(2))
            self.assertTrue(call("POST","/api/knowledge/cancel",{"job_id":started["job_id"],"confirm":True})["cancelled"])
            self.finish()
            job=call("GET","/api/knowledge/status")["job"]
            self.assertEqual(job["phase"],"cancelled")
            self.assertNotIn("result",job)
        self.assertEqual(self.repo.export_document(self.collection,SHA),self.before)
        self.admission.observe("other")
        call("POST",KNOWLEDGE_PDF_OCR_PREVIEW_PATH,self.fields,code=403)

    def test_exact_fields_native_scope_and_text_page(self):
        for update in ({"confirm":False},{"page":True},{"expected_revision":False},
                       {"expected_sha256":"0"*64},{"page":1},{"path":"not-allowed"}):
            with self.subTest(update=update), self.assertRaises(ValueError):
                self.write(lambda b:self.owner.start_pdf_ocr_preview(b,{**self.fields,**update}))
        self.assertEqual(self.raster.calls,0)
        without=KnowledgeOwner(self.store,Mock(),self.session,ocr_bridge=self.ocr)
        with self.assertRaises(PermissionError):
            self.write(lambda b:without.start_pdf_ocr_preview(b,self.fields))
        with self.assertRaises(ValueError):
            KnowledgeOwner(self.store,Mock(),self.session,raster_bridge=self.raster)

if __name__=="__main__":
    unittest.main()
