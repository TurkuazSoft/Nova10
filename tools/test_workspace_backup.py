# Dosya Yolu: REPO_ROOT/tools/test_workspace_backup.py
# Amac: Mantiksal yedek, scope, staging, transaction ve restart.
# Modul - Python Test | Version: 0.1.0
import hashlib
import json
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch
import sqlite3

from repositories.sqlite_workspace import SQLiteWorkspace
from repositories.workspace_repository import WorkspaceConflict
from services.workspace_backup import export_bundle, parse_bundle, _json
from services.work_draft import canonical_draft
from tools.test_workspace_data import WorkspaceDataTests as Harness

def source_fixture(path):
    src=SQLiteWorkspace(path)
    src.initialize()
    data={"id":"p"*32,"name":"QA Türkçe","updated_at":"2026-12-29T07:00:00Z"}
    src.create_project(data)
    src.create_conversation({"id":"c"*32,"mode":"Ask","project_id":data["id"],"title":"Sohbet","updated_at":data["updated_at"]})
    src.record_fixture_turn("c"*32,"r"*32,"f"*64,"fixture user",lambda h,q:"fixture answer",data["updated_at"])
    src.create_conversation({"id":"w"*32,"mode":"Work","project_id":data["id"],"title":"Taslak","updated_at":data["updated_at"]})
    src.reserve_chat_job("w"*32,"j"*32,"a"*64,"work prompt",requested_mode="Work")
    src.finish_chat_job("j"*32,canonical_draft(json.dumps({"objective":"QA","steps":[{"action":"read","proposed_capability":"none"}],"prerequisites":[]})),data["updated_at"])
    src.reserve_chat_job("w"*32,"k"*32,"b"*64,"failed prompt",requested_mode="Work")
    src.fail_chat_job("k"*32,"JOB_INTERRUPTED")
    src.create_file("x"*32,data["id"],"örnek.txt",("çığış\n"+"x"*20000).encode(),data["updated_at"])
    src.patch_settings({"display_name":"QA"})
    src.patch_settings({"assistant_prompt":"Kısa Türkçe cevap."})
    src.patch_project(data["id"],{"instructions":"Project preferences","preferred_model":"qwen3:1.7b"})
    src.save_template("t"*32,"Özetle","ozet","Özetle.",data["updated_at"],create=True)
    return src

