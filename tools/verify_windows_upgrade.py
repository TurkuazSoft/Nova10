# Dosya Yolu: REPO_ROOT/tools/verify_windows_upgrade.py
# Amac: Eski gercek portable paket ile yeni surum arasinda izole QA
# Modul - Python Test
# Version: 0.1.0
# Aciklama: P0.22 schema4 -> schema14, salt okunur snapshot ve geri donus
# Bagimli Oldugu Katman: Tool | CLI | Repository
"""Native cross-version acceptance, using only generated hosted QA profiles."""
import http.client
import json
import os
from pathlib import Path
import re
import shutil
import socket
import sqlite3
import subprocess
import time
from contextlib import closing, contextmanager
import uuid

from tools.verify_windows_portable_desktop import URL, require, request
from tools.verify_windows_console_session import helper, terminate_exact_tree
from services.workspace_backup import WORKSPACE_SCHEMA

OLD_COMMIT = "063467121dc714aef2cb3705274ad8db33421224"
OLD_TREE = "1a9b3bae9de2fc97cc4563f3a18acfa9c6491356"
OLD_ARTIFACT = 18119382463
OLD_OUTER_SHA = "c76fdfe6557202c9fb1d54b08f2eaadc1cbf30508b7f176cf600b0fd4af1d699"
OLD_INNER_SHA = "a5bfbbc2f9eb71d1ba02e5fc64aaa8ab82b8c71b74d2b91df06a7bfc6138bffd"
OLD_MANIFEST_SHA = "6ae72bda68010376ce45afc6b62e534487eb094343017dd8cf642367fdbb088d"
OLD_ZIP = "Nova10-Windows-x64-QA-063467121dc7.zip"
OLD_TABLES = ("workspace_settings", "projects", "conversations", "messages",
              "chat_results", "chat_jobs")
APP_ID = 0x4E313057
MODEL = "smollm2:135m"


def verify_baseline(artifact, work):
    # Existing safe extractor and payload verifier, pinned exact artifact.
    from tools.windows_qa_package import digest, extract_verified_zip, verify_extracted
    require(digest(artifact) == OLD_OUTER_SHA, "QA_UPGRADE_BASELINE_OUTER")
    outer = work / "baseline"
    extract_verified_zip(artifact, outer)
    require(set(p.name for p in outer.iterdir()) == {OLD_ZIP,"qa-receipt.json","SHA256SUMS.txt"},
            "QA_UPGRADE_BASELINE_MEMBERS")
    receipt = json.loads((outer/"qa-receipt.json").read_text("utf-8"))
    require(receipt["source_commit"] == OLD_COMMIT and receipt["source_tree"] == OLD_TREE
            and receipt["status"] == "PASS" and receipt["qa_only"] is True
            and receipt["release_authorized"] is False and receipt["package_sha256"] == OLD_INNER_SHA
            and receipt["manifest_sha256"] == OLD_MANIFEST_SHA and receipt["integrity"]=="PASS"
            and receipt["portable_root_layout"]=="PASS" and receipt["real_model"]=="PASS",
            "QA_UPGRADE_BASELINE_RECEIPT")
    inner = outer/OLD_ZIP
    require(digest(inner) == OLD_INNER_SHA, "QA_UPGRADE_BASELINE_INNER")
    old = work/"old-extracted"
    extract_verified_zip(inner, old)
    manifest = verify_extracted(old, OLD_MANIFEST_SHA)
    require(len(manifest["files"]) == 436 and manifest["source_commit"]==OLD_COMMIT
            and manifest["source_tree"]==OLD_TREE and manifest["qa_only"] is True,
            "QA_UPGRADE_BASELINE_PAYLOADS")
    return old, manifest


def snapshot(db, version):
    """Read-only: never initialize an old DB with the candidate repository."""
    require(db.is_file() and db.resolve() == db, "QA_UPGRADE_DB_MISSING")
    with closing(sqlite3.connect(db.as_uri()+"?mode=ro",uri=True)) as conn:
        require(conn.execute("PRAGMA user_version").fetchone()[0] == version
                and conn.execute("PRAGMA application_id").fetchone()[0] == APP_ID,
                "QA_UPGRADE_SCHEMA")
        require(conn.execute("PRAGMA integrity_check").fetchall() == [("ok",)]
                and not conn.execute("PRAGMA foreign_key_check").fetchall(), "QA_UPGRADE_DB_INTEGRITY")
        tables = OLD_TABLES + (("project_files",) if version >= 5 else ()) + (("prompt_templates",) if version >= 7 else ()) + (("project_notes",) if version >= 11 else ())
        actual = {row[0] for row in conn.execute("SELECT name FROM sqlite_master WHERE type='table' AND name NOT LIKE 'sqlite_%'")}
        require(actual == set(tables), "QA_UPGRADE_TABLES")
        return {name: conn.execute(f"SELECT * FROM {name} ORDER BY rowid").fetchall() for name in tables}


