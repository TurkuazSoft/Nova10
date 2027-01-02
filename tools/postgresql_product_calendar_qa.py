# Dosya Yolu: REPO_ROOT/tools/postgresql_product_calendar_qa.py
# Amac: Gercek urun rol yapisinda izole takvim schema/host adayi
# Modul - Python QA | Version: 0.1.0
# Aciklama: Sentetik A/B, acik yetki, ACL, tam yedek ve yeniden acilis; canli veri yok.
# Bagimli Oldugu Katman: PostgreSQLWorkspaceHost | Calendar schema
from tools.postgresql_local_model_qa import request,login,need
from tools.postgresql_local_workspace import workspace_listener
from repositories.postgresql_calendar_schema import ensure_product_calendar_schema,product_calendar_state,TABLE
from repositories.postgresql_restore_grants import ensure_product_restore_grants
from tools.postgresql_workspace_host import _open_workspace_roles


def verify_product_calendar(port,passwords,admin,obs_a,obs_b,*,custody):
    import psycopg
    from services.calendar_backup import parse_calendar
    from hashlib import sha256
    def denied(fn):
        try:fn()
        except PermissionError:return
        raise RuntimeError("PG_PRODUCT_CALENDAR_REFUSAL")
    need(product_calendar_state(admin)=="absent","PG_PRODUCT_CALENDAR_ABSENT")
    def absent_host():
        with _open_workspace_roles(port,passwords.__getitem__,observe=lambda:obs_a,custody=custody,calendar_enabled=True):
            raise RuntimeError("PG_PRODUCT_CALENDAR_ABSENT_HOST")
    denied(absent_host)
    calls=0
    def revoked():
        nonlocal calls
        custody();calls+=1
        if calls==2:raise PermissionError("PG_PRODUCT_CALENDAR_REVOKED")
    denied(lambda:ensure_product_calendar_schema(admin,custody=revoked))
    need(calls==2 and product_calendar_state(admin)=="absent","PG_PRODUCT_CALENDAR_DDL_ROLLBACK")
    need(ensure_product_calendar_schema(admin,custody=custody)=="created","PG_PRODUCT_CALENDAR_CREATE")
    need(ensure_product_calendar_schema(admin,custody=custody)=="existing","PG_PRODUCT_CALENDAR_REOPEN")
    # Existing or unexpected definitions are refused, not repaired.
    admin.execute(f"GRANT DELETE ON {TABLE} TO nova10_data")
    try:
        denied(lambda:ensure_product_calendar_schema(admin,custody=custody))
        denied(absent_host)
        need(admin.execute("SELECT has_table_privilege('nova10_data',%s,'DELETE')",(TABLE,)).fetchone()==(True,),"PG_PRODUCT_CALENDAR_NO_REPAIR")
    finally:admin.execute(f"REVOKE DELETE ON {TABLE} FROM nova10_data")
    need(ensure_product_calendar_schema(admin,custody=custody,restore=True)=="extended","PG_PRODUCT_CALENDAR_RESTORE_GRANT")
    need(product_calendar_state(admin)=="restore" and ensure_product_restore_grants(admin,custody=custody)=="existing","PG_PRODUCT_CALENDAR_LEGACY_GRANTS")
    need(ensure_product_calendar_schema(admin,custody=custody,restore=True)=="existing","PG_PRODUCT_CALENDAR_RESTORE_REOPEN")
    for role,sql in (("nova10_data",f"DELETE FROM {TABLE}"),("nova10_restore",f"UPDATE {TABLE} SET state='cancelled'"),("nova10_restore",f"DELETE FROM {TABLE}")):
        with psycopg.connect(host="127.0.0.1",port=port,dbname="nova10",user=role,password=passwords[role],autocommit=True) as conn:
            try:conn.execute(sql)
            except psycopg.errors.InsufficientPrivilege:pass
            else:raise RuntimeError("PG_PRODUCT_CALENDAR_ROLE")
    obs=[obs_a]
    def open_host(enabled):
        return _open_workspace_roles(port,passwords.__getitem__,observe=lambda:obs[0],custody=custody,
                                     enable_restore=True,calendar_enabled=enabled)
    with open_host(False) as host,workspace_listener(host,{}) as url:
        h=login(url,host)
        me,_=request(url,"GET","/api/auth/me",200,headers=h)
        need("calendar.local" not in me["permissions"],"PG_PRODUCT_CALENDAR_DEFAULT")
        request(url,"GET","/api/calendar/reminders",403,headers=h)
    with open_host(True) as host,workspace_listener(host,{}) as url:
        h=login(url,host)
        me,_=request(url,"GET","/api/auth/me",200,headers=h)
        need({"calendar.local","calendar.backup","time.context.session_only"}<=set(me["permissions"]) and "admin.panel.view" not in me["permissions"],"PG_PRODUCT_CALENDAR_SCOPE")
        before_a,_=request(url,"GET","/api/workspace/backup/export",200,headers=h,raw=True)
        made,_=request(url,"POST","/api/calendar/reminders",201,{"title":"Synthetic product calendar","local_at":"2027-01-04T10:00","zone":"Europe/Istanbul","confirm":True},h)
        row=made["reminder"]
        request(url,"POST","/api/calendar/reminders/"+row["id"]+"/cancel",200,{"revision":1,"confirm":True},h)
        raw,_=request(url,"GET","/api/calendar/backup/export",200,headers=h,raw=True)
        need(len(parse_calendar(raw)[0])==1 and parse_calendar(raw)[0][0].state=="cancelled","PG_PRODUCT_CALENDAR_EXPORT")
        obs[0]=obs_b
        request(url,"GET","/api/calendar/reminders",403,headers=h)
        hb=login(url,host)
        before_b,_=request(url,"GET","/api/workspace/backup/export",200,headers=hb,raw=True)
        b,_=request(url,"GET","/api/calendar/reminders",200,headers=hb)
        need(not b["reminders"],"PG_PRODUCT_CALENDAR_OWNER")
        headers={**hb,"Content-Type":"application/json"}
        preview,_=request(url,"POST","/api/calendar/backup/inspect",200,raw,headers)
        need(preview["sha256"]==sha256(raw).hexdigest() and preview["restore_ready"],"PG_PRODUCT_CALENDAR_PREVIEW")
        confirm={**headers,"X-Nova10-Calendar-Receipt":preview["receipt"],"X-Nova10-Calendar-Confirm":"true"}
        request(url,"POST","/api/calendar/backup/restore",200,raw,confirm)
        result,_=request(url,"GET","/api/calendar/backup/export",200,headers=hb,raw=True)
        need(result==raw,"PG_PRODUCT_CALENDAR_RESTORE")
        need(request(url,"GET","/api/workspace/backup/export",200,headers=hb,raw=True)[0]==before_b,"PG_PRODUCT_CALENDAR_B_LEGACY")
    obs[0]=obs_a
    with open_host(True) as host,workspace_listener(host,{}) as url:
        h=login(url,host)
        need(request(url,"GET","/api/calendar/backup/export",200,headers=h,raw=True)[0]==raw,"PG_PRODUCT_CALENDAR_REOPEN_DATA")
        need(request(url,"GET","/api/workspace/backup/export",200,headers=h,raw=True)[0]==before_a,"PG_PRODUCT_CALENDAR_A_LEGACY")
    return "PASS"
