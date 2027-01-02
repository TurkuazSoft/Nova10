# Dosya Yolu: REPO_ROOT/tools/postgresql_research_qa.py
# Amac: Gercek PG enrollment ile sabit yerel SearXNG HTTP ve revoke kabul.
# Modul - Python QA | BURAK DEV STANDARD
"""Disposable owner fixture, not native provider installation or external search."""
from concurrent.futures import ThreadPoolExecutor
from contextlib import contextmanager
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import json
import os
from threading import Event, Thread
from urllib.parse import parse_qs
from unittest.mock import patch
from controllers.postgresql_workspace_controller import PostgreSQLWorkspaceController
from repositories.postgresql_workspace_preferences import PostgreSQLWorkspacePreferences
from repositories.postgresql_workspace_backup_port import PostgreSQLWorkspaceBackupPort
from services.web_workspace_research import WorkspaceResearch
from services.web_workspace_session import WorkspaceSession
from tools.postgresql_workspace_http_qa import _server, _login

QUERY="Türkçe OEM ön kapı 9807289880"
SOURCE={"title":"Sentetik kapı","url":"https://example.com/door","snippet":"Ön kapı 9807289880"}
PAGE={"url":SOURCE["url"],"text":"Sentetik sayfa metni 9807289880 Türkçe","sha256":"c"*64}
SELECT={"provider":"searxng-local","confirm":True}
SEARCH={"query":QUERY,"confirm":True}

def require(ok,code):
    if not ok:raise RuntimeError(code)

@contextmanager
def provider():
    entered,release=Event(),Event()
    captures=[]
    class Handler(BaseHTTPRequestHandler):
        def do_POST(self):
            body=self.rfile.read(int(self.headers["Content-Length"]))
            captures.append((self.path,dict(self.headers),parse_qs(body.decode("ascii"))))
            entered.set()
            if release.wait(5):
                try:
                    self.send_response(200)
                    self.send_header("Content-Type","application/json")
                    self.end_headers()
                    self.wfile.write(json.dumps({"results":[{"title":SOURCE["title"],"url":SOURCE["url"],
                                                             "content":SOURCE["snippet"]}]}).encode())
                except OSError:pass
        def log_message(self,*_):pass
    server=ThreadingHTTPServer(("127.0.0.1",0),Handler)
    thread=Thread(target=server.serve_forever,daemon=True)
    thread.start()
    try:yield server.server_address[1],entered,release,captures
    finally:
        release.set()
        server.shutdown();server.server_close();thread.join(3)

def browser_input():
    """The existing fixed Windows browser candidate, or explicit Linux QA input."""
    from pathlib import Path
    from hashlib import sha256
    name="NOVA10_OCR_BROWSER_QA" if os.name=="nt" else "NOVA10_RESEARCH_BROWSER_QA"
    value=os.environ.get(name)
    if not value:return None
    path=Path(value).resolve(strict=True)
    digest=sha256(path.read_bytes()).hexdigest()
    if os.name=="nt":
        require(os.environ.get("GITHUB_ACTIONS")=="true" and
                os.environ.get("GITHUB_REPOSITORY")=="TurkuazSoft/Nova10" and
                os.environ.get("NOVA10_PG_FIXED_QA")=="synthetic-only" and
                digest==os.environ.get("NOVA10_OCR_BROWSER_SHA"),"PG_RESEARCH_BROWSER_WINDOWS_SCOPE")
        version=os.environ.get("NOVA10_OCR_BROWSER_VERSION")
    else:
        require(os.geteuid()!=0 and digest==os.environ.get("NOVA10_RESEARCH_BROWSER_SHA"),
                "PG_RESEARCH_BROWSER_LINUX_SCOPE")
        version=os.environ.get("NOVA10_RESEARCH_BROWSER_VERSION")
    require(bool(version),"PG_RESEARCH_BROWSER_VERSION")
    return path,digest,version


