# Dosya Yolu: REPO_ROOT/tools/postgresql_local_workspace_qa.py
# Amac: Gercek native PostgreSQL owner ve local HTTP data-only kabul.
# Modul - Python QA | BURAK DEV STANDARD
import http.client
import json

from controllers.web_workspace_controller import CSRF_HEADER
from services.project_memory_session import WindowsAccountObservation
from tools.postgresql_local_workspace import workspace_listener
from tools.postgresql_workspace_host import open_owned_vault_workspace, _open_workspace_roles
from postgresql_driver_qa import require


def verify_local_workspace(job,prepared,password,*,linux_port=None,linux_credentials=None,report=None):
    owner=WindowsAccountObservation("a"*64,(1,2),1)
    current=[owner]
    if job is not None:
        context=open_owned_vault_workspace(job,prepared,password,observe=lambda:current[0],
                                           fixture=True)
    else:
        context=_open_workspace_roles(linux_port,linux_credentials,observe=lambda:current[0],
                                      custody=lambda:None)
    with context as host:
        with workspace_listener(host,{"/":("text/html; charset=utf-8",b"Scoped QA asset")}) as url:
            port=int(url.removesuffix("/").rsplit(":",1)[1])
            def request(method,path,fields=None,headers=None):
                con=http.client.HTTPConnection("127.0.0.1",port,timeout=6)
                try:
                    hdr={"Origin":url.removesuffix("/"),**(headers or {})}
                    body=None
                    if fields is not None:
                        hdr["Content-Type"]="application/json"
                        body=json.dumps(fields).encode()
                    con.request(method,path,body=body,headers=hdr)
                    res=con.getresponse()
                    return res.status,dict(res.getheaders()),res.read()
                finally:
                    con.close()
            require(request("GET","/")[2]==b"Scoped QA asset" and
                    request("GET","/api/projects")[0]==403 and
                    request("GET","/v1/runtime/status")[0]==401,
                    "PG_QA_LOCAL_WORKSPACE_SCOPE")
            code=host._issue_pairing(approve=lambda:True)
            status,headers,raw=request("POST","/api/auth/login",{"code":code})
            require(status==200,"PG_QA_LOCAL_WORKSPACE_LOGIN")
            h={"Cookie":headers["Set-Cookie"].split(";",1)[0],
               CSRF_HEADER:json.loads(raw)["csrf"]}
            status,_,raw=request("GET","/api/auth/me",headers=h)
            me=json.loads(raw)
            require(status==200 and me["workspace_ready"] is True and me["role"]=="user"
                    and me["desktop_handoff"] is True and set(me["permissions"])=={
                    "chat.use","projects.view","settings.personal","files.preview",
                    "workspace.backup.export","postgresql.data_only","dataset.preview.local"},
                    "PG_QA_LOCAL_WORKSPACE_SCOPE")
            status,_,raw=request("GET","/api/projects",headers=h)
            require(status==200 and json.loads(raw)["projects"][0]["name"]=="A - Türkçe",
                    "PG_QA_LOCAL_WORKSPACE_DATA")
            require(request("GET","/api/workspace/backup/export",headers=h)[0]==200
                    and request("GET","/api/models",headers=h)[0]==404 and
                    request("POST","/api/chat",{},headers=h)[0] in (403,404)
                    and request("POST","/api/workspace/backup/restore",{},headers=h)[0]==403
                    and request("GET","/api/system/settings",headers=h)[0] in (403,404)
                    and request("GET","/api/projects",headers={**h,"Origin":"https://invalid.example"})[0]==403,
                    "PG_QA_LOCAL_WORKSPACE_SCOPE")
            # Actual backend/HTTP re-pair, same native job and enrolled owner.
            # Dialog clicks are synthetic fixture decisions, not physical consent.
            from threading import Event
            from tools.postgresql_local_workspace import foreground_tray_loop
            checked,snapshot=host.tray_owner_snapshot(owner)
            require(checked,"PG_QA_TRAY_OWNER_SNAPSHOT")
            from concurrent.futures import ThreadPoolExecutor
            # Read-only role already holding a real enrollment transaction:
            # the tray may not interrupt or block it.
            with host._reader.hold(snapshot) as granted:
                require(granted and host.tray_owner_snapshot(owner)==(False,None),"PG_QA_TRAY_OWNER_BUSY")
                with ThreadPoolExecutor(max_workers=1) as worker:
                    require(worker.submit(host.tray_owner_snapshot,owner).result(timeout=5)==(False,None),
                            "PG_QA_TRAY_OWNER_BUSY")
            require(host.tray_owner_snapshot(owner)==(True,snapshot),"PG_QA_TRAY_OWNER_BUSY")
            def exercise(approval,open_handoff):
                stop,reopen=Event(),Event();reopen.set()
                keys=iter([None,"\r"])
                foreground_tray_loop(host,before=owner,enrollment=snapshot,url=url,stop=stop,reopen=reopen,
                    maintenance_enabled=False,read_key=lambda:next(keys),monotonic=lambda:0.,sleep=lambda _:None,
                    confirm=approval,open_handoff=open_handoff)
                require(stop.is_set(),"PG_QA_TRAY_OWNER_STOP")
            def forbidden(*_):
                raise RuntimeError("PG_QA_TRAY_OWNER_UNAPPROVED")
            exercise(lambda _:False,forbidden)
            require(request("GET","/api/projects",headers=h)[0]==200,"PG_QA_TRAY_OWNER_DECLINE")
            opened=[]
            def handoff(target,new_code):
                require(target==url and new_code!=code,"PG_QA_TRAY_OWNER_HANDOFF")
                st,hd,body=request("POST","/api/auth/login",{"code":new_code})
                require(st==200,"PG_QA_TRAY_OWNER_HANDOFF")
                fresh={"Cookie":hd["Set-Cookie"].split(";",1)[0],CSRF_HEADER:json.loads(body)["csrf"]}
                require(request("POST","/api/auth/login",{"code":new_code})[0]!=200,"PG_QA_TRAY_OWNER_REPLAY")
                opened.append(fresh)
                return True
            exercise(lambda _:True,handoff)
            require(len(opened)==1 and request("GET","/api/projects",headers=h)[0]==403
                    and request("GET","/api/projects",headers=opened[0])[0]==200,
                    "PG_QA_TRAY_OWNER_ROTATION")
            h=opened[0]
            def revoked(_):
                current[0]=WindowsAccountObservation("b"*64,(3,4),2)
                return True
            try:exercise(revoked,forbidden)
            except PermissionError:pass
            else:raise RuntimeError("PG_QA_TRAY_OWNER_REVOKE")
            require(request("GET","/api/auth/me",headers=h)[0]==403 and
                    request("GET","/api/projects",headers=h)[0]==403,
                    "PG_QA_LOCAL_WORKSPACE_REVOKE")
    if report is not None:report["tray_owner_continuity_fixture"]="PASS"
    return "PASS"


