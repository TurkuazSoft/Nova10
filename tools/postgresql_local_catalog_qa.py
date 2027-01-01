# Dosya Yolu: REPO_ROOT/tools/postgresql_local_catalog_qa.py
# Amac: Kapsamli PG native model katalogu ve tek indirme kabulü.
# Modul - Python QA | BURAK DEV STANDARD
import time
from services.local_model_catalog import BY_ID
from tools.postgresql_local_model_qa import request,need,login

MODEL="smollm2:135m"


def native_catalog_pull(url,h):
    catalog,_=request(url,"GET","/api/models/catalog",200,headers=h)
    fixed=next(row for row in catalog["models"] if row["id"]==MODEL)
    need(fixed==BY_ID[MODEL].public(),"QA_PG_CATALOG_EXACT")
    inv,_=request(url,"GET","/api/models/local/installed",200,headers=h)
    need(inv["engine_ready"] and inv["models"]==[],"QA_PG_CATALOG_EMPTY_STORE")
    request(url,"POST","/api/models/pulls",400,{"model":MODEL,"confirm":False},h)
    request(url,"POST","/api/models/pulls",403,{"model":"unauthorized:latest","confirm":True},h)
    request(url,"POST","/api/models/import/inspect",404,{"path":"C:/","confirm":True},h)
    job,_=request(url,"POST","/api/models/pulls",202,{"model":MODEL,"confirm":True},h)
    end=time.monotonic()+240
    while time.monotonic()<end:
        status,_=request(url,"GET","/api/models/pulls/"+job["job_id"],200,headers=h)
        if status["status"]=="completed":break
        need(status["status"]!="failed","QA_PG_CATALOG_NATIVE_PULL")
        time.sleep(.3)
    else:raise RuntimeError("QA_PG_CATALOG_TIMEOUT")
    need(status["completed_bytes"]==BY_ID[MODEL].size_bytes,"QA_PG_CATALOG_SIZE")
    request(url,"GET","/api/models",404,headers=h)
    request(url,"POST","/api/models/pulls",409,{"model":MODEL,"confirm":True},h)
    inv,_=request(url,"GET","/api/models/local/installed",200,headers=h)
    need(inv["models"]==[{"name":MODEL}],"QA_PG_CATALOG_INSTALLED")
    print("QA_PG_CATALOG_PHASE_NATIVE_PULL_PASS",flush=True)


def verify_catalog_linux(port,passwords):
    """Actual product HTTP/PG, explicitly fake pull transport (no network)."""
    from unittest.mock import patch
    from pathlib import Path
    from threading import Event
    from services.portable_ollama_runtime import PortableOllamaRuntime
    from services.project_memory_session import WindowsAccountObservation
    from services.local_model_acquisition import LocalModelAcquisition
    from tools.postgresql_workspace_host import _open_workspace_roles
    from tools.postgresql_local_workspace import workspace_listener
    before=WindowsAccountObservation("a"*64,(1,2),1)
    other=WindowsAccountObservation("b"*64,(3,4),2)
    current=[before]
    entered,finished=Event(),Event()
    def slow(model,progress,cancel,guard,*,port):
        need(model==BY_ID[MODEL] and port==11434,"QA_PG_CATALOG_SYNTHETIC_MODEL")
        guard();entered.set()
        if not cancel.wait(8):raise RuntimeError("QA_PG_CATALOG_CANCEL_TIMEOUT")
        finished.set()
    runtime=PortableOllamaRuntime(Path.cwd())
    with _open_workspace_roles(port,passwords.__getitem__,observe=lambda:current[0],custody=lambda:None) as host:
        with patch.object(runtime,"require_ready",return_value=None), \
                patch.object(LocalModelAcquisition,"_inventory",return_value={}), \
                patch("services.local_model_acquisition.shutil.disk_usage",return_value=type("Free",(),{"free":10**12})()), \
                workspace_listener(host,{},portable_runtime=runtime) as url:
            acquire=host._controller._acquire;acquire._transport=slow
            h=login(url,host)
            me,_=request(url,"GET","/api/auth/me",200,headers=h)
            need({"models.acquire","models.catalog_pull_only"}<=set(me["permissions"]),"QA_PG_CATALOG_CAPABILITY")
            request(url,"POST","/api/models/import/inspect",404,{"path":"/","confirm":True},h)
            for scenario in ("cancel","logout","native"):
                entered.clear();finished.clear()
                job,_=request(url,"POST","/api/models/pulls",202,{"model":MODEL,"confirm":True},h)
                need(entered.wait(3),"QA_PG_CATALOG_ENTERED")
                request(url,"POST","/api/models/pulls",429,{"model":MODEL,"confirm":True},h)
                if scenario=="cancel":
                    request(url,"POST","/api/models/pulls/"+job["job_id"]+"/cancel",200,{"confirm":True},h)
                elif scenario=="logout":
                    request(url,"POST","/api/auth/logout",200,headers=h)
                else:current[0]=other
                need(finished.wait(4),"QA_PG_CATALOG_REVOKE_CANCEL")
                until=time.monotonic()+4
                while acquire.busy() and time.monotonic()<until:time.sleep(.025)
                need(not acquire.busy() and acquire.active()["status"]=="failed","QA_PG_CATALOG_NO_COMPLETION")
                if scenario!="cancel":
                    request(url,"GET","/api/models/pulls/active",403,headers=h)
                    h=login(url,host)
                    value,_=request(url,"GET","/api/models/pulls/active",200,headers=h)
                    need(value["job"] is None,"QA_PG_CATALOG_NO_JOB_LEAK")
                    request(url,"GET","/api/models/pulls/"+job["job_id"],404,headers=h)
                    if scenario=="native":current[0]=before
    return "PASS"