def exercise_dataset_browser(page):
    """Actual local file preview/download in native-owner admitted React UI."""
    from pathlib import Path
    from hashlib import sha256
    from playwright.sync_api import expect
    rows=[{"input":f"Synthetic QA private-mark {i}","output":f"Yanıt {i}",
           "source":"synthetic","license":"CC0","group":f"g{i}","split":split}
          for i,split in enumerate(("train","validation","test"))]
    def encoded(values):
        return ("\n".join(json.dumps(row,ensure_ascii=False,separators=(",",":")) for row in values)+"\n").encode()
    source=encoded(rows)
    uploads=[]
    def request(req):
        if req.method in ("POST","PUT","PATCH") or "private-mark" in (req.post_data or ""):
            uploads.append(req.method)
    page.on("request",request)
    try:
        page.get_by_role("button",name="Yönetim Merkezi",exact=True).click()
        nav=page.get_by_role("navigation",name="Yönetim bölümleri")
        expect(nav.get_by_text("Kullanıcılar",exact=True)).to_have_count(0)
        nav.get_by_text("Veri Seti Merkezi",exact=True).click()
        panel=page.get_by_role("region",name="Veri Seti Merkezi",exact=True)
        field=panel.get_by_label("JSONL seç",exact=False)
        def choose(raw):
            field.set_input_files({"name":"synthetic.jsonl","mimeType":"application/json","buffer":raw})
        choose(source)
        expect(panel.get_by_text("3 kayıt doğrulandı")).to_be_visible()
        expect(panel.get_by_text(sha256(source).hexdigest(),exact=True)).to_be_visible()
        for button in panel.get_by_role("button",name="İndir",exact=True).all():
            expect(button).to_be_disabled()
        summary=panel.get_by_role("button",name="Özet ve SHA-256 indir")
        expect(summary).to_be_disabled()
        panel.get_by_role("checkbox").check()
        outputs={}
        for i,button in enumerate(panel.get_by_role("button",name="İndir",exact=True).all()):
            with page.expect_download() as dl:button.click()
            binary=Path(dl.value.path()).read_bytes()
            split=rows[i]["split"]
            require(dl.value.suggested_filename==f"nova10-{split}.jsonl" and binary==encoded([rows[i]]),"PG_DATASET_EXPORT")
            outputs[split]={"count":1,"sha256":sha256(binary).hexdigest()}
        with page.expect_download() as dl:summary.click()
        packet=json.loads(Path(dl.value.path()).read_bytes())
        require(packet=={"schema":"nova10.dataset.preview.v1","source_sha256":sha256(source).hexdigest(),"count":3,"parts":outputs},"PG_DATASET_MANIFEST")
        panel.get_by_text("Yanıt düzelt ve sürüm hazırla",exact=True).click()
        panel.get_by_label("Düzeltilmiş yanıt").fill("Düzeltilmiş Türkçe yanıt")
        panel.get_by_label("Düzeltme nedeni").fill("Synthetic reviewed correction")
        panel.get_by_label("Düzeltme kaynağı").fill("Synthetic reference")
        panel.get_by_role("button",name="Düzeltmeyi uygula").click()
        expect(panel.get_by_text("1 düzeltme hazır.",exact=False)).to_be_visible()
        expect(summary).to_be_disabled()
        revision=panel.get_by_role("button",name="Düzeltilmiş JSONL indir")
        expect(revision).to_be_disabled()
        panel.get_by_role("checkbox").check()
        revised=[dict(rows[0],output="Düzeltilmiş Türkçe yanıt"),*rows[1:]]
        with page.expect_download() as dl:revision.click()
        binary=Path(dl.value.path()).read_bytes()
        require(binary==encoded(revised),"PG_DATASET_REVISION_EXPORT")
        with page.expect_download() as dl:summary.click()
        packet=json.loads(Path(dl.value.path()).read_bytes())
        require(packet["schema"]=="nova10.dataset.revision.v1" and
                packet["source_sha256"]==sha256(source).hexdigest() and
                packet["revision_sha256"]==sha256(binary).hexdigest() and
                packet["corrections"]==[{"row":1,"before_sha256":sha256(encoded([rows[0]])[:-1]).hexdigest(),
                "after_sha256":sha256(encoded([revised[0]])[:-1]).hexdigest(),
                "parent_sha256":sha256(source).hexdigest(),"revision_sha256":sha256(binary).hexdigest(),
                "reason":"Synthetic reviewed correction","reference":"Synthetic reference"}],
                "PG_DATASET_REVISION_MANIFEST")
        replay=panel.get_by_role("button",name="Geri yükleme dosyasını indir")
        with page.expect_download() as dl:replay.click()
        journal=Path(dl.value.path()).read_bytes()
        j=json.loads(journal)
        require(j["schema"]=="nova10.dataset.replay.v1" and j["steps"]==[dict(packet["corrections"][0],output=revised[0]["output"])] and
                j["source_sha256"]==packet["source_sha256"] and j["revision_sha256"]==packet["revision_sha256"],"PG_DATASET_REPLAY_EXPORT")
        # Simulate a fresh local selection; no server copy or cached revision.
        choose(source)
        expect(summary).to_be_disabled()
        replay_field=panel.get_by_label("Düzeltme sürümünü geri yükle",exact=False)
        replay_field.set_input_files({"name":"replay.json","mimeType":"application/json","buffer":journal.replace(b"reviewed correction",b"changed correction").replace(b"revision_sha256",b"unknown_sha256",1)})
        expect(panel.get_by_role("alert")).to_be_visible()
        expect(revision).to_have_count(0)
        expect(summary).to_be_disabled()
        replay_field.set_input_files({"name":"replay.json","mimeType":"application/json","buffer":journal})
        expect(revision).to_have_count(1)
        panel.get_by_text("Yanıt düzelt ve sürüm hazırla",exact=True).click()
        expect(panel.get_by_text("1 düzeltme hazır.",exact=False)).to_be_visible()
        expect(revision).to_be_disabled()
        expect(replay).to_be_disabled()
        panel.get_by_role("checkbox").check()
        with page.expect_download() as dl:revision.click()
        require(Path(dl.value.path()).read_bytes()==encoded(revised),"PG_DATASET_REPLAY_RECONSTRUCTION")
        with page.expect_download() as dl:replay.click()
        require(Path(dl.value.path()).read_bytes()==journal,"PG_DATASET_REPLAY_CANONICAL")
        panel.get_by_role("button",name="Orijinale dön").click()
        expect(revision).to_have_count(0)
        expect(summary).to_be_disabled()
        panel.get_by_role("checkbox").check()
        with page.expect_download() as dl:summary.click()
        require(json.loads(Path(dl.value.path()).read_bytes())=={"schema":"nova10.dataset.preview.v1","source_sha256":sha256(source).hexdigest(),"count":3,"parts":outputs},"PG_DATASET_RESTORE_ORIGINAL")
        choose(encoded([*rows,dict(rows[0],output="conflict")]))
        expect(panel.get_by_role("alert")).to_contain_text("Mükerrer")
        expect(summary).to_have_count(0)
        choose(source)
        expect(summary).to_be_disabled()
        panel.get_by_role("button",name="Temizle",exact=True).click()
        expect(field).to_have_value("")
        expect(summary).to_have_count(0)
        # New local dataset: incomplete draft cannot export, exact source
        # and split checks survive both manual entry and pasted TSV.
        panel.get_by_role("button",name="Yeni veri seti oluştur",exact=True).click()
        builder=panel.get_by_role("region",name="Yeni yerel veri seti")
        builder.get_by_label("Girdi / soru").fill(rows[0]["input"])
        builder.get_by_label("Doğrulanmış yanıt").fill(rows[0]["output"])
        builder.get_by_label("Kaynak ve dayanak").fill(rows[0]["source"])
        builder.get_by_label("Kullanım hakkı / lisans").fill(rows[0]["license"])
        builder.get_by_label("Grup (aynı araç / aynı örnek ailesi)").fill(rows[0]["group"])
        builder.get_by_role("button",name="Kaydı ekle",exact=True).click()
        builder.get_by_role("button",name="Taslağı doğrula ve önizle").click()
        expect(builder.get_by_role("alert")).to_contain_text("Her bölüm")
        expect(summary).to_have_count(0)
        builder.get_by_text("Excel'den kayıt yapıştır (TSV)",exact=True).click()
        keys=("input","output","source","license","group","split")
        tsv="\t".join(keys)+"\n"+"\n".join("\t".join(row[key] for key in keys) for row in rows[1:])
        paste=builder.get_by_label("Sekme ayrılmış kayıtlar")
        paste.fill(tsv+"\n"+"\t".join(rows[1][key] for key in keys))
        builder.get_by_role("button",name="Yapıştırılan kayıtları ekle").click()
        expect(builder.get_by_role("alert")).to_contain_text("Mükerrer")
        expect(builder.get_by_text("1/1000 kayıt",exact=False)).to_be_visible()
        paste.fill(tsv)
        builder.get_by_role("button",name="Yapıştırılan kayıtları ekle").click()
        expect(builder.get_by_text("3/1000 kayıt",exact=False)).to_be_visible()
        builder.get_by_role("button",name="Taslağı doğrula ve önizle").click()
        expect(panel.get_by_text("3 kayıt doğrulandı")).to_be_visible()
        full=panel.get_by_role("button",name="Tam orijinal JSONL indir")
        expect(full).to_be_disabled()
        panel.get_by_role("checkbox").check()
        with page.expect_download() as dl:full.click()
        require(Path(dl.value.path()).read_bytes()==source,"PG_DATASET_BUILDER_EXACT_EXPORT")
        builder.get_by_label("Mevcut kayıt").select_option("0")
        builder.get_by_label("Doğrulanmış yanıt").fill("Reviewed locally")
        expect(full).to_have_count(0)
        builder.get_by_role("button",name="Kaydı düzenle").click()
        builder.get_by_role("button",name="Taslağı doğrula ve önizle").click()
        expect(full).to_be_disabled()
        panel.get_by_role("checkbox").check()
        with page.expect_download() as dl:full.click()
        require(Path(dl.value.path()).read_bytes()==encoded([dict(rows[0],output="Reviewed locally"),*rows[1:]]),"PG_DATASET_BUILDER_EDIT_EXPORT")
        panel.get_by_role("button",name="JSONL dosyası incele",exact=True).click()
        expect(builder).to_have_count(0)
        expect(field).to_have_value("")
        # Single-file archive is verified against exact imported UTF-8 bytes,
        # not the normalized preview. Include BOM, CRLF and noncanonical spacing.
        import base64
        original_bytes=b"\xef\xbb\xbf"+("\r\n".join(json.dumps(row,ensure_ascii=False) for row in rows)+"\r\n").encode()
        choose(original_bytes)
        expect(panel.get_by_text(sha256(original_bytes).hexdigest(),exact=True)).to_be_visible()
        backup=panel.get_by_role("button",name="Tek dosya yedeğini indir",exact=True)
        expect(backup).to_be_disabled()
        panel.get_by_role("checkbox").check()
        with page.expect_download() as dl:full.click()
        require(Path(dl.value.path()).read_bytes()==original_bytes,"PG_DATASET_ORIGINAL_BYTES")
        panel.get_by_text("Yanıt düzelt ve sürüm hazırla",exact=True).click()
        panel.get_by_label("Düzeltilmiş yanıt").fill("Review archived")
        panel.get_by_label("Düzeltme nedeni").fill("Synthetic backup")
        panel.get_by_label("Düzeltme kaynağı").fill("Synthetic reference")
        panel.get_by_role("button",name="Düzeltmeyi uygula").click()
        expect(revision).to_be_visible()
        expect(backup).to_be_disabled()
        panel.get_by_role("checkbox").check()
        with page.expect_download() as dl:backup.click()
        archive=Path(dl.value.path()).read_bytes()
        packet=json.loads(archive)
        require(dl.value.suggested_filename=="nova10-dataset-backup.json" and
                base64.b64decode(packet["original_base64"],validate=True)==original_bytes and
                packet["source_sha256"]==sha256(original_bytes).hexdigest(),"PG_DATASET_BACKUP_EXACT")
        panel.get_by_role("button",name="Tek dosya yedeğini aç",exact=True).click()
        backup_field=panel.get_by_label("Veri seti yedeği (en fazla 10 MiB)",exact=True)
        def open_backup(raw):
            backup_field.set_input_files({"name":"backup.json","mimeType":"application/json","buffer":raw})
        open_backup(archive.replace(packet["revision_sha256"].encode(),b"0"*64,1))
        expect(panel.get_by_role("alert")).to_be_visible()
        expect(backup).to_have_count(0)
        open_backup(archive)
        expect(revision).to_be_visible()
        expect(backup).to_be_disabled()
        panel.get_by_role("checkbox").check()
        with page.expect_download() as dl:full.click()
        require(Path(dl.value.path()).read_bytes()==original_bytes,"PG_DATASET_BACKUP_ORIGINAL")
        with page.expect_download() as dl:revision.click()
        require(Path(dl.value.path()).read_bytes()==encoded([dict(rows[0],output="Review archived"),*rows[1:]]),"PG_DATASET_BACKUP_REVISION")
        with page.expect_download() as dl:backup.click()
        require(Path(dl.value.path()).read_bytes()==archive,"PG_DATASET_BACKUP_REPLAY")
        panel.get_by_role("button",name="Temizle",exact=True).click()
        expect(backup).to_have_count(0)
        panel.get_by_role("button",name="JSONL dosyası incele",exact=True).click()
        choose(source)
        expect(summary).to_be_disabled()
        page.keyboard.press("Escape")
        expect(panel).to_have_count(0)
        page.get_by_role("button",name="Yönetim Merkezi",exact=True).click()
        nav.get_by_text("Veri Seti Merkezi",exact=True).click()
        expect(panel.get_by_label("JSONL seç",exact=False)).to_have_value("")
        expect(summary).to_have_count(0)
        page.keyboard.press("Escape")
        require(not uploads,"PG_DATASET_NETWORK_WRITE")
    finally:page.remove_listener("request",request)


