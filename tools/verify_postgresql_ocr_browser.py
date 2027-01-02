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
SELECTED_PDF_SHA="e2520f9420388b8edd30ea550c334d76a05a029467cfd21621e244e6689b6fc8"
# Derived with exact pypdf 7.4.2 wheel
# SHA 50c057d2928b337757944aff50d9da4f72666381f9f94f3684f490f1380bd3f7.
# The fixed browser test does not claim a new Windows native PDF parser proof.
SELECTED_PDF_RECEIPT=b'{"ok":true,"schema":"nova10.pdf-text.v1","state":"partial_text","source_sha256":"e2520f9420388b8edd30ea550c334d76a05a029467cfd21621e244e6689b6fc8","parser_version":"7.4.2","page_count":3,"text_pages":1,"ocr_performed":false,"pages":[{"page":1,"state":"text","text":"SOURCE TEXT"},{"page":2,"state":"no_extractable_text","text":""},{"page":3,"state":"no_extractable_text","text":""}]}'
SELECTED_PDF_RECEIPT_SHA="d523104ad355205c9867ac49d279c810ba36cbdd5e47efc488d4ff07ef61dd06"


class FixedSelectedPdfReceipt:
    def extract(self,source,cancel,allowed):
        require(hashlib.sha256(source).hexdigest()==SELECTED_PDF_SHA and not cancel.is_set() and allowed(),
                "PG_PDF_OCR_FIXTURE_ADMISSION")
        require(hashlib.sha256(SELECTED_PDF_RECEIPT).hexdigest()==SELECTED_PDF_RECEIPT_SHA,
                "PG_PDF_OCR_FIXTURE_RECEIPT")
        return SELECTED_PDF_RECEIPT