def profile_root(local):
    return local/"Nova10-QA"/"Nova10"


def workspace(local):
    return profile_root(local)/"workspace"/"workspace.sqlite3"


@contextmanager
def closed_profile(local, *, timeout=20):
    """Acquire the application's own OS lock before reading durable state.

    Port closure alone does not prove the runtime child is finished. Exclude
    only its empty coordination lock from snapshots, never any database.
    """
    from contextlib import ExitStack
    from tools.runtime_instance_lock import hold_runtime_instance,RuntimeInstanceBusyError
    root=profile_root(local)
    require(root.is_dir() and root.resolve()==root,"QA_UPGRADE_PROFILE_ROOT")
    deadline=time.monotonic()+timeout
    with ExitStack() as stack:
        while True:
            try:
                stack.enter_context(hold_runtime_instance(root))
                break
            except RuntimeInstanceBusyError:
                require(time.monotonic()<deadline,"QA_UPGRADE_PROFILE_STILL_LOCKED")
                time.sleep(.15)
        yield


def workspace_inventory(local):
    """Exact migration scope: the canonical user workspace SQLite data.

    Native registry/worker/control-plane credentials are a separate authority
    domain and must not be cloned into a fresh QA identity. The source entire
    profile remains untouched; only the DB being migrated is copied.
    """
    from tools.windows_qa_package import digest,plain
    db=workspace(local)
    require(db.is_file() and plain(db) and db.resolve()==db
            and plain(db.parent),"QA_UPGRADE_WORKSPACE_PATH")
    # Old workspace uses SQLite rollback journal; reject any unexpected
    # sidecar or extra file rather than silently omitting possible user data.
    require(set(db.parent.iterdir())=={db},"QA_UPGRADE_WORKSPACE_NOT_QUIESCENT")
    return {db.relative_to(local).as_posix():{"size":db.stat().st_size,"sha256":digest(db)}}


def copy_closed_workspace(source,destination):
    require(not destination.exists(),"QA_UPGRADE_SNAPSHOT_EXISTS")
    with closed_profile(source):
        original=workspace_inventory(source)
        target=workspace(destination)
        target.parent.mkdir(parents=True)
        shutil.copy2(workspace(source),target)
        require(workspace_inventory(destination)==original and workspace_inventory(source)==original,
                "QA_UPGRADE_SNAPSHOT_COPY")
    return original


def wait_port_closed():
    deadline=time.monotonic()+15
    while time.monotonic()<deadline:
        free=True
        for port in (8766,11434):
            with socket.socket() as sock:
                sock.settimeout(.2)
                free = free and sock.connect_ex(("127.0.0.1",port)) != 0
        if free:return
        time.sleep(.15)
    raise RuntimeError("QA_UPGRADE_PORTS_IN_USE")


@contextmanager
def paired_console(exe, cwd, env, local):
    """Use same native console transport as existing exact portable QA."""
    wait_port_closed()
    require(local.is_dir() and local.resolve()==local,"QA_UPGRADE_PROFILE")
    process=subprocess.Popen([str(exe),"--console"],cwd=cwd,env=dict(env,LOCALAPPDATA=str(local)),
                             creationflags=subprocess.CREATE_NEW_CONSOLE)
    try:
        deadline=time.monotonic()+45
        while time.monotonic()<deadline and process.poll() is None:
            captured=helper(process.pid,"capture").get("output","")
            match=re.search(r"Tek kullanimlik esleme kodu:\s*([A-Za-z0-9_-]{43})",captured)
            if match and "OBSERVATION_READY" in "".join(captured.split()):
                code=match[1]
                break
            time.sleep(.15)
        else:raise RuntimeError("QA_UPGRADE_CONSOLE_NOT_READY")
        login,cookie=request("POST","/api/auth/login",200,{"code":code},{"Origin":URL})
        del code
        headers={"Origin":URL,"Cookie":cookie.split(";",1)[0],"X-Nova10-CSRF":login["csrf"]}
        status,_=request("GET","/api/auth/me",200,headers=headers)
        require(status["authenticated"] and status["workspace_ready"]
                and "memory.view" not in status["permissions"],"QA_UPGRADE_SESSION")
        yield headers
        request("POST","/api/auth/logout",200,headers=headers)
        require(helper(process.pid,"stop").get("sent") is True,"QA_UPGRADE_STOP")
        require(process.wait(timeout=20) in (0,0xC000013A),"QA_UPGRADE_EXIT")
        wait_port_closed()
        # Rust launcher may exit on Ctrl+C first; the Python child can still
        # hold the profile lock after closing HTTP and Ollama listeners.
        with closed_profile(local):
            pass
    finally:
        terminate_exact_tree(process)


