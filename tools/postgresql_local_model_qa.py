# Dosya Yolu: REPO_ROOT/tools/postgresql_local_model_qa.py
# Amac: Disposable Windows QA'da gerçek portable model ve gerçek PG birlikte.
# Modul - Python QA | BURAK DEV STANDARD
"""Fixed package CI only: reuse the already downloaded QA model, no user data."""
import http.client
import json
import os
from pathlib import Path
import secrets
import time
from uuid import uuid4

from controllers.web_workspace_controller import CSRF_HEADER
from services.portable_ollama_runtime import PortableOllamaRuntime
from services.project_memory_session import WindowsAccountObservation
from tools.portable_postgresql import PortablePostgreSQLInstaller
from tools.portable_postgresql_driver import PortablePostgreSQLDriver, load_windows_driver
from tools.postgresql_windows_private_root import create_private_directory
from tools.postgresql_windows_provision import prepare_owned_windows_cluster, initialize_owned_database
from tools.postgresql_local_setup import _owned_setup_job, _ensure_owner
from tools.postgresql_workspace_host import open_owned_vault_workspace
from tools.postgresql_local_workspace import workspace_listener

MODEL="smollm2:135m"


def need(ok,code):
    if not ok:
        raise RuntimeError(code)


def request(url,method,path,expected,fields=None,headers=None,raw=False):
    port=int(url.removesuffix("/").rsplit(":",1)[1])
    conn=http.client.HTTPConnection("127.0.0.1",port,timeout=15)
    try:
        hdr={"Origin":url.removesuffix("/"),**(headers or {})}
        body=None
        if fields is not None:
            if type(fields) is bytes:
                body=fields
            else:
                hdr["Content-Type"]="application/json"
                body=json.dumps(fields).encode()
        conn.request(method,path,body=body,headers=hdr)
        res=conn.getresponse()
        payload=res.read()
        need(res.status in ((expected,) if isinstance(expected,int) else expected),
             "QA_PG_MODEL_HTTP_STATUS_"+str(res.status))
        return (payload if raw else json.loads(payload)),dict(res.getheaders())
    finally:
        conn.close()


def login(url,host):
    code=host._issue_pairing(approve=lambda:True)
    data,headers=request(url,"POST","/api/auth/login",200,{"code":code})
    return {"Cookie":headers["Set-Cookie"].split(";",1)[0],CSRF_HEADER:data["csrf"]}