class SelectedAndPngOcr:
    """Only this QA transport wraps the exact existing PNG gate."""
    def __init__(self,png_bridge,native):
        self.png_bridge=png_bridge
        self.native=native
        self.engine_sha256=native.engine_sha256
        self.selected_calls=0
    def recognize(self,source,cancel,allowed):
        if source==PNG:
            return self.png_bridge.recognize(source,cancel,allowed)
        self.selected_calls+=1
        return self.native.recognize(source,cancel,allowed)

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
    selected_bridge=None
    if windows:
        from services.ocr_raster_native_bridge import InstalledRasterCandidate
        raster=InstalledRasterCandidate(package)
        require(raster.status(),"PG_PDF_OCR_BROWSER_RASTER_STATUS")
        selected_bridge=SelectedAndPngOcr(bridge,native_ocr)
        owner=KnowledgeOwner(store,FixedSelectedPdfReceipt(),session,
                             ocr_bridge=selected_bridge,raster_bridge=raster)
    else:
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
            def reopen_knowledge(page):
                page.get_by_role("button",name="Yönetim Merkezi",exact=True).click()
                nav=page.get_by_role("navigation",name="Yönetim bölümleri")
                nav.get_by_text("Bilgi Tabanı",exact=True).click()
                return page.get_by_label("Yerel OCR önizleme",exact=True)
            def intake_handoff(page,button,expected_text,source_sha,kind):
                nonlocal phase
                import re
                prefix="PG_OCR_INTAKE_"+("PNG" if kind=="png" else "PDF")+"_"
                phase=prefix+"STATUS"
                editable=expected_text.replace("\r\n","\n").replace("\r","\n").replace("\f","\n")
                writes=[]
                def watch(req):
                    if req.method in ("POST","PUT","PATCH","DELETE"):writes.append(req.method)
                page.on("request",watch)
                try:
                    with page.expect_response(lambda r:r.url==origin+"/api/knowledge/status" and r.request.method=="GET") as fresh:
                        button.click()
                    require(fresh.value.status==200,"PG_OCR_INTAKE_FRESH_STATUS")
                    phase=prefix+"PENDING"
                    intake=page.get_by_role("region",name="Yerel parça talebi",exact=True)
                    pending=intake.get_by_role("region",name="Seçilen OCR aktarımı",exact=True)
                    expect(pending).to_be_visible()
                    expect(pending.locator("pre")).to_have_text(expected_text)
                    require(pending.locator("pre").text_content()==expected_text,"PG_OCR_INTAKE_RAW_TEXT")
                    expect(pending.get_by_text(re.compile(source_sha))).to_be_visible()
                    phase=prefix+"REPLACE"
                    field=intake.get_by_label("Ruhsat OCR metni (isteğe bağlı)" if kind=="png" else "Parça listesi (her parça ayrı satır)",exact=True)
                    # Existing manual input cannot be overwritten implicitly.
                    field.fill("önceki yerel metin")
                    accept=pending.get_by_role("button",name="Ruhsat alanına al" if kind=="png" else "Parça alanına al",exact=True)
                    expect(accept).to_be_disabled()
                    pending.get_by_role("checkbox",name="Dolu hedef alanın metnini değiştirmeyi onaylıyorum.").check()
                    accept.click()
                    phase=prefix+"EDITABLE"
                    expect(field).to_have_value(editable)
                    require(field.input_value()==editable,"PG_OCR_INTAKE_EDITABLE_TEXT")
                    expect(pending).to_have_count(0)
                    phase=prefix+"PROVENANCE"
                    expect(intake.get_by_text(re.compile(source_sha))).to_be_visible()
                    original_hash=hashlib.sha256(expected_text.encode("utf-8")).hexdigest()
                    expect(intake.get_by_text(re.compile("OCR asıl metin SHA-256 "+original_hash))).to_be_visible()
                    phase=prefix+"INSPECT"
                    intake.get_by_role("button",name="Yerel talebi incele").click()
                    expect(intake.get_by_text(re.compile("Yerel kaynak SHA-256:"))).to_be_visible()
                    phase=prefix+"EDIT"
                    field.fill("elle düzenlenen metin")
                    expect(intake.get_by_text(re.compile(source_sha))).to_have_count(0)
                    phase=prefix+"CLEAR"
                    intake.get_by_role("button",name="Talebi temizle",exact=True).click()
                    expect(field).to_have_value("")
                    require(not writes,"PG_OCR_INTAKE_UNREQUESTED_WRITE")
                finally:page.remove_listener("request",watch)
            try:
                # Separate owner-approved Office fixture before OCR; no model,
                # collection mutation or persisted preview. Actual ZIP bytes.
                phase="PG_OFFICE_BROWSER_PREVIEW"
                context,page,panel=pair(obs_a)
                try:
                    from tools.test_office_preview import office_fixture
                    office=page.get_by_role("region",name="Yerel Office önizleme")
                    expect(office).to_be_visible()
                    owner_url=origin+"/api/knowledge/office/preview"
                    binding=session.current_binding()
                    def collections_snapshot():
                        return session.run_current_binding_write(binding,lambda b:store.bind(b).list_collections())
                    before_collections=collections_snapshot()
                    posts=[]
                    page.on("request",lambda req:posts.append(req.url) if req.method=="POST" and req.url==owner_url else None)
                    for kind,needle in (("docx","OEM 9807289880"),("xlsx","A1: 0012345")):
                        source=office_fixture(kind)
                        office.get_by_label("Office dosyası").set_input_files({"name":"fixture."+kind,"mimeType":"application/octet-stream","buffer":source})
                        expect(office.get_by_label("Office metni",exact=True)).to_have_count(0)
                        with page.expect_response(lambda r:r.url==owner_url and r.request.method=="POST") as finished:
                            office.get_by_role("button",name="Office metnini oku",exact=True).click()
                        reply=finished.value
                        require(reply.status==200 and reply.json()["source_sha256"]==hashlib.sha256(source).hexdigest()
                                and reply.json()["stored"] is False,phase)
                        expect(office.get_by_label("Office metni",exact=True)).to_contain_text(needle)
                        expect(office.get_by_label("Office metni",exact=True)).to_contain_text("Ön kapı sağ çıtası")
                    require(len(posts)==2 and "WEBSERVICE" not in office.get_by_label("Office metni",exact=True).text_content()
                            and collections_snapshot()==before_collections,phase)
                    phase="PG_OFFICE_BROWSER_REVOKE"
                    def revoked(route):
                        set_observation(obs_b)
                        route.continue_()
                    # Revoke immediately at the request, not before the click;
                    # deterministic pre-body admission failure.
                    page.route(owner_url,revoked)
                    with page.expect_response(lambda r:r.url==owner_url and r.request.method=="POST") as refused:
                        office.get_by_role("button",name="Office metnini oku",exact=True).click()
                    require(refused.value.status==403,phase)
                    expect(office.get_by_label("Office metni",exact=True)).to_have_count(0)
                    expect(office.get_by_text("Belge işlenemedi veya izin sona erdi. Dosya kaydedilmedi.",exact=True)).to_be_visible()
                finally:context.close()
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
                    phase="PG_OCR_INTAKE_PNG_HANDOFF"
                    before_text=panel.locator("pre").text_content()
                    intake_handoff(page,panel.get_by_role("button",name="PNG metnini yerel parça talebine aç",exact=True),before_text,SOURCE_SHA,"png")
                    panel=reopen_knowledge(page)
                    expect(panel.locator("pre")).to_have_text(before_text)
                    require(bridge.actual_calls==1,"PG_OCR_INTAKE_RERUN")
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
                    expect(panel.get_by_role("button",name="PNG metnini yerel parça talebine aç",exact=True)).to_have_count(0)
                    set_observation(obs_a)
                    expect(panel.locator("pre")).to_have_count(0)
                finally:context.close()
                phase="PG_OCR_BROWSER_OWNER_B"
                context,page,panel=pair(obs_b)
                try:
                    expect(panel.locator("pre")).to_have_count(0)
                    expect(page.get_by_label("Office metni",exact=True)).to_have_count(0)
                    require(bridge.actual_calls==2 and bridge.calls==3,"OCR_BROWSER_OWNER_COUNTS")
                finally:context.close()
                if windows:
                    phase="PG_PDF_OCR_BROWSER_FIXTURE_INGEST"
                    context,page,panel=pair(obs_a)
                    try:
                        # Use real existing UI ingestion, a pinned parser receipt
                        # for the public fixture, then actual native raster/OCR.
                        pdf=(ROOT/"tools/ocr-qa/synthetic-selected-pages.pdf").read_bytes()
                        require(hashlib.sha256(pdf).hexdigest()==SELECTED_PDF_SHA,phase)
                        admin=page.get_by_label("Yerel PDF bilgi tabanı",exact=True)
                        admin.get_by_label("Yeni koleksiyon").fill("Selected PDF OCR QA")
                        admin.get_by_role("button",name="Koleksiyon oluştur",exact=True).click()
                        select_box=admin.get_by_label("Koleksiyon",exact=True)
                        select_box.select_option(label="Selected PDF OCR QA (0)")
                        collection=select_box.input_value()
                        require(len(collection)==32,phase)
                        phase="PG_PDF_OCR_BROWSER_INGEST_ACK"
                        admin.get_by_label("PDF dosyası",exact=True).set_input_files({
                            "name":"selected-qa.pdf","mimeType":"application/pdf","buffer":pdf})
                        with page.expect_response(lambda r:r.url==origin+"/api/knowledge/ingest"
                                                  and r.request.method=="POST",timeout=15000) as pending:
                            admin.get_by_role("button",name="Seçilen PDF'yi işle ve kaydet",exact=True).click()
                        reply=pending.value
                        require(reply.status==202 and reply.json()["operation"]=="ingest"
                                and reply.json()["sha256"]==SELECTED_PDF_SHA,phase)
                        phase="PG_PDF_OCR_BROWSER_DOCUMENT_LIST"
                        expect(admin.get_by_text("selected-qa.pdf",exact=True)).to_be_visible(timeout=15000)
                        # Exact selected source and unchanged backup via scoped
                        # repository; no user data and no persistent OCR result.
                        def owned(method,*args):
                            # The browser-created native session's own binding.
                            binding=session.current_binding()
                            return session.run_current_binding_write(binding,
                                lambda b:getattr(store.bind(b),method)(*args))
                        before=owned("export_document",collection,SELECTED_PDF_SHA)
                        phase="PG_PDF_OCR_BROWSER_PAGE_SELECT"
                        admin.get_by_role("button",name="Sayfaları aç",exact=True).click()
                        expect(admin.get_by_text("selected-qa.pdf · Sayfa 1/3",exact=True)).to_be_visible()
                        expect(admin.get_by_role("button",name="Seçili PDF sayfasını OCR ile oku",exact=True)).to_have_count(0)
                        admin.get_by_label("Sayfa seç",exact=True).fill("2")
                        admin.get_by_role("button",name="Sayfayı getir",exact=True).click()
                        expect(admin.get_by_text("selected-qa.pdf · Sayfa 2/3",exact=True)).to_be_visible()
                        phase="PG_PDF_OCR_BROWSER_NATIVE_RESULT"
                        button=admin.get_by_role("button",name="Seçili PDF sayfasını OCR ile oku",exact=True)
                        with page.expect_response(lambda r:r.url==origin+"/api/knowledge/ocr/pdf-preview"
                                                  and r.request.method=="POST",timeout=10000) as pending:
                            button.click()
                        reply=pending.value
                        require(reply.status==202 and reply.json()["operation"]=="ocr_pdf_preview",phase)
                        result=admin.get_by_label("PDF OCR metni",exact=True)
                        expect(result).to_contain_text("OEM 9807289880",timeout=110000)
                        for line in ("Türkçe: Ön kapı sağ çıtası","İngilizce: FRONT RIGHT DOOR TRIM"):
                            expect(result).to_contain_text(line)
                        require(selected_bridge.selected_calls==1 and
                                owned("export_document",collection,SELECTED_PDF_SHA)==before,phase)
                        phase="PG_PDF_OCR_BROWSER_PROVENANCE"
                        admin.get_by_text("PDF OCR kaynak ve motor bilgisi",exact=True).click()
                        expect(admin.get_by_text(SELECTED_PDF_SHA,exact=True)).to_be_visible()
                        expect(admin.get_by_text(raster.renderer_sha256,exact=True)).to_be_visible()
                        phase="PG_OCR_INTAKE_PDF_HANDOFF"
                        before_text=result.text_content()
                        intake_handoff(page,admin.get_by_role("button",name="PDF sayfası metnini yerel parça talebine aç",exact=True),before_text,SELECTED_PDF_SHA,"pdf")
                        panel=reopen_knowledge(page)
                        admin=page.get_by_label("Yerel PDF bilgi tabanı",exact=True)
                        admin.get_by_label("Koleksiyon",exact=True).select_option(value=collection)
                        admin.get_by_role("button",name="Sayfaları aç",exact=True).click()
                        admin.get_by_label("Sayfa seç",exact=True).fill("2")
                        admin.get_by_role("button",name="Sayfayı getir",exact=True).click()
                        result=admin.get_by_label("PDF OCR metni",exact=True)
                        expect(result).to_have_text(before_text)
                        require(selected_bridge.selected_calls==1 and owned("export_document",collection,SELECTED_PDF_SHA)==before,phase)
                        phase="PG_PDF_OCR_BROWSER_DISCARD"
                        admin.get_by_role("button",name="PDF OCR önizlemesini kaldır",exact=True).click()
                        expect(result).to_have_count(0)
                        expect(admin.get_by_text("Sayfa 2: PDF OCR önizlemesi kaldırıldı",exact=True)).to_be_visible()
                        require(owned("export_document",collection,SELECTED_PDF_SHA)==before,phase)
                        phase="PG_PDF_OCR_BROWSER_OWNER_B"
                    finally:context.close()
                    context,page,panel=pair(obs_b)
                    try:
                        expect(page.get_by_label("PDF OCR metni",exact=True)).to_have_count(0)
                        expect(page.get_by_label("Koleksiyon",exact=True).locator("option").filter(
                            has_text="Selected PDF OCR QA")).to_have_count(0)
                    finally:context.close()
            finally:browser.close()
        phase="PG_OCR_BROWSER_CHANGED"
        require(hashlib.sha256(chromium.read_bytes()).hexdigest()==browser_sha,phase)
        return {"knowledge_ocr_browser_windows_native" if windows else "knowledge_ocr_browser_linux_fixture":"PASS",
                "ocr_intake_png_browser":"PASS","office_preview_owner_browser_fixture":"PASS",
                **({"selected_pdf_owner_browser_native":"PASS","ocr_intake_pdf_browser":"PASS"} if windows else {})}
    except Exception:
        # Assertion messages can contain response bodies or URLs. Publish only fixed phase.
        if windows:raise RuntimeError(phase) from None
        raise
    finally:
        bridge.release.set();server.stop();set_observation(obs_a)