def verify_native_calendar_foreground(job,prepared,password,owner):
    """Exact native Job/vault/role composition on a fresh disposable cluster.

    Synthetic observation fixture, not a physical Windows login or attended console.
    """
    from tools.postgresql_local_model_qa import request,login,need
    from tools.postgresql_workspace_host import _connect_fixed
    from tools.postgresql_local_setup import _ensure_owner
    from repositories.postgresql_calendar_schema import product_calendar_state
    from repositories.postgresql_restore_grants import _state as legacy_restore_state
    from services.calendar_backup import parse_calendar
    from hashlib import sha256
    other=WindowsAccountObservation("f"*64,(9,10),4)
    current=[owner]
    def inspect_schema(expected):
        with _connect_fixed(job.port,prepared.bootstrap_role,password,lambda:job.assert_workspace_target(prepared)) as admin:
            need(product_calendar_state(admin)==expected and legacy_restore_state(admin)=="absent","PG_NATIVE_CALENDAR_GRANT_SCOPE")
    inspect_schema("absent")
    calls=0
    def revoked():
        nonlocal calls
        calls+=1
        # First custody is valid, final transaction custody is revoked.
        return owner if calls==1 else None
    try:
        with open_owned_vault_workspace(job,prepared,password,fixture=True,observe=revoked,enable_calendar=True):
            raise RuntimeError("PG_NATIVE_CALENDAR_REVOKE_NOT_ENFORCED")
    except PermissionError:pass
    need(calls==2,"PG_NATIVE_CALENDAR_REVOKE_BOUNDARY")
    inspect_schema("absent")
    with open_owned_vault_workspace(job,prepared,password,fixture=True,observe=lambda:current[0],
                                    enable_calendar=True) as host,workspace_listener(host,{}) as url:
        h=login(url,host)
        me,_=request(url,"GET","/api/auth/me",200,headers=h)
        need({"calendar.local","calendar.backup.export","workspace.backup.export"}<=set(me["permissions"])
             and not {"calendar.backup","workspace.backup","admin.panel.view"}&set(me["permissions"]),"PG_NATIVE_CALENDAR_EXPORT_SCOPE")
        made,_=request(url,"POST","/api/calendar/reminders",201,{"title":"Native fixture reminder","local_at":"2027-01-04T10:00","zone":"Europe/Istanbul","confirm":True},h)
        request(url,"POST","/api/calendar/reminders/"+made["reminder"]["id"]+"/cancel",200,{"revision":1,"confirm":True},h)
        raw,_=request(url,"GET","/api/calendar/backup/export",200,headers=h,raw=True)
        need(len(parse_calendar(raw)[0])==1 and parse_calendar(raw)[0][0].state=="cancelled","PG_NATIVE_CALENDAR_EXACT_EXPORT")
        request(url,"POST","/api/calendar/backup/inspect",403,raw,{**h,"Content-Type":"application/json"})
    inspect_schema("data")
    need(_ensure_owner(job,prepared,password,observe_now=lambda:other,before=other,approve=lambda:True,fixture=True)=="created","PG_NATIVE_CALENDAR_FRESH_OWNER")
    with open_owned_vault_workspace(job,prepared,password,fixture=True,observe=lambda:current[0],
                                    enable_calendar=True,enable_calendar_restore=True) as host,workspace_listener(host,{}) as url:
        h=login(url,host)
        need(request(url,"GET","/api/calendar/backup/export",200,headers=h,raw=True)[0]==raw,"PG_NATIVE_CALENDAR_REOPEN")
        current[0]=other
        request(url,"GET","/api/calendar/backup/export",403,headers=h)
        hb=login(url,host)
        me,_=request(url,"GET","/api/auth/me",200,headers=hb)
        need("calendar.backup" in me["permissions"] and "workspace.backup" not in me["permissions"],"PG_NATIVE_CALENDAR_RESTORE_SCOPE")
        headers={**hb,"Content-Type":"application/json"}
        request(url,"POST","/api/workspace/backup/inspect",403,raw,headers)
        preview,_=request(url,"POST","/api/calendar/backup/inspect",200,raw,headers)
        need(preview["restore_ready"] and preview["sha256"]==sha256(raw).hexdigest(),"PG_NATIVE_CALENDAR_PREVIEW")
        request(url,"POST","/api/calendar/backup/restore",200,raw,{**headers,"X-Nova10-Calendar-Receipt":preview["receipt"],"X-Nova10-Calendar-Confirm":"true"})
        need(request(url,"GET","/api/calendar/backup/export",200,headers=hb,raw=True)[0]==raw,"PG_NATIVE_CALENDAR_RESTORE")
    inspect_schema("restore")
    with open_owned_vault_workspace(job,prepared,password,fixture=True,observe=lambda:current[0],
                                    enable_calendar=True) as host,workspace_listener(host,{}) as url:
        hb=login(url,host)
        me,_=request(url,"GET","/api/auth/me",200,headers=hb)
        need("calendar.backup.export" in me["permissions"] and "calendar.backup" not in me["permissions"],"PG_NATIVE_CALENDAR_RESTORE_NOT_PERSISTED")
        request(url,"POST","/api/calendar/backup/inspect",403,raw,{**hb,"Content-Type":"application/json"})
        need(request(url,"GET","/api/calendar/backup/export",200,headers=hb,raw=True)[0]==raw,"PG_NATIVE_CALENDAR_DATA_PERSISTED")
    return "PASS"