def exercise_parts_intake_browser(page):
    """Actual user Files panel, bounded local text and reviewed reply only."""
    from playwright.sync_api import expect
    writes=[]
    def request(req):
        if req.method in ("POST","PUT","PATCH","DELETE") or "private-mark" in (req.post_data or ""):writes.append(req.method)
    page.on("request",request)
    try:
        page.get_by_role("button",name="Dosyalar",exact=True).click()
        page.get_by_text("Belge gelen kutusu / Parça talebi",exact=True).click()
        panel=page.get_by_role("region",name="Yerel parça talebi",exact=True)
        panel.get_by_label("Ruhsat OCR metni").fill("Ad Soyad: private-mark synthetic\nVIN: VF3ABCD1234567890")
        panel.get_by_label("Parça listesi (her parça ayrı satır)").fill("2 adet Yağ filtresi\nTermostat x3\nTC: 12345678901")
        panel.get_by_role("button",name="Yerel talebi incele").click()
        panel.get_by_label("Şasi adayı").select_option("VF3ABCD1234567890")
        expect(panel.get_by_text("Parça listesi satırı 1",exact=True)).to_be_visible()
        expect(panel.get_by_text("Şüpheli veya geçersiz parça satırları atlandı",exact=False)).to_be_visible()
        checked=panel.get_by_role("checkbox",name="Parçayı kontrol ettim, taslağa ekle",exact=True)
        checked.nth(0).check()
        panel.get_by_role("button",name="Seçili parçalardan cevap taslağı").click()
        draft=panel.get_by_label("Cevap taslağı (gönderilmez)")
        text=draft.input_value()
        require("2 adet Yağ filtresi" in text and "VF3ABCD" not in text and "private-mark" not in text and "Termostat" not in text and "12345678901" not in text,"PG_PARTS_DRAFT_SCOPE")
        copy=panel.get_by_role("button",name="Taslağı kopyala")
        expect(copy).to_be_disabled()
        panel.get_by_role("checkbox",name="Taslağı ve paylaşılacak bilgileri kontrol ettim.").check()
        expect(copy).to_be_enabled()
        panel.get_by_label("Parça",exact=True).nth(0).fill("Yağ filtresi kontrol")
        expect(draft).to_have_count(0)
        expect(checked.nth(0)).not_to_be_checked()
        panel.get_by_role("button",name="Talebi temizle").click()
        expect(panel.get_by_label("Ruhsat OCR metni")).to_have_value("")
        expect(draft).to_have_count(0)
        page.get_by_role("button",name="Sohbetler",exact=True).click()
        require(not writes,"PG_PARTS_UNREQUESTED_NETWORK_WRITE")
    finally:page.remove_listener("request",request)


