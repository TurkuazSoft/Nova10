# Dosya Yolu: REPO_ROOT/tools/postgresql_calendar_series_access_qa.py
# Amac: Urun owner-bound seri HTTP/React ve v2/v1 yedek kabulü
# Modul - Python QA | Version: 0.1.0
"""Fixed disposable product-layout fixtures only; no real owner or network clock."""
from hashlib import sha256

from services.calendar_backup import parse_calendar,export_calendar
from services.calendar_series import parse_series_calendar,export_series_calendar
from tools.postgresql_local_model_qa import login,request,need
from tools.postgresql_local_workspace import workspace_listener
from repositories.postgresql_calendar_series_schema import PG_SERIES
from repositories.postgresql_calendar_schema import TABLE

CAL="/api/calendar/"
BACKUP=CAL+"backup/"
DUE=1799046000


def fixture_clock(host):
    from services.time_context import TimeContext
    from services.roughtime_chain import Assertion,Measurement
    from services.roughtime_wire import SignedSample
    from services.roughtime_transport import CHAIN_SOURCES
    tick=[100.0];calls=[]
    def signer(event):
        need(not event.is_set(),"PG_SERIES_CLOCK_CANCELLED")
        calls.append(True)
        return Measurement(tuple(Assertion(provider,SignedSample(DUE,3,tick[0],tick[0])) for provider in CHAIN_SOURCES*2),tick[0])
    def no_ntp(_):
        raise RuntimeError("PG_SERIES_UNREQUESTED_NTP")
    host.calendar._clock=TimeContext(no_ntp,lambda:tick[0],signed_sampler=signer)
    return tick,calls


def make_series(url,h,title):
    fields={"title":title,"local_at":"2027-01-04T10:00","zone":"Europe/Istanbul","frequency":"daily","count":3}
    preview,_=request(url,"POST",CAL+"repeat/inspect",200,fields,h)
    need(preview["count"]==3 and len(preview["occurrences"])==3,"PG_SERIES_HTTP_PREVIEW")
    body={"receipt":preview["receipt"],"confirm":True}
    made,_=request(url,"POST",CAL+"repeat/create",201,body,h)
    need(made["created"]==3 and len(made["series_id"])==32,"PG_SERIES_HTTP_CREATE")
    request(url,"POST",CAL+"repeat/create",409,body,h)
    return made["series_id"]


def group(rows,identifier):
    return next(g for g in rows["series"] if g["id"]==identifier)


def upload(url,h,raw,expected=200):
    headers={**h,"Content-Type":"application/json"}
    preview,_=request(url,"POST",BACKUP+"inspect",expected,raw,headers)
    return preview,headers


def restore(url,headers,raw,receipt,expected=200):
    return request(url,"POST",BACKUP+"restore",expected,raw,
                   {**headers,"X-Nova10-Calendar-Receipt":receipt,"X-Nova10-Calendar-Confirm":"true"})[0]