def verify_native_calendar_series_foreground(job,prepared,password,owner):
    """Explicit series schema on the same disposable actual Windows Job/vault."""
    from tools.postgresql_local_model_qa import request,login,need
    from tools.postgresql_workspace_host import _connect_fixed
    from tools.postgresql_local_setup import _ensure_owner
    from repositories.postgresql_calendar_schema import product_calendar_state
    from repositories.postgresql_calendar_series_schema import product_calendar_series_state
    from repositories.postgresql_restore_grants import _state as legacy_restore_state
    from tools.postgresql_calendar_series_access_qa import make_series,upload,restore
    from services.calendar_series import parse_series_calendar
    # No real login; follow previous foreground test on the same disposable cluster.
    other=WindowsAccountObservation("d"*64,(11,12),5);current=[owner]
    def state(expected):
        with _connect_fixed(job.port,prepared.bootstrap_role,password,lambda:job.assert_workspace_target(prepared)) as admin:
            need(product_calendar_state(admin)=="restore" and product_calendar_series_state(admin)==expected
                 and legacy_restore_state(admin)=="absent","PG_NATIVE_SERIES_GRANT_SCOPE")
    state("absent")
    calls=0
    def revoked():
        nonlocal calls
        calls+=1
        return owner if calls<4 else None
    try:
        with open_owned_vault_workspace(job,prepared,password,fixture=True,observe=revoked,
                                       enable_calendar=True,enable_calendar_series=True):
            raise RuntimeError("PG_NATIVE_SERIES_REVOKE_NOT_ENFORCED")
    except PermissionError:pass
    need(calls==4,"PG_NATIVE_SERIES_REVOKE_BOUNDARY")
    state("absent")
    with open_owned_vault_workspace(job,prepared,password,fixture=True,observe=lambda:current[0],
                                    enable_calendar=True,enable_calendar_series=True) as host,workspace_listener(host,{}) as url:
        h=login(url,host)
        gid=make_series(url,h,"Native finite series")
        request(url,"POST","/api/calendar/series/"+gid+"/pause",200,{"revision":1,"confirm":True},h)
        raw,_=request(url,"GET","/api/calendar/backup/export",200,headers=h,raw=True)
        snap=parse_series_calendar(raw)[0]
        need(len(snap.series)==1 and snap.series[0].state=="paused","PG_NATIVE_SERIES_EXPORT")
        request(url,"POST","/api/calendar/backup/inspect",403,raw,{**h,"Content-Type":"application/json"})
    state("data")
    try:
        with open_owned_vault_workspace(job,prepared,password,fixture=True,observe=lambda:current[0],enable_calendar=True):
            raise RuntimeError("PG_NATIVE_SERIES_LEGACY_OPEN")
    except PermissionError:pass
    need(_ensure_owner(job,prepared,password,observe_now=lambda:other,before=other,approve=lambda:True,fixture=True)=="created","PG_NATIVE_SERIES_NEW_OWNER")
    with open_owned_vault_workspace(job,prepared,password,fixture=True,observe=lambda:current[0],
                                    enable_calendar=True,enable_calendar_series=True,enable_calendar_restore=True) as host,workspace_listener(host,{}) as url:
        h=login(url,host)
        need(request(url,"GET","/api/calendar/backup/export",200,headers=h,raw=True)[0]==raw,"PG_NATIVE_SERIES_REOPEN")
        current[0]=other
        request(url,"GET","/api/calendar/reminders",403,headers=h)
        hb=login(url,host)
        me,_=request(url,"GET","/api/auth/me",200,headers=hb)
        need("calendar.backup" in me["permissions"] and "workspace.backup" not in me["permissions"],"PG_NATIVE_SERIES_RESTORE_SCOPE")
        preview,headers=upload(url,hb,raw)
        need(preview["restore_ready"] and preview["series_count"]==1 and preview["backup_version"]==2,"PG_NATIVE_SERIES_PREVIEW")
        result=restore(url,headers,raw,preview["receipt"])
        need(result["series_restored"]==1 and request(url,"GET","/api/calendar/backup/export",200,headers=hb,raw=True)[0]==raw,
             "PG_NATIVE_SERIES_RESTORE_EXACT")
    state("restore")
    with open_owned_vault_workspace(job,prepared,password,fixture=True,observe=lambda:current[0],
                                    enable_calendar=True,enable_calendar_series=True) as host,workspace_listener(host,{}) as url:
        h=login(url,host)
        need(request(url,"GET","/api/calendar/backup/export",200,headers=h,raw=True)[0]==raw,"PG_NATIVE_SERIES_REOPEN_EXACT")
        request(url,"POST","/api/calendar/backup/inspect",403,raw,{**h,"Content-Type":"application/json"})
    with open_owned_vault_workspace(job,prepared,password,fixture=True,observe=lambda:current[0]) as host,workspace_listener(host,{}) as url:
        h=login(url,host)
        request(url,"GET","/api/calendar/reminders",403,headers=h)
    return "PASS"
