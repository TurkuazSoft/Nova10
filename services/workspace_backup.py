# Dosya Yolu: REPO_ROOT/services/workspace_backup.py
# Amac: Sürüm ve hash doğrulamalı yerel mantıksal çalışma alanı yedeği.
# Modul - Python Service | Version: 0.1.0
# Bagimli Oldugu Katman: Workspace repository
# Data only: no SQL, filesystem paths, model state, identity or native authority.
import base64
from collections import defaultdict
import hashlib
import json
import re

from repositories.workspace_repository import WorkspaceLimit
from services.assistant_prompt import validate_custom_prompt
from services.knowledge_chat_context import decode_citation
from services.local_model_identity import validate_profile_model
from services.conversation_variants import decode_tags, KINDS
from services.chat_file_context import decode_metadata, snapshot_reference
from services.project_notes import validate_note,note_snapshot,decode_note_refs,decode_summary_origin,NOTE_LIMIT,PROJECT_NOTE_LIMIT
from services.prompt_library import validate_template, PROMPT_LIMIT
from services.workspace_files import (validate_file, decode_upload, PROJECT_FILE_COUNT,
                                      PROJECT_BYTES, TOTAL_BYTES)

BACKUP_MAX = 128 * 1024 * 1024
BACKUP_FORMAT = "nova10-workspace-backup"
BACKUP_VERSION = 1

WORKSPACE_SCHEMA = 14
TABLES = {
    "workspace_settings": ("id","display_name","default_model","ui_scale","chat_bubbles","assistant_prompt"),
    "projects": ("id","name","pinned","description","summary","updated_at","instructions","preferred_model"),
    "conversations": ("id","mode","title","pinned","archived","project_id","summary","updated_at","tags_json","fork_source_id","fork_kind","fork_start","fork_count","summary_origin_json"),
    "messages": ("id","conversation_id","role","content","created_at","knowledge_citation_json","completion_status"),
    "chat_results": ("request_id","conversation_id","fingerprint","answer_id"),
    "chat_jobs": ("request_id","conversation_id","fingerprint","status","question","answer_id","error","file_refs_json","note_refs_json","answer_source"),
    "prompt_templates": ("id","title","shortcut","body","updated_at"),
    "project_notes": ("id","project_id","title","title_key","body","sha256","updated_at"),
    "project_files": ("id","project_id","name","name_key","size","sha256","created_at","content"),
}
LIMITS = {"workspace_settings":1,"projects":100,"conversations":200,
          "messages":40000,"chat_results":20000,"chat_jobs":60000,"project_files":3200,"prompt_templates":PROMPT_LIMIT,"project_notes":NOTE_LIMIT}

def compatible_restore_settings(current, incoming):
    # Existing empty-workspace rule, shared by both adapters. The incoming
    # row must already have passed schema14 backup validation.
    defaults={"id":1,"display_name":"","default_model":"","ui_scale":100,
              "chat_bubbles":0,"assistant_prompt":""}
    return current==defaults or current==incoming


def _check(ok):
    if not ok:
        raise ValueError("BACKUP_INVALID")

def _string(value, maximum, *, required=False):
    _check(type(value) is str and len(value)<=maximum and (value or not required))
    value.encode("utf-8",errors="strict")
    return value

def _field(value, maximum, *, required=False):
    _string(value,maximum,required=required)
    _check(value==value.strip() and all(ord(c)>=32 or c in "\n\t" for c in value))
    return value

def _id(value):
    _check(type(value) is str and re.fullmatch(r"[A-Za-z0-9_-]{32}",value) is not None)
    return value

def _digest(value):
    _check(type(value) is str and re.fullmatch(r"[a-f0-9]{64}",value) is not None)
    return value

def _integer(value,minimum,maximum):
    _check(type(value) is int and minimum<=value<=maximum)
    return value

def _unique(pairs):
    result=dict(pairs)
    _check(len(result)==len(pairs))
    return result