def main():
    base=Path.cwd().resolve(strict=True)
    runner=Path(os.environ["RUNNER_TEMP"]).resolve(strict=True)
    engine=Path(__file__).resolve().parents[2]
    selected_qa=os.environ.get("NOVA10_PG_PACKAGED_OCR_QA")=="selected-page"
    inputs={"fixture.pdf"}|({"selected.pdf"} if selected_qa else set())
    need(os.name=="nt" and os.environ.get("GITHUB_ACTIONS")=="true"
         and os.environ.get("GITHUB_REPOSITORY")=="TurkuazSoft/Nova10"
         and os.environ.get("NOVA10_PG_MODEL_QA")=="synthetic-only"
         and base.parent==runner and base.name.startswith("nova10-pg-native-")
         and {p.name for p in base.iterdir()}==inputs
         and (engine/"package-manifest.json").is_file(),
         "QA_PG_MODEL_SCOPE")
    from tools.postgresql_local_knowledge_qa import (verify_native_knowledge,SOURCE_SHA,
        verify_packaged_selected_ocr,SELECTED_PDF_SHA,SELECTED_PDF_BYTES)
    import hashlib
    source=(base/"fixture.pdf").read_bytes()
    need(len(source)==615 and hashlib.sha256(source).hexdigest()==SOURCE_SHA,"QA_PG_KNOWLEDGE_FIXTURE")
    from services.pdf_native_bridge import InstalledPdfCandidate
    bridge=InstalledPdfCandidate(engine)
    need(bridge.status(),"QA_PG_KNOWLEDGE_NATIVE_RUNTIME")
    manifest=json.loads((engine/"package-manifest.json").read_text(encoding="utf-8"))
    need(selected_qa==("ocr_packaged_runtime" in manifest),"QA_PG_SELECTED_PACKAGE_MARKER")
    selected=None
    if selected_qa:
        selected=(base/"selected.pdf").read_bytes()
        need(len(selected)==SELECTED_PDF_BYTES and hashlib.sha256(selected).hexdigest()==SELECTED_PDF_SHA,
             "QA_PG_SELECTED_SOURCE_PIN")
    # Only our new protected PG paths; reused Ollama store belongs to the
    # package job's prior exact native model acceptance, never downloaded here.
    app=base/"app-root";app.mkdir()
    root=create_private_directory(base,"cluster-fixture")
    print("QA_PG_MODEL_PHASE_ACQUIRE",flush=True)
    PortablePostgreSQLInstaller(app).prepare(allow_download=True)
    PortablePostgreSQLDriver(app).prepare(allow_download=True)
    load_windows_driver(app)
    print("QA_PG_MODEL_PHASE_INIT",flush=True)
    prepared=prepare_owned_windows_cluster(app,root,password=secrets.token_hex(32),fixture=True)
    before=WindowsAccountObservation("a"*64,(1,2),1)
    current=[before]
    observe=lambda:current[0]
    ocr=raster=None
    if selected_qa:
        # Real statuses and real existing consent parser; fixture observation
        # is explicitly synthetic, not a claim of physical owner acceptance.
        import io
        from unittest.mock import patch
        from tools.postgresql_local_workspace import select_installed_ocr,select_installed_raster
        class FixtureTty(io.StringIO):
            def isatty(self):return True
        def consent():
            return dict(app_root=engine,before=before,source=FixtureTty("EVET\n"),output=FixtureTty())
        with patch("tools.postgresql_local_workspace.read_windows_account",side_effect=observe):
            ocr=select_installed_ocr(pdf_bridge=bridge,**consent())
            raster=select_installed_raster(ocr_bridge=ocr,**consent())
        need(ocr is not None and raster is not None and ocr.exe==raster.exe==bridge.exe,
             "QA_PG_SELECTED_NATIVE_ADMISSION")
    question="Say hello in one short sentence."
    with _owned_setup_job(app,prepared,observe_now=observe,before=before,fixture=True) as (job,pw):
        initialize_owned_database(job,prepared,pw,fixture=True)
        need(_ensure_owner(job,prepared,pw,observe_now=observe,before=before,
                           approve=lambda:True,fixture=True)=="created","QA_PG_MODEL_ENROLL")
        with open_owned_vault_workspace(job,prepared,pw,observe=observe,fixture=True) as host:
            runtime=PortableOllamaRuntime(engine)
            with workspace_listener(host,{},portable_runtime=runtime,pdf_bridge=bridge,
                                    ocr_bridge=ocr,raster_bridge=raster) as url:
                h=login(url,host)
                me,_=request(url,"GET","/api/auth/me",200,headers=h)
                need("postgresql.local_model" in me["permissions"] and
                     "postgresql.data_only" not in me["permissions"] and
                     "admin.panel.view" not in me["permissions"] and
                     {"models.acquire","models.catalog_pull_only"}<=set(me["permissions"]),"QA_PG_MODEL_PERMISSION")
                request(url,"GET","/api/models",404,headers=h)
                request(url,"POST","/api/models/local/activate",403,{"model":MODEL,"confirm":True},h)
                print("QA_PG_MODEL_PHASE_PREPARE",flush=True)
                request(url,"POST","/api/models/local/prepare",202,{"confirm":True},h)
                until=time.monotonic()+95
                while time.monotonic()<until:
                    status,_=request(url,"GET","/api/models/local/portable",200,headers=h)
                    phase=status["runtime"]["phase"]
                    if phase=="ready":break
                    need(phase not in ("failed","downloading"),"QA_PG_MODEL_ENGINE")
                    time.sleep(.3)
                else:raise RuntimeError("QA_PG_MODEL_ENGINE_TIMEOUT")
                from tools.postgresql_local_catalog_qa import native_catalog_pull
                native_catalog_pull(url,h)
                from services.local_model_catalog import BY_ID
                from services.web_workspace_ollama import LocalOllamaProvider
                need(LocalOllamaProvider(guard=runtime.require_ready).inventory().get(MODEL)
                     ==BY_ID[MODEL].digest,"QA_PG_MODEL_DIGEST")
                rows,_=request(url,"POST","/api/models/local/list",200,{},h)
                need(any(row["name"]==MODEL for row in rows["models"]),"QA_PG_MODEL_INVENTORY")
                request(url,"GET","/api/models",404,headers=h)
                request(url,"POST","/api/models/local/activate",200,{"model":MODEL,"confirm":True},h)
                row,_=request(url,"POST","/api/conversations",201,{"mode":"Ask"},h)
                cid=row["conversation"]["id"];rid=uuid4().hex
                fields={"model":MODEL,"mode":"Ask","conversation_id":cid,"request_id":rid,
                        "messages":[{"role":"user","content":question}]}
                print("QA_PG_MODEL_PHASE_INFERENCE",flush=True)
                request(url,"POST","/api/chat",202,fields,h)
                request(url,"POST","/api/chat",202,fields,h)
                until=time.monotonic()+95
                while time.monotonic()<until:
                    answer,_=request(url,"GET","/api/chat/"+rid,200,headers=h)
                    if answer["status"]=="completed":break
                    need(answer["status"]!="failed","QA_PG_MODEL_RESPONSE_FAILED")
                    time.sleep(.3)
                else:raise RuntimeError("QA_PG_MODEL_RESPONSE_TIMEOUT")
                need(answer["provider"]=="ollama-local" and bool(answer["answer"].strip()),"QA_PG_MODEL_RESPONSE")
                data,_=request(url,"GET","/api/conversations/"+cid,200,headers=h)
                messages=data["messages"]
                need(len(messages)==2 and messages[0]["content"]==question and
                     messages[1]["content"]==answer["answer"],"QA_PG_MODEL_PERSISTED")
                saved,_=request(url,"GET","/api/workspace/backup/export",200,headers=h,raw=True)
                from services.workspace_backup import parse_bundle
                rows,counts,_=parse_bundle(saved)
                need(counts["messages"]==2,"QA_PG_MODEL_BACKUP")
                # Actual pinned small local model, synthetic measurements, no user
                # prompt or chat writes. This is a core transport qualification,
                # not a product/native owner advice activation or physical user test.
                from services.owner_maintenance import OwnerMaintenanceCandidate,MaintenanceMetrics
                from services.maintenance_model_advice import MaintenanceOllamaProvider
                def owned_job():
                    job.assert_workspace_target(prepared)
                    return True
                maintenance=OwnerMaintenanceCandidate(host.admission,expected=before,observe=observe,
                    instance_guard=owned_job,approved=True,
                    metrics_probe=lambda:MaintenanceMetrics(4,30,1024,100,1000,50),
                    db_probe=host._reader.probe_connection,model_probe=runtime.maintenance_phase)
                chat=host._controller._local_chat
                until=time.monotonic()+3
                while chat.busy() and time.monotonic()<until:time.sleep(.05)
                binding=host.session.current_binding()
                def admit(b):
                    need(maintenance.available(b),"QA_PG_MAINTENANCE_OWNER")
                    return chat.reserve_maintenance(b)
                lease=host.session.run_current_binding_write(binding,admit)
                try:
                    def guard():
                        def finite_scope(b):
                            if not maintenance.available(b):raise PermissionError("QA_PG_MAINTENANCE_OWNER")
                            chat.require_maintenance(b,lease)
                        host.session.run_current_binding_write(binding,finite_scope)
                        runtime.require_ready()
                    report=host.session.run_current_binding_write(binding,maintenance.read)
                    need({"RAM_LOW","DISK_LOW"}<=set(report["findings"]),"QA_PG_MAINTENANCE_SYNTHETIC_FINDINGS")
                    result=MaintenanceOllamaProvider(MODEL,BY_ID[MODEL].digest,
                        guard=guard,deadline=time.monotonic()+60).rank(report)
                    guard()
                    need(result["status"]=="prioritized" and result["primary"] in report["findings"]
                         and result["report_fingerprint"]==report["fingerprint"]
                         and {p["code"] for p in result["priorities"]}==set(report["findings"]),
                         "QA_PG_MAINTENANCE_LOCAL_PRIORITY")
                finally:chat.release_maintenance(binding,lease)
                need(request(url,"GET","/api/workspace/backup/export",200,headers=h,raw=True)[0]==saved,
                     "QA_PG_MAINTENANCE_DATA_CHANGED")
                print("QA_PG_ACTUAL_MAINTENANCE_PRIORITY_PASS",flush=True)
                print("QA_PG_KNOWLEDGE_PHASE_NATIVE_PDF",flush=True)
                collection,target,document_backup=verify_native_knowledge(url,h,source,request,lookup_enabled=True)
                if selected_qa:
                    selected_collection,selected_backup,selected_fields=verify_packaged_selected_ocr(
                        url,h,selected,request,engine_sha=ocr.engine_sha256,renderer_sha=raster.renderer_sha256)
                from tools.postgresql_local_context_qa import verify_context
                print("QA_PG_CONTEXT_PHASE_SELECTED_INFERENCE",flush=True)
                context_cid,context_messages=verify_context(url,h,collection,MODEL)
                print("QA_PG_CONTEXT_PHASE_SELECTED_INFERENCE_PASS",flush=True)
                saved,_=request(url,"GET","/api/workspace/backup/export",200,headers=h,raw=True)
                # Durable native observation change removes readiness, model
                # inventory and read access without mutating the other owner.
                current[0]=WindowsAccountObservation("b"*64,(3,4),2)
                request(url,"GET","/api/auth/me",403,headers=h)
                request(url,"POST","/api/models/local/list",403,{},h)
                request(url,"GET","/api/conversations/"+cid,403,headers=h)
                request(url,"GET","/api/knowledge/collections",403,headers=h)
                request(url,"POST","/api/knowledge/backup/export",403,
                        {"collection":collection,"sha256":SOURCE_SHA,"confirm":True},h)
                if selected_qa:
                    request(url,"POST","/api/knowledge/ocr/pdf-preview",403,selected_fields,h)
                current[0]=before
            need(runtime.status()["phase"]=="stopped","QA_PG_MODEL_STOP")
    print("QA_PG_MODEL_PHASE_RESTART",flush=True)
    with _owned_setup_job(app,prepared,observe_now=observe,before=before,fixture=True) as (job,pw):
        with open_owned_vault_workspace(job,prepared,pw,observe=observe,fixture=True) as host:
            with workspace_listener(host,{},pdf_bridge=bridge) as url:
                h=login(url,host)
                data,_=request(url,"GET","/api/conversations/"+cid,200,headers=h)
                need(data["messages"]==messages,"QA_PG_MODEL_RESTART")
                context,_=request(url,"GET","/api/conversations/"+context_cid,200,headers=h)
                need(context["messages"]==context_messages,"QA_PG_CONTEXT_RESTART")
                for ident in (collection,target):
                    stored,_=request(url,"POST","/api/knowledge/backup/export",200,
                                      {"collection":ident,"sha256":SOURCE_SHA,"confirm":True},h,raw=True)
                    need(stored==document_backup,"QA_PG_KNOWLEDGE_RESTART")
                if selected_qa:
                    # Fresh session has PDF permission only; the original
                    # stored source survives and temporary OCR does not.
                    stored,_=request(url,"POST","/api/knowledge/backup/export",200,
                        {"collection":selected_collection,"sha256":SELECTED_PDF_SHA,"confirm":True},h,raw=True)
                    need(stored==selected_backup,"QA_PG_SELECTED_RESTART")
                    request(url,"POST","/api/knowledge/ocr/pdf-preview",403,selected_fields,h)
                    status,_=request(url,"GET","/api/knowledge/status",200,headers=h)
                    need(status["job"] is None,"QA_PG_SELECTED_RESTART_PREVIEW")
    print("QA_PG_MODEL_PHASE_RESTORE",flush=True)
    from tools.postgresql_local_restore_qa import restore_http
    other=WindowsAccountObservation("b"*64,(3,4),2)
    current[0]=other
    with _owned_setup_job(app,prepared,observe_now=observe,before=other,fixture=True) as (job,pw):
        need(_ensure_owner(job,prepared,pw,observe_now=observe,before=other,
                           approve=lambda:True,fixture=True)=="created","QA_PG_RESTORE_ENROLL")
        with open_owned_vault_workspace(job,prepared,pw,observe=observe,fixture=True,enable_restore=True) as host:
            with workspace_listener(host,{}) as url:
                hb=login(url,host)
                restore_http(url,hb,saved)
                current[0]=before
                request(url,"POST","/api/workspace/backup/inspect",403,saved,
                        {**hb,"Content-Type":"application/json"})
                ha=login(url,host)
                original,_=request(url,"GET","/api/workspace/backup/export",200,headers=ha,raw=True)
                need(original==saved,"QA_PG_RESTORE_SOURCE")
                current[0]=other
    with _owned_setup_job(app,prepared,observe_now=observe,before=other,fixture=True) as (job,pw):
        with open_owned_vault_workspace(job,prepared,pw,observe=observe,fixture=True,enable_restore=True) as host:
            with workspace_listener(host,{},pdf_bridge=bridge if selected_qa else None) as url:
                hb=login(url,host)
                restored,_=request(url,"GET","/api/workspace/backup/export",200,headers=hb,raw=True)
                need(restored==saved,"QA_PG_RESTORE_RESTART")
                if selected_qa:
                    rows,_=request(url,"GET","/api/knowledge/collections",200,headers=hb)
                    need(all(row["id"]!=selected_collection for row in rows["collections"]),
                         "QA_PG_SELECTED_OTHER_OWNER")
                    request(url,"POST","/api/knowledge/page",400,
                        {"collection":selected_collection,"sha256":SELECTED_PDF_SHA,"page":2},hb)
                    request(url,"POST","/api/knowledge/ocr/pdf-preview",403,selected_fields,hb)
    if selected_qa:print("QA_PG_ACTUAL_PACKAGED_SELECTED_OCR_PASS",flush=True)
    print("QA_PG_ACTUAL_LOCAL_MODEL_PASS",flush=True)
    print("QA_PG_ACTUAL_NATIVE_KNOWLEDGE_PASS",flush=True)
    print("QA_PG_ACTUAL_WORKSPACE_RESTORE_PASS",flush=True)
    print("QA_PG_ACTUAL_SELECTED_CONTEXT_PASS",flush=True)
    print("QA_PG_ACTUAL_CATALOG_PULL_PASS",flush=True)

