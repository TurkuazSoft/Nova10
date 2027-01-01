# Dosya Yolu: REPO_ROOT/tools/verify_postgresql_ocr_browser.py
# Amac: Gercek PG owner ve React ekraninda secili PNG OCR kabul.
# Modul - Python QA
# Version: 0.1.0
# Aciklama: Sabit sentetik PNG, gercek native Windows veya pinli Linux OCR.
# Bagimli Oldugu Katman: Test | WebUI | PostgreSQL
"""Developer-only browser qualification, never an alternate product endpoint."""
import hashlib
import json
import os
from pathlib import Path
import subprocess
from types import SimpleNamespace
from unittest.mock import Mock
from controllers.postgresql_workspace_controller import PostgreSQLWorkspaceController
from repositories.postgresql_workspace_preferences import PostgreSQLWorkspacePreferences
from repositories.postgresql_workspace_backup_port import PostgreSQLWorkspaceBackupPort
from services.knowledge_owner import KnowledgeOwner
from services.web_workspace_session import WorkspaceSession
from tools.control_plane_http_server import ControlPlaneHttpServer
from tools.verify_postgresql_ocr_preview import SOURCE_SHA, PNG, FixedOcrBridge, require
from tools.verify_ocr_candidate import MODELS, REQUIRED_TEXT
from tools.webui_assets import load_webui_assets

ROOT=Path(__file__).resolve().parents[1]
LINUX_ENGINE_SHA="74b76a5b994adcc18be362bf64ed5118082b2401d5d9a35242e92fc4c62e2b4b"


class FixedLinuxOcr:
    """Pinned developer-only system engine, fixed public fixture, no user upload."""
    engine_sha256=LINUX_ENGINE_SHA
    def __init__(self,tessdata):
        self.tessdata=tessdata.resolve(strict=True)
        self.engine=Path("/usr/bin/tesseract").resolve(strict=True)
        require(os.name=="posix" and hashlib.sha256(self.engine.read_bytes()).hexdigest()==LINUX_ENGINE_SHA,
                "OCR_BROWSER_ENGINE_PIN")
        for name,pin in MODELS.items():
            require(hashlib.sha256((self.tessdata/name).read_bytes()).hexdigest()==pin,"OCR_BROWSER_LANGUAGE_PIN")
    def recognize(self,source,cancel,allowed):
        require(source==PNG and not cancel.is_set() and allowed(),"OCR_BROWSER_ENGINE_ADMISSION")
        process=subprocess.run([str(self.engine),"stdin","stdout","--tessdata-dir",str(self.tessdata),
                                "-l","tur+eng","--psm","6"],input=source,capture_output=True,
                               timeout=30,check=True)
        text=process.stdout.decode("utf-8")
        require(all(line in text for line in REQUIRED_TEXT) and allowed() and not cancel.is_set(),
                "OCR_BROWSER_ENGINE_TEXT")
        return json.dumps({"schema":"nova10.ocr-preview.v1","source_sha256":SOURCE_SHA,"width":2000,
                           "height":850,"engine_sha256":LINUX_ENGINE_SHA,"text":text}).encode()


def start_blocked_via_browser(page,button,origin,bridge):
    """Keep the synchronous Playwright dispatcher alive until the intercepted
    upload reaches the server. A raw Event.wait directly after click can starve
    the route callback and therefore prevent the worker from entering at all.
    """
    with page.expect_response(lambda response:
            response.url==origin+"/api/knowledge/ocr/preview"
            and response.request.method=="POST",timeout=5000) as pending:
        button.click(timeout=4000)
    response=pending.value
    require(response.status==202,"PG_OCR_BROWSER_CANCEL_START")
    body=response.json()
    require(type(body) is dict and body.get("ok") is True
            and body.get("operation")=="ocr_preview" and body.get("sha256")==SOURCE_SHA
            and body.get("phase")=="running"
            and isinstance(body.get("job_id"),str) and len(body["job_id"])==32,
            "PG_OCR_BROWSER_CANCEL_START")
    require(not bridge.release.is_set(),"PG_OCR_BROWSER_CANCEL_START")


def cancel_via_browser(page,button,origin,bridge):
    """A click schedules Fetch; wait for server acknowledgement before
    releasing the blocked fixture. A rejected response cannot release it.
    No production cancellation behavior or browser sandbox setting changes.
    """
    with page.expect_response(lambda response:
            response.url==origin+"/api/knowledge/cancel"
            and response.request.method=="POST",timeout=5000) as pending:
        button.click(timeout=4000)
    response=pending.value
    require(response.status==200,"PG_OCR_BROWSER_CANCEL_ACK")
    body=response.json()
    require(type(body) is dict and body.get("ok") is True and body.get("cancelled") is True,
            "PG_OCR_BROWSER_CANCEL_ACK")
    require(bridge.allowed_after is None and not bridge.release.is_set(),"PG_OCR_BROWSER_CANCEL_ACK")
    bridge.release.set()