def _json(value):
    return json.dumps(value,ensure_ascii=False,sort_keys=True,separators=(",",":"),allow_nan=False).encode("utf-8")

def _counts(data):
    return {name:len(rows) for name,rows in data.items()}

def validate_data(data, *, schema=WORKSPACE_SCHEMA):
    # Validate and reconstruct only the fixed schema's typed data. Returns rows
    # with decoded BLOBs; never initializes a schema from imported content.
    _check(schema in (5,6,7,8,9,10,11,12,13,WORKSPACE_SCHEMA) and type(data) is dict)
    expected=set(TABLES)-({"project_notes"} if schema<11 else set())-({"prompt_templates"} if schema<7 else set())
    _check(set(data)==expected)
    valid={}
    for table,columns in TABLES.items():
        if schema==5 and table=="workspace_settings":
            columns=columns[:-1]
        if schema<8 and table=="projects":
            columns=columns[:-2]
        if table=="conversations":
            if schema<11:columns=columns[:-1]
            if schema<9:columns=columns[:-5]
        if table=="messages":
            if schema<14:columns=columns[:-1]
            if schema<13:columns=columns[:-1]
        if table=="chat_jobs":
            if schema<12:columns=columns[:-1]
            if schema<11:columns=columns[:-1]
            if schema<10:columns=columns[:-1]
        rows=[] if table not in expected else data[table]
        _check(type(rows) is list and len(rows)<=LIMITS[table])
        for row in rows:
            _check(type(row) is dict and set(row)==set(columns))
        valid[table]=[dict(row) for row in rows]
    _check(len(valid["workspace_settings"])==1)
    settings=valid["workspace_settings"][0]
    _integer(settings["id"],1,1);_integer(settings["chat_bubbles"],0,1)
    _check(type(settings["ui_scale"]) is int and settings["ui_scale"] in (100,110,125,150))
    _field(settings["display_name"],64)
    _check(all(ord(c)>=32 and not 127<=ord(c)<=159 for c in settings["display_name"]))
    # Only the empty default-model preference is qualified in the workspace.
    _check(settings["default_model"]=="")
    if schema==5:
        # The old bytes/checksum remain unchanged, only the validated restore
        # rows receive the new empty preference.
        settings["assistant_prompt"]=""
    _check(validate_custom_prompt(settings["assistant_prompt"])==settings["assistant_prompt"])
    prompt_ids=set(); shortcuts=set()
    for row in valid["prompt_templates"]:
        key=_id(row["id"]); _check(key not in prompt_ids); prompt_ids.add(key)
        fields=(row["title"],row["shortcut"],row["body"])
        _check(validate_template(*fields)==fields and row["shortcut"] not in shortcuts)
        shortcuts.add(row["shortcut"]); _string(row["updated_at"],64,required=True)
    projects=set()
    for row in valid["projects"]:
        key=_id(row["id"]);_check(key not in projects);projects.add(key)
        _field(row["name"],120,required=True);_integer(row["pinned"],0,1)
        _field(row["description"],500);_field(row["summary"],1600)
        if schema<8: row.update(instructions="",preferred_model="")
        _check(validate_custom_prompt(row["instructions"])==row["instructions"])
        _check(validate_profile_model(row["preferred_model"])==row["preferred_model"])
        _string(row["updated_at"],64,required=True)
    conversations={}
    for row in valid["conversations"]:
        key=_id(row["id"]);_check(key not in conversations);conversations[key]=row
        if schema<9: row.update(tags_json="[]",fork_source_id=None,fork_kind="",fork_start=0,fork_count=0)
        if schema<11:row["summary_origin_json"]=""
        origin=decode_summary_origin(row["summary_origin_json"])
        if origin:_check(origin["approved_sha256"]==hashlib.sha256(row["summary"].encode()).hexdigest())
        decode_tags(row["tags_json"])
        start=_integer(row["fork_start"],0,200); count=_integer(row["fork_count"],0,198)
        _check(start%2==0 and count%2==0 and start+count<=200)
        if row["fork_source_id"] is None:
            _check(row["fork_kind"]=="" and start==count==0)
        else:
            _check(_id(row["fork_source_id"])!=key and row["fork_kind"] in KINDS and row["mode"]!="Work")
            _check(start==0 or row["fork_kind"]=="continue")
        _check(row["mode"] in ("Auto","Ask","Reason","Work"))
        _field(row["title"],120,required=True);_field(row["summary"],1600)
        _integer(row["pinned"],0,1);_integer(row["archived"],0,1)
        if row["project_id"] is not None:
            _check(_id(row["project_id"]) in projects)
        _string(row["updated_at"],64,required=True)
    messages={};message_counts=defaultdict(int);message_bytes=defaultdict(int);ordered=defaultdict(list)
    for row in valid["messages"]:
        key=_integer(row["id"],1,2**63-2)
        _check(key not in messages);messages[key]=row
        cid=_id(row["conversation_id"]);_check(cid in conversations);ordered[cid].append(row)
        _check(row["role"] in ("user","assistant"))
        _string(row["content"],256*1024)
        if schema<13:row["knowledge_citation_json"]=""
        if schema<14:row["completion_status"]=""
        _check(row["completion_status"] in ("","length"))
        if row["completion_status"]:
            _check(row["role"]=="assistant" and conversations[cid]["mode"] in ("Ask","Auto")
                   and bool(row["content"].strip()) and len(row["content"].encode("utf-8"))<=16384)
        citation=decode_citation(row["knowledge_citation_json"])
        if citation is not None:
            _check(row["role"]=="assistant" and conversations[cid]["mode"]!="Work"
                   and bool(row["content"].strip()) and len(row["content"].encode("utf-8"))<=16384)
        message_counts[cid]+=1;message_bytes[cid]+=len(row["content"].encode("utf-8"))
        _check(message_counts[cid]<=200 and message_bytes[cid]<=256*1024)
        _string(row["created_at"],64,required=True)
    for cid,row in conversations.items():
        _check(row["fork_count"]<=message_counts[cid])
        if row["fork_source_id"] is None: continue
        # Copied history is data, not fabricated inference/job receipts. If
        # source still exists, verify exact copied rows and acyclic lineage.
        chain={cid}; parent=row["fork_source_id"]
        while parent in conversations:
            _check(parent not in chain);chain.add(parent)
            parent=conversations[parent]["fork_source_id"]
        branch_rows=sorted(ordered[cid],key=lambda m:m["id"])
        _check(len(branch_rows)%2==0 and all(m["role"]==("user" if i%2==0 else "assistant") for i,m in enumerate(branch_rows)))
        if row["fork_source_id"] in conversations:
            src=sorted(ordered[row["fork_source_id"]],key=lambda m:m["id"])
            start,count=row["fork_start"],row["fork_count"]
            _check(start+count<=len(src))
            fields=lambda m:(m["role"],m["content"],m["created_at"],m["knowledge_citation_json"],m["completion_status"])
            _check([fields(m) for m in branch_rows[:count]]==[fields(m) for m in src[start:start+count]])
    from services.time_context import is_local_clock_question
    previous_user={}
    for cid,rows in ordered.items():
        by_id=sorted(rows,key=lambda m:m["id"])
        previous_user.update({right["id"]:left["content"] for left,right in zip(by_id,by_id[1:])
                              if left["role"]=="user" and right["role"]=="assistant"})
    requests=set();answers=set();citation_answers=set();completion_answers=set();job_counts=defaultdict(int);fixtures=set()
    for table in ("chat_results","chat_jobs"):
        for row in valid[table]:
            key=_id(row["request_id"]);_check(key not in requests);requests.add(key)
            cid=_id(row["conversation_id"]);_check(cid in conversations);_digest(row["fingerprint"])
            if table=="chat_results":
                _check(conversations[cid]["mode"] in ("Auto","Ask") and conversations[cid]["fork_source_id"] is None)
                fixtures.add(cid)
            else:
                if schema<10: row["file_refs_json"]="[]"
                if schema<11:row["note_refs_json"]="[]"
                if schema<12:row["answer_source"]="ollama-local"
                _check(row["answer_source"] in ("ollama-local","local-time-context"))
                refs=decode_metadata(row["file_refs_json"])
                note_refs=decode_note_refs(row["note_refs_json"])
                _check(len(refs)+len(note_refs)<=2 and (not (refs or note_refs) or conversations[cid]["mode"]!="Work"))
                _check(row["answer_source"]!="local-time-context" or (not refs and not note_refs and conversations[cid]["mode"] in ("Auto","Ask")))
                job_counts[cid]+=1;_check(job_counts[cid]<=300 and cid not in fixtures)
                _check(row["status"] in ("completed","failed") and row["question"] is None)
                if row["status"]=="failed":
                    _check(row["answer_id"] is None)
                    _check(type(row["error"]) is str and re.fullmatch(r"[A-Z0-9_]{1,128}",row["error"]) is not None)
                    continue
                _check(row["error"] is None)
            aid=_integer(row["answer_id"],1,2**63-2)
            _check(aid not in answers and aid in messages and messages[aid]["conversation_id"]==cid
                   and messages[aid]["role"]=="assistant")
            if table=="chat_jobs" and row["answer_source"]=="local-time-context":
                _check(aid in previous_user and is_local_clock_question(previous_user[aid]))
            if messages[aid]["knowledge_citation_json"]:
                _check(table=="chat_jobs" and row["answer_source"]=="ollama-local"
                       and not refs and not note_refs)
                citation_answers.add(aid)
            if messages[aid]["completion_status"]:
                _check(table=="chat_jobs" and row["answer_source"]=="ollama-local")
                completion_answers.add(aid)
            answers.add(aid)
    # Imported historical citations confer no lookup grant or model authority.
    # New answer citations must belong to a completed local job, or be an
    # exact inherited prefix. The source DB itself is intentionally separate.
    for cid,rows in ordered.items():
        copied=conversations[cid]["fork_count"]
        for index,row in enumerate(sorted(rows,key=lambda m:m["id"])):
            if row["knowledge_citation_json"]:
                _check(row["id"] in citation_answers or
                       (index<copied and conversations[cid]["fork_source_id"] is not None))
            if row["completion_status"]:
                _check(row["id"] in completion_answers or
                       (index<copied and conversations[cid]["fork_source_id"] is not None))
    _check(all(row["fork_source_id"] not in fixtures for row in conversations.values()))
    stored_files={};file_ids=set();file_names=set();file_counts=defaultdict(int);file_bytes=defaultdict(int);total=0
    for row in valid["project_files"]:
        key=_id(row["id"]);_check(key not in file_ids);file_ids.add(key)
        pid=_id(row["project_id"]);_check(pid in projects)
        blob=decode_upload(row["content"]);name,name_key,digest=validate_file(row["name"],blob)
        _check(row["name"]==name and row["name_key"]==name_key and row["sha256"]==digest)
        _check(_integer(row["size"],1,262144)==len(blob))
        _check((pid,name_key) not in file_names);file_names.add((pid,name_key))
        _string(row["created_at"],64,required=True)
        file_counts[pid]+=1;file_bytes[pid]+=len(blob);total+=len(blob)
        _check(file_counts[pid]<=PROJECT_FILE_COUNT and file_bytes[pid]<=PROJECT_BYTES and total<=TOTAL_BYTES)
        row["content"]=blob;stored_files[key]=row
    for job in valid["chat_jobs"]:
        for ref in decode_metadata(job["file_refs_json"]):
            if ref["id"] in stored_files:
                expected,_=snapshot_reference(stored_files[ref["id"]],ref["sha256"])
                _check(expected==ref)
    notes={};names=set();counts=defaultdict(int)
    for row in valid["project_notes"]:
        key=_id(row["id"]);pid=_id(row["project_id"])
        _check(key not in notes and pid in projects)
        title,title_key,body,digest=validate_note(row["title"],row["body"])
        _check((title,title_key,body,digest)==(row["title"],row["title_key"],row["body"],row["sha256"]))
        _check((pid,title_key) not in names);names.add((pid,title_key));counts[pid]+=1
        _check(counts[pid]<=PROJECT_NOTE_LIMIT);_string(row["updated_at"],64,required=True);notes[key]=row
    for job in valid["chat_jobs"]:
        for ref in decode_note_refs(job["note_refs_json"]):
            if ref["id"] in notes and notes[ref["id"]]["sha256"]==ref["sha256"]:
                _check(note_snapshot(notes[ref["id"]],ref["sha256"])[0]==ref)
    for cid,row in conversations.items():
        origin=decode_summary_origin(row["summary_origin_json"])
        if origin and origin["branch_id"] in conversations:
            branch=conversations[origin["branch_id"]]
            _check(branch["fork_source_id"]==cid and branch["fork_kind"]=="continue" and branch["fork_count"]==origin["copied_count"])
            _check(any(hashlib.sha256(messages[j["answer_id"]]["content"].encode()).hexdigest()==origin["answer_sha256"]
                       for j in valid["chat_jobs"] if j["conversation_id"]==origin["branch_id"] and j["status"]=="completed"))
    return valid

