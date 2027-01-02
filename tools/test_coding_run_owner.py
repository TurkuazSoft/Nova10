# Dosya Yolu: REPO_ROOT/tools/test_coding_run_owner.py
# Amac: Gercek kayit revizyonu ve tek kullanimlik yerel operator onayi
import json
from pathlib import Path
import tempfile
import unittest
from unittest.mock import Mock

from repositories.sqlite_workspace import SQLiteWorkspace
from repositories.workspace_repository import WorkspaceConflict
from services.coding_run_owner import CodingRunOwner,InstalledCodingCandidate,parse_result
from services.coding_workspace import CodingWorkspace
from services.web_workspace_data import WorkspaceData


class CodingRunOwnerTests(unittest.TestCase):
    def setUp(self):
        temp=tempfile.TemporaryDirectory();self.addCleanup(temp.cleanup)
        self.root=Path(temp.name).resolve()
        repo=SQLiteWorkspace(self.root/"workspace.db");repo.initialize()
        self.cid=WorkspaceData(repo).create_conversation({"mode":"Ask"})["id"]
        self.workspace=CodingWorkspace(self.root,repo)
        self.source="print('owner source', 7**3)\n"
        fields={"proposal":json.dumps({"files":[{"path":"src/main.py","source":self.source}]}),"base_revision":None}
        preview=self.workspace.preview_bundle(self.cid,fields)
        saved=self.workspace.save_bundle(self.cid,{**fields,"preview_sha256":preview["preview_sha256"],"confirm":True})
        self.fields={"revision":saved["revision"],"manifest_sha256":saved["manifest_sha256"],"entrypoint":"src/main.py"}
        self.file=self.root/saved["relative_path"]/"files/src/main.py"
        self.bridge=Mock()
        self.bridge.status.return_value={"runtime_sha256":"a"*64,"adapter_sha256":"b"*64}
        self.bridge.run.return_value={"kind":"EXIT","exit_code":0,"stdout":"owner source 343\n","stderr":"","stdout_bytes":17,"stderr_bytes":0,"fuel":100}
        self.clock=Mock(return_value=100)
        self.owner=object();self.service=CodingRunOwner(self.workspace,self.bridge,clock=self.clock)

    @staticmethod
    def approval(preview):
        return {"confirmation_token":preview["confirmation_token"],"run_plan_sha256":preview["run_plan_sha256"],"confirm":True}

    def test_exact_owner_one_shot_and_unchanged(self):
        p=self.service.preview(self.owner,self.cid,self.fields)
        self.assertEqual(p["source"],self.source)
        self.bridge.run.assert_not_called()
        self.assertEqual(self.service.confirm(self.owner,self.cid,self.approval(p))["stdout"],"owner source 343\n")
        self.assertEqual(self.bridge.run.call_args.args[1],{"src/main.py":self.source})
        with self.assertRaises(WorkspaceConflict):self.service.confirm(self.owner,self.cid,self.approval(p))
        self.bridge.run.assert_called_once()
        self.assertEqual(self.file.read_bytes(),self.source.encode())

    def test_other_owner_or_expired_consumes_and_no_launch(self):
        for owner,clock in ((object(),100),(self.owner,220)):
            self.clock.return_value=100
            p=self.service.preview(self.owner,self.cid,self.fields)
            self.clock.return_value=clock
            with self.assertRaises(WorkspaceConflict):self.service.confirm(owner,self.cid,self.approval(p))
            with self.assertRaises(WorkspaceConflict):self.service.confirm(self.owner,self.cid,self.approval(p))
        self.bridge.run.assert_not_called()

    def test_tampering_after_preview_and_revocation(self):
        p=self.service.preview(self.owner,self.cid,self.fields)
        self.file.write_text("print(9)",encoding="utf-8")
        with self.assertRaises(WorkspaceConflict):self.service.confirm(self.owner,self.cid,self.approval(p))
        self.file.write_bytes(self.source.encode())
        p=self.service.preview(self.owner,self.cid,self.fields);self.service.revoke()
        with self.assertRaises(WorkspaceConflict):self.service.confirm(self.owner,self.cid,self.approval(p))
        self.bridge.run.assert_not_called()

    def test_native_frames_are_not_permission_or_commands(self):
        raw=b"NOVA10_WASI_REPORT_V1 kind=EXIT exit=1 fuel=2 stdout=0 stderr=3\nerr"
        self.assertEqual(parse_result(raw)["stderr"],"err")
        for bad in (raw+b"x",raw.replace(b"exit=1",b"exit=256"),raw.replace(b"stderr=3",b"stderr=9"),raw.replace(b"fuel=2",b"fuel=2000000000")):
            with self.assertRaises(WorkspaceConflict):parse_result(bad)


    def test_installed_app_requires_special_native_status(self):
        bridge=InstalledCodingCandidate(self.root)
        bridge._run=Mock(return_value=b"NOVA10_CODING_RUNTIME_VERIFIED manifest="+b"a"*64+b" inventory="+b"b"*64+b" adapter="+b"c"*64+b" files=779 execution_admitted=false distribution_ready=false\n")
        self.assertTrue(bridge.app_available())
        bridge._run.assert_called_once_with("--coding-app-status-qa",timeout=30)
        bridge._run.return_value=b"arbitrary stdout"
        self.assertFalse(bridge.app_available())
        bridge._run.side_effect=WorkspaceConflict("CODING_RUN_NATIVE_UNAVAILABLE")
        self.assertFalse(bridge.app_available())