class WorkspaceBackupTests(unittest.TestCase):
    setUp=Harness.setUp
    request=Harness.request
    login=Harness.login
    call=Harness.call

    def headers(self):
        return {"Cookie":self.cookie,"Origin":self.origin,"X-Nova10-CSRF":self.proof,"Content-Type":"application/json"}

    def upload(self,action,raw,receipt=None,headers=None):
        h=self.headers() if headers is None else dict(headers)
        if receipt is not None:
            h["X-Nova10-Backup-Receipt"]=receipt
        status,_,body=self.request("POST","/api/workspace/backup/"+action,raw,h)
        return status,json.loads(body)

    def sample(self):
        return source_fixture(self.path.with_name("source.db"))

    def test_exact_export_staging_restore_reopen_and_data_isolation(self):
        src=self.sample();before=self.repo.backup_snapshot()
        raw=export_bundle(src.backup_snapshot())
        status,info=self.upload("inspect",raw)
        self.assertEqual(status,200);self.assertTrue(info["restore_ready"])
        self.assertEqual(info["sha256"],hashlib.sha256(raw).hexdigest())
        self.assertEqual(info["counts"]["messages"],4)
        self.assertEqual(self.repo.backup_snapshot(),before)
        self.assertEqual(self.upload("restore",raw,info["receipt"])[0],200)
        reopened=SQLiteWorkspace(self.path);reopened.initialize()
        self.assertEqual(reopened.backup_snapshot(),src.backup_snapshot())
        status,_,actual=self.request("GET","/api/workspace/backup/export",headers=self.headers())
        self.assertEqual(status,200);self.assertEqual(actual,raw)
        self.assertEqual(self.upload("restore",raw,info["receipt"])[0],409)
        status,info=self.upload("inspect",raw);self.assertEqual(status,200);self.assertFalse(info["restore_ready"])
        self.assertIsNone(info["receipt"])
        self.assertEqual(self.repo.backup_snapshot(),src.backup_snapshot())

    def test_cookie_origin_and_session_bound_receipt(self):
        raw=export_bundle(self.sample().backup_snapshot())
        self.assertEqual(self.request("GET","/api/workspace/backup/export",headers={"Cookie":self.cookie})[0],403)
        self.assertEqual(self.upload("inspect",raw,headers={"Cookie":self.cookie,"Origin":self.origin,"Content-Type":"application/json"})[0],403)
        self.assertEqual(self.upload("inspect",raw,headers={**self.headers(),"Origin":"http://wrong.test"})[0],403)
        self.assertEqual(self.upload("restore",raw)[0],409)
        preview=self.upload("inspect",raw)[1]
        self.assertEqual(self.call("POST","/api/auth/logout",b"")[0],200)
        self.origin,self.code=self.server.issue_workspace_pairing();self.origin=self.origin.rstrip("/")
        self.cookie=self.login()
        self.assertEqual(self.upload("restore",raw,preview["receipt"])[0],409)
        self.assertEqual(self.repo.list_projects(),[])

    def test_changed_bytes_and_expired_receipt(self):
        raw=export_bundle(self.sample().backup_snapshot())
        preview=self.upload("inspect",raw)[1]
        # Same payload, different exact bytes: cannot use old preview token.
        self.assertEqual(self.upload("restore",raw+b" ",preview["receipt"])[0],409)
        self.assertEqual(self.upload("restore",raw,preview["receipt"])[0],409)
        preview=self.upload("inspect",raw)[1]
        with patch("controllers.web_workspace_controller.time.monotonic",return_value=1e20):
            # Workspace session has its original bound clock; only preview expiry moves.
            self.assertEqual(self.upload("restore",raw,preview["receipt"])[0],409)
        self.assertEqual(self.repo.list_projects(),[])

    def test_dry_run_target_race_and_changed_preferences(self):
        raw=export_bundle(self.sample().backup_snapshot())
        preview=self.upload("inspect",raw)[1]
        self.repo.create_project({"id":"z"*32,"name":"Existing","updated_at":"now"})
        before=self.repo.backup_snapshot()
        self.assertEqual(self.upload("restore",raw,preview["receipt"])[0],409)
        self.assertEqual(self.repo.backup_snapshot(),before)
        self.repo.delete_project("z"*32)
        self.repo.patch_settings({"ui_scale":125})
        self.assertFalse(self.upload("inspect",raw)[1]["restore_ready"])
        self.assertEqual(self.repo.read_settings()["ui_scale"],125)

    def test_untrusted_schema_checksum_relationship_and_file_validation(self):
        original=export_bundle(self.sample().backup_snapshot())
        variants=[]
        def mutate(fn,*,rehash=True):
            data=json.loads(original);fn(data)
            if rehash:
                data["manifest"]["payload_sha256"]=hashlib.sha256(_json(data["data"])).hexdigest()
            variants.append(_json(data))
        mutate(lambda d:d["manifest"].update(schema=15))
        mutate(lambda d:d["manifest"].update(version=True))
        mutate(lambda d:d["data"]["projects"][0].update(name="Changed"),rehash=False)
        mutate(lambda d:d["data"]["projects"][0].update(sql="DROP TABLE projects"))
        mutate(lambda d:d["data"]["conversations"][0].update(project_id="z"*32))
        mutate(lambda d:d["data"]["chat_jobs"][0].update(answer_id=2))
        mutate(lambda d:d["data"]["chat_jobs"][0].update(status="running",question="Injected"))
        mutate(lambda d:d["data"]["project_files"][0].update(name="../escape.txt"))
        mutate(lambda d:d["data"]["project_files"][0].update(content="YQ=="))
        mutate(lambda d:d["data"]["workspace_settings"][0].update(default_model="remote:latest"))
        mutate(lambda d:d["data"]["workspace_settings"][0].update(assistant_prompt="ş"*1025))
        mutate(lambda d:d["data"]["prompt_templates"][0].update(shortcut="../bad"))
        mutate(lambda d:d["data"]["prompt_templates"].append(dict(d["data"]["prompt_templates"][0],id="z"*32)))
        mutate(lambda d:d["data"]["projects"][0].update(preferred_model="https://example.invalid"))
        mutate(lambda d:d["data"]["projects"][0].update(instructions="ş"*1025))
        mutate(lambda d:d["manifest"].update(schema=5))
        mutate(lambda d:d["manifest"]["counts"].update(projects=True))
        variants += [b'{"manifest":{},"manifest":{},"data":{}}',b"SQLite format 3\x00",b'{"x":NaN}']
        for raw in variants:
            with self.subTest(raw=raw[:50]):
                self.assertEqual(self.upload("inspect",raw)[0],400)
        self.assertEqual(self.repo.list_projects(),[])

    def test_schema5_backup_defaults_prompt_without_rewriting_source(self):
        bundle=json.loads(export_bundle(self.sample().backup_snapshot()))
        for row in bundle["data"]["messages"]:del row["knowledge_citation_json"];del row["completion_status"]
        bundle["manifest"]["schema"]=5
        for row in bundle["data"]["conversations"]: del row["summary_origin_json"]
        for row in bundle["data"]["chat_jobs"]: del row["answer_source"]
        for row in bundle["data"]["chat_jobs"]: del row["note_refs_json"]
        del bundle["data"]["project_notes"]
        del bundle["manifest"]["counts"]["project_notes"]
        for row in bundle["data"]["chat_jobs"]: del row["file_refs_json"]
        for row in bundle["data"]["conversations"]:
            for column in ("tags_json","fork_source_id","fork_kind","fork_start","fork_count"): del row[column]
        del bundle["data"]["workspace_settings"][0]["assistant_prompt"]
        for row in bundle["data"]["projects"]:
            del row["instructions"]; del row["preferred_model"]
        del bundle["data"]["prompt_templates"]
        del bundle["manifest"]["counts"]["prompt_templates"]
        bundle["manifest"]["payload_sha256"]=hashlib.sha256(_json(bundle["data"])).hexdigest()
        raw=_json(bundle)
        rows,_,_=parse_bundle(raw)
        self.assertEqual(rows["workspace_settings"][0]["assistant_prompt"],"")
        self.assertNotIn("assistant_prompt",json.loads(raw)["data"]["workspace_settings"][0])
        self.assertTrue(self.repo.inspect_backup(rows))
        self.repo.restore_backup(rows)
        self.assertEqual(self.repo.read_settings()["assistant_prompt"],"")
        self.assertEqual(self.repo.read_settings()["display_name"],"QA")

    def test_schema6_backup_defaults_library_and_keeps_user_prompt(self):
        bundle=json.loads(export_bundle(self.sample().backup_snapshot()))
        for row in bundle["data"]["messages"]:del row["knowledge_citation_json"];del row["completion_status"]
        bundle["manifest"]["schema"]=6
        for row in bundle["data"]["conversations"]: del row["summary_origin_json"]
        for row in bundle["data"]["chat_jobs"]: del row["answer_source"]
        for row in bundle["data"]["chat_jobs"]: del row["note_refs_json"]
        del bundle["data"]["project_notes"]
        del bundle["manifest"]["counts"]["project_notes"]
        for row in bundle["data"]["chat_jobs"]: del row["file_refs_json"]
        for row in bundle["data"]["conversations"]:
            for column in ("tags_json","fork_source_id","fork_kind","fork_start","fork_count"): del row[column]
        for row in bundle["data"]["projects"]:
            del row["instructions"]; del row["preferred_model"]
        del bundle["data"]["prompt_templates"]
        del bundle["manifest"]["counts"]["prompt_templates"]
        bundle["manifest"]["payload_sha256"]=hashlib.sha256(_json(bundle["data"])).hexdigest()
        rows,counts,_=parse_bundle(_json(bundle))
        self.assertEqual(counts["prompt_templates"],0)
        self.repo.restore_backup(rows)
        self.assertEqual(self.repo.list_templates(),[])
        self.assertEqual(self.repo.read_settings()["assistant_prompt"],"Kısa Türkçe cevap.")

    def test_schema7_backup_defaults_project_profile_and_preserves_library(self):
        bundle=json.loads(export_bundle(self.sample().backup_snapshot()))
        for row in bundle["data"]["messages"]:del row["knowledge_citation_json"];del row["completion_status"]
        bundle["manifest"]["schema"]=7
        for row in bundle["data"]["conversations"]: del row["summary_origin_json"]
        for row in bundle["data"]["chat_jobs"]: del row["answer_source"]
        for row in bundle["data"]["chat_jobs"]: del row["note_refs_json"]
        del bundle["data"]["project_notes"]
        del bundle["manifest"]["counts"]["project_notes"]
        for row in bundle["data"]["chat_jobs"]: del row["file_refs_json"]
        for row in bundle["data"]["conversations"]:
            for column in ("tags_json","fork_source_id","fork_kind","fork_start","fork_count"): del row[column]
        for row in bundle["data"]["projects"]:
            del row["instructions"]; del row["preferred_model"]
        bundle["manifest"]["payload_sha256"]=hashlib.sha256(_json(bundle["data"])).hexdigest()
        rows,counts,_=parse_bundle(_json(bundle))
        self.repo.restore_backup(rows)
        self.assertEqual(counts["prompt_templates"],1)
        self.assertEqual(self.repo.list_projects()[0]["instructions"],"")
        self.assertEqual(self.repo.list_projects()[0]["preferred_model"],"")

    def test_variant_backup_exact_lineage_and_schema8(self):
        src=self.sample()
        # Actual completed receipt in a separate Ask conversation.
        src.create_conversation({"id":"v"*32,"mode":"Ask","project_id":"p"*32,"title":"Variant","updated_at":"now"})
        src.reserve_chat_job("v"*32,"s"*32,"f"*64,"Question")
        src.finish_chat_job("s"*32,"Answer","now")
        src.fork_conversation("v"*32,"b"*32,"fork",1,2,"now")
        raw=export_bundle(src.backup_snapshot())
        rows,_,_=parse_bundle(raw)
        self.repo.restore_backup(rows)
        self.assertEqual(self.repo.backup_snapshot(),src.backup_snapshot())
        bundle=json.loads(raw)
        branch=next(c for c in bundle["data"]["conversations"] if c["id"]=="b"*32)
        branch["fork_source_id"]="b"*32
        bundle["manifest"]["payload_sha256"]=hashlib.sha256(_json(bundle["data"])).hexdigest()
        with self.assertRaises(ValueError):parse_bundle(_json(bundle))
        # Legacy schema8 predates variants, use legacy fixture without branches.
        old=json.loads(export_bundle(source_fixture(self.path.with_name("legacy8.db")).backup_snapshot()))
        for r in old["data"]["conversations"]:
            for col in ("tags_json","fork_source_id","fork_kind","fork_start","fork_count"):del r[col]
        for row in old["data"]["messages"]:del row["knowledge_citation_json"];del row["completion_status"]
        old["manifest"]["schema"]=8
        for row in old["data"]["conversations"]: del row["summary_origin_json"]
        for row in old["data"]["chat_jobs"]: del row["answer_source"]
        for row in old["data"]["chat_jobs"]: del row["note_refs_json"]
        del old["data"]["project_notes"]
        del old["manifest"]["counts"]["project_notes"]
        for row in old["data"]["chat_jobs"]: del row["file_refs_json"]
        old["manifest"]["payload_sha256"]=hashlib.sha256(_json(old["data"])).hexdigest()
        restored,_,_=parse_bundle(_json(old))
        self.assertTrue(all(r["tags_json"]=="[]" and r["fork_source_id"] is None for r in restored["conversations"]))

    def test_attachment_metadata_backup_exact_and_schema9(self):
        src=self.sample()
        src.create_conversation({"id":"v"*32,"mode":"Ask","project_id":"p"*32,"title":"Reference","updated_at":"now"})
        file=src.create_file("n"*32,"p"*32,"bound.txt",b"x"*4095+"ş".encode(),"now")
        snap=src.reserve_chat_job("v"*32,"s"*32,"f"*64,"Question",file_selection=[{"id":file["id"],"sha256":file["sha256"]}])
        self.assertEqual(snap.file_references[0][0]["excerpt_bytes"],4095)
        src.finish_chat_job("s"*32,"Answer","now")
        raw=export_bundle(src.backup_snapshot());rows,_,_=parse_bundle(raw)
        self.repo.restore_backup(rows)
        self.assertEqual(self.repo.backup_snapshot(),src.backup_snapshot())
        self.assertEqual(self.repo.read_conversation("v"*32)[1][0]["file_refs"][0]["name"],"bound.txt")
        # Invalid metadata for an existing file must not be accepted.
        bundle=json.loads(raw)
        job=next(j for j in bundle["data"]["chat_jobs"] if j["request_id"]=="s"*32)
        ref=json.loads(job["file_refs_json"]);ref[0]["sha256"]="a"*64
        job["file_refs_json"]=json.dumps(ref,ensure_ascii=False,sort_keys=True,separators=(",",":"))
        bundle["manifest"]["payload_sha256"]=hashlib.sha256(_json(bundle["data"])).hexdigest()
        with self.assertRaises(ValueError):parse_bundle(_json(bundle))
        old=json.loads(export_bundle(source_fixture(self.path.with_name("legacy9.db")).backup_snapshot()))
        for row in old["data"]["messages"]:del row["knowledge_citation_json"];del row["completion_status"]
        old["manifest"]["schema"]=9
        for row in old["data"]["conversations"]: del row["summary_origin_json"]
        for row in old["data"]["chat_jobs"]: del row["answer_source"]
        for row in old["data"]["chat_jobs"]: del row["note_refs_json"]
        del old["data"]["project_notes"]
        del old["manifest"]["counts"]["project_notes"]
        for j in old["data"]["chat_jobs"]: del j["file_refs_json"]
        old["manifest"]["payload_sha256"]=hashlib.sha256(_json(old["data"])).hexdigest()
        old_rows,_,_=parse_bundle(_json(old))
        self.assertTrue(all(j["file_refs_json"]=="[]" for j in old_rows["chat_jobs"]))

    def test_notes_and_summary_origin_exact_backup_schema10(self):
        src=self.sample();project="p"*32
        n=src.save_note(project,"n"*32,"QA","Source note","now",create=True)
        cid="v"*32; branch="b"*32
        src.create_conversation({"id":cid,"mode":"Ask","project_id":project,"title":"Note summary","updated_at":"now"})
        src.reserve_chat_job(cid,"q"*32,"a"*64,"Question",note_selection=[{"id":n["id"],"sha256":n["sha256"]}])
        src.finish_chat_job("q"*32,"Answer","now")
        src.fork_conversation(cid,branch,"continue",1,2,"now")
        src.reserve_chat_job(branch,"s"*32,"b"*64,"Summarize")
        src.finish_chat_job("s"*32,"Summary draft","now")
        sha=hashlib.sha256(b"Summary draft").hexdigest()
        src.save_summary(cid,"Approved",branch,"now",expected_sha=sha)
        # Historical note metadata survives explicit editing and removal.
        src.save_note(project,n["id"],"QA","Edited","later",create=False,expected_sha=n["sha256"])
        raw=export_bundle(src.backup_snapshot());rows,_,_=parse_bundle(raw)
        self.repo.restore_backup(rows)
        self.assertEqual(self.repo.backup_snapshot(),src.backup_snapshot())
        self.assertEqual(self.repo.read_conversation(cid)[0]["summary_origin"]["branch_id"],branch)
        self.assertEqual(self.repo.read_conversation(cid)[1][0]["note_refs"][0]["sha256"],n["sha256"])
        bundle=json.loads(raw)
        record=next(c for c in bundle["data"]["conversations"] if c["id"]==cid)
        record["summary"]="Tampered"
        bundle["manifest"]["payload_sha256"]=hashlib.sha256(_json(bundle["data"])).hexdigest()
        with self.assertRaises(ValueError):parse_bundle(_json(bundle))
        old=json.loads(export_bundle(source_fixture(self.path.with_name("legacy10.db")).backup_snapshot()))
        for row in old["data"]["messages"]:del row["knowledge_citation_json"];del row["completion_status"]
        old["manifest"]["schema"]=10
        for r in old["data"]["conversations"]:del r["summary_origin_json"]
        for r in old["data"]["chat_jobs"]:del r["answer_source"]
        for r in old["data"]["chat_jobs"]:del r["note_refs_json"]
        del old["data"]["project_notes"];del old["manifest"]["counts"]["project_notes"]
        old["manifest"]["payload_sha256"]=hashlib.sha256(_json(old["data"])).hexdigest()
        restored,_,_=parse_bundle(_json(old));self.assertEqual(restored["project_notes"],[])

    def test_knowledge_citation_boundary_backup_fork_and_legacy12(self):
        from services.knowledge_chat_context import encode_citation
        src=self.sample()
        cid,branch,rid="a"*32,"b"*32,"u"*32
        src.create_conversation({"id":cid,"mode":"Ask","project_id":None,"title":"Citation","updated_at":"now"})
        citation={"schema":"nova10.knowledge-citation.v1","collection":"c"*32,"query":"9807289880",
                  "ref":{"sha256":"a"*64,"page":1,"offset":3,"original_page_sha":"b"*64,"text_sha":"c"*64,"revision":0}}
        src.reserve_chat_job(cid,rid,"d"*64,"Exact PDF question")
        answer="ş"*8192
        src.finish_chat_job(rid,answer,"now",knowledge_citation=citation)
        src.fork_conversation(cid,branch,"fork",1,2,"now")
        original=src.read_conversation(cid)[1][1]
        self.assertEqual(original["content"],answer)
        self.assertEqual(src.read_conversation(branch)[1][1],original)
        raw=export_bundle(src.backup_snapshot())
        rows,_,_=parse_bundle(raw)
        self.repo.restore_backup(rows)
        self.assertEqual(self.repo.backup_snapshot(),src.backup_snapshot())
        self.assertEqual(SQLiteWorkspace(self.path).read_conversation(branch)[1][1],original)
        self.assertEqual(self.repo.read_chat_job(rid)["knowledge_citation"],original["knowledge_citation"])
        self.assertNotIn("epoch",original["knowledge_citation"])
        # A user backup is not an authorization grant. Reject malformed,
        # user-role, fixture, altered copied-source citation data.
        for mutation in ("user","bad","fork","fixture"):
            bundle=json.loads(raw)
            msgs=bundle["data"]["messages"]
            if mutation=="user":
                next(m for m in msgs if m["conversation_id"]==cid and m["role"]=="user")["knowledge_citation_json"]=encode_citation(citation)
            elif mutation=="bad":
                next(m for m in msgs if m["conversation_id"]==cid and m["role"]=="assistant")["knowledge_citation_json"]='{"epoch":"forged"}'
            elif mutation=="fixture":
                next(m for m in msgs if m["conversation_id"]=="c"*32 and m["role"]=="assistant")["knowledge_citation_json"]=encode_citation(citation)
            else:
                next(m for m in msgs if m["conversation_id"]==branch and m["role"]=="assistant")["knowledge_citation_json"]=encode_citation({**citation,"ref":{**citation["ref"],"revision":1}})
            bundle["manifest"]["payload_sha256"]=hashlib.sha256(_json(bundle["data"])).hexdigest()
            with self.subTest(mutation=mutation),self.assertRaises(ValueError):
                parse_bundle(_json(bundle))
        legacy=source_fixture(self.path.with_name("legacy12.db"))
        legacy_id="a"*32;legacy_rid="u"*32
        old_answer="Old answer with historical plain citation PDF SHA-256 "+"1"*64
        legacy.create_conversation({"id":legacy_id,"mode":"Ask","project_id":None,"title":"Legacy","updated_at":"now"})
        legacy.reserve_chat_job(legacy_id,legacy_rid,"d"*64,"Old question")
        legacy.finish_chat_job(legacy_rid,old_answer,"now")
        old=json.loads(export_bundle(legacy.backup_snapshot()))
        for row in old["data"]["messages"]:del row["knowledge_citation_json"];del row["completion_status"]
        old["manifest"]["schema"]=12
        old["manifest"]["payload_sha256"]=hashlib.sha256(_json(old["data"])).hexdigest()
        legacy_restored=SQLiteWorkspace(self.path.with_name("legacy12-restored.db"));legacy_restored.initialize()
        legacy_restored.restore_backup(parse_bundle(_json(old))[0])
        self.assertEqual(legacy_restored.read_chat_job(legacy_rid)["answer"],old_answer)
        self.assertNotIn("knowledge_citation",legacy_restored.read_chat_job(legacy_rid))
        # Native schema12 -> 13 upgrade of an isolated test database.
        with sqlite3.connect(self.path.with_name("legacy12.db")) as db:
            db.execute("ALTER TABLE messages DROP COLUMN completion_status")
            db.execute("ALTER TABLE messages DROP COLUMN knowledge_citation_json")
            db.execute("PRAGMA user_version=12")
        legacy.initialize();legacy.initialize()
        self.assertEqual(legacy.read_chat_job(legacy_rid)["answer"],old_answer)
        self.assertNotIn("knowledge_citation",legacy.read_chat_job(legacy_rid))

    def test_completion_receipt_backup_fork_legacy13_and_reject_forgery(self):
        src=self.sample()
        cid,branch,rid="a"*32,"b"*32,"u"*32
        src.create_conversation({"id":cid,"mode":"Ask","project_id":None,"title":"Cutoff","updated_at":"now"})
        src.reserve_chat_job(cid,rid,"d"*64,"Question")
        src.finish_chat_job(rid,"ş"*8192,"now",completion_status="length")
        src.fork_conversation(cid,branch,"fork",1,2,"now")
        original=src.read_conversation(cid)[1]
        self.assertEqual(original[1]["completion_status"],"length")
        raw=export_bundle(src.backup_snapshot())
        self.repo.restore_backup(parse_bundle(raw)[0])
        self.assertEqual(self.repo.read_conversation(branch)[1],original)
        self.assertEqual(self.repo.read_chat_job(rid)["completion_status"],"length")
        for case,conversation,role,value in (
            ("user",cid,"user","length"),("fixture","c"*32,"assistant","length"),
            ("work","w"*32,"assistant","length"),("unknown",cid,"assistant","made-up"),
            ("fork_changed",branch,"assistant","")):
            bundle=json.loads(raw)
            next(row for row in bundle["data"]["messages"] if row["conversation_id"]==conversation and row["role"]==role)["completion_status"]=value
            bundle["manifest"]["payload_sha256"]=hashlib.sha256(_json(bundle["data"])).hexdigest()
            with self.subTest(case=case),self.assertRaises(ValueError):
                parse_bundle(_json(bundle))
        # Schema13 has no completion field and must not synthesize a cutoff.
        old=json.loads(raw)
        for row in old["data"]["messages"]:del row["completion_status"]
        old["manifest"]["schema"]=13
        old["manifest"]["payload_sha256"]=hashlib.sha256(_json(old["data"])).hexdigest()
        target=SQLiteWorkspace(self.path.with_name("legacy13-restored.db"));target.initialize()
        target.restore_backup(parse_bundle(_json(old))[0])
        self.assertEqual(target.read_chat_job(rid)["answer"],original[1]["content"])
        self.assertNotIn("completion_status",target.read_chat_job(rid))
        # Real SQLite schema13 -> schema14 retains all existing rows with no fabricated status.
        with sqlite3.connect(self.path.with_name("source.db")) as db:
            db.execute("ALTER TABLE messages DROP COLUMN completion_status")
            db.execute("PRAGMA user_version=13")
        src.initialize();src.initialize()
        self.assertEqual(src.read_chat_job(rid)["answer"],original[1]["content"])
        self.assertNotIn("completion_status",src.read_chat_job(rid))

    def test_export_busy_and_atomic_rollback(self):
        src=self.sample();raw=export_bundle(src.backup_snapshot());rows,_,_=parse_bundle(raw)
        src.reserve_chat_job("w"*32,"n"*32,"b"*64,"pending",requested_mode="Work")
        with self.assertRaisesRegex(WorkspaceConflict,"BACKUP_CHAT_BUSY"):
            src.backup_snapshot()
        # Simulate a late database failure after a valid staging inspection.
        self.assertTrue(self.repo.inspect_backup(rows))
        before=self.repo.backup_snapshot()
        def fail_after_insert(c,values):
            SQLiteWorkspace._insert_backup(c,values)
            raise sqlite3.OperationalError("simulated failure")
        with patch.object(self.repo,"_insert_backup",side_effect=fail_after_insert):
            with self.assertRaises(sqlite3.OperationalError):
                self.repo.restore_backup(rows)
        self.assertEqual(self.repo.backup_snapshot(),before)

    def test_upload_cap_only_on_backup_routes(self):
        from controllers.web_workspace_controller import workspace_body_limit,MAX_BODY
        from services.workspace_backup import BACKUP_MAX
        self.assertEqual(workspace_body_limit("POST","/api/workspace/backup/inspect"),BACKUP_MAX)
        for method,path in (("GET","/api/workspace/backup/inspect"),("POST","/api/workspace/backup/inspect?x"),("POST","/api/projects")):
            self.assertEqual(workspace_body_limit(method,path),MAX_BODY)
        with patch("services.workspace_backup.BACKUP_MAX",10):
            self.assertEqual(self.upload("inspect",b"x"*11)[0],400) # inspect maps invalid/limit to 400

del Harness

if __name__=="__main__":
    unittest.main()