def verify_ocr_browser(store, data, admission, set_observation, obs_a, obs_b, chromium, tessdata=None):
    """Fixed owner fixture, actual native OCR on Windows; pinned Linux remains optional."""
    import psycopg
    from playwright.sync_api import sync_playwright,expect
    chromium=chromium.resolve(strict=True)
    browser_sha=hashlib.sha256(chromium.read_bytes()).hexdigest()
    windows=os.name=="nt"
    if windows:
        require(os.environ.get("GITHUB_ACTIONS")=="true" and
                os.environ.get("GITHUB_REPOSITORY")=="TurkuazSoft/Nova10" and
                os.environ.get("NOVA10_PG_FIXED_QA")=="synthetic-only" and
                browser_sha==os.environ.get("NOVA10_OCR_BROWSER_SHA"),
                "PG_OCR_BROWSER_WINDOWS_SCOPE")
        from services.ocr_native_bridge import InstalledOcrCandidate
        package=Path(os.environ["NOVA10_OCR_QA_PACKAGE"]).resolve(strict=True)
        require(package.parent==Path(os.environ["RUNNER_TEMP"]).resolve(strict=True)
                and package.name.startswith("nova10-ocr-owner-"),"PG_OCR_BROWSER_PACKAGE")
        native_ocr=InstalledOcrCandidate(package)
        require(native_ocr.status(),"PG_OCR_BROWSER_NATIVE_STATUS")
    else:
        require(os.name=="posix" and os.geteuid()!=0 and tessdata is not None,"PG_OCR_BROWSER_LINUX_SCOPE")
        native_ocr=FixedLinuxOcr(tessdata)
    session=WorkspaceSession()
    repository=PostgreSQLWorkspacePreferences(data,admission)
    backup=PostgreSQLWorkspaceBackupPort(session,repository)
    bridge=FixedOcrBridge(native_ocr,stall_seconds=15)
    owner=KnowledgeOwner(store,Mock(),session,ocr_bridge=bridge)
    controller=PostgreSQLWorkspaceController(session,repository,psycopg.Error,
        assets=load_webui_assets(ROOT/"webui/dist"),backup=backup,local_admission=admission,knowledge_owner=owner)
    native=Mock();native.handle.return_value=SimpleNamespace(status_code=401,body={"ok":False},request_id="fixture")
    server=ControlPlaneHttpServer(native,"127.0.0.1",0,5,16384,web_workspace=controller)
    host,port=server.start();origin=f"http://{host}:{port}"
    phase="PG_OCR_BROWSER_LAUNCH"
    try:
        with sync_playwright() as driver:
            # Only a fresh fixture browser profile, no user cookies or remote page reads.
            browser=driver.chromium.launch(executable_path=str(chromium),headless=True,chromium_sandbox=True,
                args=["--disable-background-networking","--disable-component-update","--no-first-run"])
            if windows:
                phase="PG_OCR_BROWSER_VERSION"
                require(browser.version==os.environ.get("NOVA10_OCR_BROWSER_VERSION"),
                        "PG_OCR_BROWSER_VERSION")
            phase="PG_OCR_BROWSER_PAIR"
            def pair(obs):
                set_observation(obs)
                code=session.issue(bind=admission.bind)
                context=browser.new_context(viewport={"width":1280,"height":900},service_workers="block")
                context.route("**/*",lambda route:route.continue_() if route.request.url.startswith(origin+"/") else route.abort())
                page=context.new_page()
                page.set_default_timeout(15000)
                page.goto(origin+"/#nova10-pair="+code,wait_until="domcontentloaded")
                expect(page.locator(".app-shell")).to_be_visible()
                require("#nova10-pair" not in page.url,"OCR_BROWSER_HANDOFF")
                page.get_by_role("button",name="Yönetim Merkezi",exact=True).click()
                nav=page.get_by_role("navigation",name="Yönetim bölümleri")
                expect(nav.get_by_text("Kullanıcılar",exact=True)).to_have_count(0)
                nav.get_by_text("Bilgi Tabanı",exact=True).click()
                panel=page.get_by_label("Yerel OCR önizleme",exact=True)
                expect(panel).to_be_visible()
                expect(panel.get_by_label("OCR için PNG")).to_be_enabled()
                return context,page,panel
            def select(panel):
                expect(panel.get_by_label("OCR için PNG")).to_be_enabled()
                panel.get_by_label("OCR için PNG").set_input_files({"name":"fixture.png","mimeType":"image/png","buffer":PNG})
                expect(panel.get_by_text("Kaynak SHA-256: "+SOURCE_SHA,exact=True)).to_be_visible()
            try:
                context,page,panel=pair(obs_a)
                try:
                    phase="PG_OCR_BROWSER_SELECT"
                    select(panel)
                    require(bridge.calls==0,"OCR_BROWSER_EXPLICIT")
                    phase="PG_OCR_BROWSER_NATIVE_TEXT"
                    bridge.arm()
                    panel.get_by_role("button",name="Seçilen PNG'yi OCR ile oku",exact=True).click()
                    expect(panel.get_by_text("Geçici OCR önizlemesi",exact=True)).to_be_visible(timeout=55000)
                    for line in REQUIRED_TEXT:
                        expect(panel.locator("pre")).to_contain_text(line)
                    expect(panel.get_by_text("Doğrulanmamış metin · Güven puanı bilinmiyor · Kaydedilmedi",exact=True)).to_be_visible()
                    require(bridge.actual_calls==1,"OCR_BROWSER_NATIVE_COUNT")
                    phase="PG_OCR_BROWSER_PROVENANCE"
                    panel.get_by_text("OCR kaynak ve motor bilgisi",exact=True).click()
                    expect(panel.get_by_text(native_ocr.engine_sha256,exact=True)).to_be_visible()
                    phase="PG_OCR_BROWSER_MOBILE"
                    page.set_viewport_size({"width":390,"height":844})
                    require(page.evaluate("document.documentElement.scrollWidth <= window.innerWidth"),"OCR_BROWSER_MOBILE")
                    phase="PG_OCR_BROWSER_DISCARD"
                    panel.get_by_role("button",name="OCR önizlemesini kaldır",exact=True).click()
                    expect(panel.locator("pre")).to_have_count(0)
                    expect(panel.get_by_text("OCR önizlemesi kaldırıldı",exact=True)).to_be_visible()
                    phase="PG_OCR_BROWSER_CANCEL_SELECT"
                    select(panel)
                    bridge.arm(blocked=True)
                    phase="PG_OCR_BROWSER_CANCEL_START"
                    start_blocked_via_browser(page,panel.get_by_role("button",name="Seçilen PNG'yi OCR ile oku",exact=True),origin,bridge)
                    phase="PG_OCR_BROWSER_CANCEL_ENTERED"
                    require(bridge.entered.wait(3),phase)
                    phase="PG_OCR_BROWSER_CANCEL_ACK"
                    cancel_via_browser(page,panel.get_by_role("button",name="OCR'yi iptal et",exact=True),origin,bridge)
                    phase="PG_OCR_BROWSER_CANCEL_REAP"
                    owner._thread.join(8)
                    require(not owner._thread.is_alive(),"PG_OCR_BROWSER_CANCEL_REAP")
                    phase="PG_OCR_BROWSER_CANCEL_NO_NATIVE"
                    require(bridge.allowed_after is False and bridge.actual_calls==1,"PG_OCR_BROWSER_CANCEL_NO_NATIVE")
                    phase="PG_OCR_BROWSER_CANCEL_RENDER"
                    expect(panel.get_by_text("OCR önizlemesi kaldırıldı",exact=True)).to_be_visible()
                    expect(panel.locator("pre")).to_have_count(0)
                    phase="PG_OCR_BROWSER_REVOKE"
                    select(panel);bridge.arm()
                    panel.get_by_role("button",name="Seçilen PNG'yi OCR ile oku",exact=True).click()
                    expect(panel.locator("pre")).to_contain_text(REQUIRED_TEXT[0],timeout=55000)
                    set_observation(obs_b)
                    expect(panel.locator("pre")).to_have_count(0,timeout=10000)
                    set_observation(obs_a)
                    expect(panel.locator("pre")).to_have_count(0)
                finally:context.close()
                phase="PG_OCR_BROWSER_OWNER_B"
                context,page,panel=pair(obs_b)
                try:
                    expect(panel.locator("pre")).to_have_count(0)
                    require(bridge.actual_calls==2 and bridge.calls==3,"OCR_BROWSER_OWNER_COUNTS")
                finally:context.close()
            finally:browser.close()
        phase="PG_OCR_BROWSER_CHANGED"
        require(hashlib.sha256(chromium.read_bytes()).hexdigest()==browser_sha,phase)
        return {"knowledge_ocr_browser_windows_native" if windows else "knowledge_ocr_browser_linux_fixture":"PASS"}
    except Exception:
        # Assertion messages can contain response bodies or URLs. Publish only fixed phase.
        if windows:raise RuntimeError(phase) from None
        raise
    finally:
        bridge.release.set();server.stop();set_observation(obs_a)
