# Dosya Yolu: REPO_ROOT/tools/test_postgresql_local_model.py
# Amac: PG sahibine bağlı portable model hazırlama ve seçim kontratı.
# Modul - Python Test | BURAK DEV STANDARD
import json
import unittest
from unittest.mock import Mock,patch

from controllers.postgresql_workspace_controller import PostgreSQLWorkspaceController
from services.web_workspace_chat import WorkspaceLocalChat
from services.web_workspace_session import WorkspaceSession

MODEL="qa-local:latest"


class LocalModelPgTests(unittest.TestCase):
    def test_selectable_pg_requires_fixed_port_and_owned_guard(self):
        for kwargs in ({},{"selection_guard":Mock(),"selection_port":1234}):
            with self.assertRaises(ValueError):
                WorkspaceLocalChat(None,None,job_port=Mock(),**kwargs)

    def test_activation_recovery_only_for_confirmed_binding(self):
        guard=Mock()
        jobs=Mock()
        chat=WorkspaceLocalChat(None,None,job_port=jobs,selection_guard=guard)
        binding=object()
        fake=Mock()
        fake.inventory.return_value={MODEL:"a"*64}
        fake.model=MODEL
        fake.reason_supported.return_value=False
        fake.work_supported.return_value=False
        with patch("services.web_workspace_chat.LocalOllamaProvider",return_value=fake):
            with self.assertRaises(PermissionError):
                chat.activate(binding,{"model":MODEL,"confirm":True})
            self.assertEqual(chat.list_installed(binding),[{"name":MODEL}])
            self.assertEqual(chat.models(binding),[])
            with self.assertRaises(PermissionError):
                chat.activate(object(),{"model":MODEL,"confirm":True})
            jobs.recover_bound.assert_not_called()
            chat.activate(binding,{"model":MODEL,"confirm":True})
            jobs.recover_bound.assert_called_once_with(binding)
            self.assertEqual(chat.models(binding)[0]["name"],MODEL)
            self.assertEqual(chat.models(object()),[])

    def test_model_routes_bound_catalog_only_no_import_or_admin(self):
        session=WorkspaceSession();session.start()
        admission=Mock()
        runtime=Mock()
        chat=Mock(selectable=True)
        chat.models.return_value=[]
        chat.busy.return_value=False
        runtime.prepare.return_value={"phase":"checking"}
        c=PostgreSQLWorkspaceController(session,Mock(),RuntimeError,backup=Mock(),
            local_admission=admission,local_chat=chat,portable_runtime=runtime)
        token,proof=session.login(session.issue())
        hdr={"Host":"127.0.0.1:12345","Origin":"http://127.0.0.1:12345",
             "Cookie":"nova10_workspace_session="+token,"X-Nova10-CSRF":proof,
             "Content-Type":"application/json"}
        def call(method,path,fields=None,headers=hdr):
            return c.handle(method,path,headers,b"" if fields is None else json.dumps(fields).encode(),
                            origin="http://127.0.0.1:12345")
        me=json.loads(call("GET","/api/auth/me").body)
        self.assertIn("models.select",me["permissions"])
        self.assertIn("models.acquire",me["permissions"])
        self.assertIn("models.catalog_pull_only",me["permissions"])
        self.assertNotIn("admin.panel.view",me["permissions"])
        self.assertEqual(call("POST","/api/models/pulls",{}).status,400)
        self.assertEqual(call("POST","/api/models/import/inspect",{"path":"C:/","confirm":True}).status,404)
        self.assertEqual(call("POST","/api/models/local/prepare",{"confirm":True},
                         {**hdr,"X-Nova10-CSRF":"bad"}).status,403)
        runtime.prepare.assert_not_called()
        self.assertEqual(call("POST","/api/models/local/prepare",{"confirm":True}).status,202)
        admission.current_owner.side_effect=PermissionError()
        self.assertEqual(call("POST","/api/models/local/list",{}).status,403)
        chat.list_installed.assert_not_called()

if __name__=="__main__":unittest.main()
