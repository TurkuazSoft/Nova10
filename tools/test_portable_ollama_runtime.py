# Dosya Yolu: REPO_ROOT/tools/test_portable_ollama_runtime.py
# Amac: Portable Ollama hazirlik ve WebUI yetki siniri
# Modul - Python Test
# Version: 0.1.0
# Aciklama: Izole sentetik kurulum ve HTTP; Windows native ayri
# Bagimli Oldugu Katman: Tool | Service | Controller | Test

import json
from pathlib import Path
import tempfile
import time
import unittest
from types import SimpleNamespace
from unittest.mock import Mock
from threading import Event

from controllers.web_workspace_controller import WebWorkspaceController
from repositories.sqlite_workspace import SQLiteWorkspace
from services.portable_ollama_runtime import PortableOllamaRuntime
from services.web_workspace_chat import WorkspaceLocalChat
from services.web_workspace_data import WorkspaceData
from services.web_workspace_ollama import LocalModelError
from services.web_workspace_session import WorkspaceSession
from tools.control_plane_http_server import ControlPlaneHttpServer
from tools.test_web_workspace import HttpTests as _Harness
from tools.test_workspace_local_chat import synthetic_server, MODEL


class RuntimeTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.root = Path(self.tmp.name).resolve()
        self.base = self.root / "runtime" / "ollama"
        self.base.mkdir(parents=True)
        exe = self.base / "ollama.exe"
        exe.write_bytes(b"test fixture, never executed")
        self.installer = Mock(base=self.base, asset=SimpleNamespace(version="0.0.0", size=123))
        self.installer.prepare.return_value = exe
        self.proc = Mock()
        self.proc.alive.return_value = True
        self.proc.owns_listener.return_value = True
        self.factory = Mock(return_value=self.proc)
        self.free = Mock(return_value=True)
        self.version = Mock(return_value="0.0.0")
        self.runtime = PortableOllamaRuntime(self.root, installer=self.installer,
            process_factory=self.factory, port_free=self.free, version_probe=self.version,
            env_factory=lambda *a: {}, startup_timeout=1)
        self.addCleanup(self.runtime.stop)

    def wait_phase(self, expected):
        until = time.monotonic()+4
        while time.monotonic()<until:
            result = self.runtime.status()
            if result["phase"] in ("ready","failed","stopped"):
                self.assertEqual(result["phase"],expected)
                return result
            time.sleep(.01)
        self.fail("prepare timeout")

    def test_explicit_start_only_and_reuse(self):
        self.assertEqual(self.runtime.status()["phase"],"idle")
        self.installer.prepare.assert_not_called()
        with self.assertRaises(LocalModelError):
            self.runtime.require_ready()
        self.runtime.prepare()
        self.assertEqual(self.wait_phase("ready")["version"],"0.0.0")
        self.runtime.require_ready()
        self.assertEqual(self.runtime.prepare()["phase"],"ready")
        self.installer.prepare.assert_called_once()
        self.factory.assert_called_once()
        self.assertTrue((self.base/"models").is_dir())
        self.runtime.stop()
        self.proc.close.assert_called_once()
        with self.assertRaises(LocalModelError):
            self.runtime.require_ready()

    def test_busy_port_never_downloads_or_stops_unrelated_listener(self):
        self.free.return_value = False
        self.runtime.prepare()
        self.assertEqual(self.wait_phase("failed")["error"],"OLLAMA_PORT_IN_USE")
        self.installer.prepare.assert_not_called()
        self.factory.assert_not_called()
        self.proc.close.assert_not_called()

    def test_version_mismatch_and_process_lost_fail_closed(self):
        self.version.return_value="wrong"
        self.runtime.prepare()
        self.assertEqual(self.wait_phase("failed")["error"],"OLLAMA_VERSION_MISMATCH")
        self.proc.close.assert_called_once()
        with self.assertRaises(LocalModelError):
            self.runtime.require_ready()
        self.version.return_value="0.0.0"
        self.runtime.prepare()
        self.wait_phase("ready")
        self.proc.owns_listener.return_value=False
        with self.assertRaises(LocalModelError):
            self.runtime.require_ready()
        self.assertEqual(self.runtime.status()["error"],"OLLAMA_PROCESS_LOST")

    def test_one_prepare_and_cancelled_during_download(self):
        started, release = Event(),Event()
        def install(_progress, cancel):
            started.set()
            self.assertTrue(cancel.wait(3))
            release.set()
            from tools.portable_ollama import PortableOllamaError
            raise PortableOllamaError("OLLAMA_PREPARE_CANCELLED")
        self.installer.prepare.side_effect=install
        self.runtime.prepare()
        self.assertTrue(started.wait(1))
        self.runtime.prepare()
        self.installer.prepare.assert_called_once()
        self.runtime.stop()
        self.assertTrue(release.wait(1))
        self.factory.assert_not_called()