def exercise_series_http(open_host,admin,obs,obs_a,obs_b,owner_a,owner_b):
    """Use the actual dispatcher/owner/role graph; clean only disposable test rows."""
    obs[0]=obs_a
    with open_host(True) as host:
        tick,calls=fixture_clock(host)
        with workspace_listener(host,{}) as url:
            h=login(url,host)
            base_legacy,_=request(url,"GET","/api/workspace/backup/export",200,headers=h,raw=True)
            base_raw,_=request(url,"GET",BACKUP+"export",200,headers=h,raw=True)
            base=parse_series_calendar(base_raw)[0]
            need(not base.series,"PG_SERIES_HTTP_BASE")
            one,_=request(url,"POST",CAL+"reminders",201,{"title":"Independent one-shot","local_at":"2027-01-04T10:00","zone":"Europe/Istanbul","confirm":True},h)
            one_id=one["reminder"]["id"]
            gid=make_series(url,h,"HTTP finite series")
            rows,_=request(url,"GET",CAL+"reminders",200,headers=h)
            g=group(rows,gid);member=g["member_ids"][0]
            need(rows["series_available"] and g["state"]=="active" and g["revision"]==1
                 and len(g["member_ids"])==3 and not calls,"PG_SERIES_HTTP_LIST")
            request(url,"POST",CAL+"series/"+gid+"/pause",400,{"revision":1,"confirm":True,"owner_id":owner_b},h)
            request(url,"POST",CAL+"series/"+gid+"/pause",403,{"revision":1,"confirm":True},{**h,"X-Nova10-CSRF":"bad"})
            request(url,"POST",CAL+"series/"+gid+"/pause",403,{"revision":1,"confirm":True},{**h,"Origin":"https://invalid.example"})
            request(url,"POST","/api/time-context/configure",200,{"location":"İstanbul","offset_minutes":180,"confirm":True},h)
            request(url,"POST","/api/time-context/sync",200,{"confirm":True,"mode":"signed"},h)
            host.calendar.clock._signed._worker.join(3)
            tick[0]+=6
            rows,_=request(url,"GET",CAL+"reminders",200,headers=h)
            due=lambda rr:{r["id"] for r in rr["reminders"] if r["due"]}
            need(member in due(rows) and one_id in due(rows) and len(calls)==1,"PG_SERIES_HTTP_SIGNED_DUE")
            me,_=request(url,"GET","/api/auth/me",200,headers=h);before_count=me["calendar_notice"]["due_count"]
            paused,_=request(url,"POST",CAL+"series/"+gid+"/pause",200,{"revision":1,"confirm":True},h)
            need(paused["series"]["revision"]==2 and paused["series"]["state"]=="paused","PG_SERIES_HTTP_PAUSE")
            rows,_=request(url,"GET",CAL+"reminders",200,headers=h)
            me,_=request(url,"GET","/api/auth/me",200,headers=h)
            need(member not in due(rows) and one_id in due(rows) and me["calendar_notice"]["due_count"]==before_count-1
                 and len(calls)==1,"PG_SERIES_HTTP_NOTICE_PAUSE")
            request(url,"POST",CAL+"reminders/"+member+"/acknowledge",400,{"revision":1,"confirm":True},h)
            request(url,"POST",CAL+"series/"+gid+"/resume",409,{"revision":1,"confirm":True},h)
            request(url,"POST",CAL+"series/"+gid+"/resume",200,{"revision":2,"confirm":True},h)
            request(url,"POST",CAL+"reminders/"+member+"/acknowledge",200,{"revision":1,"confirm":True},h)
            request(url,"POST",CAL+"series/"+gid+"/cancel",200,{"revision":3,"confirm":True},h)
            rows,_=request(url,"GET",CAL+"reminders",200,headers=h)
            ended=group(rows,gid);states={r["id"]:r["state"] for r in rows["reminders"]}
            need(ended["state"]=="cancelled" and ended["revision"]==4 and states[member]=="acknowledged"
                 and all(states[i]=="cancelled" for i in ended["member_ids"][1:]),"PG_SERIES_HTTP_CANCEL_HISTORY")
            paused_gid=make_series(url,h,"Paused backup series")
            request(url,"POST",CAL+"series/"+paused_gid+"/pause",200,{"revision":1,"confirm":True},h)
            raw,_=request(url,"GET",BACKUP+"export",200,headers=h,raw=True)
            snap,digest=parse_series_calendar(raw)
            need({g.state for g in snap.series}=={"paused","cancelled"} and len(snap.reminders)==len(base.reminders)+7,
                 "PG_SERIES_HTTP_V2_EXPORT")
            request(url,"POST",BACKUP+"inspect",403,raw,{**h,"Content-Type":"application/json","X-Nova10-CSRF":"bad"})
            preview,_=upload(url,h,raw)
            need(not preview["restore_ready"] and preview["backup_version"]==2 and preview["series_count"]==2,"PG_SERIES_HTTP_NONEMPTY")
            need(request(url,"GET","/api/workspace/backup/export",200,headers=h,raw=True)[0]==base_legacy,"PG_SERIES_HTTP_LEGACY_UNCHANGED")
            obs[0]=obs_b
            request(url,"GET",CAL+"reminders",403,headers=h)
            hb=login(url,host)
            request(url,"POST",CAL+"series/"+gid+"/cancel",404,{"revision":4,"confirm":True},hb)
            b_base_raw,_=request(url,"GET",BACKUP+"export",200,headers=hb,raw=True);b_base=parse_series_calendar(b_base_raw)[0]
            b_legacy,_=request(url,"GET","/api/workspace/backup/export",200,headers=hb,raw=True)
            # Disposable fixture only: clear B's initial v1-equivalent reminders,
            # exercise both formats, restore B baseline exactly.
            need(not b_base.series,"PG_SERIES_HTTP_B_BASE")
            admin.execute(f"DELETE FROM {TABLE} WHERE owner_id=%s",(owner_b,))
            preview,headers=upload(url,hb,raw)
            need(preview["restore_ready"] and preview["series_count"]==2 and preview["sha256"]==digest,"PG_SERIES_HTTP_V2_INSPECT")
            restore(url,headers,raw+b" ",preview["receipt"],409)
            restore(url,headers,raw,preview["receipt"],403)
            preview,headers=upload(url,hb,raw)
            done=restore(url,headers,raw,preview["receipt"])
            need(done["restored"]==len(snap.reminders) and done["series_restored"]==2 and
                 request(url,"GET",BACKUP+"export",200,headers=hb,raw=True)[0]==raw,"PG_SERIES_HTTP_V2_EXACT")
            admin.execute(f"DELETE FROM {PG_SERIES} WHERE owner_id=%s",(owner_b,))
            admin.execute(f"DELETE FROM {TABLE} WHERE owner_id=%s",(owner_b,))
            v1=export_calendar(b_base.reminders)
            preview,headers=upload(url,hb,v1)
            need(preview["backup_version"]==1 and preview["series_count"]==0 and preview["restore_ready"],"PG_SERIES_HTTP_V1_INSPECT")
            done=restore(url,headers,v1,preview["receipt"])
            need(done["series_restored"]==0 and request(url,"GET",BACKUP+"export",200,headers=hb,raw=True)[0]==b_base_raw and
                 request(url,"GET","/api/workspace/backup/export",200,headers=hb,raw=True)[0]==b_legacy,"PG_SERIES_HTTP_V1_UNGROUPED")
            obs[0]=obs_a;ha=login(url,host)
            need(request(url,"GET",BACKUP+"export",200,headers=ha,raw=True)[0]==raw,"PG_SERIES_HTTP_OWNER_A")
    # Remove only the additional synthetic A series/reminders; existing rows unchanged.
    for extra in snap.series:
        admin.execute(f"DELETE FROM {PG_SERIES} WHERE owner_id=%s AND id=%s",(owner_a,extra.id))
    base_ids={r.id for r in base.reminders}
    for row in snap.reminders:
        if row.id not in base_ids:admin.execute(f"DELETE FROM {TABLE} WHERE owner_id=%s AND id=%s",(owner_a,row.id))
    with open_host(False) as host,workspace_listener(host,{}) as url:
        h=login(url,host)
        need(request(url,"GET",BACKUP+"export",200,headers=h,raw=True)[0]==base_raw,"PG_SERIES_HTTP_EXPORT_ONLY")
        request(url,"POST",BACKUP+"inspect",403,raw,{**h,"Content-Type":"application/json"})
    return "PASS"


