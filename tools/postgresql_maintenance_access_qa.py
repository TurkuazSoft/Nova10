# Dosya Yolu: REPO_ROOT/tools/postgresql_maintenance_access_qa.py
# Amac: Gercek PG urun rolunde Gozcu HTTP ve React sahip siniri
# Modul - Python QA | Version: 0.1.0
"""Only disposable fixture roles; no real owner or external reporting."""
import json
from contextlib import contextmanager
from pathlib import Path
from tempfile import TemporaryDirectory
from tools.postgresql_workspace_host import _open_workspace_roles
from tools.postgresql_local_workspace import workspace_listener
from tools.postgresql_local_model_qa import login,request,need

HEALTH="/api/maintenance/health"


@contextmanager
def _maintenance_stage(code):
    # Keep a closed failure stage, never emit a raw Playwright/SQL/native
    # exception or accidentally report a cleanup phase as the root failure.
    from tools.postgresql_qa_diagnostics import safe_child_codes
    try:
        yield
    except Exception as exc:
        if isinstance(exc,RuntimeError):
            known=safe_child_codes("RuntimeError: "+str(exc))
            if known!=("PG_DIAG_UNCLASSIFIED",):
                raise RuntimeError(",".join(known)) from None
        raise RuntimeError(code) from None


def exercise_health(open_host,obs,a,b):
    obs[0]=a
    with open_host(False) as host,workspace_listener(host,{}) as url:
        h=login(url,host)
        me,_=request(url,"GET","/api/auth/me",200,headers=h)
        need("owner_maintenance" not in me,"PG_MAINTENANCE_DEFAULT")
        request(url,"GET",HEALTH,403,headers=h)
    with open_host(True) as host,workspace_listener(host,{}) as url:
        request(url,"GET",HEALTH,403)
        h=login(url,host)
        before,_=request(url,"GET","/api/workspace/backup/export",200,headers=h,raw=True)
        me,_=request(url,"GET","/api/auth/me",200,headers=h)
        need(me["owner_maintenance"] is True and me["role"]=="user" and "admin.panel.view" not in me["permissions"],
             "PG_MAINTENANCE_OWNER_ADVERTISEMENT")
        request(url,"GET",HEALTH,403,headers={**h,"X-Nova10-CSRF":"invalid"})
        request(url,"GET",HEALTH,403,headers={**h,"Origin":"https://invalid.example"})
        request(url,"POST",HEALTH,404,{},h)
        result,_=request(url,"GET",HEALTH,200,headers=h)
        report=result["report"]
        need(report["database"]["status"]=="ready" and report["metrics"]["logical_cpus"]>0
             and report["local_only"] and not report["action_authority"] and not report["external_reporting"]
             and report["model_advice"]=="not_run" and report["runtime_graph"] is None,
             "PG_MAINTENANCE_HTTP_MEASURE")
        raw=json.dumps(result,ensure_ascii=False)
        need("A - Türkçe" not in raw and a.sid_sha256 not in raw and b.sid_sha256 not in raw and "B - Türkçe" not in raw,
             "PG_MAINTENANCE_HTTP_PRIVATE")
        request(url,"GET","/api/admin/users",(403,404),headers=h)
        need(request(url,"GET","/api/workspace/backup/export",200,headers=h,raw=True)[0]==before,
             "PG_MAINTENANCE_HTTP_DATA_CHANGED")
        obs[0]=b
        request(url,"GET",HEALTH,403,headers=h)
        hb=login(url,host)
        me,_=request(url,"GET","/api/auth/me",200,headers=hb)
        need("owner_maintenance" not in me and me["workspace_ready"],"PG_MAINTENANCE_HTTP_OTHER_OWNER")
        request(url,"GET",HEALTH,403,headers=hb)
        obs[0]=a;h=login(url,host)
        request(url,"GET",HEALTH,200,headers=h)
    return "PASS"


