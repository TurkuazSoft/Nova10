# Dosya Yolu: REPO_ROOT/tools/test_windows_upgrade.py
# Amac: Final paket upgrade fixture ve kaynak pinleri
# Modul - Python Test
# Version: 0.1.0
# Aciklama: Sentetik SQLite kopya ve degisik artifact negatifleri; native kabul ayri
# Bagimli Oldugu Katman: Test | Repository
from contextlib import closing
from pathlib import Path
import shutil
import sqlite3
import tempfile
import unittest

from repositories.sqlite_workspace import SQLiteWorkspace
from services.web_workspace_data import WorkspaceData
from tools.verify_windows_upgrade import verify_preserved_rows
from tools.verify_windows_upgrade import verify_baseline, snapshot, OLD_ARTIFACT, OLD_OUTER_SHA, copy_verified_reuse, copy_closed_workspace, workspace_inventory, profile_root, closed_profile
from tools.windows_qa_package import sha_inventory


class CrossVersionTests(unittest.TestCase):
    def setUp(self):
        directory=tempfile.TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        self.root=Path(directory.name).resolve()

    def test_changed_baseline_rejected_before_extraction(self):
        archive=self.root/"changed.zip"
        archive.write_bytes(b"not authorized baseline bytes")
        work=self.root/"work"
        with self.assertRaisesRegex(RuntimeError,"QA_UPGRADE_BASELINE_OUTER"):
            verify_baseline(archive,work)
        self.assertFalse(work.exists())

    def test_schema4_copy_migration_preserves_records_and_old_snapshot(self):
        before=self.root/"old";before.mkdir()
        db=before/"workspace.sqlite3"
        repo=SQLiteWorkspace(db);repo.initialize()
        data=WorkspaceData(repo)
        project=data.create_project({"name":"Fixture"})
        conversation=data.create_conversation({"mode":"Ask","project_id":project["id"]})
        repo.reserve_chat_job(conversation["id"],"a"*32,"b"*64,"Old question")
        repo.finish_chat_job("a"*32,"Old response","now")
        data.patch_settings({"display_name":"Fixture"})
        # Fixture only. Native gate seeds true schema4 with actual older EXE.
        with closing(sqlite3.connect(db)) as c:
            c.execute("ALTER TABLE conversations DROP COLUMN tags_json")
            c.execute("ALTER TABLE conversations DROP COLUMN fork_source_id")
            c.execute("ALTER TABLE conversations DROP COLUMN fork_kind")
            c.execute("ALTER TABLE conversations DROP COLUMN fork_start")
            c.execute("ALTER TABLE conversations DROP COLUMN fork_count")
            c.execute("ALTER TABLE projects DROP COLUMN instructions")
            c.execute("ALTER TABLE projects DROP COLUMN preferred_model")
            c.execute("DROP TABLE prompt_templates")
            c.execute("DROP TABLE project_files")
            c.execute("ALTER TABLE workspace_settings DROP COLUMN assistant_prompt")
            c.execute("ALTER TABLE chat_jobs DROP COLUMN file_refs_json")
            c.execute("ALTER TABLE conversations DROP COLUMN summary_origin_json")
            c.execute("ALTER TABLE chat_jobs DROP COLUMN answer_source")
            c.execute("ALTER TABLE chat_jobs DROP COLUMN note_refs_json")
            c.execute("DROP TABLE project_notes")
            c.execute("ALTER TABLE messages DROP COLUMN completion_status")
            c.execute("ALTER TABLE messages DROP COLUMN knowledge_citation_json")
            c.execute("PRAGMA user_version=4")
            c.commit()
        rows=snapshot(db,4)
        original=sha_inventory(before)
        self.assertEqual(len(rows["projects"]),1)
        self.assertEqual(len(rows["conversations"]),1)
        target=self.root/"new";shutil.copytree(before,target)
        SQLiteWorkspace(target/db.name).initialize()
        new=snapshot(target/db.name,14)
        self.assertEqual(new["project_files"],[])
        self.assertEqual(new["prompt_templates"],[])
        self.assertEqual(new["project_notes"],[])
        expected={**rows,"messages":[(*r,"","") for r in rows["messages"]],"workspace_settings":[(*r,"") for r in rows["workspace_settings"]],"projects":[(*r,"","") for r in rows["projects"]],"conversations":[(*r,"[]",None,"",0,0,"") for r in rows["conversations"]],"chat_jobs":[(*r,"[]","[]","ollama-local") for r in rows["chat_jobs"]]}
        self.assertEqual({k:v for k,v in new.items() if k not in ("project_files","prompt_templates","project_notes")},expected)
        verify_preserved_rows(rows,new)
        with self.assertRaisesRegex(RuntimeError,"QA_UPGRADE_DATA_LOSS"):
            verify_preserved_rows(rows,{**new,"workspace_settings":[(*rows["workspace_settings"][0],"unexpected")]})
        self.assertEqual(sha_inventory(before),original)
        with self.assertRaisesRegex(RuntimeError,"QA_UPGRADE_SCHEMA"):
            snapshot(target/db.name,4)

    def test_verified_engine_copy_retains_source_and_refuses_existing_target(self):
        src=self.root/"engine";src.mkdir()
        for part,filename in (("runtime-v0.40.26","ollama.exe"),("models","tag")):
            (src/part).mkdir()
            (src/part/filename).write_bytes(b"fixture "+filename.encode())
        original=sha_inventory(src)
        dest=self.root/"old-copy"
        copies=copy_verified_reuse(src,dest,("runtime-v0.40.26","models"))
        self.assertEqual(len(copies),2)
        self.assertEqual(sha_inventory(dest),original)
        self.assertEqual(sha_inventory(src),original)
        with self.assertRaisesRegex(RuntimeError,"QA_UPGRADE_ENGINE_COPY_PATH"):
            copy_verified_reuse(src,dest,("runtime-v0.40.26","models"))
        self.assertEqual(sha_inventory(src),original)

    def test_workspace_copy_requires_closed_lock_and_never_clones_native_credentials(self):
        from unittest.mock import patch
        import subprocess
        import sys
        local=self.root/"profile";root=profile_root(local);root.mkdir(parents=True)
        lock=root/"runtime.lock"
        lock.touch()
        (root/"workspace").mkdir()
        (root/"workspace"/"workspace.sqlite3").write_bytes(b"fixture database")
        # Native credential/registry files are not part of workspace schema
        # migration and must never be copied to separate runtime identities.
        (root/"control-plane").mkdir()
        (root/"control-plane"/"control-plane.token").write_bytes(b"synthetic token")
        (root/"nova10_goal_registry.db").write_bytes(b"separate synthetic native state")
        code=("from pathlib import Path; import sys; "
              "from tools.runtime_instance_lock import hold_runtime_instance\n"
              "with hold_runtime_instance(Path(sys.argv[1])):\n"
              "    print('LOCKED',flush=True); sys.stdin.read()")
        child=subprocess.Popen([sys.executable,"-B","-c",code,str(root)],stdin=subprocess.PIPE,
                               stdout=subprocess.PIPE,stderr=subprocess.PIPE,text=True)
        try:
            self.assertEqual(child.stdout.readline().strip(),"LOCKED")
            with self.assertRaisesRegex(RuntimeError,"QA_UPGRADE_PROFILE_STILL_LOCKED"):
                with closed_profile(local,timeout=.01):
                    self.fail("active profile admitted")
        finally:
            child.stdin.close()
            try:child.wait(timeout=5)
            except subprocess.TimeoutExpired:
                child.kill();child.wait()
            child.stdout.close();child.stderr.close()
        self.assertEqual(child.returncode,0)
        from tools.windows_qa_package import digest
        def locked_digest(path):
            if path.parent.name!="workspace" or path.name!="workspace.sqlite3":
                raise PermissionError("simulated locked separate native state")
            return digest(path)
        with patch("tools.windows_qa_package.digest",side_effect=locked_digest):
            dest=self.root/"snapshot"
            inventory=copy_closed_workspace(local,dest)
            self.assertEqual(inventory,workspace_inventory(local))
            self.assertEqual(inventory,workspace_inventory(dest))
            self.assertFalse((profile_root(dest)/"runtime.lock").exists())
            self.assertFalse((profile_root(dest)/"control-plane").exists())
            self.assertFalse((profile_root(dest)/"nova10_goal_registry.db").exists())
            self.assertTrue((root/"control-plane"/"control-plane.token").is_file())
            (root/"workspace"/"workspace.sqlite3-wal").write_bytes(b"pending journal")
            with self.assertRaisesRegex(RuntimeError,"QA_UPGRADE_WORKSPACE_NOT_QUIESCENT"):
                copy_closed_workspace(local,self.root/"refused")
            self.assertFalse((self.root/"refused").exists())

    def test_pin_and_exact_read_only_workflow_contract(self):
        wf=(Path(__file__).resolve().parents[1]/".github/workflows/ci.yml").read_text()
        self.assertIn(f"/actions/artifacts/{OLD_ARTIFACT}/zip",wf)
        self.assertIn(OLD_OUTER_SHA,wf)
        self.assertIn("actions: read",wf)
        self.assertIn("--baseline-artifact",wf)
        self.assertNotIn("actions: write",wf)
        self.assertNotIn("contents: write",wf)
        self.assertNotIn("pull_request_target:",wf)


if __name__=="__main__":
    unittest.main()