def exercise_series_browser(open_host,admin,obs,obs_a,obs_b,owner_a,owner_b,assets,browser_config):
    """Actual React/HTTP in fixed CI browser, never a real signed-in user."""
    if browser_config is None:return "NOT_RUN"
    import os
    from playwright.sync_api import sync_playwright,expect
    binary,digest,version=browser_config
    obs[0]=obs_a
    with open_host(True) as host:
        tick,calls=fixture_clock(host)
        with workspace_listener(host,assets) as url, sync_playwright() as driver:
            origin=url.removesuffix("/")
            browser=driver.chromium.launch(executable_path=str(binary),headless=True,chromium_sandbox=os.name=="nt",
                args=["--disable-background-networking","--disable-component-update","--no-first-run"])
            try:
                need(browser.version==version,"PG_SERIES_BROWSER_VERSION")
                def pair(owner):
                    obs[0]=owner
                    context=browser.new_context(viewport={"width":1280,"height":900},service_workers="block")
                    context.route("**/*",lambda route:route.continue_() if route.request.url.startswith(url) else route.abort())
                    page=context.new_page();page.set_default_timeout(10000)
                    code=host._issue_pairing(approve=lambda:True)
                    with page.expect_response(lambda r:r.url==url+"api/auth/login" and r.request.method=="POST") as paired:
                        page.goto(url+"#nova10-pair="+code,wait_until="domcontentloaded")
                    need(paired.value.status==200,"PG_SERIES_BROWSER_PAIR")
                    expect(page.locator(".app-shell")).to_be_visible()
                    return context,page,{"Origin":origin,"X-Nova10-CSRF":paired.value.json()["csrf"]}
                def exported(ctx,h):
                    res=ctx.request.get(url+"api/calendar/backup/export",headers=h)
                    need(res.status==200,"PG_SERIES_BROWSER_EXPORT");return res.body()
                def panel_tasks(page):
                    page.get_by_role("button",name="Görevler",exact=True).click()
                    return page.get_by_role("region",name="Zamanlanmış görevler",exact=True)
                def panel_backup(page):
                    page.get_by_title("Hesap menüsünü aç").click()
                    page.get_by_role("menuitem",name="Ayarlar",exact=True).click()
                    page.get_by_role("button",name="Veriler",exact=False).click()
                    return page.get_by_role("region",name="Takvim yedeği",exact=True)
                a,page,h=pair(obs_a)
                a_base=parse_series_calendar(exported(a,h))[0]
                panel=panel_tasks(page)
                panel.get_by_label("Hatırlatma",exact=True).fill("React finite series A")
                panel.get_by_label("Yerel tarih ve saat").fill("2027-01-04T10:00")
                panel.get_by_label("Saat dilimi (IANA)").fill("Europe/Istanbul")
                panel.get_by_label("Tekrar",exact=True).select_option("daily")
                panel.get_by_label("Toplam hatırlatma sayısı (2–30)").fill("3")
                panel.get_by_role("button",name="Tekrar tarihlerini önizle").click()
                preview=panel.get_by_role("region",name="Tekrar önizlemesi",exact=True)
                expect(preview.get_by_text("3 hatırlatma")).to_be_visible()
                expect(preview.get_by_text("2027-01-04 10:00 · Europe/Istanbul")).to_be_visible()
                with page.expect_response(lambda r:r.url.endswith("/api/calendar/repeat/create")) as made:
                    preview.get_by_role("button",name="Tüm hatırlatmaları kaydet").click()
                need(made.value.status==201,"PG_SERIES_BROWSER_CREATE")
                identifier=made.value.json()["series_id"]
                group_panel=panel.get_by_role("region",name="Hatırlatma serileri",exact=True)
                series_card=group_panel.get_by_role("listitem").filter(has_text="React finite series A")
                expect(series_card.get_by_text("Etkin",exact=False)).to_be_visible()
                # Explicit signed synthetic sample, never a real external measurement.
                need(not calls,"PG_SERIES_BROWSER_NO_IMPLICIT_CLOCK")
                need(a.request.post(url+"api/time-context/configure",headers=h,
                    data={"location":"İstanbul","offset_minutes":180,"confirm":True}).status==200,"PG_SERIES_BROWSER_CLOCK_CONFIGURE")
                need(a.request.post(url+"api/time-context/sync",headers=h,data={"confirm":True,"mode":"signed"}).status==200,
                     "PG_SERIES_BROWSER_SIGNED")
                host.calendar.clock._signed._worker.join(3);tick[0]+=6
                panel.get_by_role("button",name="Yenile",exact=True).click()
                expect(panel.get_by_role("button",name="Okudum",exact=True)).to_have_count(1)
                # Explicit confirmation, including a cancelled draft, no automatic action.
                series_card.get_by_role("button",name="Duraklat",exact=True).click()
                confirm=group_panel.get_by_role("region",name="Seri işlem onayı",exact=True)
                expect(confirm.get_by_role("button",name="Seri işlemini onayla")).to_be_visible()
                confirm.get_by_role("button",name="Vazgeç",exact=True).click()
                expect(series_card.get_by_text("Etkin",exact=False)).to_be_visible()
                expect(panel.get_by_role("button",name="Okudum",exact=True)).to_have_count(1)
                series_card.get_by_role("button",name="Duraklat",exact=True).click()
                with page.expect_response(lambda r:r.url.endswith("/series/"+identifier+"/pause")) as paused:
                    confirm.get_by_role("button",name="Seri işlemini onayla").click()
                need(paused.value.status==200,"PG_SERIES_BROWSER_PAUSE")
                expect(series_card.get_by_text("Duraklatıldı",exact=False)).to_be_visible()
                expect(panel.get_by_role("button",name="Okudum",exact=True)).to_have_count(0)
                series_card.get_by_role("button",name="Sürdür",exact=True).click()
                with page.expect_response(lambda r:r.url.endswith("/series/"+identifier+"/resume")) as resumed:
                    confirm.get_by_role("button",name="Seri işlemini onayla").click()
                need(resumed.value.status==200,"PG_SERIES_BROWSER_RESUME")
                expect(series_card.get_by_text("Etkin",exact=False)).to_be_visible()
                expect(panel.get_by_role("button",name="Okudum",exact=True)).to_have_count(1)
                series_card.get_by_role("button",name="Duraklat",exact=True).click()
                with page.expect_response(lambda r:r.url.endswith("/series/"+identifier+"/pause")) as paused_again:
                    confirm.get_by_role("button",name="Seri işlemini onayla").click()
                need(paused_again.value.status==200,"PG_SERIES_BROWSER_PAUSE_AGAIN")
                expect(series_card.get_by_text("Duraklatıldı",exact=False)).to_be_visible()
                raw=exported(a,h);snap=parse_series_calendar(raw)[0]
                need(len(snap.series)==1 and snap.series[0].id==identifier and snap.series[0].state=="paused" and len(calls)==1,
                     "PG_SERIES_BROWSER_V2")
                backup=panel_backup(page)
                with page.expect_download() as dl:
                    backup.get_by_role("button",name="Takvim yedeğini indir").click()
                need(dl.value.path().read_bytes()==raw,"PG_SERIES_BROWSER_DOWNLOAD")
                a.close()
                b,pb,bh=pair(obs_b)
                baseline_raw=exported(b,bh);baseline=parse_series_calendar(baseline_raw)[0]
                need(not baseline.series,"PG_SERIES_BROWSER_B_EMPTY_SERIES")
                admin.execute(f"DELETE FROM {TABLE} WHERE owner_id=%s",(owner_b,))
                target=panel_backup(pb)
                target.get_by_label("Takvim JSON yedeği").set_input_files({"name":"series.json","mimeType":"application/json","buffer":raw})
                target.get_by_role("button",name="Takvim yedeğini doğrula").click()
                expect(target.get_by_text("Seri: 1 · v2",exact=True)).to_be_visible()
                with pb.expect_response(lambda r:r.url.endswith("/api/calendar/backup/restore")) as restored:
                    target.get_by_role("button",name="Takvim geri yüklemeyi onayla").click()
                need(restored.value.status==200 and restored.value.json()["series_restored"]==1,"PG_SERIES_BROWSER_V2_RESTORE")
                expect(target.get_by_text("Takvim geri yükleme tamamlandı.")).to_be_visible()
                need(exported(b,bh)==raw,"PG_SERIES_BROWSER_V2_EXACT")
                pb.get_by_role("button",name="Sohbete dön").click()
                bpanel=panel_tasks(pb)
                expect(bpanel.get_by_role("region",name="Hatırlatma serileri").get_by_text("Duraklatıldı",exact=False)).to_be_visible()
                # Cancellation via actual UI leaves only terminal history.
                bcard=bpanel.get_by_role("region",name="Hatırlatma serileri").get_by_role("listitem").filter(has_text="React finite series A")
                bcard.get_by_role("button",name="Seriyi iptal et",exact=True).click()
                with pb.expect_response(lambda r:r.url.endswith("/series/"+identifier+"/cancel")) as cancelled:
                    bpanel.get_by_role("region",name="Seri işlem onayı").get_by_role("button",name="Seri işlemini onayla").click()
                need(cancelled.value.status==200,"PG_SERIES_BROWSER_CANCEL")
                expect(bcard.get_by_text("İptal edildi",exact=False)).to_be_visible()
                admin.execute(f"DELETE FROM {PG_SERIES} WHERE owner_id=%s",(owner_b,))
                admin.execute(f"DELETE FROM {TABLE} WHERE owner_id=%s",(owner_b,))
                v1=export_calendar(baseline.reminders)
                target=panel_backup(pb)
                target.get_by_label("Takvim JSON yedeği").set_input_files({"name":"old.json","mimeType":"application/json","buffer":v1})
                target.get_by_role("button",name="Takvim yedeğini doğrula").click()
                expect(target.get_by_text("Eski v1 yedeği: tekil hatırlatmalar olarak geri yüklenir.",exact=True)).to_be_visible()
                target.get_by_role("button",name="Takvim geri yüklemeyi onayla").click()
                expect(target.get_by_text("Takvim geri yükleme tamamlandı.")).to_be_visible()
                need(exported(b,bh)==baseline_raw,"PG_SERIES_BROWSER_V1_COMPAT")
                b.close()
                a,page,h=pair(obs_a)
                need(exported(a,h)==raw,"PG_SERIES_BROWSER_OWNER_A")
                a.close()
            finally:browser.close()
        need(sha256(binary.read_bytes()).hexdigest()==digest,"PG_SERIES_BROWSER_BINARY_CHANGED")
    for extra in snap.series:admin.execute(f"DELETE FROM {PG_SERIES} WHERE owner_id=%s AND id=%s",(owner_a,extra.id))
    base_ids={r.id for r in a_base.reminders}
    for row in snap.reminders:
        if row.id not in base_ids:admin.execute(f"DELETE FROM {TABLE} WHERE owner_id=%s AND id=%s",(owner_a,row.id))
    return "PASS"
