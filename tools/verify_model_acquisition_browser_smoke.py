# Dosya Yolu: REPO_ROOT/tools/verify_model_acquisition_browser_smoke.py
# Amac: Gercek React model katalogu, secim onayi, indirme ve kaynak kopyalama
# Modul - Python Test
# Version: 0.1.0
# Aciklama: Sentetik Ollama, yerel dosya fixture; Windows/model ayri
# Bagimli Oldugu Katman: Controller | Service | View | Test

import argparse
import re
from pathlib import Path
import tempfile
from threading import Event
from unittest.mock import Mock
from types import SimpleNamespace

from playwright.sync_api import sync_playwright, expect
from controllers.web_workspace_controller import WebWorkspaceController
from repositories.sqlite_workspace import SQLiteWorkspace
from services.local_model_acquisition import LocalModelAcquisition
from services.model_provider_connections import ModelProviderConnections
from services.bilge_task_worker import BilgeTaskWorker
from tools.test_model_provider_connections import HUB, INFERENCE
from services.web_workspace_chat import WorkspaceLocalChat
from services.web_workspace_ollama import LocalModelError
from services.web_workspace_data import WorkspaceData
from services.web_workspace_session import WorkspaceSession
from tools.control_plane_http_server import ControlPlaneHttpServer
from tools.test_local_model_acquisition import pull_server, MODEL, BILGE, NEMOTRON, GATED
from tools.test_local_model_import import source_fixture
from tools.verify_browser_smoke import pair, ORIGIN
from tools.portable_qa import open_local_handoff
from tools.verify_product_smoke import require
from tools.webui_assets import load_webui_assets


