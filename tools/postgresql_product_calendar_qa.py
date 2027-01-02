# Dosya Yolu: REPO_ROOT/tools/postgresql_product_calendar_qa.py
# Amac: Gercek urun rol yapisinda izole takvim schema/host adayi
# Modul - Python QA | Version: 0.1.0
# Aciklama: Sentetik A/B, acik yetki, ACL, tam yedek ve yeniden acilis; canli veri yok.
# Bagimli Oldugu Katman: PostgreSQLWorkspaceHost | Calendar schema
from tools.postgresql_local_model_qa import request,login,need
from tools.postgresql_local_workspace import workspace_listener
from repositories.postgresql_calendar_schema import ensure_product_calendar_schema,product_calendar_state,TABLE
from repositories.postgresql_restore_grants import _state as legacy_restore_state
from tools.postgresql_workspace_host import _open_workspace_roles


def verify_export_only_browser(host,url,expected,browser_config):
    """Actual personal Data panel must expose download but never upload in this scope."""
    import os
    from hashlib import sha256
    from playwright.sync_api import sync_playwright,expect
    binary,digest,version=browser_config
    with sync_playwright() as driver:
        browser=driver.chromium.launch(executable_path=str(binary),headless=True,chromium_sandbox=os.name=="nt",
            args=["--disable-background-networking","--disable-component-update","--no-first-run"])
        try:
            need(browser.version==version,"PG_PRODUCT_CALENDAR_BROWSER_VERSION")
            context=browser.new_context(viewport={"width":1280,"height":900},service_workers="block")
            context.route("**/*",lambda route:route.continue_() if route.request.url.startswith(url) else route.abort())
            page=context.new_page();page.set_default_timeout(10000)
            code=host._issue_pairing(approve=lambda:True)
            with page.expect_response(lambda r:r.url==url+"api/auth/login" and r.request.method=="POST") as paired:
                page.goto(url+"#nova10-pair="+code,wait_until="domcontentloaded")
            need(paired.value.status==200,"PG_PRODUCT_CALENDAR_BROWSER_LOGIN")
            expect(page.locator(".app-shell")).to_be_visible()
            page.get_by_title("Hesap menüsünü aç").click()
            page.get_by_role("menuitem",name="Ayarlar",exact=True).click()
            page.get_by_role("button",name="Veriler",exact=False).click()
            panel=page.get_by_role("region",name="Takvim yedeği",exact=True)
            expect(panel.get_by_role("button",name="Takvim yedeğini indir")).to_be_visible()
            expect(panel.get_by_label("Takvim JSON yedeği",exact=True)).to_have_count(0)
            expect(panel.get_by_role("button",name="Takvim yedeğini doğrula")).to_have_count(0)
            expect(panel.get_by_role("button",name="Takvim geri yüklemeyi onayla")).to_have_count(0)
            with page.expect_download() as download:
                panel.get_by_role("button",name="Takvim yedeğini indir").click()
            need(download.value.suggested_filename=="nova10-calendar.json" and download.value.path().read_bytes()==expected,"PG_PRODUCT_CALENDAR_BROWSER_DOWNLOAD")
            context.close()
        finally:browser.close()
    need(sha256(binary.read_bytes()).hexdigest()==digest,"PG_PRODUCT_CALENDAR_BROWSER_CHANGED")
    return "PASS"