def export_bundle(data):
    # Snapshot is obtained in one repository read transaction; no partial backup.
    encoded={table:[dict(row) for row in rows] for table,rows in data.items()}
    for row in encoded["project_files"]:
        row["content"]=base64.b64encode(row["content"]).decode("ascii")
    validate_data(encoded)
    manifest={"format":BACKUP_FORMAT,"version":BACKUP_VERSION,"schema":WORKSPACE_SCHEMA,
              "counts":_counts(encoded),"payload_sha256":hashlib.sha256(_json(encoded)).hexdigest()}
    raw=_json({"manifest":manifest,"data":encoded})
    if len(raw)>BACKUP_MAX:
        raise WorkspaceLimit("BACKUP_SIZE_LIMIT")
    return raw

def parse_bundle(raw):
    if not raw or len(raw)>BACKUP_MAX:
        raise WorkspaceLimit("BACKUP_SIZE_LIMIT")
    try:
        bundle=json.loads(raw.decode("utf-8"),object_pairs_hook=_unique,
                          parse_constant=lambda _: _check(False))
        _check(type(bundle) is dict and set(bundle)=={"manifest","data"})
        manifest,data=bundle["manifest"],bundle["data"]
        _check(type(manifest) is dict and set(manifest)=={"format","version","schema","counts","payload_sha256"})
        _check(manifest["format"]==BACKUP_FORMAT and type(manifest["version"]) is int
               and manifest["version"]==BACKUP_VERSION and type(manifest["schema"]) is int
               and manifest["schema"] in (5,6,7,8,9,10,11,12,13,WORKSPACE_SCHEMA))
        # Validate before indexing or canonicalizing the untrusted document.
        rows=validate_data(data,schema=manifest["schema"])
        counts=manifest["counts"]
        _check(type(counts) is dict and all(type(v) is int for v in counts.values()) and counts==_counts(data))
        _check(_digest(manifest["payload_sha256"])==hashlib.sha256(_json(data)).hexdigest())
        return rows,_counts(rows),hashlib.sha256(raw).hexdigest()
    except (TypeError,KeyError,RecursionError,OverflowError,UnicodeError,ValueError):
        raise ValueError("BACKUP_INVALID") from None