def run_browser(data,admission,set_observation,obs_a,obs_b,driver_error,fixture,browser_config,*,admin,restore,owner_a):
    """Actual React+PG HTTP through the same fixed local protocol fixture."""
    import re
    from pathlib import Path
    from hashlib import sha256
    from types import SimpleNamespace
    from tempfile import TemporaryDirectory
    from unittest.mock import Mock
    from services.portable_ollama_runtime import PortableOllamaRuntime
    from services.web_workspace_chat import WorkspaceLocalChat
    from repositories.postgresql_workspace_chat_port import PostgreSQLChatJobPort
    from playwright.sync_api import sync_playwright,expect
    from tools.control_plane_http_server import ControlPlaneHttpServer
    from tools.webui_assets import load_webui_assets
    port,entered,release,captures=fixture
    release.set();captures.clear()
    chromium,digest,version=browser_config
    session=WorkspaceSession()
    repo=PostgreSQLWorkspacePreferences(data,admission)
    backup=PostgreSQLWorkspaceBackupPort(session,repo)
    service=WorkspaceResearch(admitted_local_port=port,local_only=True)
    assets=load_webui_assets(Path(__file__).resolve().parents[1]/"webui/dist")
    # The data-only pane intentionally hides the composer. Use the existing
    # model-enabled composition with a real idle portable runtime, no model
    # acquisition, start or inference in this research fixture.
    runtime_root=TemporaryDirectory(prefix="nova10-research-idle-runtime-")
    runtime=PortableOllamaRuntime(Path(runtime_root.name))
    chat=WorkspaceLocalChat(None,None,job_port=PostgreSQLChatJobPort(session,repo),
                            selection_guard=runtime.require_ready)
    from services.web_workspace_calendar import WorkspaceCalendar
    from repositories.postgresql_calendar_repository import PostgreSQLCalendarRepository, PostgreSQLCalendarRestoreCandidate, TABLE
    calendar_repo=PostgreSQLCalendarRepository(repo)
    try:WorkspaceCalendar(calendar_repo,session=session,restore=PostgreSQLCalendarRestoreCandidate(data,admission))
    except PermissionError:pass
    else:raise RuntimeError("PG_CALENDAR_BACKUP_DATA_ROLE_COMPOSITION")
    # Fixed synthetic signer assertions only. No external network or wall clock.
    from services.time_context import TimeContext
    from services.roughtime_chain import Assertion, Measurement
    from services.roughtime_wire import SignedSample
    from services.roughtime_transport import CHAIN_SOURCES
    tick=[100.0]
    due_utc=1799046000
    signed_calls=[]
    ntp_calls=[]
    def signed_fixture(event):
        signed_calls.append(True)
        require(not event.is_set(),"PG_CALENDAR_TIME_CANCELLED")
        return Measurement(tuple(Assertion(provider,SignedSample(due_utc,3,tick[0],tick[0]))
                            for provider in CHAIN_SOURCES*2),tick[0])
    def ntp_fixture(host):
        ntp_calls.append(host)
        return due_utc,tick[0]
    clock=TimeContext(ntp_fixture,lambda:tick[0],signed_sampler=signed_fixture)
    calendar=WorkspaceCalendar(calendar_repo,session=session,restore=PostgreSQLCalendarRestoreCandidate(restore,admission),clock=clock)
    require(not calendar.scoped_for(repo,admission,WorkspaceSession()),"PG_CALENDAR_BACKUP_WRONG_SESSION")

    controller=PostgreSQLWorkspaceController(session,repo,driver_error,assets=assets,backup=backup,
        local_admission=admission,portable_runtime=runtime,local_chat=chat,research_access=service,calendar_access=calendar)
    native=Mock()
    native.handle.return_value=SimpleNamespace(status_code=401,body={"ok":False},request_id="fixture")
    server=ControlPlaneHttpServer(native,"127.0.0.1",0,5,16384,web_workspace=controller)
    host,http_port=server.start();origin=f"http://{host}:{http_port}"
    try:
        with sync_playwright() as driver:
            browser=driver.chromium.launch(executable_path=str(chromium),headless=True,
                chromium_sandbox=os.name=="nt",
                args=["--disable-background-networking","--disable-component-update","--no-first-run"])
            try:
                require(browser.version==version,"PG_RESEARCH_BROWSER_VERSION")
                def pair(obs):
                    set_observation(obs)
                    code=session.issue(bind=admission.bind)
                    context=browser.new_context(viewport={"width":1280,"height":900},service_workers="block")
                    context.route("**/*",lambda route:route.continue_() if route.request.url.startswith(origin+"/") else route.abort())
                    page=context.new_page();page.set_default_timeout(10000)
                    with page.expect_response(lambda r:r.url==origin+"/api/auth/login" and r.request.method=="POST") as login:
                        page.goto(origin+"/#nova10-pair="+code,wait_until="domcontentloaded")
                    require(login.value.status==200,"PG_RESEARCH_BROWSER_LOGIN")
                    proof=login.value.json()["csrf"]
                    expect(page.locator(".app-shell")).to_be_visible()
                    page.get_by_role("button",name="Web araştırması",exact=True).click()
                    panel=page.get_by_role("region",name="Web araştırması",exact=True)
                    expect(panel.get_by_role("button",name="Bu oturum için SearXNG seç")).to_be_visible()
                    expect(panel.get_by_label("Ollama arama API anahtarı")).to_have_count(0)
                    return context,page,panel,proof
                def export(context,proof):
                    reply=context.request.get(origin+"/api/workspace/backup/export",
                        headers={"Origin":origin,"X-Nova10-CSRF":proof})
                    require(reply.status==200,"PG_RESEARCH_BROWSER_BACKUP")
                    return reply.body()
                def calendar_export(context,proof):
                    reply=context.request.get(origin+"/api/calendar/backup/export",
                        headers={"Origin":origin,"X-Nova10-CSRF":proof})
                    require(reply.status==200,"PG_CALENDAR_BACKUP_BROWSER_EXPORT")
                    return reply.body()
                b,_,_,bp=pair(obs_b)
                before_b=export(b,bp);calendar_b=calendar_export(b,bp);b.close()
                a,page,panel,ap=pair(obs_a)
                before_a=export(a,ap)
                exercise_dataset_browser(page)
                require(export(a,ap)==before_a,"PG_DATASET_BACKUP_CHANGED")
                exercise_parts_intake_browser(page)
                require(export(a,ap)==before_a,"PG_PARTS_BACKUP_CHANGED")
                # Leaving the chat unmounts its research popover. Reopen
                # the existing transient panel explicitly, no query/grant.
                page.get_by_role("button",name="Web araştırması",exact=True).click()
                panel.get_by_role("button",name="Bu oturum için SearXNG seç").click()
                expect(panel.get_by_label("Arama sorgusu")).to_be_visible()
                require(not captures,"PG_RESEARCH_BROWSER_UNREQUESTED")
                def search():
                    panel.get_by_label("Arama sorgusu").fill(QUERY)
                    panel.get_by_role("button",name="Sorguyu SearXNG’ye gönder").click()
                    expect(panel.get_by_role("link",name=SOURCE["title"])).to_be_visible()
                search()
                draft=page.get_by_label("Nova10'a soru sor");draft.fill("Taslak korunacak")
                service.configure(service._binding,SELECT)
                panel.get_by_role("button",name="Kaynağı taslağa ekle").click(timeout=3000)
                expect(panel.get_by_role("link",name=SOURCE["title"])).to_have_count(0)
                expect(draft).to_have_value("Taslak korunacak")
                require(len(captures)==1,"PG_RESEARCH_BROWSER_STALE_QUERY")
                search()
                panel.get_by_role("button",name="Kaynağı taslağa ekle").click()
                expect(draft).to_have_value(re.compile("Taslak korunacak.*https://example.com/door",re.S))
                require(len(captures)==2 and all(path=="/search" and
                    wire=={"q":[QUERY],"format":["json"]} and "Cookie" not in headers and
                    "Authorization" not in headers for path,headers,wire in captures),"PG_RESEARCH_BROWSER_WIRE")
                with patch("services.research_page_preview.read_page",return_value=PAGE) as reader:
                    panel.get_by_role("button",name="Bu sayfayı webden oku").click()
                    expect(panel.get_by_text(PAGE["text"],exact=True)).to_be_visible()
                    require(reader.call_count==1 and reader.call_args.args[0]==SOURCE["url"],"PG_PAGE_BROWSER_SELECTED")
                    panel.get_by_role("button",name="Sayfa metnini taslağa ekle").click()
                    expect(draft).to_have_value(re.compile("Taslak korunacak.*Sentetik sayfa metni",re.S))
                require(export(a,ap)==before_a,"PG_RESEARCH_BROWSER_A_CHANGED")
                # Destroy the active provider without selecting a cloud default.
                service.withdraw_local_provider()
                expect(panel.get_by_text("Sunucu kullanılabilir bir sağlayıcı bildirmedi.",exact=False)).to_be_visible(timeout=10000)
                expect(panel.get_by_role("link",name=SOURCE["title"])).to_have_count(0)
                expect(panel.get_by_text(PAGE["text"],exact=True)).to_have_count(0)
                expect(panel.get_by_label("Ollama arama API anahtarı")).to_have_count(0)
                expect(draft).to_have_value(re.compile("Taslak korunacak.*https://example.com/door",re.S))
                require(export(a,ap)==before_a,"PG_RESEARCH_BROWSER_A_WITHDRAW_CHANGED")
                # Actual Tasks navigation with independent calendar-only permission.
                page.get_by_role("button",name="Görevler",exact=True).click()
                calendar_panel=page.get_by_role("region",name="Zamanlanmış görevler",exact=True)
                expect(calendar_panel.get_by_text("Bir defalık veya sonlu tekrar halinde kişisel hatırlatmalar.",exact=False)).to_be_visible()
                expect(page.get_by_role("button",name="Yeni plan taslağı")).to_have_count(0)
                calendar_panel.get_by_label("Hatırlatma",exact=True).fill("Synthetic calendar browser A")
                calendar_panel.get_by_label("Yerel tarih ve saat").fill("2027-01-04T10:00")
                calendar_panel.get_by_label("Saat dilimi (IANA)").fill("invalid/zone")
                with page.expect_response(lambda r:r.url==origin+"/api/calendar/reminders" and r.request.method=="POST") as invalid_calendar:
                    calendar_panel.get_by_role("button",name="Hatırlatmayı kaydet").click()
                require(invalid_calendar.value.status==400,"PG_CALENDAR_BROWSER_ZONE_REFUSED")
                expect(calendar_panel.get_by_role("alert")).to_contain_text("Bilgileri kontrol et")
                expect(calendar_panel.get_by_label("Hatırlatma",exact=True)).to_have_value("Synthetic calendar browser A")
                expect(calendar_panel.get_by_role("button",name="Hatırlatmayı kaydet")).to_be_enabled()
                calendar_panel.get_by_label("Saat dilimi (IANA)").fill("Europe/Istanbul")
                with page.expect_response(lambda r:r.url==origin+"/api/calendar/reminders" and r.request.method=="POST") as made:
                    calendar_panel.get_by_role("button",name="Hatırlatmayı kaydet").click()
                require(made.value.status==201,"PG_CALENDAR_BROWSER_CREATE")
                created=made.value.json()["reminder"]
                require(created["due_utc"]==1799046000 and created["state"]=="scheduled","PG_CALENDAR_BROWSER_UTC")
                card=calendar_panel.get_by_role("listitem").filter(has_text="Synthetic calendar browser A")
                expect(card.get_by_text("Planlandı",exact=False)).to_be_visible()
                with page.expect_response(lambda r:r.url.endswith("/cancel") and "/api/calendar/" in r.url) as stopped:
                    card.get_by_role("button",name="Hatırlatmayı iptal et").click()
                require(stopped.value.status==200,"PG_CALENDAR_BROWSER_CANCEL")
                expect(card.get_by_text("İptal edildi",exact=False)).to_be_visible()
                expect(card.get_by_role("button",name="Hatırlatmayı iptal et")).to_have_count(0)
                calendar_headers={"Origin":origin,"X-Nova10-CSRF":ap}
                require(a.request.get(origin+"/api/calendar/reminders",headers={**calendar_headers,"X-Nova10-CSRF":"invalid"}).status==403,"PG_CALENDAR_BROWSER_CSRF")
                require(a.request.post(origin+"/api/calendar/reminders",headers=calendar_headers,data={"title":"Injected owner","local_at":"2027-01-04T10:00","zone":"Europe/Istanbul","confirm":True,"owner_id":"10000000-0000-0000-0000-000000000002"}).status==400,"PG_CALENDAR_BROWSER_OWNER_INJECTION")
                require(a.request.post(origin+"/api/calendar/reminders",headers={**calendar_headers,"Origin":"https://invalid.example"},data={"title":"Cross origin","local_at":"2027-01-04T10:00","zone":"Europe/Istanbul","confirm":True}).status==403,"PG_CALENDAR_BROWSER_ORIGIN")

                require(a.request.post(origin+"/api/calendar/reminders/"+created["id"]+"/acknowledge",headers=calendar_headers,data={"confirm":True,"revision":2}).status==400,"PG_CALENDAR_BROWSER_ACK_CLOSED")
                require(not signed_calls and not ntp_calls,"PG_CALENDAR_TIME_UNREQUESTED")
                expect(calendar_panel.get_by_role("button",name="Okudum",exact=True)).to_have_count(0)
                require(export(a,ap)==before_a,"PG_CALENDAR_BROWSER_LEGACY_UNCHANGED")
                # Use the real user Settings > Data, not the management center.
                page.get_by_title("Hesap menüsünü aç").click()
                page.get_by_role("menuitem",name="Ayarlar",exact=True).click()
                page.get_by_role("button",name="Veriler",exact=False).click()
                panel_backup=page.get_by_role("region",name="Takvim yedeği",exact=True)
                expect(panel_backup.get_by_role("button",name="Takvim yedeğini indir")).to_be_visible()
                calendar_raw=calendar_export(a,ap)
                from services.calendar_backup import parse_calendar,MAX_BYTES
                records,calendar_digest=parse_calendar(calendar_raw)
                require(len(records)==4 and calendar_raw!=calendar_b,"PG_CALENDAR_BACKUP_BROWSER_RECORDS")
                with page.expect_download() as downloaded:
                    panel_backup.get_by_role("button",name="Takvim yedeğini indir").click()
                require(downloaded.value.suggested_filename=="nova10-calendar.json"
                        and downloaded.value.path().read_bytes()==calendar_raw,"PG_CALENDAR_BACKUP_BROWSER_DOWNLOAD")
                upload=panel_backup.get_by_label("Takvim JSON yedeği",exact=True)
                upload.set_input_files({"name":"calendar.json","mimeType":"application/json","buffer":calendar_raw})
                inspect=panel_backup.get_by_role("button",name="Takvim yedeğini doğrula")
                with page.expect_response(lambda r:r.url.endswith("/api/calendar/backup/inspect")) as nonempty:
                    inspect.click()
                require(nonempty.value.status==200 and nonempty.value.json()["restore_ready"] is False,"PG_CALENDAR_BACKUP_BROWSER_NONEMPTY")
                expect(panel_backup.get_by_text("Takvim boş değil; geri yükleme engellendi.")).to_be_visible()
                expect(panel_backup.get_by_role("button",name="Takvim geri yüklemeyi onayla")).to_have_count(0)
                # No unauthenticated body read: send headers alone, expect
                # immediate refusal before the five-second transport timeout.
                import socket
                with socket.create_connection((host,http_port),timeout=2) as sock:
                    sock.settimeout(2)
                    sock.sendall((f"POST /api/calendar/backup/inspect HTTP/1.1\r\nHost: {host}:{http_port}\r\nOrigin: {origin}\r\nContent-Type: application/json\r\nContent-Length: {MAX_BYTES}\r\nConnection: close\r\n\r\n").encode("ascii"))
                    with sock.makefile("rb") as response:
                        require(b" 403 " in response.readline(128),"PG_CALENDAR_BACKUP_PREBODY_DENY")
                headers={**calendar_headers,"Content-Type":"application/json"}
                inspect_url=origin+"/api/calendar/backup/inspect"
                restore_url=origin+"/api/calendar/backup/restore"
                require(a.request.post(inspect_url,headers=headers,data=calendar_raw+b" ").status==400,"PG_CALENDAR_BACKUP_BROWSER_INVALID")
                require(a.request.post(inspect_url,headers=headers,data=b" "* (MAX_BYTES+1)).status==403,"PG_CALENDAR_BACKUP_BROWSER_BOUND")
                require(a.request.post(inspect_url,headers={**headers,"X-Nova10-CSRF":"invalid"},data=calendar_raw).status==403,"PG_CALENDAR_BACKUP_BROWSER_CSRF")
                require(a.request.post(inspect_url,headers={**headers,"Origin":"https://invalid.example"},data=calendar_raw).status==403,"PG_CALENDAR_BACKUP_BROWSER_ORIGIN")
                # Empty ONLY known disposable synthetic owner A's fixture,
                # then restore the actual downloaded bytes through the UI.
                require(admin.execute(f"DELETE FROM {TABLE} WHERE owner_id=%s",(owner_a,)).rowcount==4,"PG_CALENDAR_BACKUP_FIXTURE_CLEAR")
                with page.expect_response(lambda r:r.url.endswith("/api/calendar/backup/inspect")) as ready:
                    inspect.click()
                plan=ready.value.json();require(plan["restore_ready"] and plan["sha256"]==calendar_digest and plan["count"]==4,"PG_CALENDAR_BACKUP_BROWSER_PLAN")
                expect(panel_backup.get_by_text("Hatırlatma: 4",exact=True)).to_be_visible()
                expect(panel_backup.get_by_text("SHA-256: "+calendar_digest,exact=True)).to_be_visible()
                restore_headers={**headers,"X-Nova10-Calendar-Receipt":plan["receipt"],"X-Nova10-Calendar-Confirm":"true"}
                require(a.request.post(restore_url,headers={**restore_headers,"X-Nova10-Calendar-Confirm":"false"},data=calendar_raw).status==403,"PG_CALENDAR_BACKUP_BROWSER_CONFIRM")
                require(a.request.post(restore_url,headers={**restore_headers,"X-Nova10-Calendar-Receipt":"x"*43},data=calendar_raw).status==403,"PG_CALENDAR_BACKUP_BROWSER_RECEIPT")
                require(a.request.post(restore_url,headers=restore_headers,data=calendar_raw+b" ").status==409,"PG_CALENDAR_BACKUP_BROWSER_DIGEST")
                require(a.request.post(restore_url,headers=restore_headers,data=calendar_raw).status==403,"PG_CALENDAR_BACKUP_BROWSER_REPLAY")
                require(not parse_calendar(calendar_export(a,ap))[0],"PG_CALENDAR_BACKUP_BROWSER_NO_WRITE")
                with page.expect_response(lambda r:r.url.endswith("/api/calendar/backup/inspect")) as rechecked:
                    inspect.click()
                require(rechecked.value.json()["restore_ready"],"PG_CALENDAR_BACKUP_BROWSER_RECHECK")
                with page.expect_response(lambda r:r.url.endswith("/api/calendar/backup/restore")) as restored:
                    panel_backup.get_by_role("button",name="Takvim geri yüklemeyi onayla").click()
                require(restored.value.status==200 and restored.value.json()["restored"]==4,"PG_CALENDAR_BACKUP_BROWSER_RESTORE")
                expect(panel_backup.get_by_text("Takvim geri yükleme tamamlandı.")).to_be_visible()
                require(calendar_export(a,ap)==calendar_raw and export(a,ap)==before_a,"PG_CALENDAR_BACKUP_BROWSER_EXACT")
                # Real settings and Tasks screens; existing clock context is
                # session-only, and no source is contacted without consent.
                for title in ("Signed due A","Signed stale A"):
                    reply=a.request.post(origin+"/api/calendar/reminders",headers=calendar_headers,
                        data={"title":title,"local_at":"2027-01-04T10:00","zone":"Europe/Istanbul","confirm":True})
                    require(reply.status==201,"PG_CALENDAR_TIME_FIXTURE_CREATE")
                    if title=="Signed due A":due_record=reply.json()["reminder"]
                    else:stale_record=reply.json()["reminder"]
                page.get_by_role("button",name="Kişiselleştirme",exact=False).click()
                time_panel=page.get_by_role("region",name="Konum ve zaman bağlamı",exact=True)
                expect(time_panel.get_by_role("button",name="Bu oturum için kaydet")).to_be_visible()
                expect(time_panel.get_by_role("checkbox",name="Konum ve saat dilimlerini bu cihazda hatırla",exact=False)).to_have_count(0)
                time_panel.get_by_label("Kullanıcı IANA bölgesi").fill("Europe/Istanbul")
                time_panel.get_by_label("Kullanıcı şehir/ülke",exact=False).fill("İstanbul")
                machine_zone=time_panel.get_by_label("Makine saat dilimi türü")
                machine_zone.select_option("iana")
                time_panel.get_by_label("Makine IANA bölgesi").fill("Europe/Berlin")
                with page.expect_response(lambda r:r.url.endswith("/api/time-context/configure")) as configured:
                    time_panel.get_by_role("button",name="Bu oturum için kaydet").click()
                require(configured.value.status==200 and configured.value.json()["configured"],"PG_CALENDAR_TIME_PROFILE")
                config_url=origin+"/api/time-context/configure"
                profile={"user":{"location":"İstanbul","timezone_kind":"iana","zone":"Europe/Istanbul","offset_minutes":None},
                         "machine":{"location":"","timezone_kind":"iana","zone":"Europe/Berlin","offset_minutes":None},
                         "remember":True,"confirm":True}
                require(a.request.post(config_url,headers=calendar_headers,data=profile).status==400,"PG_CALENDAR_TIME_PERSIST_DENIED")
                require(a.request.get(origin+"/api/time-context/status",headers={**calendar_headers,"X-Nova10-CSRF":"invalid"}).status==403,"PG_CALENDAR_TIME_CSRF")
                require(a.request.post(config_url,headers={**calendar_headers,"Origin":"https://invalid.example"},data=profile).status==403,"PG_CALENDAR_TIME_ORIGIN")
                require(not signed_calls and not ntp_calls,"PG_CALENDAR_TIME_NO_IMPLICIT_NETWORK")
                with page.expect_response(lambda r:r.url.endswith("/api/time-context/sync")) as ntp:
                    time_panel.get_by_role("button",name="Ağ saatini bu oturumda aç",exact=True).click()
                require(ntp.value.status==200 and ntp.value.json()["source"]=="crosschecked_unauthenticated_ntp"
                        and len(ntp_calls)==2 and not signed_calls,"PG_CALENDAR_TIME_NTP_FIXTURE")
                list_url=origin+"/api/calendar/reminders"
                ack_url=list_url+"/"+due_record["id"]+"/acknowledge"
                def cal_status():
                    reply=a.request.get(list_url,headers=calendar_headers)
                    require(reply.status==200,"PG_CALENDAR_TIME_LIST")
                    return reply.json()
                require(cal_status()["clock_status"]=="unverified","PG_CALENDAR_TIME_NTP_NOT_SIGNED")
                def notice_status():
                    reply=a.request.get(origin+"/api/auth/me",headers=calendar_headers)
                    require(reply.status==200,"PG_CALENDAR_NOTICE_ME")
                    return reply.json()["calendar_notice"]
                require(notice_status()=={"clock_status":"unverified","due_count":0},"PG_CALENDAR_NOTICE_NTP_DENIED")
                require(a.request.post(ack_url,headers=calendar_headers,data={"revision":1,"confirm":True}).status==400,"PG_CALENDAR_TIME_NTP_ACK_DENIED")
                with page.expect_response(lambda r:r.url.endswith("/api/time-context/sync")) as sync:
                    time_panel.get_by_role("button",name="İmzalı ağ saatini bu oturumda aç").click()
                require(sync.value.status==200,"PG_CALENDAR_TIME_SIGNED_SYNC")
                expect(time_panel.get_by_text("İmzalı ağ saati:",exact=False)).to_be_visible(timeout=10000)
                require(len(signed_calls)==1 and len(ntp_calls)==2,"PG_CALENDAR_TIME_SINGLE_MEASUREMENT")
                require(cal_status()["clock_status"]=="verified" and not next(r for r in cal_status()["reminders"] if r["id"]==due_record["id"])["due"],"PG_CALENDAR_TIME_CONSERVATIVE_LOWER_BOUND")
                page.get_by_role("button",name="Sohbete dön").click()
                page.get_by_role("button",name="Görevler",exact=True).click()
                due_panel=page.get_by_role("region",name="Zamanlanmış görevler",exact=True)
                due_card=due_panel.get_by_role("listitem").filter(has_text="Signed due A")
                stale_card=due_panel.get_by_role("listitem").filter(has_text="Signed stale A")
                expect(due_card.get_by_text("Planlandı",exact=False)).to_be_visible()
                expect(due_card.get_by_role("button",name="Okudum",exact=True)).to_have_count(0)
                require(a.request.post(ack_url,headers=calendar_headers,data={"revision":1,"confirm":True}).status==400,"PG_CALENDAR_TIME_EARLY_DENIED")
                # Existing auth/me 30s polling is the only automatic read.
                # Show a notice while the user is in chat, no new timer or action.
                raw_before_notice=calendar_export(a,ap)
                early_count=sum(r["due"] for r in cal_status()["reminders"])
                require(notice_status()=={"clock_status":"verified","due_count":early_count},"PG_CALENDAR_NOTICE_EARLY")
                page.get_by_role("button",name="Sohbetler",exact=True).click()
                polled=[]
                def count_poll(req):
                    if req.url==origin+"/api/auth/me" and req.method=="GET":polled.append(True)
                page.on("request",count_poll)
                try:
                    tick[0]+=5.0
                    due_count=sum(r["due"] for r in cal_status()["reminders"])
                    require(due_count==early_count+2,"PG_CALENDAR_NOTICE_DUE_COUNT")
                    banner=page.get_by_role("region",name="Hatırlatma bildirimi")
                    expect(banner.get_by_text(f"Son kontrolde zamanı gelen {due_count} hatırlatma var.",exact=True)).to_be_visible(timeout=35000)
                    require(polled and notice_status()=={"clock_status":"verified","due_count":due_count},"PG_CALENDAR_NOTICE_EXISTING_POLL")
                finally:page.remove_listener("request",count_poll)
                require(calendar_export(a,ap)==raw_before_notice and len(signed_calls)==1 and len(ntp_calls)==2,"PG_CALENDAR_NOTICE_READ_ONLY")
                expect(page.get_by_role("button",name="Görevler",exact=True).locator(".nova-calendar-badge")).to_have_text(str(due_count))
                banner.get_by_role("button",name="Görevleri aç").click()
                expect(due_card.get_by_text("Zamanı geldi (imzalı saat)")).to_be_visible()
                require(a.request.post(ack_url,headers=calendar_headers,data={"revision":1,"confirm":True,"signed_sample":[1,2]}).status==400,"PG_CALENDAR_TIME_CLIENT_SAMPLE_DENIED")
                with page.expect_response(lambda r:r.url==ack_url) as acknowledged:
                    due_card.get_by_role("button",name="Okudum",exact=True).click()
                require(acknowledged.value.status==200 and acknowledged.value.json()["reminder"]["state"]=="acknowledged","PG_CALENDAR_TIME_MANUAL_ACK")
                expect(due_card.get_by_text("Onaylandı",exact=False)).to_be_visible()
                expect(page.get_by_role("button",name="Görevler",exact=True).locator(".nova-calendar-badge")).to_have_text(str(due_count-1))
                require(a.request.post(ack_url,headers=calendar_headers,data={"revision":1,"confirm":True}).json()["reminder"]["revision"]==2,"PG_CALENDAR_TIME_ACK_IDEMPOTENT")
                expect(stale_card.get_by_role("button",name="Okudum",exact=True)).to_be_enabled()
                tick[0]+=301.0
                stale_url=list_url+"/"+stale_record["id"]+"/acknowledge"
                with page.expect_response(lambda r:r.url==stale_url) as stale:
                    stale_card.get_by_role("button",name="Okudum",exact=True).click()
                require(stale.value.status==400,"PG_CALENDAR_TIME_STALE_DENIED")
                expect(due_panel.get_by_text("Saat doğrulanmadı.",exact=False)).to_be_visible()
                expect(stale_card.get_by_role("button",name="Okudum",exact=True)).to_have_count(0)
                expect(page.get_by_role("button",name="Görevler",exact=True).locator(".nova-calendar-badge")).to_have_count(0)
                require(notice_status()=={"clock_status":"unverified","due_count":0},"PG_CALENDAR_NOTICE_STALE")
                require(cal_status()["background_enabled"] is False and len(signed_calls)==1 and len(ntp_calls)==2
                        and export(a,ap)==before_a,"PG_CALENDAR_TIME_NO_BACKGROUND_OR_LEGACY_CHANGE")
                revoke=a.request.post(origin+"/api/time-context/revoke",headers=calendar_headers,data={"confirm":True})
                require(revoke.status==200 and not revoke.json()["configured"] and cal_status()["clock_status"]=="unverified","PG_CALENDAR_TIME_USER_REVOKE")
                # Finite weekly/daily expansion, same personal Tasks form and actual
                # PostgreSQL. Preview/cancel/replay cannot create any records.
                before_repeat=calendar_export(a,ap)
                due_panel.get_by_label("Hatırlatma",exact=True).fill("Synthetic weekly repeat")
                due_panel.get_by_label("Yerel tarih ve saat").fill("2027-03-13T02:30")
                due_panel.get_by_label("Saat dilimi (IANA)").fill("America/New_York")
                due_panel.get_by_label("Tekrar",exact=True).select_option("daily")
                due_panel.get_by_label("Toplam hatırlatma sayısı (2–30)").fill("2")
                preview_button=due_panel.get_by_role("button",name="Tekrar tarihlerini önizle")
                repeat_inspect=origin+"/api/calendar/repeat/inspect"
                repeat_create=origin+"/api/calendar/repeat/create"
                with page.expect_response(lambda r:r.url==repeat_inspect) as gap:
                    preview_button.click()
                require(gap.value.status==400 and calendar_export(a,ap)==before_repeat,"PG_CALENDAR_REPEAT_DST_GAP")
                expect(due_panel.get_by_role("alert")).to_contain_text("Tekrar tarihlerini kontrol et")
                due_panel.get_by_label("Yerel tarih ve saat").fill("2027-01-05T10:00")
                due_panel.get_by_label("Saat dilimi (IANA)").fill("Europe/Istanbul")
                due_panel.get_by_label("Tekrar",exact=True).select_option("weekly")
                due_panel.get_by_label("Toplam hatırlatma sayısı (2–30)").fill("3")
                with page.expect_response(lambda r:r.url==repeat_inspect) as repeat:
                    preview_button.click()
                packet=repeat.value.json();require(repeat.value.status==200 and packet["count"]==3 and
                    [r["local_at"] for r in packet["occurrences"]]==["2027-01-05T10:00","2027-01-12T10:00","2027-01-19T10:00"],"PG_CALENDAR_REPEAT_PREVIEW")
                require(calendar_export(a,ap)==before_repeat,"PG_CALENDAR_REPEAT_READ_ONLY")
                region=due_panel.get_by_role("region",name="Tekrar önizlemesi")
                expect(region.get_by_text("2027-01-19 10:00 · Europe/Istanbul",exact=True)).to_be_visible()
                with page.expect_response(lambda r:r.url.endswith("/api/calendar/repeat/revoke")) as gone:
                    region.get_by_role("button",name="Vazgeç").click()
                require(gone.value.status==200 and calendar_export(a,ap)==before_repeat,"PG_CALENDAR_REPEAT_CANCEL")
                require(a.request.post(repeat_create,headers=calendar_headers,data={"receipt":packet["receipt"],"confirm":True}).status==409,"PG_CALENDAR_REPEAT_CANCELLED_RECEIPT")
                with page.expect_response(lambda r:r.url==repeat_inspect) as repeat:
                    preview_button.click()
                packet=repeat.value.json()
                with page.expect_response(lambda r:r.url==repeat_create) as applied:
                    region.get_by_role("button",name="Tüm hatırlatmaları kaydet").click()
                require(applied.value.status==201 and applied.value.json()["created"]==3,"PG_CALENDAR_REPEAT_CREATE")
                expect(due_panel.get_by_role("listitem").filter(has_text="Synthetic weekly repeat")).to_have_count(3)
                after_repeat=calendar_export(a,ap)
                all_rows,_=parse_calendar(after_repeat)
                require(len(all_rows)==len(parse_calendar(before_repeat)[0])+3 and
                        len({r.id for r in all_rows if r.title=="Synthetic weekly repeat"})==3,
                        "PG_CALENDAR_REPEAT_BACKUP")
                require(a.request.post(repeat_create,headers=calendar_headers,data={"receipt":packet["receipt"],"confirm":True}).status==409 and calendar_export(a,ap)==after_repeat,"PG_CALENDAR_REPEAT_REPLAY")
                foreign_plan=a.request.post(repeat_inspect,headers=calendar_headers,data={"title":"Owner-bound preview","local_at":"2027-02-01T10:00","zone":"Europe/Istanbul","frequency":"weekly","count":2})
                require(foreign_plan.status==200 and calendar_export(a,ap)==after_repeat,"PG_CALENDAR_REPEAT_FOREIGN_PREVIEW")
                foreign_receipt=foreign_plan.json()["receipt"]
                set_observation(obs_b)
                require(a.request.post(repeat_create,headers=calendar_headers,data={"receipt":foreign_receipt,"confirm":True}).status==403,"PG_CALENDAR_REPEAT_NATIVE_REVOKE")
                require(a.request.get(origin+"/api/calendar/reminders",headers=calendar_headers).status==403,"PG_CALENDAR_BROWSER_NATIVE_REVOKE")
                require(a.request.post(inspect_url,headers=headers,data=calendar_raw).status==403,"PG_CALENDAR_BACKUP_BROWSER_REVOKE")
                require(a.request.get(origin+"/api/time-context/status",headers=calendar_headers).status==403,"PG_CALENDAR_TIME_NATIVE_REVOKE")
                # B gets a new durable binding without sharing A's configuration.
                a.close();set_observation(obs_b)
                bc=browser.new_context(service_workers="block")
                bc.route("**/*",lambda route:route.continue_() if route.request.url.startswith(origin+"/") else route.abort())
                code=session.issue(bind=admission.bind)
                pg=bc.new_page()
                with pg.expect_response(lambda r:r.url==origin+"/api/auth/login" and r.request.method=="POST") as login:
                    pg.goto(origin+"/#nova10-pair="+code,wait_until="domcontentloaded")
                require(login.value.status==200,"PG_RESEARCH_BROWSER_B_LOGIN")
                expect(pg.locator(".app-shell")).to_be_visible()
                pg.get_by_role("button",name="Web araştırması",exact=True).click()
                bp=pg.get_by_role("region",name="Web araştırması",exact=True)
                expect(bp.get_by_text("Sunucu kullanılabilir bir sağlayıcı bildirmedi.",exact=False)).to_be_visible()
                expect(bp.get_by_label("Ollama arama API anahtarı")).to_have_count(0)
                expect(bp.get_by_role("link",name=SOURCE["title"])).to_have_count(0)
                pg.get_by_role("button",name="Yönetim Merkezi",exact=True).click()
                nav=pg.get_by_role("navigation",name="Yönetim bölümleri")
                expect(nav.get_by_text("Kullanıcılar",exact=True)).to_have_count(0)
                nav.get_by_text("Veri Seti Merkezi",exact=True).click()
                dataset=pg.get_by_role("region",name="Veri Seti Merkezi",exact=True)
                expect(dataset.get_by_label("JSONL seç",exact=False)).to_have_value("")
                expect(dataset.get_by_role("button",name="Özet ve SHA-256 indir")).to_have_count(0)
                pg.keyboard.press("Escape")
                pg.get_by_role("button",name="Görevler",exact=True).click()
                b_cal=pg.get_by_role("region",name="Zamanlanmış görevler",exact=True)
                expect(b_cal.get_by_text("Ayrı hatırlatma B",exact=True)).to_be_visible()
                expect(b_cal.get_by_text("Synthetic calendar browser A",exact=True)).to_have_count(0)
                b_headers={"Origin":origin,"X-Nova10-CSRF":login.value.json()["csrf"]}
                require(bc.request.post(origin+"/api/calendar/reminders/"+created["id"]+"/cancel",headers=b_headers,data={"revision":2,"confirm":True}).status==404,"PG_CALENDAR_BROWSER_OTHER_OWNER")
                require(export(bc,login.value.json()["csrf"])==before_b,"PG_RESEARCH_BROWSER_B_CHANGED")
                require(bc.request.post(repeat_create,headers=b_headers,data={"receipt":foreign_receipt,"confirm":True}).status==409,"PG_CALENDAR_REPEAT_OTHER_OWNER")
                require(calendar_export(bc,login.value.json()["csrf"])==calendar_b,"PG_CALENDAR_BACKUP_BROWSER_B_CHANGED")
                require(bc.request.post(restore_url,headers={**restore_headers,**b_headers},data=calendar_raw).status==403,"PG_CALENDAR_BACKUP_BROWSER_OTHER_OWNER")
                b_notice=bc.request.get(origin+"/api/auth/me",headers=b_headers)
                require(b_notice.status==200 and b_notice.json()["calendar_notice"]=={"clock_status":"unverified","due_count":0},"PG_CALENDAR_NOTICE_OTHER_OWNER")
                expect(pg.get_by_role("button",name="Görevler",exact=True).locator(".nova-calendar-badge")).to_have_count(0)
                b_time=bc.request.get(origin+"/api/time-context/status",headers=b_headers)
                require(b_time.status==200 and not b_time.json()["configured"] and b_time.json()["source"]=="unavailable","PG_CALENDAR_TIME_OTHER_OWNER")
                require(bc.request.post(ack_url,headers=b_headers,data={"revision":1,"confirm":True}).status==404,"PG_CALENDAR_TIME_OTHER_OWNER_ACK")
                bc.close()
                require(len(captures)==2,"PG_RESEARCH_BROWSER_EXTRA_QUERY")
            finally:browser.close()
    finally:
        server.stop();runtime_root.cleanup();set_observation(obs_a)
    require(sha256(chromium.read_bytes()).hexdigest()==digest,"PG_RESEARCH_BROWSER_CHANGED")
    return "PASS"


