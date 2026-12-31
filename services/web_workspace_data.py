# Dosya Yolu: REPO_ROOT/services/web_workspace_data.py
# Amac: Workspace proje ve sohbet metadata is kurallari
# Modul - Python Service
# Version: 0.1.0
# Aciklama: Repository bagimsiz, allowlisted alan ve limitler; model cagrisi yok
# Bagimli Oldugu Katman: Repository

from datetime import datetime, timezone
import re
import json
import base64
from services.workspace_files import decode_upload
from services.work_draft import canonical_draft
from uuid import uuid4
from services.assistant_prompt import validate_custom_prompt
from services.local_model_identity import validate_profile_model
from services.conversation_variants import encode_tags, KINDS
from repositories.workspace_repository import WorkspaceDataRepository

ID = re.compile(r"[A-Za-z0-9_-]{32}")
MODES = ("Auto", "Ask", "Reason", "Work")

def identifier(value):
    if type(value) is not str or ID.fullmatch(value) is None:
        raise ValueError("WORKSPACE_ID_INVALID")
    return value

def _text(value, limit, *, empty=False):
    if type(value) is not str:
        raise ValueError("WORKSPACE_TEXT_INVALID")
    value = value.strip()
    if (not value and not empty) or len(value) > limit or any(ord(c)<32 and c not in '\n\t' for c in value):
        raise ValueError("WORKSPACE_TEXT_INVALID")
    value.encode("utf-8", errors="strict")
    return value

def _boolean(value):
    if type(value) is not bool:
        raise ValueError("WORKSPACE_BOOL_INVALID")
    return value

def _now():
    return datetime.now(timezone.utc).isoformat(timespec="milliseconds")