def prepare_reused(headers):
    from services.local_model_catalog import BY_ID
    state,_=request("GET","/api/models/local/portable",200,headers=headers)
    require(state["runtime"]["phase"]=="idle","QA_UPGRADE_IMPLICIT_ENGINE")
    request("POST","/api/models/local/prepare",202,{"confirm":True},headers)
    deadline=time.monotonic()+180
    phases=set()
    while time.monotonic()<deadline:
        state,_=request("GET","/api/models/local/portable",200,headers=headers)
        phase=state["runtime"]["phase"]
        phases.add(phase)
        require(phase in {"checking","starting","ready"},"QA_UPGRADE_ENGINE_REDOWNLOAD")
        if phase=="ready":break
        time.sleep(.6)
    else:raise RuntimeError("QA_UPGRADE_ENGINE_TIMEOUT")
    require(state["runtime"]["version"]=="0.40.26","QA_UPGRADE_ENGINE_VERSION")
    listed,_=request("POST","/api/models/local/list",200,{},headers)
    require(any(item["name"]==MODEL for item in listed["models"]),"QA_UPGRADE_INSTALLED_TAG")
    # Compare the real local Ollama manifest digest to the pinned catalog;
    # the runtime's ready state has already checked owned loopback listener.
    conn=http.client.HTTPConnection("127.0.0.1",11434,timeout=5)
    try:
        conn.request("GET","/api/tags")
        result=conn.getresponse()
        require(result.status==200,"QA_UPGRADE_TAGS")
        tags=json.loads(result.read(2_000_000))["models"]
        require(any(row.get("name")==MODEL and row.get("digest","").removeprefix("sha256:")==BY_ID[MODEL].digest
                    for row in tags),"QA_UPGRADE_MODEL_DIGEST")
    finally:conn.close()
    request("POST","/api/models/local/activate",200,{"model":MODEL,"confirm":True},headers)
    return sorted(phases)


def actual_chat(headers, project, prompt):
    convo,_=request("POST","/api/conversations",201,{"mode":"Ask","project_id":project},headers)
    cid=convo["conversation"]["id"]
    rid=uuid.uuid4().hex
    request("POST","/api/chat",202,{"model":MODEL,"mode":"Ask","conversation_id":cid,
        "request_id":rid,"messages":[{"role":"user","content":prompt}]},headers)
    deadline=time.monotonic()+100
    while time.monotonic()<deadline:
        answer,_=request("GET","/api/chat/"+rid,200,headers=headers)
        if answer["status"]=="completed":break
        require(answer["status"]!="failed","QA_UPGRADE_ACTUAL_RESPONSE_FAILED")
        time.sleep(.5)
    else:raise RuntimeError("QA_UPGRADE_ACTUAL_RESPONSE_TIMEOUT")
    require(answer["provider"]=="ollama-local" and isinstance(answer["answer"],str)
            and bool(answer["answer"].strip()),"QA_UPGRADE_ACTUAL_RESPONSE_EMPTY")
    saved,_=request("GET","/api/conversations/"+cid,200,headers=headers)
    require(len(saved["messages"])==2 and saved["messages"][0]["content"]==prompt
            and saved["messages"][1]["content"]==answer["answer"],"QA_UPGRADE_CHAT_PERSIST")
    return cid, saved


def preserved(headers, projects, settings, cid, conversation,*, upgraded=False):
    got,_=request("GET","/api/projects",200,headers=headers)
    expected_projects={**projects,"projects":[{**row,"instructions":"","preferred_model":""} for row in projects["projects"]]} if upgraded else projects
    require(got==expected_projects,"QA_UPGRADE_PROJECTS")
    got,_=request("GET","/api/settings",200,headers=headers)
    expected={**settings,"settings":{**settings["settings"],"assistant_prompt":""}} if upgraded else settings
    require(got==expected,"QA_UPGRADE_SETTINGS")
    got,_=request("GET","/api/conversations/"+cid,200,headers=headers)
    expected_conversation={**conversation,"conversation":{**conversation["conversation"],"tags":[],"fork_source_id":None,"fork_kind":"","fork_start":0,"fork_count":0}} if upgraded else conversation
    require(got==expected_conversation,"QA_UPGRADE_MESSAGES")