def exercise_research(data,admission,set_observation,obs_a,obs_b,set_b_active,driver_error,*,admin,restore,owner_a):
    def run(port,entered=None,release=None,captures=None):
        session=WorkspaceSession()
        repository=PostgreSQLWorkspacePreferences(data,admission)
        backup=PostgreSQLWorkspaceBackupPort(session,repository)
        service=WorkspaceResearch(admitted_local_port=port,local_only=True)
        controller=PostgreSQLWorkspaceController(session,repository,driver_error,backup=backup,
                     local_admission=admission,research_access=service)
        with _server(controller) as request:
            def call(h,method,path,body=None,expected=200):
                status,_,raw=request(method,path,body,h)
                require(status==expected,"PG_RESEARCH_HTTP_"+str(status)+"_EXPECTED_"+str(expected))
                row=json.loads(raw)
                if expected!=200:require("results" not in row,"PG_RESEARCH_STALE_RESULT")
                return row
            def pair(obs):
                set_observation(obs)
                return _login(request,session,admission.bind)
            def export(h):
                status,_,raw=request("GET","/api/workspace/backup/export",headers=h)
                require(status==200,"PG_RESEARCH_BACKUP")
                return raw
            set_observation(obs_a)
            plain=_login(request,session)
            call(plain,"GET","/api/research/status",expected=403)
            call(plain,"GET","/api/calendar/reminders",expected=403)
            call(plain,"GET","/api/calendar/backup/export",expected=403)
            call(plain,"GET","/api/time-context/status",expected=403)
            call(plain,"POST","/api/calendar/backup/inspect",{},403)
            call(plain,"POST","/api/research/configure",SELECT,403)
            b=pair(obs_b);before_b=export(b)
            h=pair(obs_a);before_a=export(h)
            me=call(h,"GET","/api/auth/me")
            require("research.configure" in me["permissions"] and "admin.panel.view" not in me["permissions"],"PG_RESEARCH_PERMISSION")
            state=call(h,"GET","/api/research/status")
            require(state["available_providers"]==["searxng-local"] and not state["configured"],"PG_RESEARCH_DEFAULT")
            call(h,"POST","/api/research/search",SEARCH,403)
            for bad in (dict(SELECT,port=1234),dict(SELECT,url="http://127.0.0.1"),{"api_key":"not-a-real-secret","confirm":True}):
                call(h,"POST","/api/research/configure",bad,400)
            call({**h,"X-Nova10-CSRF":"invalid"},"POST","/api/research/configure",SELECT,403)
            call(h,"POST","/api/research/configure",SELECT)
            call(h,"POST","/api/research/search",dict(SEARCH,history=[]),400)
            if captures is not None:
                require(not captures,"PG_RESEARCH_UNREQUESTED")
                release.set()
            result=call(h,"POST","/api/research/search",SEARCH)
            require(result["provider"]=="searxng-local" and result["results"]==[SOURCE],"PG_RESEARCH_RESULT")
            fields={"receipt":result["preview_receipt"],"index":0,"confirm":True}
            with patch("services.research_page_preview.read_page",return_value=PAGE) as reader:
                call(h,"POST","/api/research/preview",dict(fields,url="https://example.net/"),400)
                call({**h,"X-Nova10-CSRF":"invalid"},"POST","/api/research/preview",fields,403)
                require(not reader.called,"PG_PAGE_UNREQUESTED")
                require(call(h,"POST","/api/research/preview",fields)["page"]==PAGE,"PG_PAGE_SELECTED")
                require(reader.call_count==1 and reader.call_args.args[0]==SOURCE["url"],"PG_PAGE_EXACT")
            if captures is None:
                require(call(h,"POST","/api/research/search",{"query":"missing fixture","confirm":True})["results"]==[],"PG_RESEARCH_EXACT")
            else:
                path,headers,wire=captures[-1]
                require(path=="/search" and wire=={"q":[QUERY],"format":["json"]}
                        and "Cookie" not in headers and "Authorization" not in headers,"PG_RESEARCH_WIRE")
                def race(headers,stop):
                    entered.clear();release.clear()
                    with ThreadPoolExecutor(max_workers=1) as pool:
                        future=pool.submit(call,headers,"POST","/api/research/search",SEARCH,403)
                        try:
                            require(entered.wait(3),"PG_RESEARCH_ENTERED")
                            stop()
                            future.result(timeout=3)
                            require(not release.is_set(),"PG_RESEARCH_REVOKE_WAIT")
                        finally:release.set()
                    service._worker.join(3)
                    require(not service._worker.is_alive(),"PG_RESEARCH_WORKER")
                race(h,lambda:set_observation(obs_b))
                set_observation(obs_a)
                require(not call(h,"GET","/api/research/status")["configured"],"PG_RESEARCH_OBS_REPLAY")
                require(export(h)==before_a,"PG_RESEARCH_A_CHANGED")
                b=pair(obs_b)
                call(b,"POST","/api/research/preview",fields,403)
                require(not call(b,"GET","/api/research/status")["configured"],"PG_RESEARCH_B_REPLAY")
                call(b,"POST","/api/research/configure",SELECT)
                try:race(b,lambda:set_b_active(False))
                finally:set_b_active(True)
                call(b,"GET","/api/research/status",expected=403)
                b=pair(obs_b)
                require(not call(b,"GET","/api/research/status")["configured"],"PG_RESEARCH_REV_REPLAY")
                call(b,"POST","/api/research/configure",SELECT)
                race(b,lambda:call(b,"POST","/api/auth/logout"))
                b=pair(obs_b)
                require(export(b)==before_b,"PG_RESEARCH_B_CHANGED")
                h=pair(obs_a)
            call(h,"POST","/api/research/configure",SELECT)
            service.withdraw_local_provider()
            call(h,"POST","/api/research/search",SEARCH,403)
            call(h,"POST","/api/research/configure",SELECT,403)
            require(export(h)==before_a,"PG_RESEARCH_A_CHANGED")
            b=pair(obs_b)
            require(export(b)==before_b,"PG_RESEARCH_B_CHANGED")
        set_observation(obs_a)
    # The existing full enrolled PG/HTTP exercise also passes through real
    # Windows TCP and process custody in the hosted runner. The synthetic
    # enrollment observer is deliberately separate from the raw OS identity;
    # no service/session-0 process is elevated to physical owner.
    browser_config=browser_input()
    browser_result=None
    if os.name=="nt":
        from tools.windows_memory_account import _read_process_identity
        from tools.windows_research_listener import _NativePeerCustody
        from services.searxng_loopback_candidate import search_local
        raw=_read_process_identity()
        require(raw is not None,"PG_RESEARCH_NATIVE_PROCESS_IDENTITY")
        with provider() as fixture:
            peer=_NativePeerCustody(fixture[0],raw,lambda:_read_process_identity()==raw)
            try:
                def guarded(port,query,job):
                    return search_local(port,query,job,peer=peer)
                with patch("services.searxng_loopback_candidate.search_local",side_effect=guarded) as calls:
                    run(*fixture)
                    require(calls.call_count>=4,"PG_RESEARCH_NATIVE_TRANSPORT_NOT_USED")
                    if browser_config:
                        count=calls.call_count
                        browser_result=run_browser(data,admission,set_observation,obs_a,obs_b,
                            driver_error,fixture,browser_config,admin=admin,restore=restore,owner_a=owner_a)
                        require(calls.call_count==count+2,"PG_RESEARCH_BROWSER_NATIVE_TRANSPORT")
                peer.check_listener()
            finally:peer.close()
    else:
        with provider() as fixture:
            run(*fixture)
            if browser_config:
                browser_result=run_browser(data,admission,set_observation,obs_a,obs_b,
                    driver_error,fixture,browser_config,admin=admin,restore=restore,owner_a=owner_a)
    receipt={"research_owner_http":"PASS","research_owner_revoke":"PASS","research_no_persistence":"PASS","research_page_preview_http":"PASS"}
    if os.name=="nt":
        receipt["research_native_peer_http_fixture"]="PASS"
    if browser_result:
        receipt["research_owner_browser_fixture"]=browser_result
        receipt["research_page_preview_browser_fixture"]=browser_result
        receipt["dataset_local_preview_browser"]=browser_result
        receipt["dataset_local_builder_browser"]=browser_result
        receipt["dataset_local_backup_browser"]=browser_result
        receipt["parts_intake_local_browser"]=browser_result
        receipt["calendar_owner_tasks_browser"]=browser_result
        receipt["calendar_owner_backup_browser"]=browser_result
        receipt["calendar_owner_signed_time_browser"]=browser_result
        receipt["calendar_owner_notice_browser"]=browser_result
        receipt["calendar_owner_repeat_browser"]=browser_result
        if os.name=="nt":
            receipt["research_native_peer_browser_fixture"]=browser_result
    # Explicit developer-only port from the separately held, pinned offline
    # upstream fixture. Never read from production startup or a browser.
    if os.name=="posix" and os.environ.get("NOVA10_SEARXNG_PG_QA_PORT"):
        run(int(os.environ["NOVA10_SEARXNG_PG_QA_PORT"]))
        receipt["research_real_offline_upstream"]="PASS"
    return receipt