def exercise_browser(open_host,obs,a,b,assets,config):
    if config is None:return "NOT_RUN"
    import os
    from playwright.sync_api import sync_playwright,expect
    binary,digest,version=config
    obs[0]=a
    with open_host(True) as host,workspace_listener(host,assets) as url,sync_playwright() as driver:
        browser=driver.chromium.launch(executable_path=str(binary),headless=True,chromium_sandbox=os.name=="nt",
            args=["--disable-background-networking","--disable-component-update","--no-first-run"])
        try:
            need(browser.version==version,"PG_MAINTENANCE_BROWSER_VERSION")
            def pair(owner):
                obs[0]=owner
                context=browser.new_context(viewport={"width":1280,"height":900},service_workers="block")
                context.route("**/*",lambda route:route.continue_() if route.request.url.startswith(url) else route.abort())
                page=context.new_page();page.set_default_timeout(10000)
                code=host._issue_pairing(approve=lambda:True)
                with page.expect_response(lambda r:r.url==url+"api/auth/login" and r.request.method=="POST") as paired:
                    page.goto(url+"#nova10-pair="+code,wait_until="domcontentloaded")
                need(paired.value.status==200,"PG_MAINTENANCE_BROWSER_PAIR")
                expect(page.locator(".app-shell")).to_be_visible()
                return context,page,{"Origin":url.removesuffix("/"),"X-Nova10-CSRF":paired.value.json()["csrf"]}
            stage="PG_MAINTENANCE_BROWSER_PAIR_A"
            ctx,page,h=pair(a)
            stage="PG_MAINTENANCE_BROWSER_OPEN"
            calls=[]
            page.on("request",lambda r:calls.append(1) if r.url==url+HEALTH.removeprefix("/") else None)
            page.get_by_role("button",name="Yönetim Merkezi",exact=True).click()
            page.get_by_role("button",name="Gözcü",exact=True).click()
            panel=page.get_by_role("region",name="Nova10 Gözcü",exact=True)
            expect(panel).to_be_visible()
            need(not calls,"PG_MAINTENANCE_BROWSER_NO_IMPLICIT_PROBE")
            stage="PG_MAINTENANCE_BROWSER_REQUEST"
            with page.expect_response(lambda r:r.url==url+HEALTH.removeprefix("/")) as sampled:
                panel.get_by_role("button",name="Sağlık raporu al",exact=True).click()
            need(sampled.value.status==200,"PG_MAINTENANCE_BROWSER_SAMPLE")
            stage="PG_MAINTENANCE_BROWSER_RESULT_REGION"
            expect(panel.get_by_role("region",name="Yerel sağlık sonucu")).to_be_visible()
            expect(panel.get_by_text("Kullanılabilir RAM",exact=True)).to_be_visible()
            need(len(calls)==1,"PG_MAINTENANCE_BROWSER_ONE_CLICK")
            ctx.close()
            stage="PG_MAINTENANCE_BROWSER_OTHER_OWNER"
            ctx,page,h=pair(b)
            page.get_by_role("button",name="Yönetim Merkezi",exact=True).click()
            expect(page.get_by_role("button",name="Gözcü",exact=True)).to_have_count(0)
            need(ctx.request.get(url+HEALTH.removeprefix("/"),headers=h).status==403,"PG_MAINTENANCE_BROWSER_SCOPE")
            ctx.close()
        except Exception as exc:
            from tools.postgresql_qa_diagnostics import safe_child_codes
            known=safe_child_codes("RuntimeError: "+str(exc)) if isinstance(exc,RuntimeError) else ("PG_DIAG_UNCLASSIFIED",)
            raise RuntimeError(",".join(known) if known!=("PG_DIAG_UNCLASSIFIED",) else locals().get("stage","PG_MAINTENANCE_BROWSER_SETUP")) from None
        finally:browser.close()
    return "PASS"


def verify_product_maintenance(port,passwords,a,b,custody,*,phase=lambda _:None):
    from tools.postgresql_research_qa import browser_input
    from tools.webui_assets import load_webui_assets
    obs=[a]
    with TemporaryDirectory(prefix="nova10-maintenance-http-") as root:
        @contextmanager
        def open_host(enabled):
            with _open_workspace_roles(port,passwords.__getitem__,observe=lambda:obs[0],custody=custody) as host:
                if enabled:
                    def guard():
                        custody()
                        return obs[0]==a
                    host._install_owner_maintenance(expected=a,instance_guard=guard,resource_root=Path(root).resolve())
                yield host
        phase("MAINTENANCE_HEALTH_HTTP")
        with _maintenance_stage("PG_MAINTENANCE_HTTP_FIXTURE"):
            http=exercise_health(open_host,obs,a,b)
        config=browser_input()
        assets=load_webui_assets(Path(__file__).resolve().parents[1]/"webui/dist") if config else {}
        phase("MAINTENANCE_HEALTH_BROWSER")
        with _maintenance_stage("PG_MAINTENANCE_BROWSER_SETUP"):
            browser=exercise_browser(open_host,obs,a,b,assets,config)
        phase("MAINTENANCE_ADVICE_HTTP")
        advice_http=verify_advice_http(open_host,obs,a,b)
        phase("MAINTENANCE_ADVICE_BROWSER")
        advice_browser=verify_advice_browser(open_host,obs,a,b,assets,config)
    return {"maintenance_owner_http_fixture":http,"maintenance_owner_browser_fixture":browser,
            "maintenance_advice_owner_http_fixture":advice_http,"maintenance_advice_owner_browser_fixture":advice_browser}