def verify_preserved_rows(old_rows,new_rows):
    """Pure schema4->14 comparison, separate from engine byte inventory."""
    for table,rows in old_rows.items():
        expected_rows=[(*row,"","") for row in rows] if table=="messages" else [(*row,"") for row in rows] if table=="workspace_settings" else [(*row,"","") for row in rows] if table=="projects" else [(*row,"[]",None,"",0,0,"") for row in rows] if table=="conversations" else [(*row,"[]","[]","ollama-local") for row in rows] if table=="chat_jobs" else rows
        require(all(row in new_rows[table] for row in expected_rows),"QA_UPGRADE_DATA_LOSS")


def verify_original_payload(root, manifest_sha):
    from tools.windows_qa_package import digest, plain
    marker=root/"package-manifest.json"
    require(digest(marker)==manifest_sha,"QA_UPGRADE_PACKAGE_MANIFEST")
    manifest=json.loads(marker.read_text("utf-8"))
    for name,info in manifest["files"].items():
        path=root/name
        require(path.is_file() and plain(path) and path.stat().st_size==info["size"]
                and digest(path)==info["sha256"],"QA_UPGRADE_PACKAGE_PAYLOAD")
    return manifest


def copy_verified_reuse(source,destination,pieces):
    from tools.windows_qa_package import sha_inventory, plain
    require(source.is_dir() and plain(source) and not destination.exists()
            and destination.parent.resolve()==destination.parent,"QA_UPGRADE_ENGINE_COPY_PATH")
    expected={part:sha_inventory(source/part) for part in pieces}
    require(all(expected.values()),"QA_UPGRADE_ENGINE_COPY_SOURCE")
    total=sum(info["size"] for files in expected.values() for info in files.values())
    require(shutil.disk_usage(destination.parent).free>=total+512*1024**2,"QA_UPGRADE_ENGINE_COPY_DISK")
    destination.mkdir()
    for part in pieces:
        shutil.copytree(source/part,destination/part,copy_function=shutil.copy2)
    require({part:sha_inventory(destination/part) for part in pieces}==expected
            and {part:sha_inventory(source/part) for part in pieces}==expected,
            "QA_UPGRADE_ENGINE_COPY_INTEGRITY")
    return expected