class WorkspaceData:
    def __init__(self, repository: WorkspaceDataRepository):
        self.repo = repository

    def save_template(self, data, key=None):
        if set(data)!={"title","shortcut","body"}:
            raise ValueError("PROMPT_FIELDS_INVALID")
        return self.repo.save_template(uuid4().hex if key is None else identifier(key),
                                       data["title"],data["shortcut"],data["body"],_now(),create=key is None)

    def delete_template(self,key,data):
        if data!={"confirm":True} or data["confirm"] is not True:
            raise ValueError("PROMPT_CONFIRM_REQUIRED")
        self.repo.delete_template(identifier(key))

    def list_notes(self,project):
        return self.repo.list_notes(identifier(project))
    def read_note(self,project,key):
        return self.repo.read_note(identifier(project),identifier(key))
    def save_note(self,project,data,key=None):
        expected={"title","body"} if key is None else {"title","body","expected_sha256"}
        if set(data)!=expected:raise ValueError("NOTE_FIELDS_INVALID")
        sha=data.get("expected_sha256")
        if key is not None and (type(sha) is not str or not re.fullmatch(r"[a-f0-9]{64}",sha)):
            raise ValueError("NOTE_CHANGED")
        return self.repo.save_note(identifier(project),uuid4().hex if key is None else identifier(key),
            data["title"],data["body"],_now(),create=key is None,expected_sha=sha)
    def delete_note(self,project,key,data):
        if set(data)!={"confirm","expected_sha256"} or data["confirm"] is not True or type(data["expected_sha256"]) is not str:
            raise ValueError("NOTE_CONFIRM_REQUIRED")
        self.repo.delete_note(identifier(project),identifier(key),data["expected_sha256"])

    def list_files(self, project):
        return self.repo.list_files(identifier(project))

    def upload_file(self, project, data):
        if set(data) != {"name", "content_base64"}:
            raise ValueError("FILE_FIELDS_INVALID")
        return self.repo.create_file(uuid4().hex, identifier(project), data["name"],
                                     decode_upload(data["content_base64"]), _now())

    def file_content(self, project, key):
        record, content = self.repo.read_file(identifier(project), identifier(key))
        return {**record, "content_base64": base64.b64encode(content).decode("ascii")}

    def delete_file(self, project, key, data):
        if set(data) != {"confirm"} or data["confirm"] is not True:
            raise ValueError("FILE_CONFIRM_REQUIRED")
        self.repo.delete_file(identifier(project), identifier(key))

    def list_work_jobs(self):
        rows = self.repo.list_work_jobs()
        projected = []
        for row in rows[:100]:
            answer = row.pop("answer")
            row["objective"] = None
            if row["status"] == "completed":
                try:
                    row["objective"] = json.loads(canonical_draft(answer))["objective"]
                except ValueError:
                    row["error"] = "WORK_DRAFT_INVALID"
            projected.append(row)
        return {"rows": projected, "truncated": len(rows) > 100}

    def work_job(self, key):
        row = self.repo.read_work_job(identifier(key))
        if row is None:
            return None
        answer = row.pop("answer")
        # Old/invalid persisted text is never treated as an authorized plan.
        if row["status"] == "completed":
            try:
                row["draft"] = json.loads(canonical_draft(answer))
            except ValueError:
                row["draft"] = None
                row["error"] = "WORK_DRAFT_INVALID"
        else:
            row["draft"] = None
        return row

    def read_settings(self):
        return self.repo.read_settings()

    def patch_settings(self, data):
        if len(data) != 1 or not set(data) <= {"display_name","default_model","ui_scale","chat_bubbles","assistant_prompt"}:
            raise ValueError("WORKSPACE_FIELDS_INVALID")
        key,value = next(iter(data.items()))
        if key == "display_name":
            if type(value) is not str or any(ord(ch)<32 or 127<=ord(ch)<=159 for ch in value):
                raise ValueError("WORKSPACE_TEXT_INVALID")
            value = _text(value,64,empty=True)
        elif key == "assistant_prompt":
            value = validate_custom_prompt(value)
        elif key == "ui_scale":
            if type(value) is not int or value not in (100,110,125,150):
                raise ValueError("WORKSPACE_SCALE_INVALID")
        elif key == "chat_bubbles":
            value = _boolean(value)
        elif type(value) is not str or value != "":
            # Until the same-session installed-model selection contract is
            # qualified, only clearing the preference is permitted.
            raise ValueError("WORKSPACE_DEFAULT_MODEL_UNAVAILABLE")
        return self.repo.patch_settings({key:value})

    def create_project(self, data):
        if set(data) != {"name"}:
            raise ValueError("WORKSPACE_FIELDS_INVALID")
        return self.repo.create_project({"id":uuid4().hex,"name":_text(data["name"],120),"updated_at":_now()})

    def patch_project(self, key, data, *, verified_model=""):
        if not data or not set(data) <= {"name","description","summary","pinned","instructions","preferred_model"}:
            raise ValueError("WORKSPACE_FIELDS_INVALID")
        patch = {}
        for k,v in data.items():
            if k=="instructions": patch[k]=validate_custom_prompt(v)
            elif k=="preferred_model":
                patch[k]=validate_profile_model(v)
                if v and v!=verified_model: raise PermissionError("MODEL_SELECTION_DENIED")
            else: patch[k] = _boolean(v) if k=="pinned" else _text(v,{"name":120,"description":500,"summary":1600}[k],empty=k!="name")
        return self.repo.patch_project(identifier(key),{**patch,"updated_at":_now()})

    def create_conversation(self, data):
        if set(data) not in ({"mode"},{"mode","project_id"}) or data["mode"] not in MODES:
            raise ValueError("WORKSPACE_FIELDS_INVALID")
        project = data.get("project_id")
        if project is not None:
            identifier(project)
        return self.repo.create_conversation({"id":uuid4().hex,"mode":data["mode"],"title":"Yeni sohbet",
                                              "project_id":project,"updated_at":_now()})

    def fork_conversation(self,data):
        if (set(data)!={"source_id","kind","index","expected_count"} or data["kind"] not in KINDS
            or type(data["index"]) is not int or type(data["expected_count"]) is not int
            or not 0<=data["index"]<200 or not 2<=data["expected_count"]<=200):
            raise ValueError("CHAT_FORK_INVALID")
        return self.repo.fork_conversation(identifier(data["source_id"]),uuid4().hex,data["kind"],
                                          data["index"],data["expected_count"],_now())

    def patch_conversation(self, key, data):
        if set(data) in ({"summary"},{"summary","summary_source_id","summary_source_sha"}):
            value=_text(data["summary"],1600,empty=True)
            source=identifier(data["summary_source_id"]) if "summary_source_id" in data else None
            sha=data.get("summary_source_sha")
            if source and (type(sha) is not str or not re.fullmatch(r"[a-f0-9]{64}",sha)):raise ValueError("SUMMARY_SOURCE_INVALID")
            return self.repo.save_summary(identifier(key),value,source,_now(),expected_sha=sha)
        if len(data)!=1 or not set(data) <= {"title","summary","pinned","archived","project_id","tags"}:
            raise ValueError("WORKSPACE_FIELDS_INVALID")
        k,v=next(iter(data.items()))
        if k=="tags": k,v="tags_json",encode_tags(v)
        elif k in ("pinned","archived"):
            v=_boolean(v)
        elif k=="project_id":
            v=identifier(v) if v is not None else None
        else:
            v=_text(v,1600 if k=="summary" else 120,empty=k=="summary")
        return self.repo.patch_conversation(identifier(key),{k:v,"updated_at":_now()})

    def delete(self, data, *, project):
        if set(data)!={"id","confirm"} or data["confirm"] is not True:
            raise ValueError("WORKSPACE_CONFIRM_REQUIRED")
        key=identifier(data["id"])
        return self.repo.delete_project(key) if project else self.repo.delete_conversation(key)

    def search(self,data):
        if set(data) not in ({"query"},{"query","project_id"}):
            raise ValueError("WORKSPACE_FIELDS_INVALID")
        q=_text(data["query"],100)
        if len(q)<2:
            raise ValueError("WORKSPACE_QUERY_INVALID")
        key=identifier(data["project_id"]) if "project_id" in data else None
        return self.repo.search_messages(q,key)