def verify_native_maintenance(job,prepared,password,a):
    """Native protected root and exact Job listener, not physical owner login."""
    from services.project_memory_session import WindowsAccountObservation
    from tools.postgresql_workspace_host import open_owned_vault_workspace
    # Owner d enrolled by preceding mandatory native series test.
    b=WindowsAccountObservation("d"*64,(11,12),5);obs=[a]
    def open_host(enabled):
        return open_owned_vault_workspace(job,prepared,password,fixture=True,
            observe=lambda:obs[0],enable_maintenance=enabled)
    with _maintenance_stage("PG_MAINTENANCE_NATIVE_FIXTURE"):
        return exercise_health(open_host,obs,a,b)


ADVICE_LIST="/api/maintenance/models"
ADVICE="/api/maintenance/advice"


def verify_advice_http(open_host,obs,a,b):
    """Real PG owner/HTTP and local socket; only model result is synthetic."""
    from threading import Event
    from concurrent.futures import ThreadPoolExecutor
    from tools.test_maintenance_model_advice import server,MODEL,DIGEST
    from tools.test_owner_maintenance_advice_access import fixture_transport
    from services.portable_ollama_runtime import PortableOllamaRuntime
    from services.owner_maintenance import MaintenanceMetrics
    from unittest.mock import patch
    choice={"model":MODEL,"digest":DIGEST,"confirm":True}
    entered=Event();release=Event();block=[False]
    def paused(_):
        if block[0]:entered.set();release.wait(8)
    try:
        with TemporaryDirectory(prefix="nova10-advice-fixture-") as root,server(change=paused) as (model_port,calls),fixture_transport(model_port):
            def runtime():
                r=PortableOllamaRuntime(Path(root).resolve())
                r.require_ready=lambda:None  # exact synthetic owned-engine fixture only
                return r
            obs[0]=a
            with open_host(False) as host,workspace_listener(host,{},portable_runtime=runtime()) as url:
                h=login(url,host)
                request(url,"POST",ADVICE_LIST,403,{"confirm":True},h)
                me,_=request(url,"GET","/api/auth/me",200,headers=h)
                need("owner_maintenance_advice" not in me and not calls,"PG_ADVICE_NOT_OWNER")
            with open_host(True) as host,workspace_listener(host,{}) as url:
                h=login(url,host)
                request(url,"POST",ADVICE_LIST,403,{"confirm":True},h)
                need(not calls,"PG_ADVICE_NO_MODEL_SCOPE")
            with open_host(True) as host,workspace_listener(host,{},portable_runtime=runtime()) as url:
                h=login(url,host)
                me,_=request(url,"GET","/api/auth/me",200,headers=h)
                need(me.get("owner_maintenance_advice") is True and me.get("owner_maintenance") is True
                     and not calls,"PG_ADVICE_EXPLICIT_SCOPE")
                request(url,"POST",ADVICE_LIST,403,{"confirm":True},{**h,"Origin":"https://invalid.example"})
                request(url,"POST",ADVICE,403,choice,{**h,"X-Nova10-CSRF":"wrong"})
                for invalid in ({},{**choice,"report":{}},{**choice,"digest":"wrong"},{**choice,"confirm":False}):
                    request(url,"POST",ADVICE,400,invalid,h)
                need(not calls,"PG_ADVICE_INPUT_DENIED")
                before,_=request(url,"GET","/api/workspace/backup/export",200,headers=h,raw=True)
                listed,_=request(url,"POST",ADVICE_LIST,200,{"confirm":True},h)
                need(listed["models"]==[{"name":MODEL,"digest":DIGEST}],"PG_ADVICE_EXACT_LIST")
                # No finding from client, real SELECT1 under admitted owner;
                # known synthetic resource readings qualify the model payload.
                with patch.object(host._controller._maintenance,"_metrics",return_value=MaintenanceMetrics(4,30,1024,100,1000,50)):
                    # Stale-tag denial needs a measured finding; a clean report
                    # intentionally never contacts even the selected model.
                    request(url,"POST",ADVICE,503,{**choice,"digest":"b"*64},h)
                    good,_=request(url,"POST",ADVICE,200,choice,h)
                    report,advice=good["report"],good["advice"]
                    need(advice["status"]=="prioritized" and advice["primary"] in report["findings"]
                         and advice["report_fingerprint"]==report["fingerprint"]
                         and {"DISK_LOW","RAM_LOW"}<=set(report["findings"]),"PG_ADVICE_HTTP_OUTPUT")
                    sent=[c for c in calls if c[:2]==("POST","/api/chat")]
                    need(len(sent)==1 and "user_data" not in sent[0][2]["messages"][1]["content"]
                         and "A - Türkçe" not in json.dumps(sent[0]),"PG_ADVICE_MODEL_SCOPE")
                    need(request(url,"GET","/api/workspace/backup/export",200,headers=h,raw=True)[0]==before,
                         "PG_ADVICE_DATA_UNCHANGED")
                    block[0]=True
                    with ThreadPoolExecutor(max_workers=1) as worker:
                        future=worker.submit(request,url,"POST",ADVICE,403,choice,h)
                        need(entered.wait(5),"PG_ADVICE_REVOKE_ENTERED")
                        try:
                            request(url,"POST",ADVICE_LIST,429,{"confirm":True},h)
                            obs[0]=b
                            future.result(timeout=8)
                            need(calls[-1][:2]==("POST","/api/chat"),"PG_ADVICE_REVOKE_NO_FOLLOWUP")
                        finally:release.set()
                other=login(url,host)
                me,_=request(url,"GET","/api/auth/me",200,headers=other)
                need("owner_maintenance_advice" not in me and me["workspace_ready"],"PG_ADVICE_OTHER_OWNER")
                request(url,"POST",ADVICE,403,choice,other)
    finally:release.set()
    return "PASS"