def verify_cross_version(*, artifact, work, candidate_root, candidate_manifest_sha, cwd, env):
    from tools.windows_qa_package import digest, sha_inventory
    from tools.portable_ollama import MANIFEST
    require(os.name=="nt","QA_UPGRADE_WINDOWS_REQUIRED")
    work.mkdir()
    print("CHECK: upgrade-baseline-extract",flush=True)
    old, old_manifest = verify_baseline(artifact,work)
    candidate_manifest=verify_original_payload(candidate_root,candidate_manifest_sha)
    require(candidate_manifest["source_commit"]!=OLD_COMMIT,"QA_UPGRADE_CANDIDATE_IS_OLD")
    # Closed test-owned engine installation and model store. Use independent
    # exact copies, not directory renames: Windows may retain file-sharing
    # locks after engine shutdown; neither baseline nor candidate is moved.
    current_engine=candidate_root/"runtime"/"ollama"
    old_engine=old/"runtime"/"ollama"
    pieces=("runtime-v0.40.26","models")
    print("CHECK: upgrade-engine-copy",flush=True)
    expected=copy_verified_reuse(current_engine,old_engine,pieces)
    require(MANIFEST in expected[pieces[0]],"QA_UPGRADE_ENGINE_MANIFEST")
    engine_mtime=(current_engine/pieces[0]/"ollama.exe").stat().st_mtime_ns
    old_local=work/"old-local";old_local.mkdir()
    print("CHECK: upgrade-old-native-seed",flush=True)
    with paired_console(old/"nova10.exe",cwd,env,old_local) as headers:
        old_phases=prepare_reused(headers)
        created,_=request("POST","/api/projects",201,{"name":"Upgrade QA project"},headers)
        pid=created["project"]["id"]
        request("PATCH","/api/projects/"+pid,200,{"description":"Synthetic schema migration"},headers)
        for patch in ({"display_name":"Upgrade QA"},{"ui_scale":125},{"chat_bubbles":True}):
            request("PATCH","/api/settings",200,patch,headers)
        cid,conversation=actual_chat(headers,pid,"Say hello in one short sentence.")
        projects,_=request("GET","/api/projects",200,headers=headers)
        settings,_=request("GET","/api/settings",200,headers=headers)
    require({part:sha_inventory(old_engine/part) for part in pieces}==expected
            and {part:sha_inventory(current_engine/part) for part in pieces}==expected
            and (old_engine/pieces[0]/"ollama.exe").stat().st_mtime_ns==engine_mtime,
            "QA_UPGRADE_OLD_ENGINE_BYTES")
    print("CHECK: upgrade-schema4-snapshot",flush=True)
    old_rows=snapshot(workspace(old_local),4)
    require(len(old_rows["projects"])==1 and len(old_rows["conversations"])==1
            and len(old_rows["messages"])==2 and len(old_rows["chat_jobs"])==1,"QA_UPGRADE_SEED")
    # Untouched pre-upgrade user workspace remains byte-identical; only an
    # isolated copy is migrated, and a separate copy is opened for rollback.
    preserved_profile=work/"pre-upgrade-snapshot"
    preserved_hashes=copy_closed_workspace(old_local,preserved_profile)
    upgraded=work/"upgraded-local"; rollback=work/"rollback-local"
    shutil.copytree(preserved_profile,upgraded)
    shutil.copytree(preserved_profile,rollback)
    require(workspace_inventory(upgraded)==preserved_hashes and workspace_inventory(rollback)==preserved_hashes,
            "QA_UPGRADE_CLONE_BYTES")
    print("CHECK: upgrade-new-native-migration",flush=True)
    with paired_console(candidate_root/"nova10.exe",cwd,env,upgraded) as headers:
        preserved(headers,projects,settings,cid,conversation,upgraded=True)
        files,_=request("GET",f"/api/projects/{pid}/files",200,headers=headers)
        require(files["files"]==[],"QA_UPGRADE_FILES_SCHEMA")
        new_phases=prepare_reused(headers)
        actual_chat(headers,pid,"Say goodbye in one short sentence.")
    new_rows=snapshot(workspace(upgraded),WORKSPACE_SCHEMA)
    verify_preserved_rows(old_rows,new_rows)
    require(new_rows["prompt_templates"]==[] and new_rows["project_files"]==[] and len(new_rows["messages"])==4,
            "QA_UPGRADE_NEW_DATA")
    require({part:sha_inventory(current_engine/part) for part in pieces}==expected
            and (current_engine/pieces[0]/"ollama.exe").stat().st_mtime_ns==engine_mtime,
            "QA_UPGRADE_REUSED_ENGINE_BYTES")
    print("CHECK: upgrade-old-native-rollback",flush=True)
    with paired_console(old/"nova10.exe",cwd,env,rollback) as headers:
        preserved(headers,projects,settings,cid,conversation)
    require(snapshot(workspace(rollback),4)==old_rows,"QA_UPGRADE_ROLLBACK_SCHEMA")
    with closed_profile(old_local):
        require(workspace_inventory(preserved_profile)==preserved_hashes
                and workspace_inventory(old_local)==preserved_hashes,"QA_UPGRADE_ORIGINAL_CHANGED")
    # Package payloads are still exact, and old archive was never touched.
    print("CHECK: upgrade-unchanged-package-snapshot",flush=True)
    require(digest(artifact)==OLD_OUTER_SHA,"QA_UPGRADE_OLD_ARCHIVE_CHANGED")
    require(verify_original_payload(old,OLD_MANIFEST_SHA)==old_manifest,"QA_UPGRADE_OLD_PAYLOAD_CHANGED")
    require(verify_original_payload(candidate_root,candidate_manifest_sha)==candidate_manifest,
            "QA_UPGRADE_CANDIDATE_PAYLOAD_CHANGED")
    return {"baseline_commit":OLD_COMMIT,"baseline_artifact":OLD_ARTIFACT,"baseline_archive_sha256":OLD_OUTER_SHA,
            "source_schema":4,"target_schema":WORKSPACE_SCHEMA,"old_actual_model":"PASS","upgraded_actual_model":"PASS",
            "old_rows_preserved":"PASS","new_data":"PASS","rollback_old_schema":"PASS",
            "untouched_snapshot":"PASS","snapshot_scope":"WORKSPACE_SQLITE_ONLY",
            "native_credentials_copied":False,"reused_engine_model_bytes":"PASS","model_download":"NOT_RUN",
            "old_engine_phases":old_phases,"new_engine_phases":new_phases,"physical_user_pc":"NOT_RUN"}
