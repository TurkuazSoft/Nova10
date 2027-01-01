# Dosya Yolu: REPO_ROOT/tools/verify_portable_ollama_browser_smoke.py
# Amac: Portable motor hazirligi React ve gercek HTTP kabul testi
# Modul - Python Test
# Version: 0.1.0
# Aciklama: Sentetik installer ve Ollama; native Windows ayrica CI
# Bagimli Oldugu Katman: Tool | Service | View | Test

import argparse
import hashlib
import json
import re
from datetime import datetime, timezone
from pathlib import Path
from threading import Event
import tempfile
import time
from types import SimpleNamespace
from unittest.mock import Mock

from playwright.sync_api import sync_playwright, expect
from controllers.web_workspace_controller import WebWorkspaceController
from repositories.sqlite_workspace import SQLiteWorkspace
from services.portable_ollama_runtime import PortableOllamaRuntime
from services.assistant_prompt import chat_system_prompt
from services.web_workspace_chat import WorkspaceLocalChat
from services.work_draft import QUALIFIED_MODEL
from services.web_workspace_data import WorkspaceData
from services.web_workspace_session import WorkspaceSession
from services.web_workspace_research import WorkspaceResearch
from services.coding_workspace import CodingWorkspace
from services.time_context import TimeContext
from services.time_profile import TimeProfileStore
from services.web_workspace_tasks import WorkspaceTaskAccess, TaskReadGrant
from services.project_memory_session import WindowsMemoryAccount, WindowsAccountObservation, WindowsMemorySession
from services.contracts import PrincipalStatus, Principal
from services.goal_contracts import GoalRecord, GoalState
from repositories.sqlite_principal_repository import SqlitePrincipalRepository
from repositories.sqlite_goal_registry_repository import SqliteGoalRegistryRepository
from repositories.sqlite_action_ledger_repository import SqliteActionLedgerRepository
from repositories.sqlite_goal_assignment_repository import SqliteGoalAssignmentRepository
from repositories.sqlite_scheduler_repository import SqliteSchedulerRepository
from tools.control_plane_http_server import ControlPlaneHttpServer
from tools.test_workspace_local_chat import synthetic_server, MODEL
from tools.verify_browser_smoke import pair
from tools.verify_product_smoke import require
from tools.webui_assets import load_webui_assets


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--chromium", type=Path, required=True)
    args = parser.parse_args()
    root = Path(__file__).resolve().parents[1]
    chromium = args.chromium.resolve(strict=True)
    with tempfile.TemporaryDirectory(prefix="nova10-portable-ollama-") as state, synthetic_server() as (provider, port), sync_playwright() as driver:
        app = Path(state)
        base = app/"runtime/ollama"
        base.mkdir(parents=True)
        exe = base/"ollama.exe"
        exe.write_bytes(b"fixture does not execute")
        installer = Mock(base=base, asset=SimpleNamespace(version="0.0.0-test", size=100))
        release = Event()
        def prepare(progress,cancel):
            progress("downloading",25,100)
            until = time.monotonic()+15
            while not release.wait(.1):
                if cancel.is_set() or time.monotonic()>until:
                    raise RuntimeError("fixture cancelled")
            progress("verifying",100,100)
            return exe
        installer.prepare.side_effect=prepare
        process=Mock()
        process.alive.return_value=process.owns_listener.return_value=True
        runtime=PortableOllamaRuntime(app,installer=installer,process_factory=Mock(return_value=process),
            port_free=lambda:True,version_probe=lambda:"0.0.0-test",env_factory=lambda *a:{})
        repo=SQLiteWorkspace(app/"workspace.db")
        repo.initialize()
        time_sample=Mock(return_value=(1798561800.0,100.0))
        from services.roughtime_chain import Assertion, Measurement
        from services.roughtime_wire import SignedSample
        from services.roughtime_transport import CHAIN_SOURCES
        signed_sample=Mock(return_value=Measurement(tuple(Assertion(p,SignedSample(1798561800,3,100,100))
                                                        for p in CHAIN_SOURCES*2),100))
        time_context=TimeContext(time_sample,lambda:100.0,profile_store=TimeProfileStore(app/"time-profile.json"),
                                 signed_sampler=signed_sample)
        chat=WorkspaceLocalChat(repo,None,selection_port=port,selection_guard=runtime.require_ready,time_context=time_context)
        # Synthetic OS enrollment, real native SQLite repositories; no active goal execution.
        native_db=str(app/"native.db")
        principals,goals,actions,assignments,scheduler=(cls(native_db,1000) for cls in (
            SqlitePrincipalRepository,SqliteGoalRegistryRepository,SqliteActionLedgerRepository,
            SqliteGoalAssignmentRepository,SqliteSchedulerRepository))
        for native_repo in (principals,goals,actions,assignments,scheduler):native_repo.initialize()
        now=datetime.now(timezone.utc)
        principals.upsert_principal(Principal("owner",PrincipalStatus.ACTIVE,"qa",now))
        principals.set_memory_windows_account(WindowsMemoryAccount("owner","a"*64,1,True),None)
        goals.insert_goal(GoalRecord("qa-native","owner","QA motor görevi",GoalState.READY,None,now,now,None,1,0,None))
        goals.insert_goal(GoalRecord("other","other","Başka kullanıcı",GoalState.READY,None,now,now,None,1,0,None))
        task_access=WorkspaceTaskAccess(principals,goals,actions,assignments,scheduler,
            open_windows=lambda key:WindowsMemorySession(principals,key,
                observe=lambda:WindowsAccountObservation("a"*64,(1,2),3)))
        research_transport=Mock(return_value={"results":[{"title":"Synthetic source citation","url":"https://example.com/qa","content":"Untrusted synthetic snippet <script>not executable</script>"}]})
        controller=WebWorkspaceController(WorkspaceSession(),load_webui_assets(root/"webui/dist"),
            WorkspaceData(repo), local_chat=chat, portable_runtime=runtime, task_access=task_access,
            research_access=WorkspaceResearch(research_transport),
            coding_workspace=CodingWorkspace(app,repo),time_context=time_context)
        native=Mock()
        native.handle.return_value=SimpleNamespace(status_code=401,body={"ok":False},request_id="fixture")
        server=ControlPlaneHttpServer(native,"127.0.0.1",8766,2,16384,web_workspace=controller,workspace_task_access=task_access)
        server.start()
        try:
            _,code=server.issue_workspace_pairing()
            browser=driver.chromium.launch(executable_path=str(chromium),headless=True)
            try:
                context,page=pair(browser,code)
                try:
                    require(installer.prepare.call_count==0 and provider.tag_reads==0,"startup must not prepare or query models")
                    expect(page.get_by_role("button",name="Boş sohbet kaydı oluştur")).to_have_count(0)
                    expect(page.locator(".nova-home-shortcuts")).to_have_count(0)
                    tools_strip=page.locator(".nova-composer-tool-strip")
                    expect(tools_strip).to_be_visible()
                    buttons=tools_strip.locator("button")
                    expect(buttons).to_have_count(2)
                    require(abs(buttons.nth(0).bounding_box()["y"]-buttons.nth(1).bounding_box()["y"])<2,"desktop tool chips should share a row")
                    desktop_viewport=page.viewport_size
                    page.set_viewport_size({"width":390,"height":844})
                    expect(page.get_by_role("button",name="Sohbet menüsünü aç")).to_be_in_viewport()
                    expect(page.get_by_label("Nova10'a soru sor")).to_be_in_viewport()
                    require(page.evaluate("document.querySelector('.ow-main').getBoundingClientRect().top === 0"),"mobile main must not be pushed offscreen by drawer")
                    require(page.evaluate("document.documentElement.scrollWidth <= innerWidth"),"mobile viewport overflow")
                    page.get_by_role("button",name="Sohbet menüsünü aç").click()
                    expect(page.locator(".ow-sidebar")).to_have_class(re.compile("mobile-open"))
                    page.locator(".ow-sidebar-scrim").click(position={"x":365,"y":400})
                    expect(page.locator(".ow-sidebar")).not_to_have_class(re.compile("mobile-open"))
                    page.set_viewport_size(desktop_viewport)

                    local_field=page.get_by_label("Nova10'a soru sor")
                    local_field.fill("Saat kaç?")
                    expect(page.get_by_text("Yerel zaman ve konum bilgisi; yapay zekâ modeli gerekmez.",exact=True)).to_be_visible()
                    local_field.press("Enter")
                    expect(page.get_by_text("Güncel ağ saati doğrulanamadı.",exact=False)).to_be_visible(timeout=10000)
                    require(installer.prepare.call_count==0 and provider.tag_reads==0 and not provider.requests,
                            "model-free clock does not prepare or call Ollama")
                    page.locator(".ow-new-chat").click()
                    page.get_by_label("Nova10'a soru sor").fill("Taslak korunur")
                    page.get_by_role("button",name="Model seç",exact=True).click()
                    require(installer.prepare.call_count==0 and provider.tag_reads==0,"opening inline model chooser has no side effect")
                    expect(page.get_by_label("Sohbet modeli paneli")).to_be_visible()
                    expect(page.locator(".ow-sidebar")).to_be_visible()
                    button=page.get_by_role("button",name="Kurulu modelleri listele")
                    button.click()
                    expect(page.get_by_text("Portable Ollama hazır değil.",exact=False)).to_be_visible()
                    require(installer.prepare.call_count==0 and provider.tag_reads==0,
                            "personal inventory must never install the engine")
                    page.get_by_role("button",name="Motor ayarlarını aç",exact=True).click()
                    expect(page.get_by_role("heading",name="Yönetim Merkezi",exact=True)).to_be_visible()
                    prepare_button=page.get_by_role("button",name="Portable Ollama'yı hazırla",exact=True)
                    prepare_button.click()
                    expect(page.get_by_text("Ollama indiriliyor %25",exact=True)).to_be_visible()
                    expect(prepare_button).to_be_disabled()
                    require(provider.tag_reads==0,"model inventory before service readiness")
                    release.set()
                    expect(page.get_by_text("Portable Ollama hazır.",exact=True)).to_be_visible(timeout=20000)
                    page.get_by_role("button",name="← Sohbete dön",exact=True).click()
                    if not page.get_by_label("Sohbet modeli paneli").is_visible():
                        page.get_by_role("button",name="Model seç",exact=True).click()
                    page.get_by_role("button",name="Kurulu modelleri listele").click()
                    option=page.get_by_label("Yerel model seç")
                    expect(option.locator("option")).to_have_count(2)
                    option.select_option(MODEL)
                    page.get_by_role("button",name="Bu oturum için etkinleştir").click()
                    expect(page.locator(".nova-composer-model")).to_have_value(MODEL)
                    expect(page.get_by_label("Nova10'a soru sor")).to_have_value("Taslak korunur")
                    page.get_by_role("button",name="Modeli değiştir").click()
                    expect(page.get_by_label("Sohbet modeli paneli")).to_be_visible()
                    page.get_by_role("button",name="Modeli değiştir").click()
                    expect(page.get_by_label("Sohbet modeli paneli")).to_have_count(0)

                    page.get_by_title("Hesap menüsünü aç").click()
                    page.get_by_role("menuitem",name="Ayarlar",exact=True).click()
                    expect(page.locator(".settings-active-model strong")).to_have_text(MODEL)
                    prefs=page.get_by_role("navigation",name="Ayar bölümleri")
                    prefs.get_by_text("Kişiselleştirme",exact=True).click()
                    prompt=page.get_by_label("Ek sohbet talimatları (prompt)")
                    expect(prompt).to_have_value("")
                    prompt.fill("Kısa Türkçe cevap.")
                    page.get_by_role("button",name="Talimatları kaydet").click()
                    expect(page.get_by_role("status")).to_contain_text("Tercih yerel çalışma alanına kaydedildi.")
                    prefs.get_by_text("Genel",exact=True).click()
                    prefs.get_by_text("Kişiselleştirme",exact=True).click()
                    expect(prompt).to_have_value("Kısa Türkçe cevap.")
                    prefs.get_by_text("Genel",exact=True).click()
                    page.get_by_role("button",name="Sohbete dön",exact=False).click()
                    page.locator(".ow-new-chat").click()
                    field=page.get_by_label("Nova10'a soru sor")
                    # Named templates are local drafts, not system authority.
                    page.get_by_role("button",name="Prompt kütüphanesi").click()
                    page.get_by_role("button",name="Yeni prompt").click()
                    page.get_by_label("Prompt adı").fill("Portable test template")
                    page.get_by_label("Kısayol (/)").fill("portable")
                    page.get_by_label("Prompt metni").fill("Portable QA")
                    page.get_by_role("button",name="Prompt kaydet").click()
                    expect(page.get_by_text("Portable test template",exact=True)).to_be_visible()
                    page.get_by_label("Prompt ara").fill("no-match")
                    expect(page.get_by_text("Eşleşen taslak yok.")).to_be_visible()
                    page.get_by_label("Prompt ara").fill("Portable")
                    page.get_by_role("button",name="Düzenle",exact=True).click()
                    page.get_by_label("Prompt adı").fill("Portable template revised")
                    page.get_by_role("button",name="Prompt kaydet").click()
                    expect(page.get_by_text("Portable template revised",exact=True)).to_be_visible()
                    field.fill("/PORTABLE")
                    page.get_by_role("button",name="Taslağa ekle").click()
                    expect(field).to_have_value("Portable QA")
                    require(len(provider.requests)==0,"template selection does not send")
                    field.press("Enter")
                    expect(page.get_by_text("Sentetik Ollama HTTP: 2 mesaj.",exact=True)).to_be_visible()
                    require(installer.prepare.call_count==1 and len(provider.requests)==1,"one preparation, one synthetic turn")
                    require(provider.requests[0]["messages"][0]=={"role":"system","content":chat_system_prompt("Kısa Türkçe cevap.", model=MODEL)},"saved prompt in actual paired inference")
                    expect(page.get_by_role("button",name="Reason",exact=True)).to_be_disabled()
                    # Changing the digest after activation is not a replacement model
                    # authorization. Refuse without inference, retain the draft and
                    # expose no active selection until the user lists/activates again.
                    provider.tag["digest"]="e"*64
                    page.get_by_label("Nova10'a soru sor").fill("Stale model QA")
                    page.get_by_label("Nova10'a soru sor").press("Enter")
                    expect(page.get_by_role("alert")).to_contain_text("Seçili model artık doğrulanamıyor")
                    expect(page.get_by_label("Nova10'a soru sor")).to_have_value("Stale model QA")
                    expect(page.get_by_role("button",name="Model seç",exact=True)).to_be_visible()
                    require(len(provider.requests)==1,"stale model never invokes inference")
                    provider.show={"capabilities":["completion","thinking"],
                                   "thinking":{"values":[False,True],"default":True}}
                    page.get_by_title("Hesap menüsünü aç").click()
                    page.get_by_role("menuitem",name="Ayarlar",exact=True).click()
                    expect(page.locator(".settings-active-model strong")).to_have_text("Yok")
                    page.get_by_role("button",name="Kurulu modelleri listele").click()
                    page.get_by_label("Yerel model seç").select_option(MODEL)
                    page.get_by_role("button",name="Bu oturum için etkinleştir").click()
                    expect(page.locator(".settings-active-model strong")).to_have_text(MODEL)
                    page.get_by_role("button",name="Sohbete dön",exact=False).click()
                    reason=page.get_by_role("button",name="Reason",exact=True)
                    expect(reason).to_be_enabled()
                    reason.click()
                    page.get_by_label("Nova10'a soru sor").fill("Reason QA")
                    page.get_by_label("Nova10'a soru sor").press("Enter")
                    expect(page.get_by_text("Reason · yalnızca modelin son yanıtı kaydedilir.",exact=True)).to_be_visible()
                    expect(page.get_by_text("Sentetik Ollama HTTP: 2 mesaj.",exact=True)).to_be_visible()
                    require(provider.requests[-1].get("think") is True and "tools" not in provider.requests[-1],"actual Reason UI request")
                    require(provider.requests[-1]["messages"][0]["content"]==chat_system_prompt("Kısa Türkçe cevap.", model=MODEL),"Reason prompt")
                    expect(page.get_by_text("Synthetic internal scratchpad never serialized",exact=False)).to_have_count(0)
                    expect(page.get_by_role("button",name="Çalışma",exact=True)).to_be_disabled()
                    # Paired real browser, synthetic pinned model identity and output.
                    provider.model=QUALIFIED_MODEL.id
                    provider.tag={"name":QUALIFIED_MODEL.id,"digest":QUALIFIED_MODEL.digest}
                    page.get_by_title("Hesap menüsünü aç").click()
                    page.get_by_role("menuitem",name="Ayarlar",exact=True).click()
                    page.get_by_role("button",name="Kurulu modelleri listele").click()
                    page.get_by_label("Yerel model seç").select_option(QUALIFIED_MODEL.id)
                    page.get_by_role("button",name="Bu oturum için etkinleştir").click()
                    expect(page.locator(".settings-active-model strong")).to_have_text(QUALIFIED_MODEL.id)
                    page.get_by_role("button",name="Sohbete dön",exact=False).click()
                    page.get_by_role("button",name="Çalışma",exact=True).click()
                    page.get_by_label("Nova10'a soru sor").fill("Work QA")
                    page.get_by_label("Nova10'a soru sor").press("Enter")
                    expect(page.locator(".chat-transcript .work-draft")).to_contain_text("QA plan")
                    expect(page.locator(".chat-transcript .work-draft")).to_contain_text("çalıştırılmadı")
                    require("format" in provider.requests[-1] and "tools" not in provider.requests[-1],"bounded Work request")
                    page.get_by_role("tab",name="Plan",exact=True).click()
                    expect(page.locator(".work-panel .work-draft")).to_contain_text("QA plan")
                    page.set_viewport_size({"width":390,"height":844})
                    page.get_by_role("button",name="Studio panelini aç",exact=True).click()
                    studio=page.locator("dialog.nova-studio-dialog:modal")
                    expect(studio.get_by_role("tab",name="Plan",exact=True)).to_be_visible()
                    expect(studio.locator(".work-draft")).to_contain_text("QA plan")
                    studio.get_by_role("button",name="Revizyon iste").click()
                    expect(studio).to_have_count(0)
                    expect(page.get_by_label("Nova10'a soru sor")).to_have_value("Planı şu şekilde güncelle: ")
                    expect(page.get_by_label("Nova10'a soru sor")).to_be_focused()
                    page.set_viewport_size(desktop_viewport)
                    expect(page.locator(".work-panel .work-draft")).to_contain_text("QA plan")
                    page.get_by_label("Nova10'a soru sor").fill("Add a check")
                    page.get_by_label("Nova10'a soru sor").press("Enter")
                    expect(page.locator(".chat-transcript .work-draft")).to_have_count(2)
                    require(len(provider.requests[-1]["messages"])==4,"durable revision uses previous draft")
                    # Cancel accepted job while model is still in flight. The
                    # draft stays in the composer; existing revisions stay saved.
                    provider.release.clear()
                    provider.entered.clear()
                    page.get_by_label("Nova10'a soru sor").fill("Cancelled draft")
                    page.get_by_label("Nova10'a soru sor").press("Enter")
                    require(provider.entered.wait(3),"Work inference started")
                    page.get_by_role("button",name="Plan taslağını iptal et").click()
                    expect(page.get_by_role("alert")).to_contain_text("Plan taslağı iptal edildi")
                    provider.release.set()
                    expect(page.get_by_label("Nova10'a soru sor")).to_have_value("Cancelled draft")
                    expect(page.locator(".chat-transcript .work-draft")).to_have_count(2)
                    page.get_by_role("navigation",name="Nova10 bölümleri").get_by_role("button",name="Görevler",exact=True).click()
                    expect(page.get_by_role("heading",name="Çalışma geçmişi")).to_be_visible()
                    expect(page.get_by_role("button",name="Yeni plan taslağı")).to_be_enabled()
                    page.get_by_role("button",name="Taslak hazır",exact=False).first.click()
                    expect(page.locator("article.task-detail")).to_contain_text("QA plan")
                    with page.expect_download() as download:
                        page.get_by_role("button",name="Plan raporunu indir").click()
                    report_bytes=Path(download.value.path()).read_bytes()
                    report=json.loads(report_bytes)
                    require(report["kind"]=="work-plan-draft" and report["draft"]["objective"]=="QA plan"
                            and report["execution_allowed"] is False and report["execution_verified"] is False,
                            "exported artifact is only a draft")
                    expect(page.get_by_role("status").filter(has_text="Rapor SHA-256:")).to_contain_text(hashlib.sha256(report_bytes).hexdigest())

                    page.get_by_role("button",name="Sohbeti aç").click()
                    expect(page.locator(".chat-transcript .work-draft")).to_have_count(2)
                    page.locator(".ow-new-chat").click()
                    page.locator(".ow-history-item").filter(has=page.locator(".ow-history-mode",has_text="Çalışma")).click()
                    expect(page.locator(".chat-transcript .work-draft")).to_have_count(2)


                    # Existing project settings must supply only the approved
                    # current project's reference context to the selected model.
                    from tools.verify_menu_browser_smoke import create_project, project_action
                    create_project(page,"Context QA")
                    project_action(page,"Proje ayarları")
                    dialog=page.get_by_role("dialog",name="Proje ayarları")
                    dialog.get_by_label("Onaylı proje özeti").fill("Project Context QA: turquoise")
                    dialog.get_by_label("Proje talimatları").fill("QA project style")
                    dialog.get_by_role("button",name="Etkin modeli tercih olarak kaydet",exact=False).click()
                    dialog.get_by_role("button",name="Kaydet",exact=True).click()
                    expect(dialog).not_to_be_visible()
                    expect(page.get_by_text("Model tercihi: "+QUALIFIED_MODEL.id,exact=False)).to_be_visible()
                    page.get_by_role("tab",name="Kaynaklar").click()
                    page.get_by_label("Dosya seç",exact=True).set_input_files({"name":"qa-attachment.txt","mimeType":"text/plain","buffer":b"SYNTHETIC FILE REFERENCE ORCHID"})
                    page.get_by_role("button",name="Projeye kopyala").click()
                    expect(page.get_by_text("qa-attachment.txt",exact=True)).to_be_visible()
                    page.get_by_role("tab",name="Notlar",exact=True).click()
                    page.get_by_role("button",name="Yeni not").click()
                    page.get_by_label("Not başlığı").fill("QA note")
                    page.get_by_label("Not metni").fill("SYNTHETIC NOTE DATA COBALT")
                    page.get_by_role("button",name="Notu kaydet").click()
                    expect(page.get_by_text("QA note",exact=True)).to_be_visible()
                    page.get_by_role("button",name="Notu düzenle").click()
                    expect(page.get_by_label("Not metni")).to_have_value("SYNTHETIC NOTE DATA COBALT")
                    page.get_by_label("Not başlığı").fill("QA note revised")
                    page.get_by_role("button",name="Notu kaydet").click()
                    expect(page.get_by_text("QA note revised",exact=True)).to_be_visible()

                    page.get_by_role("tab",name="Sohbetler").click()

                    page.get_by_role("button",name="Sohbet",exact=True).click()
                    page.locator("#nova-project-quick-prompt").fill("Project context QA")
                    page.get_by_role("button",name="Projeye mesaj gönder").click()
                    expect(page.get_by_text("Sentetik Ollama HTTP: 2 mesaj.",exact=True)).to_be_visible()
                    require(provider.requests[-1]["messages"][0]["content"]==chat_system_prompt(
                        "Kısa Türkçe cevap.",model=QUALIFIED_MODEL.id,project_summary="Project Context QA: turquoise",project_instructions="QA project style"),
                        "approved project summary via actual UI and synthetic local transport")
                    provider_count=len(provider.requests)
                    page.get_by_role("button",name="Etiketleri düzenle").click()
                    page.get_by_label("Sohbet etiketleri").fill("QA, Türkçe")
                    page.get_by_role("button",name="Etiketleri kaydet").click()
                    expect(page.get_by_role("button",name="Etiketleri kaydet")).to_have_count(0)
                    page.get_by_role("button",name="Buradan dallandır").click()
                    expect(page.get_by_role("button",name="Kaynak sohbeti aç")).to_be_visible()
                    expect(page.locator(".chat-transcript article")).to_have_count(2)
                    require(len(provider.requests)==provider_count,"fork copies data without inference")
                    page.get_by_role("button",name="Kaynak sohbeti aç").click()
                    page.get_by_role("button",name="Yeni dalda yeniden yanıtla").click()
                    field=page.get_by_label("Nova10'a soru sor")
                    expect(field).to_have_value("Project context QA")
                    require(len(provider.requests)==provider_count,"regenerate draft waits for explicit send")
                    field.fill("Edited project question")
                    field.press("Enter")
                    expect(page.get_by_text("Sentetik Ollama HTTP: 2 mesaj.",exact=True)).to_be_visible()
                    require(len(provider.requests)==provider_count+1,"explicit new variant response")
                    page.get_by_role("button",name="Kaynak sohbeti aç").click()
                    expect(page.locator(".chat-transcript article")).to_have_count(2)
                    expect(page.get_by_text("Project context QA",exact=True)).to_be_visible()
                    require(len(provider.requests)==provider_count+1,"original unchanged")
                    page.get_by_label("Etiket filtrele").select_option("QA")
                    expect(page.locator(".ow-conversation-group .ow-history-item").filter(has_text="Çalışma")).to_have_count(0)
                    expect(page.locator(".ow-conversation-group .ow-history-item").filter(has_text="QA")).not_to_have_count(0)
                    page.get_by_role("button",name="Etiket filtresini kaldır").click()
                    # Explicit file selection reads only metadata until send,
                    # and no unattached turn receives the raw file text.
                    before_attachment=len(provider.requests)
                    page.get_by_role("button",name="Bu mesaja dosya ekle").click()
                    page.get_by_role("checkbox",name="qa-attachment.txt",exact=False).check()
                    expect(page.get_by_label("Seçili dosyalar")).to_contain_text("qa-attachment.txt")
                    require(len(provider.requests)==before_attachment,"selection must not infer")
                    field=page.get_by_label("Nova10'a soru sor")
                    field.fill("What is in the selected file?")
                    field.press("Enter")
                    expect(page.get_by_label("Bu mesajın dosya kaynakları")).to_contain_text("qa-attachment.txt",timeout=20000)
                    require("SYNTHETIC FILE REFERENCE ORCHID" in provider.requests[-1]["messages"][-1]["content"]
                            and "SYNTHETIC FILE REFERENCE ORCHID" not in provider.requests[-1]["messages"][0]["content"],
                            "selected excerpt only in user reference data")
                    expect(page.get_by_label("Seçili dosyalar")).to_have_count(0)
                    field.fill("Unattached next turn")
                    field.press("Enter")
                    expect(page.get_by_text("Sentetik Ollama HTTP: 6 mesaj.",exact=True)).to_be_visible(timeout=20000)
                    require("SYNTHETIC FILE REFERENCE ORCHID" not in json.dumps(provider.requests[-1]),
                            "file content is not silently reused")
                    count_before_note=len(provider.requests)
                    page.get_by_role("button",name="Bu mesaja not ekle").click()
                    page.get_by_role("checkbox",name="QA note revised").check()
                    require(len(provider.requests)==count_before_note,"note selection not inference")
                    field.fill("Selected note question")
                    field.press("Enter")
                    expect(page.get_by_label("Bu mesajın not kaynakları")).to_contain_text("QA note revised",timeout=20000)
                    require("SYNTHETIC NOTE DATA COBALT" in provider.requests[-1]["messages"][-1]["content"]
                            and "SYNTHETIC NOTE DATA COBALT" not in provider.requests[-1]["messages"][0]["content"],
                            "selected note user-side reference")
                    before_summary=len(provider.requests)
                    page.get_by_role("button",name="Son mesajlardan özet taslağı oluştur").click()
                    expect(field).to_have_value(re.compile("Yalnızca yukarıdaki.*"))
                    require(len(provider.requests)==before_summary,"summary proposal does not auto-send")
                    field.press("Enter")
                    use_summary=page.get_by_role("button",name="Yanıtı kaynak sohbet özeti olarak düzenle")
                    expect(use_summary).to_be_visible(timeout=20000)
                    require(len(provider.requests)==before_summary+1 and "SYNTHETIC NOTE DATA COBALT" not in json.dumps(provider.requests[-1]),
                            "summary uses visible copied turns only")
                    use_summary.click()
                    approval=page.get_by_role("dialog",name="Sohbet özetini düzenle")
                    expect(approval.get_by_label("Onaylı sohbet özeti")).to_have_value(re.compile("Sentetik Ollama HTTP.*"))
                    approval.get_by_label("Onaylı sohbet özeti").fill("Approved summary edited by user")
                    approval.get_by_role("button",name="Özeti kaydet").click()
                    expect(approval).not_to_be_visible()
                    page.get_by_role("button",name="Kaynak sohbeti aç").click()
                    expect(page.locator(".chat-transcript article")).to_have_count(8)
                    require(len(provider.requests)==before_summary+1,"approval does not infer or mutate source turns")
                    # A single-message advanced option set, validation and reset.
                    before_parameters=len(provider.requests)
                    page.get_by_text("Model ayarları (bu mesaj)",exact=True).click()
                    parameter=page.get_by_label("Sıcaklık",exact=True)
                    parameter.fill("1,6")
                    field.fill("Parameter QA")
                    require(not page.get_by_role("button",name=re.compile("^Gönder")).is_enabled(),"invalid parameters disable send")
                    parameter.fill("0,2")
                    page.get_by_label("Top-p",exact=True).fill("0,9")
                    page.get_by_label("En fazla üretim tokenı",exact=True).fill("1024")
                    require(len(provider.requests)==before_parameters,"editing parameters not inference")
                    field.press("Enter")
                    expect(page.locator(".chat-transcript article")).to_have_count(10,timeout=20000)
                    require(provider.requests[-1]["options"]=={"temperature":.2,"top_p":.9,"num_predict":1024},
                            "exact explicit generation options transported")
                    expect(parameter).to_have_value("")
                    field.fill("Default parameters next turn")
                    field.press("Enter")
                    expect(page.locator(".chat-transcript article")).to_have_count(12,timeout=20000)
                    require(provider.requests[-1]["options"]=={"num_predict":512},"next turn default options")
                    # Explicit research, no calls when configuring, selected source as
                    # visible user draft only: synthetic provider, not actual internet.
                    before_research=len(provider.requests)
                    page.get_by_role("button",name="Web araştırması",exact=True).click()
                    panel=page.get_by_role("region",name="Web araştırması",exact=True)
                    expect(panel.get_by_text("Kapalı.",exact=False)).to_be_visible()
                    panel.get_by_label("Ollama arama API anahtarı").fill("qa-synthetic-research-key")
                    panel.get_by_role("button",name="Bu oturum için yapılandır").click()
                    expect(panel.get_by_label("Arama sorgusu")).to_be_visible()
                    require(not research_transport.called,"configuration does not send network query")
                    panel.get_by_label("Arama sorgusu").fill("Synthetic research query")
                    panel.get_by_role("button",name="Sorguyu Ollama'ya gönder").click()
                    expect(panel.get_by_role("link",name="Synthetic source citation")).to_have_attribute("href","https://example.com/qa")
                    research_transport.assert_called_once_with("qa-synthetic-research-key","Synthetic research query")
                    require(len(provider.requests)==before_research,"research not model inference")
                    expect(panel.get_by_text("Untrusted synthetic snippet <script>not executable</script>",exact=True)).to_be_visible()
                    field.fill("Review selected source")
                    panel.get_by_role("button",name="Kaynağı taslağa ekle").click()
                    expect(field).to_have_value(re.compile("Review selected source.*Web kaynak 1.*https://example.com/qa",re.S))
                    require(len(provider.requests)==before_research,"source selection does not infer")
                    panel.get_by_role("button",name="Web araştırmasını kapat").click()
                    expect(panel.get_by_label("Ollama arama API anahtarı")).to_be_visible()
                    field.fill("")
                    provider.behavior="coding_artifact"
                    field.fill("Generate a small Python file")
                    field.press("Enter")
                    save=page.get_by_role("button",name="Çalışma klasörüne kaydet",exact=True)
                    expect(save).to_be_visible(timeout=20000)
                    require(not (app/"workspace").exists(),"no model-initiated file write")
                    save.click()
                    page.get_by_role("button",name="Yeni dosya oluştur ve kontrol et").click()
                    expect(page.get_by_text("Dosya kaydedildi",exact=True)).to_be_visible()
                    generated=list((app/"workspace/coding").glob("*/*/kod.py"))
                    require(len(generated)==1 and generated[0].read_bytes()==b"print(2 + 2)" and not (app/"runtime/workspace").exists(),"exact saved model code outside runtime")
                    expect(page.get_by_text("Sözdizimi: PASS · Çalıştırma: yapılmadı",exact=True)).to_be_visible()
                    provider.behavior="coding_bundle"
                    field.fill("Generate two complete project files")
                    field.press("Enter")
                    bundle=page.locator(".ow-code-wrap").filter(has_text="nova10-files").last
                    expect(bundle.get_by_role("button",name="Dosya paketini hazırla")).to_be_visible(timeout=20000)
                    bundle.get_by_role("button",name="Dosya paketini hazırla").click()
                    bundle.get_by_role("button",name="Dosya değişikliklerini önizle").click()
                    expect(bundle.get_by_text("2 dosya · Çalıştırma: yapılmadı",exact=True)).to_be_visible()
                    require(not list((app/"workspace/coding").glob("*/*/manifest.json")),"bundle preview makes no writes")
                    bundle.get_by_role("button",name="Yeni revizyonu kaydet").click()
                    expect(bundle.get_by_text("Dosya paketi kaydedildi",exact=True)).to_be_visible()
                    manifests=list((app/"workspace/coding").glob("*/*/manifest.json"))
                    require(len(manifests)==1,"one manifest per bundle")
                    old=manifests[0].parent
                    require((old/"files/src/main.py").read_bytes()==b"print(2)\n" and (old/"files/config.json").read_bytes()==b'{"qa":true}',"exact multi file bytes")
                    provider.behavior="coding_bundle_revision"
                    field.fill("Change only the Python file")
                    field.press("Enter")
                    bundle=page.locator(".ow-code-wrap").filter(has_text="nova10-files").last
                    expect(bundle.get_by_text("print(4)",exact=False)).to_be_visible(timeout=20000)
                    bundle.get_by_role("button",name="Dosya paketini hazırla").click()
                    bundle.get_by_label("Önceki revizyon").select_option(old.name)
                    bundle.get_by_role("button",name="Dosya değişikliklerini önizle").click()
                    expect(bundle.get_by_text("Değişti: src/main.py",exact=True)).to_be_visible()
                    expect(bundle.get_by_text("Aynı: config.json",exact=True)).to_be_visible()
                    bundle.get_by_role("button",name="Yeni revizyonu kaydet").click()
                    expect(bundle.get_by_text("Dosya paketi kaydedildi",exact=True)).to_be_visible()
                    latest=[p.parent for p in (app/"workspace/coding").glob("*/*/manifest.json") if p.parent!=old]
                    require(len(latest)==1 and (latest[0]/"files/src/main.py").read_bytes()==b"print(4)\n"
                            and (latest[0]/"files/config.json").read_bytes()==b'{"qa":true}'
                            and (old/"files/src/main.py").read_bytes()==b"print(2)\n","immutable revision and overlay")
                    provider.behavior="good"
                    brand=page.locator(".ow-sidebar .ow-brand-symbol img").first
                    expect(brand).to_be_visible()
                    require(brand.evaluate("(img)=>img.complete && img.naturalWidth>0"),"local Nova10 brand SVG loaded")
                    expect(page.locator('link[rel="icon"]')).to_have_attribute("href","/assets/nova10.svg")
                    page.get_by_title("Hesap menüsünü aç").click()
                    page.get_by_role("menuitem",name="Ayarlar",exact=True).click()
                    page.get_by_role("navigation",name="Ayar bölümleri").get_by_text("Kişiselleştirme",exact=True).click()
                    tc=page.get_by_role("region",name="Konum ve zaman bağlamı")
                    tc.get_by_label("Kullanıcı şehir/ülke (isteğe bağlı)").fill("İstanbul")
                    tc.get_by_label("Kullanıcı IANA bölgesi").fill("Europe/Istanbul")
                    tc.get_by_label("Makine şehir/ülke (isteğe bağlı)").fill("Frankfurt")
                    tc.get_by_label("Makine saat dilimi türü").select_option("iana")
                    tc.get_by_label("Makine IANA bölgesi").fill("Europe/Berlin")
                    tc.get_by_label("Konum ve saat dilimlerini bu cihazda hatırla",exact=False).check()
                    tc.get_by_role("button",name="Yerel profilleri kaydet").click()
                    expect(tc.get_by_text("Saat doğrulanamadı",exact=False)).to_be_visible()
                    require(time_sample.call_count==0 and (app/"time-profile.json").is_file(),"context persistence does not imply network")
                    tc.get_by_role("button",name="Ağ saatini bu oturumda aç",exact=True).click()
                    expect(tc.get_by_text("Ağ saati (son durum)",exact=False)).to_be_visible()
                    require(time_sample.call_count==2,"two explicit time samples")
                    page.get_by_role("button",name="Sohbete dön",exact=False).click()
                    before_clock=len(provider.requests)
                    field.fill("Saat kaç?")
                    field.press("Enter")
                    expect(page.get_by_text("Kaynak: iki ağ saati sunucusunun karşılaştırması",exact=False)).to_be_visible(timeout=20000)
                    require(len(provider.requests)==before_clock,"exact clock never invokes model")
                    field.fill("Zaman bağlamını kullanarak kısa bir merhaba yaz.")
                    field.press("Enter")
                    expect(field).to_be_enabled(timeout=20000)
                    require(len(provider.requests)==before_clock+1,"ordinary question invokes model")
                    require("crosschecked_unauthenticated_ntp" in provider.requests[-1]["messages"][0]["content"]
                            and "İstanbul" in provider.requests[-1]["messages"][0]["content"]
                            and "Frankfurt" in provider.requests[-1]["messages"][0]["content"]
                            and provider.requests[-1]["messages"][-1]["content"]=="Zaman bağlamını kullanarak kısa bir merhaba yaz." and time_sample.call_count==2,
                            "context in system and clock response deterministic")
                    field.fill("Sunucuda saat kaç?")
                    field.press("Enter")
                    expect(page.get_by_text("Makine saati yaklaşık",exact=False)).to_be_visible(timeout=20000)
                    require("UTC+01:00" in page.locator("body").inner_text() and time_sample.call_count==2,"separate server clock from user")
                    require(signed_sample.call_count==0,"no implicit signed measurement")
                    page.get_by_title("Hesap menüsünü aç").click()
                    page.get_by_role("menuitem",name="Ayarlar",exact=True).click()
                    page.get_by_role("navigation",name="Ayar bölümleri").get_by_text("Kişiselleştirme",exact=True).click()
                    tc=page.get_by_role("region",name="Konum ve zaman bağlamı")
                    tc.get_by_role("button",name="İmzalı ağ saatini bu oturumda aç",exact=True).click()
                    expect(tc.get_by_text("İmzalı ağ saati:",exact=False)).to_be_visible(timeout=10000)
                    require(signed_sample.call_count==1 and time_sample.call_count==2,"explicit signed choice only")
                    page.get_by_role("button",name="Sohbete dön",exact=False).click()
                    before_signed=len(provider.requests)
                    field.fill("Saat kaç?")
                    field.press("Enter")
                    expect(page.get_by_text("üç bağımsız imzalı ağ kaynağı",exact=False)).to_be_visible(timeout=20000)
                    require(len(provider.requests)==before_signed,"signed exact clock never invokes model")
                    field.fill("İmzalı zaman bağlamını kullanarak selam ver.")
                    field.press("Enter")
                    expect(field).to_be_enabled(timeout=20000)
                    require(len(provider.requests)==before_signed+1,"ordinary signed context question invokes model")
                    require("signed_roughtime_three_sources" in provider.requests[-1]["messages"][0]["content"]
                            and "uncertainty_seconds" in provider.requests[-1]["messages"][0]["content"]
                            and signed_sample.call_count==1 and time_sample.call_count==2,
                            "signed timestamp and uncertainty in prompt without fallback")







                finally:
                    context.close()
                _,code=server.issue_workspace_pairing(task_grant=TaskReadGrant("owner",frozenset({"qa-native"})),
                                                     approve_tasks=lambda _:True)
                context,page=pair(browser,code)
                try:
                    page.get_by_title("Hesap menüsünü aç").click()
                    page.get_by_role("menuitem",name="Ayarlar",exact=True).click()
                    page.get_by_role("navigation",name="Ayar bölümleri").get_by_text("Kişiselleştirme",exact=True).click()
                    tc=page.get_by_role("region",name="Konum ve zaman bağlamı")
                    expect(tc.get_by_label("Kullanıcı şehir/ülke (isteğe bağlı)")).to_have_value("İstanbul")
                    expect(tc.get_by_label("Makine IANA bölgesi")).to_have_value("Europe/Berlin")
                    expect(tc.get_by_text("Saat doğrulanamadı",exact=False)).to_be_visible()
                    require(time_sample.call_count==2 and signed_sample.call_count==1,"new session does not re-enable network")
                    tc.get_by_role("button",name="Bağlamı kapat ve unut").click()
                    expect(tc.get_by_text("Bağlam kapalı.",exact=True)).to_be_visible()
                    require(not (app/"time-profile.json").exists(),"explicit removal of remembered profile")
                    expect(page.get_by_label("Ek sohbet talimatları (prompt)")).to_have_value("Kısa Türkçe cevap.")
                    page.get_by_role("button",name="Varsayılana dön").click()
                    expect(page.get_by_role("status")).to_contain_text("Tercih yerel çalışma alanına kaydedildi.")
                    expect(page.get_by_label("Ek sohbet talimatları (prompt)")).to_have_value("")
                    page.get_by_role("button",name="Sohbete dön",exact=False).click()
                    page.get_by_role("navigation",name="Nova10 bölümleri").get_by_role("button",name="Görevler",exact=True).click()
                    page.get_by_role("button",name="QA motor görevi · READY").click()
                    expect(page.locator("article.task-detail")).to_contain_text("Kayıtlı başarılı işlem: 0/0")
                    expect(page.get_by_text("Başka kullanıcı")).to_have_count(0)
                    with page.expect_download() as native_download:
                        page.get_by_role("button",name="Motor gözlem raporunu indir").click()
                    native_bytes=Path(native_download.value.path()).read_bytes()
                    native_record=json.loads(native_bytes)
                    require(native_record["goal"]["id"]=="qa-native" and native_record["observed_registry_only"] is True
                            and native_record["execution_verified"] is False and "Başka kullanıcı" not in native_bytes.decode(),
                            "scope-limited native observation export")
                    expect(page.get_by_role("status").filter(has_text="Rapor SHA-256:")).to_contain_text(hashlib.sha256(native_bytes).hexdigest())
                    server.revoke_workspace_tasks()
                    page.get_by_role("button",name="Yenile").click()
                    expect(page.locator("article.task-detail")).to_have_count(0)
                    expect(page.get_by_text("Motor görevleri için yetkili yerel bağlantı yok.")).to_be_visible()
                finally:
                    context.close()
            finally:
                browser.close()
        finally:
            release.set()
            server.stop()
        require(process.close.call_count==1,"owned fixture stop")
    print("PASS: actual React, paired HTTP, explicit portable preparation/progress, synthetic model selection and owned stop; Windows and real model separate")
    return 0


if __name__=="__main__":
    raise SystemExit(main())