def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--chromium",type=Path,required=True)
    parser.add_argument("--desktop",action="store_true",help="exercise real no-code tray handoff")
    args=parser.parse_args()
    app_root=Path(__file__).resolve().parents[1]
    with tempfile.TemporaryDirectory(prefix="nova10-acquire-") as temp,pull_server() as (provider,port),sync_playwright() as driver:
        root=Path(temp).resolve()
        source,manifest=source_fixture(root)
        dest=root/"portable"/"models"; dest.mkdir(parents=True)
        provider.import_manifest=dest/"manifests"/"registry.ollama.ai"/"library"/"example"/"latest"
        runtime=Mock(models_dir=dest)
        runtime.status.return_value={"phase":"ready"}; runtime.prepare.return_value={"phase":"ready"}
        acq=LocalModelAcquisition(runtime,port=port,free_space=lambda:10**10)
        repo=SQLiteWorkspace(root/"workspace.db");repo.initialize()
        chat=WorkspaceLocalChat(repo,None,selection_port=port,selection_guard=runtime.require_ready)
        hf_transport=Mock(side_effect=lambda key,**kwargs:"authorized" if kwargs else "verified")
        session=WorkspaceSession()
        release=Event();entered=Event();calls=[]
        def local_status(root,snapshot):
            if snapshot.repo.endswith("9B-base"):
                return {"state":"absent","present_bytes":0}
            return {"state":"present_unverified","present_bytes":10,"import_record_present":True}
        def local_task(root,snapshot,runtime,installer,cancel,progress,**fields):
            calls.append((snapshot.repo,fields));entered.set()
            while not release.wait(0.05):
                if cancel.is_set():break
            return {"text":"Yerel test sonucu","input_tokens":12,"output_tokens":3}
        bilge_worker=BilgeTaskWorker(root,runtime,None,lambda binding:session.current_binding() is binding,
                              runner=local_task,snapshot_status=local_status)
        controller=WebWorkspaceController(session,load_webui_assets(app_root/"webui/dist"),WorkspaceData(repo),
            local_chat=chat,portable_runtime=runtime,model_acquisition=acq,desktop_handoff=args.desktop,model_providers=ModelProviderConnections(hf_transport),bilge_tasks=bilge_worker)
        native=Mock();native.handle.return_value=SimpleNamespace(status_code=401,body={"ok":False},request_id="fixture")
        server=ControlPlaneHttpServer(native,"127.0.0.1",8766,2,16384,web_workspace=controller)
        server.start()
        try:
            url,code=server.issue_workspace_pairing()
            browser=driver.chromium.launch(executable_path=str(args.chromium.resolve(strict=True)),headless=True)
            try:
                if args.desktop:
                    context=browser.new_context()
                    context.route("**/*",lambda route:route.continue_() if route.request.url.startswith(ORIGIN+"/") else route.abort())
                    page=context.new_page()
                    page.goto(ORIGIN,wait_until="domcontentloaded")
                    expect(page.get_by_role("heading",name="Nova10'u aç")).to_be_visible()
                    expect(page.get_by_label("Eşleme kodu")).to_have_count(0)
                    try:
                        require(open_local_handoff(url,code,opener=lambda link:page.goto(link,wait_until="domcontentloaded")),
                                "desktop open failed")
                        expect(page.locator(".app-shell")).to_be_visible()
                        require(page.evaluate("location.hash === '' && location.search === ''"),"desktop handoff URL not redacted")
                        # A replay from another fresh page cannot create a second session.
                        replay=context.new_page()
                        require(open_local_handoff(url,code,opener=lambda link:replay.goto(link,wait_until="domcontentloaded")),
                                "desktop replay launch failed")
                        expect(replay.get_by_role("heading",name="Nova10'u aç")).to_be_visible()
                        require(replay.evaluate("location.hash === ''"),"replay fragment not redacted")
                        replay.close()
                    except Exception:
                        context.close()
                        raise RuntimeError("automatic desktop handoff browser failed") from None
                else:
                    context,page=pair(browser,code)
                try:
                    # Actual React + paired controller + worker. Synthetic results
                    # are not native/official model inference evidence.
                    page.get_by_role("button",name="Bilge Görevleri",exact=True).click()
                    panel=page.get_by_label("Bilge görevleri",exact=True)
                    expect(panel).to_be_visible()
                    start=panel.get_by_role("button",name="Yerel olarak çalıştır")
                    expect(start).to_be_disabled()
                    panel.get_by_label("Görev türü").select_option("completion")
                    expect(panel.get_by_text("Model indirilmemiş",exact=True)).to_be_visible()
                    panel.get_by_label("Tamamlanacak metin").fill("Hello")
                    expect(start).to_be_disabled()
                    panel.get_by_label("Görev türü").select_option("translation")
                    panel.get_by_label("Hedef dil").select_option("English")
                    panel.get_by_label("Çevrilecek metin").fill("Merhaba")
                    require(not calls,"No implicit task admission")
                    expect(start).to_be_enabled();start.click()
                    require(entered.wait(3),"paired task did not start")
                    expect(panel.get_by_role("button",name="İptal et")).to_be_enabled()
                    panel.get_by_role("button",name="İptal et").click()
                    expect(panel.get_by_text("İptal edildi",exact=True)).to_be_visible()
                    expect(panel.get_by_label("Sonuç",exact=True)).to_have_count(0)
                    release.set();start.click()
                    expect(panel.get_by_label("Sonuç",exact=True)).to_have_value("Yerel test sonucu")
                    require(len(calls)==2 and calls[1][1]["language"]=="English" and calls[1][1]["text"]=="Merhaba","exact local fields")
                    page.set_viewport_size({"width":390,"height":844})
                    require(page.evaluate("document.documentElement.scrollWidth <= window.innerWidth"),"mobile Bilge task overflow")
                    page.set_viewport_size({"width":1440,"height":900})
                    page.get_by_role("button",name="Sohbetler",exact=True).click()
                    field=page.get_by_label("Nova10'a soru sor")
                    field.fill("Studio taslak testi")
                    page.evaluate("window.__studioDraft=document.getElementById('nova10-draft')")
                    studio=page.get_by_label("Studio paneli",exact=True)
                    expect(studio).to_be_visible()
                    expect(studio.get_by_text("Bu sohbetin kayıtlı kaynak etiketi yok.",exact=True)).to_be_visible()
                    page.get_by_role("button",name="Odak moduna geç",exact=True).click()
                    expect(studio).to_have_count(0)
                    page.get_by_role("button",name="Studio panelini aç",exact=True).click()
                    expect(studio).to_be_visible()
                    expect(field).to_have_value("Studio taslak testi")
                    require(page.evaluate("window.__studioDraft===document.getElementById('nova10-draft')"),
                            "Studio toggling replaced composer")
                    page.set_viewport_size({"width":390,"height":844})
                    expect(studio).to_have_count(0)
                    page.get_by_role("button",name="Studio panelini aç",exact=True).click()
                    mobile_studio=page.locator("dialog.nova-studio-dialog:modal")
                    expect(mobile_studio).to_be_visible()
                    require(page.evaluate("""() => {const d=document.querySelector('dialog:modal');
                        document.getElementById('nova10-draft').focus();return d.contains(document.activeElement)}"""),
                            "mobile Studio background focus")
                    require(page.evaluate("document.documentElement.scrollWidth<=innerWidth"),"mobile Studio overflow")
                    page.keyboard.press("Escape")
                    expect(mobile_studio).to_have_count(0)
                    expect(field).to_have_value("Studio taslak testi")
                    page.set_viewport_size({"width":1440,"height":900})
                    expect(studio).to_be_visible()
                    require(page.evaluate("window.__studioDraft===document.getElementById('nova10-draft')"),
                            "Studio mobile resize replaced composer")
                    field.fill("")
                    page.get_by_role("button",name="Model seç",exact=True).click()
                    expect(page.get_by_label("Sohbet modeli paneli")).to_be_visible()
                    field=page.get_by_label("Nova10'a soru sor")
                    field.fill("Modal boyunca korunacak taslak")
                    page.evaluate("window.__qaOriginalDraft=document.getElementById('nova10-draft')")
                    page.get_by_role("button",name="Model kataloğunu aç",exact=True).click()
                    modal=page.locator("dialog.nova-management-dialog:modal")
                    expect(modal).to_be_visible()
                    expect(page.locator(".ow-sidebar")).to_be_visible()
                    require(page.evaluate("""() => {const dialog=document.querySelector('dialog:modal');
                        document.querySelector('.ow-sidebar .ow-nav-link').focus();
                        return dialog.contains(document.activeElement)}"""),
                            "native dialog must prevent background keyboard focus")
                    require(page.evaluate("window.__qaOriginalDraft===document.getElementById('nova10-draft')"),
                            "management modal must not unmount the chat composer")
                    require(page.evaluate("document.querySelector('dialog:modal').contains(document.activeElement)"),
                            "modal initial focus")
                    for _ in range(12):
                        page.keyboard.press("Tab")
                        require(page.evaluate("document.querySelector('dialog:modal').contains(document.activeElement) || document.activeElement===document.body"),
                                "modal tab focus escaped to background")
                    page.keyboard.press("Escape")
                    expect(modal).to_have_count(0)
                    expect(field).to_have_value("Modal boyunca korunacak taslak")
                    require(page.evaluate("window.__qaOriginalDraft===document.getElementById('nova10-draft')"),
                            "Escape returns to same chat")
                    if not page.get_by_label("Sohbet modeli paneli").is_visible():
                        page.get_by_role("button",name="Model seç",exact=True).click()
                    page.get_by_role("button",name="Model kataloğunu aç",exact=True).click()
                    expect(modal).to_be_visible()
                    expect(page.get_by_role("heading",name="Yönetim Merkezi",exact=True)).to_have_count(1)
                    nav=page.get_by_role("navigation",name="Yönetim bölümleri")
                    # Paired desktop capability permits model management but
                    # must not grant account-admin or SMTP controls.
                    expect(nav.get_by_text("Kullanıcılar",exact=True)).to_have_count(0)
                    expect(nav.get_by_text("SMTP",exact=True)).to_have_count(0)
                    expect(nav.get_by_text("Arayüz",exact=True)).to_have_count(0)
                    expect(nav).to_be_visible()
                    nav.get_by_text("Model Sağlayıcıları",exact=True).click()
                    expect(page.get_by_role("heading",name="Model Sağlayıcıları",exact=True)).to_be_visible()
                    hub=page.locator("section.settings-card",has=page.get_by_role("heading",name="Hugging Face Hub API",exact=True))
                    inference=page.locator("section.settings-card",has=page.get_by_role("heading",name="Hugging Face Inference API",exact=True))
                    expect(hub.get_by_text("Bağlı değil",exact=True)).to_be_visible()
                    expect(inference.get_by_text("Bağlı değil",exact=True)).to_be_visible()
                    for card,key in ((hub,HUB),(inference,INFERENCE)):
                        password=card.get_by_label("API anahtarı",exact=True)
                        expect(password).to_have_attribute("type","password")
                        password.fill(key)
                        card.get_by_role("button",name="Bağlantıyı ekle",exact=True).click()
                        expect(password).to_have_value("")
                        expect(card.get_by_text("Hesap doğrulanmadı",exact=True)).to_be_visible()
                    require(not hf_transport.called,"provider configuration must not contact HF")
                    for card in (hub,inference):
                        card.get_by_role("button",name="Hesabı doğrula",exact=True).click()
                        expect(card.get_by_text("Hesap doğrulandı",exact=True)).to_be_visible()
                    hub.get_by_role("button",name="Model erişimini kontrol et",exact=True).first.click()
                    expect(hub.get_by_text("Sabit model sürümünün ağırlık dosyasına erişim doğrulandı",exact=True)).to_be_visible()
                    hub.get_by_role("button",name="Bağlantıyı kaldır",exact=True).click()
                    expect(hub.get_by_text("Bağlı değil",exact=True)).to_be_visible()
                    expect(inference.get_by_text("Hesap doğrulandı",exact=True)).to_be_visible()
                    require(hf_transport.call_count==3,"unexpected provider network call")
                    page.set_viewport_size({"width":390,"height":844})
                    require(page.evaluate("document.documentElement.scrollWidth <= window.innerWidth"),
                            "mobile model providers horizontal overflow")
                    require(page.evaluate("""() => {const r=document.querySelector('dialog:modal').getBoundingClientRect();
                        return Math.abs(r.x)<=1 && Math.abs(r.y)<=1 && Math.abs(r.width-innerWidth)<=1 && Math.abs(r.height-innerHeight)<=1}"""),
                            "mobile management must fill viewport")
                    page.set_viewport_size({"width":1440,"height":900})
                    inference.get_by_role("button",name="Bağlantıyı kaldır",exact=True).click()
                    expect(inference.get_by_text("Bağlı değil",exact=True)).to_be_visible()
                    page.get_by_role("button",name="Sohbete dön",exact=False).click()
                    expect(modal).to_have_count(0)
                    expect(field).to_have_value("Modal boyunca korunacak taslak")
                    require(page.evaluate("window.__qaOriginalDraft===document.getElementById('nova10-draft')"),
                            "close returns to same mounted chat")
                    page.get_by_title("Hesap menüsünü aç").click()
                    page.get_by_role("menuitem",name="Ayarlar",exact=True).click()
                    expect(page.get_by_role("heading",name="Kullanıcı Ayarları",exact=True)).to_be_visible()
                    nav=page.get_by_role("navigation",name="Ayar bölümleri")
                    expect(nav.get_by_text("Model Sağlayıcıları",exact=True)).to_have_count(0)
                    expect(nav.get_by_text("Model Kataloğu",exact=True)).to_have_count(0)
                    expect(nav.get_by_text("SMTP",exact=True)).to_have_count(0)
                    nav.get_by_text("Arayüz",exact=True).click()
                    expect(page.get_by_role("heading",name="Tema ve Görünüm")).to_be_visible()
                    for label in ("Açık", "Turkuaz", "Koyu"):
                        theme_button=page.get_by_role("button",name=re.compile(r"^"+label+r" "))
                        theme_button.click()
                        expect(theme_button).to_have_attribute("aria-pressed","true")
                    nav.get_by_text("Genel",exact=True).click()
                    runtime.require_ready.side_effect=LocalModelError("PORTABLE_OLLAMA_NOT_READY")
                    page.get_by_role("button",name="Model kataloğunu aç").click()
                    expect(modal).to_be_visible()
                    page.get_by_role("button",name="← Önceki ekrana dön",exact=True).click()
                    expect(modal).to_have_count(0)
                    expect(page.get_by_role("heading",name="Kullanıcı Ayarları",exact=True)).to_be_visible()
                    page.get_by_role("button",name="Model kataloğunu aç").click()
                    expect(modal.get_by_role("button",name="Motor ayarlarını aç")).to_be_visible()
                    modal.get_by_role("button",name="Kurulu",exact=True).click()
                    expect(modal.get_by_text("Kurulu model sayısı bilinmiyor; motor hazır değil.",exact=True)).to_be_visible()
                    expect(modal.locator(".catalog-summary span").nth(1)).to_have_text("— Kurulu")
                    modal.get_by_role("button",name="Motor ayarlarını aç").click()
                    expect(modal.get_by_role("button",name="Portable Ollama'yı hazırla")).to_be_visible()
                    expect(modal.get_by_role("button",name="Kurulu modelleri listele")).to_have_count(0)
                    runtime.prepare.assert_not_called()
                    require(provider.requests==[],"engine navigation must not download a model")
                    modal.get_by_role("button",name="Portable Ollama'yı hazırla").click()
                    expect(modal.get_by_text("Portable Ollama hazır.",exact=True)).to_be_visible()
                    runtime.prepare.assert_called_once()
                    runtime.require_ready.side_effect=None
                    modal.get_by_role("button",name="Model kataloğunu aç").click()
                    # Actual responsive layout: the settings content has its own
                    # scroll region and never overflows the page horizontally.
                    page.set_viewport_size({"width":390,"height":844})
                    require(page.evaluate("document.documentElement.scrollWidth <= window.innerWidth"),
                            "mobile settings horizontal overflow")
                    expect(modal.get_by_role("searchbox",name="Model ara")).to_be_visible()
                    page.set_viewport_size({"width":1440,"height":900})
                    require(page.evaluate("document.documentElement.scrollWidth <= window.innerWidth"),
                            "desktop settings horizontal overflow")
                    card=modal.locator(".download-entry",has_text=MODEL.id)
                    expect(card).to_be_visible()
                    require(provider.requests==[],"catalog must not download")
                    expect(modal.locator(".download-entry")).to_have_count(11)
                    modal.get_by_role("button",name="Kurulu",exact=True).click()
                    expect(modal.get_by_text("Motor hazır, kurulu model yok.",exact=True)).to_be_visible()
                    expect(modal.locator(".catalog-summary span").nth(1)).to_have_text("0 Kurulu")
                    modal.get_by_role("button",name="Bilge",exact=True).click()
                    expect(modal.locator(".download-entry")).to_have_count(3)
                    modal.get_by_role("button",name="Tümü",exact=True).click()
                    modal.get_by_role("searchbox",name="Model ara").fill("Kıvılcım")
                    expect(modal.locator(".download-entry")).to_have_count(1)
                    modal.get_by_role("searchbox",name="Model ara").fill("")
                    expect(modal.locator(".download-entry")).to_have_count(11)
                    for model_id in GATED:
                        tracked=modal.locator(".download-entry",has_text=model_id)
                        expect(tracked.get_by_text("RESMÎ KAYNAK · TAKİPTE")).to_be_visible()
                        expect(tracked.get_by_role("button",name="İndir",exact=True)).to_have_count(0)
                        expect(tracked.get_by_role("link",name="Model kaynağı")).to_be_visible()
                    bilge=modal.locator(".download-entry",has_text=BILGE.id)
                    expect(bilge.get_by_text("Manifest doğrulandı · gerçek model testi bekliyor")).to_be_visible()
                    bilge.get_by_role("button",name="İndir",exact=True).click()
                    expect(bilge.get_by_role("button",name="İndirmeyi onayla")).to_be_enabled()
                    expect(bilge.get_by_role("checkbox")).to_have_count(0)
                    expect(bilge.get_by_role("link",name="Built with Bilge · Lisans")).to_be_visible()
                    require(provider.requests==[],"first action is confirmation only")
                    bilge.get_by_role("button",name="Vazgeç").click()
                    nemotron=modal.locator(".download-entry",has_text=NEMOTRON.id)
                    expect(nemotron.get_by_text("Linux sohbet/Reason doğrulandı · karar motoru doğrulanmadı")).to_be_visible()
                    expect(nemotron.get_by_role("link",name="NVIDIA · Lisans")).to_have_attribute("href",NEMOTRON.license_url)
                    expect(nemotron.get_by_role("link",name="Model kaynağı")).to_have_attribute("href",NEMOTRON.source_url)
                    modal.get_by_role("button",name="Bilge",exact=True).click()
                    expect(nemotron).to_have_count(0)
                    modal.get_by_role("button",name="Tümü",exact=True).click()
                    modal.get_by_role("searchbox",name="Model ara").fill("Nemotron")
                    expect(modal.locator(".download-entry")).to_have_count(1)
                    nemotron.get_by_role("button",name="İndir",exact=True).click()
                    expect(nemotron.get_by_role("button",name="İndirmeyi onayla")).to_be_enabled()
                    require(provider.requests==[],"Nemotron must not pull before confirmation")
                    nemotron.get_by_role("button",name="Vazgeç").click()
                    modal.get_by_role("searchbox",name="Model ara").fill("")
                    # Preserve the original portable download/import acceptance.
                    provider.release.clear()
                    card.get_by_role("button",name="İndir",exact=True).click()
                    require(provider.requests==[],"first action is confirmation only")
                    card.get_by_role("button",name="İndirmeyi onayla").click()
                    expect(modal.get_by_text("İndiriliyor: "+MODEL.id,exact=True)).to_be_visible()
                    require(provider.entered.wait(3),"synthetic pull not received")
                    provider.release.set()
                    expect(card.get_by_text("Kurulu ✓",exact=True)).to_be_visible()
                    # Alternate local registry spelling is the same installed tag.
                    require(len(provider.tags)==1,"expected one pulled tag")
                    provider.tags[0]["name"]="registry.ollama.ai/library/"+MODEL.id
                    modal.get_by_role("button",name="Yenile",exact=True).click()
                    expect(card.get_by_text("Kurulu ✓",exact=True)).to_be_visible()
                    modal.get_by_text("Mevcut modelleri içe aktar",exact=False).click()
                    modal.get_by_label("Eski Ollama models klasörü").fill(str(source))
                    modal.get_by_role("button",name="Klasörü kontrol et").click()
                    select=modal.get_by_label("Kopyalanacak model")
                    expect(select.locator("option")).to_have_count(2)
                    require(not provider.import_manifest.exists(),"inspect is read-only")
                    select.select_option("example:latest")
                    modal.get_by_role("button",name="Modeli kopyala").click()
                    require(not provider.import_manifest.exists(),"copy requires confirmation")
                    modal.get_by_role("button",name="Kopyalamayı onayla").click()
                    expect(modal.get_by_text("example:latest doğrulandı. Kullanıcı Ayarları → Genel bölümünden listeleyip etkinleştirebilirsin.")).to_be_visible()
                    require(provider.import_manifest.is_file() and provider.import_manifest.read_bytes()==manifest.read_bytes(),"import manifest and source intact")
                    require(len(provider.requests)==1,"import never pulls")
                    # Noncatalog import is present before any model activation.
                    modal.get_by_role("button",name="Kurulu",exact=True).click()
                    inventory=modal.get_by_label("Gerçek kurulu modeller")
                    expect(inventory.locator(".download-entry")).to_have_count(2)
                    expect(inventory.get_by_text("example:latest",exact=True)).to_be_visible()
                    expect(inventory.get_by_text("registry.ollama.ai/library/"+MODEL.id,exact=True)).to_be_visible()
                    expect(modal.locator(".catalog-summary span").nth(1)).to_have_text("2 Kurulu")
                    modal.get_by_role("searchbox",name="Model ara").fill("example")
                    expect(inventory.locator(".download-entry")).to_have_count(1)
                    modal.get_by_role("searchbox",name="Model ara").fill("unknown fixture")
                    expect(modal.get_by_text("Aramana uygun kurulu model yok.",exact=True)).to_be_visible()
                    modal.get_by_role("searchbox",name="Model ara").fill("")
                    require(len(provider.requests)==1,"inventory is read-only")
                    modal.get_by_role("button",name="Modeli etkinleştirmeye git",exact=True).click()
                    page.get_by_role("button",name="Kurulu modelleri listele").click()
                    # No actual engine work on this injected runtime; it is already ready.
                    names=page.get_by_label("Yerel model seç").locator("option")
                    expect(names).to_have_count(3)
                    page.get_by_label("Yerel model seç").select_option("example:latest")
                    page.get_by_role("button",name="Bu oturum için etkinleştir").click()
                    expect(page.locator(".settings-active-model strong")).to_have_text("example:latest")
                    page.get_by_role("button",name="Sohbete dön",exact=False).click()
                    expect(page.locator(".ow-sidebar")).to_be_visible()
                finally:
                    context.close()
            finally:
                browser.close()
        finally:
            release.set();bilge_worker.revoke();provider.release.set();server.stop()
    print("PASS: actual React paired Bilge task (synthetic runner), catalog, explicit pull, source inspection/confirmed local copy and explicit imported-model activation (synthetic HTTP)")
    return 0


if __name__=="__main__":
    raise SystemExit(main())