def verify_selectable_model_linux(port,passwords):
    """Real PostgreSQL + explicitly synthetic HTTP on a disposable Linux fixture."""
    from unittest.mock import patch
    from services.web_workspace_ollama import LocalOllamaProvider
    from tools.test_workspace_local_chat import synthetic_server
    from tools.postgresql_workspace_host import _open_workspace_roles
    before=WindowsAccountObservation("a"*64,(1,2),1)
    current=[before]
    with synthetic_server() as (fake,synthetic_port), \
            _open_workspace_roles(port,passwords.__getitem__,observe=lambda:current[0],
                                  custody=lambda:None) as host:
        # The product still only allows fixed native port 11434. Only this
        # explicitly synthetic QA wraps construction to reach its test socket.
        def fixture_provider(model=None,*,port=11434,guard=None,expected_digest=None):
            need(port==11434 and callable(guard),"QA_PG_MODEL_SYNTHETIC_SCOPE")
            return LocalOllamaProvider(model,port=synthetic_port,guard=guard,
                                       expected_digest=expected_digest)
        runtime=PortableOllamaRuntime(Path.cwd())
        with patch.object(runtime,"require_ready",return_value=None), \
                patch("services.web_workspace_chat.LocalOllamaProvider",side_effect=fixture_provider), \
                workspace_listener(host,{},portable_runtime=runtime) as url:
            h=login(url,host)
            request(url,"GET","/api/models",404,headers=h)
            request(url,"POST","/api/models/local/activate",403,{"model":fake.model,"confirm":True},h)
            request(url,"POST","/api/models/local/list",200,{},h)
            request(url,"POST","/api/models/local/activate",200,{"model":fake.model,"confirm":True},h)
            row,_=request(url,"POST","/api/conversations",201,{"mode":"Ask"},h)
            cid=row["conversation"]["id"];rid=uuid4().hex
            fields={"model":fake.model,"mode":"Ask","conversation_id":cid,"request_id":rid,
                    "messages":[{"role":"user","content":"Synthetic selection QA"}]}
            request(url,"POST","/api/chat",202,fields,h)
            until=time.monotonic()+8
            while time.monotonic()<until:
                answer,_=request(url,"GET","/api/chat/"+rid,200,headers=h)
                if answer["status"]=="completed":break
                need(answer["status"]!="failed","QA_PG_MODEL_RESPONSE_FAILED")
                time.sleep(.02)
            else:raise RuntimeError("QA_PG_MODEL_RESPONSE_TIMEOUT")
            need(len(fake.requests)==1 and answer["answer"].startswith("Sentetik Ollama HTTP"),
                 "QA_PG_MODEL_SYNTHETIC")
            request(url,"POST","/api/chat",202,fields,h)
            need(len(fake.requests)==1,"QA_PG_MODEL_SYNTHETIC_REPLAY")
            current[0]=WindowsAccountObservation("b"*64,(3,4),2)
            request(url,"POST","/api/models/local/list",403,{},h)
    return "PASS"


if __name__=="__main__":
    try:
        main()
    except RuntimeError as exc:
        # Stable allowlisted diagnostics only; no DSN/path/password/model reply.
        import re
        print(str(exc) if re.fullmatch(r"QA_PG_[A-Z0-9_]+",str(exc)) else "QA_PG_MODEL_NATIVE_REFUSED",flush=True)
        raise SystemExit(1) from None
    except Exception:
        print("QA_PG_MODEL_NATIVE_REFUSED",flush=True)
        raise SystemExit(1) from None