class PortableRuntimeHttpTests(unittest.TestCase):
    request = _Harness.request
    login = _Harness.login

    def setUp(self):
        self.tmp=tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.repo=SQLiteWorkspace(Path(self.tmp.name)/"workspace.db")
        self.repo.initialize()
        data=WorkspaceData(self.repo)
        self.cid=data.create_conversation({"mode":"Auto"})["id"]
        port_fixture=synthetic_server()
        self.ollama,port=port_fixture.__enter__()
        self.addCleanup(port_fixture.__exit__,None,None,None)
        self.engine=Mock()
        self.engine.status.return_value={"phase":"idle","total":0,"done":0}
        self.engine.prepare.return_value={"phase":"checking"}
        self.engine.require_ready.side_effect=LocalModelError("PORTABLE_OLLAMA_NOT_READY")
        chat=WorkspaceLocalChat(self.repo,None,selection_port=port,
                                selection_guard=self.engine.require_ready)
        native=Mock()
        native.handle.return_value=SimpleNamespace(status_code=401,body={"ok":False},request_id="fixture")
        self.server=ControlPlaneHttpServer(native,"127.0.0.1",0,2,1024,web_workspace=
            WebWorkspaceController(WorkspaceSession(),{},data,local_chat=chat,portable_runtime=self.engine))
        self.host,self.port=self.server.start()
        self.addCleanup(self.server.stop)
        self.origin,self.code=self.server.issue_workspace_pairing()
        self.origin=self.origin.rstrip("/")
        self.cookie=self.login()

    def call(self,method,path,body=None):
        status,_,result=self.request(method,path,body,{"Cookie":self.cookie,"X-Nova10-CSRF":self.proof,"Origin":self.origin})
        return status,json.loads(result)

    def test_pairing_prepare_only_explicit_and_selection_guard(self):
        self.assertIn("models.portable",self.call("GET","/api/auth/me")[1]["permissions"])
        self.assertEqual(self.call("GET","/api/models/local/portable")[1]["runtime"]["phase"],"idle")
        self.engine.prepare.assert_not_called()
        self.assertEqual(self.request("POST","/api/models/local/prepare",{"confirm":True},
                                      {"Cookie":self.cookie,"Origin":self.origin})[0],403)
        self.assertEqual(self.call("POST","/api/models/local/prepare",{"confirm":False})[0],400)
        self.assertEqual(self.call("POST","/api/models/local/prepare",{"confirm":True,"path":"untrusted"})[0],400)
        self.engine.prepare.assert_not_called()
        self.assertEqual(self.call("POST","/api/models/local/list",{})[1]["error"],"PORTABLE_OLLAMA_NOT_READY")
        self.assertEqual(self.ollama.tag_reads,0)
        self.assertEqual(self.call("POST","/api/models/local/prepare",{"confirm":True})[0],202)
        self.engine.prepare.assert_called_once()
        self.engine.require_ready.side_effect=None
        self.assertEqual(self.call("POST","/api/models/local/list",{})[1]["models"],[{"name":MODEL}])
        self.assertEqual(self.call("POST","/api/models/local/activate",{"model":MODEL,"confirm":True})[0],200)
        self.engine.require_ready.side_effect=LocalModelError("PORTABLE_OLLAMA_NOT_READY")
        fields={"model":MODEL,"mode":"Ask","conversation_id":self.cid,"request_id":"a"*32,
                "messages":[{"role":"user","content":"Test"}]}
        self.assertEqual(self.call("POST","/api/chat",fields)[1]["error"],"PORTABLE_OLLAMA_NOT_READY")
        self.assertEqual(self.ollama.requests,[])


del _Harness

if __name__=="__main__":
    unittest.main()