def verify_product_calendar(port,passwords,admin,obs_a,obs_b,owner_a,owner_b,*,custody):
    import psycopg
    from pathlib import Path
    from tools.postgresql_research_qa import browser_input
    from tools.webui_assets import load_webui_assets
    browser_config=browser_input()
    browser_result="NOT_RUN"
    assets=load_webui_assets(Path(__file__).resolve().parents[1]/"webui/dist") if browser_config else {}
    from services.calendar_backup import parse_calendar
    from hashlib import sha256
    def denied(fn):
        try:fn()
        except PermissionError:return
        raise RuntimeError("PG_PRODUCT_CALENDAR_REFUSAL")
    need(product_calendar_state(admin)=="absent","PG_PRODUCT_CALENDAR_ABSENT")
    from repositories.postgresql_calendar_series_schema import ensure_product_calendar_series_schema
    denied(lambda:ensure_product_calendar_series_schema(admin,custody=custody))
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
    need(legacy_restore_state(admin)=="absent","PG_PRODUCT_CALENDAR_LEGACY_ABSENT")
    obs=[obs_a]
    def open_host(enabled,restore=False):
        return _open_workspace_roles(port,passwords.__getitem__,observe=lambda:obs[0],custody=custody,
                                     enable_restore=False,calendar_enabled=enabled,calendar_restore_enabled=restore)
    with open_host(False) as host,workspace_listener(host,{}) as url:
        h=login(url,host)
        me,_=request(url,"GET","/api/auth/me",200,headers=h)
        need("calendar.local" not in me["permissions"],"PG_PRODUCT_CALENDAR_DEFAULT")
        request(url,"GET","/api/calendar/reminders",403,headers=h)
    with open_host(True) as host,workspace_listener(host,assets) as url:
        h=login(url,host)
        me,_=request(url,"GET","/api/auth/me",200,headers=h)
        need({"calendar.local","calendar.backup.export","time.context.session_only","workspace.backup.export"}<=set(me["permissions"])
             and not {"calendar.backup","workspace.backup","admin.panel.view"}&set(me["permissions"]),"PG_PRODUCT_CALENDAR_EXPORT_ONLY_SCOPE")
        request(url,"POST","/api/calendar/backup/inspect",403,b"{}",{**h,"Content-Type":"application/json"})
        request(url,"POST","/api/workspace/backup/inspect",403,b"{}",{**h,"Content-Type":"application/json"})
        before_a,_=request(url,"GET","/api/workspace/backup/export",200,headers=h,raw=True)
        # Independent transaction holds the same owner advisory lock; verify
        # actual data-role HTTP writes cannot race an empty-target restore.
        host.repository._con.execute("SET lock_timeout='100ms'")
        with admin.transaction():
            admin.execute("SELECT pg_catalog.pg_advisory_xact_lock(pg_catalog.hashtextextended(%s,0))",("nova10-calendar:"+owner_a,))
            request(url,"POST","/api/calendar/reminders",503,{"title":"Lock refusal","local_at":"2027-01-04T10:00","zone":"Europe/Istanbul","confirm":True},h)
        empty,_=request(url,"GET","/api/calendar/reminders",200,headers=h)
        need(not empty["reminders"],"PG_PRODUCT_CALENDAR_WRITER_LOCK")
        made,_=request(url,"POST","/api/calendar/reminders",201,{"title":"Synthetic product calendar","local_at":"2027-01-04T10:00","zone":"Europe/Istanbul","confirm":True},h)
        row=made["reminder"]
        request(url,"POST","/api/calendar/reminders/"+row["id"]+"/cancel",200,{"revision":1,"confirm":True},h)
        raw,_=request(url,"GET","/api/calendar/backup/export",200,headers=h,raw=True)
        need(len(parse_calendar(raw)[0])==1 and parse_calendar(raw)[0][0].state=="cancelled","PG_PRODUCT_CALENDAR_EXPORT")
        if browser_config:
            browser_result=verify_export_only_browser(host,url,raw,browser_config)
            h=login(url,host)
        obs[0]=obs_b
        request(url,"GET","/api/calendar/reminders",403,headers=h)
    need(ensure_product_calendar_schema(admin,custody=custody,restore=True)=="extended","PG_PRODUCT_CALENDAR_RESTORE_GRANT")
    need(product_calendar_state(admin)=="restore" and legacy_restore_state(admin)=="absent","PG_PRODUCT_CALENDAR_LEGACY_GRANTS_NOT_ADDED")
    need(ensure_product_calendar_schema(admin,custody=custody,restore=True)=="existing","PG_PRODUCT_CALENDAR_RESTORE_REOPEN")
    for role,sql in (("nova10_data",f"DELETE FROM {TABLE}"),("nova10_restore",f"UPDATE {TABLE} SET state='cancelled'"),("nova10_restore",f"DELETE FROM {TABLE}"),("nova10_restore","SELECT id FROM data.preference_candidate_projects")):
        with psycopg.connect(host="127.0.0.1",port=port,dbname="nova10",user=role,password=passwords[role],autocommit=True) as conn:
            try:conn.execute(sql)
            except psycopg.errors.InsufficientPrivilege:pass
            else:raise RuntimeError("PG_PRODUCT_CALENDAR_ROLE")
    with open_host(True,restore=True) as host,workspace_listener(host,{}) as url:
        hb=login(url,host)
        me,_=request(url,"GET","/api/auth/me",200,headers=hb)
        need("calendar.backup" in me["permissions"] and "workspace.backup" not in me["permissions"],"PG_PRODUCT_CALENDAR_INDEPENDENT_RESTORE")
        request(url,"POST","/api/workspace/backup/inspect",403,b"{}",{**hb,"Content-Type":"application/json"})
        before_b,_=request(url,"GET","/api/workspace/backup/export",200,headers=hb,raw=True)
        b,_=request(url,"GET","/api/calendar/reminders",200,headers=hb)
        need(not b["reminders"],"PG_PRODUCT_CALENDAR_OWNER")
        headers={**hb,"Content-Type":"application/json"}
        preview,_=request(url,"POST","/api/calendar/backup/inspect",200,raw,headers)
        need(preview["sha256"]==sha256(raw).hexdigest() and preview["restore_ready"],"PG_PRODUCT_CALENDAR_PREVIEW")
        confirm={**headers,"X-Nova10-Calendar-Receipt":preview["receipt"],"X-Nova10-Calendar-Confirm":"true"}
        host._resources[-1].execute("SET lock_timeout='100ms'")
        with admin.transaction():
            admin.execute("SELECT pg_catalog.pg_advisory_xact_lock(pg_catalog.hashtextextended(%s,0))",("nova10-calendar:"+owner_b,))
            request(url,"POST","/api/calendar/backup/restore",503,raw,confirm)
        empty,_=request(url,"GET","/api/calendar/reminders",200,headers=hb)
        need(not empty["reminders"],"PG_PRODUCT_CALENDAR_RESTORE_LOCK")
        preview,_=request(url,"POST","/api/calendar/backup/inspect",200,raw,headers)
        confirm={**headers,"X-Nova10-Calendar-Receipt":preview["receipt"],"X-Nova10-Calendar-Confirm":"true"}
        request(url,"POST","/api/calendar/backup/restore",200,raw,confirm)
        result,_=request(url,"GET","/api/calendar/backup/export",200,headers=hb,raw=True)
        need(result==raw,"PG_PRODUCT_CALENDAR_RESTORE")
        need(request(url,"GET","/api/workspace/backup/export",200,headers=hb,raw=True)[0]==before_b,"PG_PRODUCT_CALENDAR_B_LEGACY")
    obs[0]=obs_a
    with open_host(True) as host,workspace_listener(host,{}) as url:
        h=login(url,host)
        me,_=request(url,"GET","/api/auth/me",200,headers=h)
        need("calendar.backup.export" in me["permissions"] and "calendar.backup" not in me["permissions"],"PG_PRODUCT_CALENDAR_SCOPE_NOT_PERSISTED")
        request(url,"POST","/api/calendar/backup/inspect",403,raw,{**h,"Content-Type":"application/json"})
        need(request(url,"GET","/api/calendar/backup/export",200,headers=h,raw=True)[0]==raw,"PG_PRODUCT_CALENDAR_REOPEN_DATA")
        need(request(url,"GET","/api/workspace/backup/export",200,headers=h,raw=True)[0]==before_a,"PG_PRODUCT_CALENDAR_A_LEGACY")
    return {"calendar_product_schema_host_fixture":"PASS","calendar_product_independent_restore_fixture":"PASS",
            "calendar_product_export_browser":browser_result}