def verify_advice_browser(open_host,obs,a,b,assets,config):
    if config is None:return "NOT_RUN"
    import os
    from playwright.sync_api import sync_playwright,expect
    from tools.test_maintenance_model_advice import server,MODEL
    from tools.test_owner_maintenance_advice_access import fixture_transport
    from services.portable_ollama_runtime import PortableOllamaRuntime
    from services.owner_maintenance import MaintenanceMetrics
    from unittest.mock import patch
    binary,digest,version=config
    obs[0]=a
    with TemporaryDirectory(prefix="nova10-advice-browser-") as root,server() as (model_port,calls),fixture_transport(model_port):
        runtime=PortableOllamaRuntime(Path(root).resolve());runtime.require_ready=lambda:None
        with open_host(True) as host,workspace_listener(host,assets,portable_runtime=runtime) as url,sync_playwright() as driver:
            with patch.object(host._controller._maintenance,"_metrics",return_value=MaintenanceMetrics(4,30,1024,100,1000,50)):
                browser=driver.chromium.launch(executable_path=str(binary),headless=True,chromium_sandbox=os.name=="nt",
                    args=["--disable-background-networking","--disable-component-update","--no-first-run"])
                try:
                    need(browser.version==version,"PG_ADVICE_BROWSER_VERSION")
                    def pair(owner):
                        obs[0]=owner
                        context=browser.new_context(viewport={"width":1280,"height":900},service_workers="block")
                        context.route("**/*",lambda route:route.continue_() if route.request.url.startswith(url) else route.abort())
                        page=context.new_page();page.set_default_timeout(10000)
                        code=host._issue_pairing(approve=lambda:True)
                        with page.expect_response(lambda r:r.url==url+"api/auth/login" and r.request.method=="POST") as paired:
                            page.goto(url+"#nova10-pair="+code,wait_until="domcontentloaded")
                        need(paired.value.status==200,"PG_ADVICE_BROWSER_PAIR")
                        expect(page.locator(".app-shell")).to_be_visible()
                        return context,page
                    ctx,page=pair(a)
                    page.get_by_role("button",name="Yönetim Merkezi",exact=True).click()
                    page.get_by_role("button",name="Gözcü",exact=True).click()
                    panel=page.get_by_role("region",name="Nova10 Gözcü",exact=True)
                    need(not calls,"PG_ADVICE_BROWSER_NO_IMPLICIT_MODEL")
                    with page.expect_response(lambda r:r.url==url+ADVICE_LIST.removeprefix("/")) as listed:
                        panel.get_by_role("button",name="Kurulu yerel modelleri listele").click()
                    need(listed.value.status==200,"PG_ADVICE_BROWSER_LIST")
                    start=panel.get_by_role("button",name="Yeniden ölç ve seçili modelle öneri al")
                    expect(start).to_be_disabled()
                    panel.get_by_label("Gözcü modeli").select_option(MODEL)
                    expect(start).to_be_enabled()
                    need(not [c for c in calls if c[0]=="POST"],"PG_ADVICE_BROWSER_NO_AUTO_RANK")
                    with page.expect_response(lambda r:r.url==url+ADVICE.removeprefix("/")) as advised:
                        start.click()
                    need(advised.value.status==200,"PG_ADVICE_BROWSER_RESULT")
                    expect(panel.get_by_text("modelinin seçtiği öncelik:",exact=False)).to_be_visible()
                    need(len([c for c in calls if c[:2]==("POST","/api/chat")])==1,"PG_ADVICE_BROWSER_SINGLE")
                    ctx.close()
                    ctx,page=pair(b)
                    page.get_by_role("button",name="Yönetim Merkezi",exact=True).click()
                    expect(page.get_by_role("button",name="Gözcü",exact=True)).to_have_count(0)
                    ctx.close()
                finally:browser.close()
    return "PASS"
