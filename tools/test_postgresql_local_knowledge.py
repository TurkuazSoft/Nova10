# Dosya Yolu: REPO_ROOT/tools/test_postgresql_local_knowledge.py
# Amac: PG native PDF yönetim capability ve aynı owner admission kontratı.
# Modul - Python Test | BURAK DEV STANDARD
import unittest,json
from unittest.mock import Mock,patch
from services.knowledge_owner import KnowledgeOwner
from repositories.postgresql_knowledge import PostgreSQLKnowledgeStore
from services.web_workspace_session import WorkspaceSession
from controllers.postgresql_workspace_controller import PostgreSQLWorkspaceController

class LocalKnowledgeTests(unittest.TestCase):
    def setUp(self):
        self.session=WorkspaceSession();self.session.start()
        self.admission=Mock()
        self.db=Mock(closed=False,autocommit=True)
        self.store=PostgreSQLKnowledgeStore(self.db,self.admission,role="nova10_knowledge")
        # This unit fixture is dependency-free, real check_binding/DB is
        # exercised separately by the signed native PostgreSQL acceptance.
        def check(binding):
            self.admission.current_owner(binding)
            return True
        patched=patch.object(self.store,"check_binding",side_effect=check)
        patched.start();self.addCleanup(patched.stop)
        self.owner=KnowledgeOwner(self.store,Mock(),self.session)
        token,proof=self.session.login(self.session.issue())
        self.h={"Host":"127.0.0.1:12345","Origin":"http://127.0.0.1:12345",
                "Cookie":"nova10_workspace_session="+token,"X-Nova10-CSRF":proof,
                "Content-Type":"application/json"}
        self.origin="http://127.0.0.1:12345"

    def make(self,owner):
        return PostgreSQLWorkspaceController(self.session,Mock(),RuntimeError,
                  backup=Mock(),local_admission=self.admission,knowledge_owner=owner)

    def test_only_exact_scoped_store_and_session(self):
        for owner in (KnowledgeOwner(Mock(),Mock(),self.session),
                      KnowledgeOwner(self.store,Mock(),WorkspaceSession()),
                      KnowledgeOwner(PostgreSQLKnowledgeStore(self.db,Mock(),role="nova10_knowledge"),
                                     Mock(),self.session)):
            with self.assertRaises(ValueError):self.make(owner)

    def test_capability_only_native_admitted_no_chat_lookup(self):
        c=self.make(self.owner)
        me=json.loads(c.handle("GET","/api/auth/me",self.h,b"",origin=self.origin).body)
        self.assertIn("knowledge.manage",me["permissions"])
        self.assertNotIn("knowledge.lookup",me["permissions"])
        self.assertNotIn("admin.panel.view",me["permissions"])
        self.assertTrue(c.knowledge_upload_admitted(self.h,self.origin))
        self.assertFalse(c.knowledge_upload_admitted({**self.h,"X-Nova10-CSRF":"bad"},self.origin))
        self.assertEqual(c.handle("GET","/api/knowledge/lookup/status",self.h,b"",origin=self.origin).status,403)
        self.admission.current_owner.side_effect=PermissionError()
        self.assertFalse(c.knowledge_upload_admitted(self.h,self.origin))
        self.assertEqual(c.handle("GET","/api/auth/me",self.h,b"",origin=self.origin).status,403)

    def test_packaged_selected_fixture_pin_before_http(self):
        from tools.postgresql_local_knowledge_qa import verify_packaged_selected_ocr,SELECTED_PDF_BYTES
        request=Mock()
        with self.assertRaisesRegex(RuntimeError,"^QA_PG_SELECTED_SOURCE_PIN$"):
            verify_packaged_selected_ocr("http://127.0.0.1:1",{},b"%PDF-",
                request,engine_sha="a"*64,renderer_sha="b"*64)
        with self.assertRaisesRegex(RuntimeError,"^QA_PG_SELECTED_SOURCE_PIN$"):
            verify_packaged_selected_ocr("http://127.0.0.1:1",{},b"x"*SELECTED_PDF_BYTES,
                request,engine_sha="a"*64,renderer_sha="b"*64)
        request.assert_not_called()

    def test_no_pdf_does_not_enable_upload(self):
        c=self.make(None)
        self.assertFalse(c.knowledge_upload_admitted(self.h,self.origin))
        me=json.loads(c.handle("GET","/api/auth/me",self.h,b"",origin=self.origin).body)
        self.assertNotIn("knowledge.manage",me["permissions"])

if __name__=="__main__":unittest.main()
