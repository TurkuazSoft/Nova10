# Dosya Yolu: REPO_ROOT/tools/test_coding_run_plan.py
# Amac: Rust ile ayni snapshot kimligi; gercek kaynak revizyonu, pasif plan
import tempfile
import unittest
from pathlib import Path
from services.coding_run_plan import bind_snapshot,CodingRunPlans
from services.coding_bundle import canonical
from services.coding_workspace import CodingWorkspace
from services.web_workspace_data import WorkspaceData
from repositories.sqlite_workspace import SQLiteWorkspace
from repositories.workspace_repository import WorkspaceConflict

ID="a"*32
SHA="a"*64
OTHER="b"*64
VECTOR="f6a374e43f1dd94c933c58bb32cdce1dee18e10c1fe4b2bca5150eb6d9614486"


class CodingRunPlanTests(unittest.TestCase):
    def test_cross_language_golden_and_order(self):
        files={"src/main.py":"print(1)\n","data.txt":"example"}
        self.assertEqual(bind_snapshot(ID,ID,SHA,"src/main.py",SHA,SHA,files),VECTOR)
        self.assertEqual(bind_snapshot(ID,ID,SHA,"src/main.py",SHA,SHA,dict(reversed(list(files.items())))),VECTOR)
        self.assertNotEqual(bind_snapshot(ID,ID,SHA,"src/main.py",OTHER,SHA,files),VECTOR)

    def test_only_valid_python_entrypoint_and_known_path(self):
        for name in ("../main.py","main.txt","missing.py"):
            with self.assertRaises(ValueError):
                bind_snapshot(ID,ID,SHA,name,SHA,SHA,{"main.py":"pass","main.txt":"test"})
        with self.assertRaises(ValueError):
            bind_snapshot(ID,ID,SHA,"main.py",SHA,SHA,{"main.py":"pass","MAIN.PY":"pass"})

    def test_real_revision_plan_is_passive_and_changed_revision_rejected(self):
        with tempfile.TemporaryDirectory() as temp:
            root=Path(temp).resolve()
            repo=SQLiteWorkspace(root/"workspace.sqlite3")
            repo.initialize()
            cid=WorkspaceData(repo).create_conversation({"mode":"Ask"})["id"]
            workspace=CodingWorkspace(root,repo)
            source="raise RuntimeError('must not execute')\n"
            proposal=canonical({"files":[{"path":"main.py","source":source}]}).decode()
            fields={"proposal":proposal,"base_revision":None}
            preview=workspace.preview_bundle(cid,fields)
            saved=workspace.save_bundle(cid,{**fields,"preview_sha256":preview["preview_sha256"],"confirm":True})
            revision=saved["revision"]
            entry=workspace.list_bundles(cid)["revisions"][0]
            original=root/saved["relative_path"]
            before={p.relative_to(original):p.read_bytes() for p in original.rglob("*") if p.is_file()}
            plans=CodingRunPlans(workspace)
            plan=plans.prepare(cid,revision,entry["manifest_sha256"],"main.py",runtime_sha256=SHA,adapter_sha256=OTHER)
            self.assertFalse(plan["product_authority"])
            self.assertEqual(plan["execution"],"NOT_RUN")
            self.assertEqual(plan["run_plan_sha256"],bind_snapshot(cid,revision,entry["manifest_sha256"],"main.py",SHA,OTHER,{"main.py":source}))
            self.assertEqual(before,{p.relative_to(original):p.read_bytes() for p in original.rglob("*") if p.is_file()})
            with self.assertRaises(WorkspaceConflict):
                plans.prepare(cid,revision,OTHER,"main.py",runtime_sha256=SHA,adapter_sha256=OTHER)
            (original/"files/main.py").write_text("changed",encoding="utf-8")
            with self.assertRaises(WorkspaceConflict):
                plans.prepare(cid,revision,entry["manifest_sha256"],"main.py",runtime_sha256=SHA,adapter_sha256=OTHER)
