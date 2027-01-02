# Dosya Yolu: REPO_ROOT/tools/verify_menu_browser_smoke.py
# Amac: Gercek Chromium'da erisilebilir menulerin davranis ve DB kabul testi
# Modul - Python Test | Version: 0.1.0
# Aciklama: Izole yerel state ve deterministik model fixture; gercek AI degil
# Bagimli Oldugu Katman: View | Controller | Repository
import argparse
import json
import os
from pathlib import Path
import re
import tempfile

from playwright.sync_api import expect, sync_playwright
from tools.verify_browser_smoke import pair, verify_personal_settings
from tools.verify_product_smoke import require, running_runtime


def check(label):
    print("CHECK:", label, flush=True)


def create_project(page, name):
    page.get_by_role("button", name="Yeni proje oluştur", exact=True).click()
    dialog=page.get_by_role("dialog", name="Proje oluştur")
    dialog.get_by_label("Proje adı").fill(name)
    dialog.get_by_role("button", name="Proje oluştur", exact=True).click()
    expect(dialog).not_to_be_visible()
    expect(page.get_by_role("heading",name=name,exact=True)).to_be_visible()


def project_action(page, label):
    page.get_by_role("button", name="Proje menüsü", exact=True).click()
    page.get_by_role("menuitem",name=label,exact=True).click()


def history_action(page,title,label):
    history=page.locator(".ow-conversations")
    history.get_by_role("button", name=title+" seçenekleri", exact=True).click()
    history.locator(".ow-history-menu").get_by_role("button",name=re.compile(label)).click()


def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--binary",required=True,type=Path)
    parser.add_argument("--chromium",required=True,type=Path)
    args=parser.parse_args()
    root=Path(__file__).resolve().parents[1]
    with tempfile.TemporaryDirectory(prefix="nova10-menu-qa-") as state,sync_playwright() as driver:
        env=dict(os.environ,XDG_DATA_HOME=state,NOVA10_WEBUI_ENABLED="1",NOVA10_WEBUI_CHAT_FIXTURE="1")
        for key in ("NOVA10_WEBUI_MEMORY_GRANT","NOVA10_WEBUI_MEMORY_STORAGE","NOVA10_WEBUI_OLLAMA_MODEL","NOVA10_WEBUI_TASK_GRANT","NOVA10_WEBUI_SKILL_GRANT"):
            env.pop(key,None)
        browser=driver.chromium.launch(executable_path=str(args.chromium.resolve(strict=True)),headless=True)
        try:
            with running_runtime(args.binary.resolve(strict=True),root,env) as code:
                context,page=pair(browser,code,context_options={"viewport":{"width":1280,"height":900}})
                try:
                    check("ordinary capability boundaries")
                    expect(page.get_by_text("Test modu: gerçek AI yanıtı değildir.",exact=False)).to_be_visible()
                    expect(page.get_by_role("button",name="Çalışma",exact=True)).to_be_disabled()
                    nav=page.get_by_role("navigation",name="Nova10 bölümleri")
                    for label in ("Yönetim Merkezi","Hafıza"):
                        expect(nav.get_by_role("button",name=label,exact=True)).to_have_count(0)
                    nav.get_by_role("button",name="Beceriler",exact=True).click()
                    expect(page.get_by_role("heading",name="Skills · Beceriler")).to_be_visible()
                    expect(page.locator(".nova-skill-card")).to_have_count(5)
                    expect(page.get_by_text("Kurulu değil",exact=True)).to_have_count(5)
                    expect(page.get_by_text("Yerel sahip onayı yok; hiçbir beceri seçili değil.")).to_be_visible()
                    expect(page.get_by_role("button",name="Oturum kapsamına ekle")).to_have_count(0)
                    nav.get_by_role("button",name="Görevler",exact=True).click()
                    expect(page.get_by_text("Henüz kaydedilmiş çalışma taslağı yok.")).to_be_visible()
                    expect(page.get_by_text("Motor görevleri için yetkili yerel bağlantı yok.")).to_be_visible()
                    expect(page.get_by_role("button",name="Yeni plan taslağı")).to_be_disabled()
                    page.get_by_text("Kontrollü işlem önizlemesi · yürütme kapalı",exact=True).click()
                    panel=page.get_by_label("Kontrollü işlem önizlemesi",exact=True)
                    expect(panel.get_by_text("windows.list",exact=True)).to_be_visible()
                    expect(panel.get_by_text("aura:desktop:local",exact=True)).to_be_visible()
                    expect(panel.get_by_text("{}",exact=True)).to_be_visible()
                    expect(panel.get_by_text("Hiçbir pencere okunmadı, işlem başlatılmadı.",exact=True)).to_be_visible()
                    expect(panel.get_by_text("Yerel sahip kapsamı seçili değil.",exact=True)).to_be_visible()
                    expect(panel.get_by_role("button")).to_have_count(0)
                    nav.get_by_role("button",name="Sohbetler",exact=True).click()
                    verify_personal_settings(page)
                    check("settings data/about and profile")
                    page.get_by_title("Hesap menüsünü aç").click()
                    page.get_by_role("menuitem",name="Profil").click()
                    expect(page.get_by_label("Görünen ad")).to_be_visible()
                    settings=page.get_by_role("navigation",name="Ayar bölümleri")
                    settings.get_by_text("Veriler",exact=True).click()
                    expect(page.get_by_role("heading",name="Sohbet geçmişi")).to_be_visible()
                    settings.get_by_text("Kişiselleştirme",exact=True).click()
                    expect(page.get_by_role("heading",name="Hafıza erişimi kapalı")).to_be_visible()
                    expect(page.get_by_text(".\\nova10.exe --memory",exact=True)).to_be_visible()
                    expect(page.get_by_role("button",name="Hafıza erişimini kapat")).to_have_count(0)
                    settings.get_by_text("Hakkında",exact=True).click()
                    expect(page.get_by_role("heading",name="Hakkında")).to_be_visible()
                    page.get_by_role("button",name="Sohbete dön",exact=False).click()

                    check("project menus, unavailable modes, byte limit and local link")
                    create_project(page,"Menu QA Bir")
                    expect(page.get_by_role("button",name="Reason",exact=True)).to_be_disabled()
                    expect(page.get_by_role("button",name="Çalışma",exact=True)).to_be_disabled()
                    prompt=page.locator("#nova-project-quick-prompt")
                    prompt.fill("ç"*2049)
                    expect(page.get_by_role("button",name="Projeye mesaj gönder")).to_be_disabled()
                    expect(page.get_by_text("Mesaj 4096 UTF-8 bayt sınırını aşıyor.",exact=False)).to_be_visible()
                    expect(prompt).to_have_value("ç"*2049)
                    page.get_by_role("tab",name="Kaynaklar").click()
                    expect(page.get_by_text("Henüz dosya yok.")).to_be_visible()
                    check("selected file copy, plain-text preview, download and explicit removal")
                    resource_text="<img src=x onerror=alert(1)> Türkçe QA"
                    source={"name":"qa.txt","mimeType":"text/plain","buffer":resource_text.encode()}
                    page.get_by_label("Dosya seç",exact=True).set_input_files(source)
                    page.get_by_role("button",name="Projeye kopyala").click()
                    expect(page.get_by_text("qa.txt",exact=True)).to_be_visible()
                    page.get_by_role("button",name="Önizle").click()
                    expect(page.locator(".nova-file-preview pre")).to_have_text(resource_text)
                    require(page.locator(".nova-file-preview img").count()==0,"FILE_RENDERED_MARKUP")
                    page.get_by_role("button",name="Önizlemeyi kapat").click()
                    with page.expect_download() as dl:
                        page.get_by_role("button",name="İndir",exact=True).click()
                    require(dl.value.suggested_filename=="qa.txt" and Path(dl.value.path()).read_bytes()==source["buffer"],"FILE_DOWNLOAD_EXACT")
                    page.get_by_label("Dosya seç",exact=True).set_input_files(source)
                    page.get_by_role("button",name="Projeye kopyala").click()
                    expect(page.get_by_role("alert")).to_contain_text("zaten var")
                    page.get_by_label("Dosya seç",exact=True).set_input_files({"name":"bad.exe","mimeType":"application/octet-stream","buffer":b"abc"})
                    page.get_by_role("button",name="Projeye kopyala").click()
                    expect(page.get_by_role("alert")).to_contain_text("UTF-8")
                    nav.get_by_role("button",name="Dosyalar",exact=True).click()
                    page.get_by_label("Dosya projesi").select_option(label="Menu QA Bir")
                    expect(page.get_by_text("qa.txt",exact=True)).to_be_visible()
                    page.get_by_role("button",name="Kaldır",exact=True).click()
                    page.get_by_role("alertdialog",name="Kopyayı kaldır").get_by_role("button",name="Kopyayı kaldır").click()
                    expect(page.get_by_text("Henüz dosya yok.")).to_be_visible()
                    # Reopen the same project from its sidebar, not a new chat.
                    page.get_by_role("button",name="Menu QA Bir proje ana sayfasını aç",exact=True).click()
                    expect(page.get_by_role("heading",name="Menu QA Bir")).to_be_visible()
                    page.get_by_role("tab",name="Kaynaklar").click()
                    expect(page.get_by_text("Henüz dosya yok.")).to_be_visible()
                    page.get_by_role("tab",name="Sohbetler").click()
                    project_action(page,"Projeyi yeniden adlandır")
                    dialog=page.get_by_role("dialog",name="Projeyi yeniden adlandır")
                    dialog.get_by_label("Proje adı").fill("Menu QA Düzenli")
                    dialog.get_by_role("button",name="Kaydet",exact=True).click()
                    expect(page.get_by_role("heading",name="Menu QA Düzenli")).to_be_visible()
                    project_action(page,"Proje ayarları")
                    dialog=page.get_by_role("dialog",name="Proje ayarları")
                    dialog.get_by_label("Proje açıklaması").fill("Gerçek yerel proje ayarı")
                    dialog.get_by_label("Onaylı proje özeti").fill("Menü QA özeti")
                    dialog.get_by_role("button",name="Kaydet",exact=True).click()
                    expect(page.get_by_text("Gerçek yerel proje ayarı",exact=True)).to_be_visible()
                    project_action(page,"Projeyi sabitle")
                    page.get_by_role("button",name="Proje menüsü",exact=True).click()
                    expect(page.get_by_role("menuitem",name="Sabitlemeyi kaldır")).to_be_visible()
                    page.keyboard.press("Escape")
                    page.get_by_role("button",name="Paylaş",exact=True).click()
                    dialog=page.get_by_role("dialog",name="Projeyi paylaş")
                    link=dialog.get_by_label("Yerel proje bağlantısı").input_value()
                    require(link.startswith("http://127.0.0.1:8766/#project/"),"project link scope")
                    dialog.get_by_role("button",name="Kapat",exact=True).last.click()
                    page.locator(".ow-new-chat").click()
                    expect(page.locator(".nova-home")).to_be_visible()
                    page.evaluate("(fragment)=>{window.location.hash=fragment}",link.split("#",1)[1])
                    expect(page.get_by_role("heading",name="Menu QA Düzenli")).to_be_visible()
                    require(page.evaluate("location.hash")== "", "project hash not consumed")

                    check("supported project send; history rename, pin, summary, move, export, archive")
                    page.get_by_role("button",name="Sohbet",exact=True).click()
                    prompt.fill("Menü denetimi gerçek veritabanı")
                    page.get_by_role("button",name="Projeye mesaj gönder").click()
                    expect(page.get_by_text("Kayıtlı önceki mesaj: 0.",exact=False)).to_be_visible()
                    history=page.locator(".ow-conversations")
                    # Fixture title is stable for explicitly created project thread.
                    expect(history.get_by_role("button",name="Yeni sohbet seçenekleri",exact=True)).to_have_count(2)
                    # Find the selected conversation, never operate on other QA chat.
                    history.locator(".ow-history-row:has(.ow-history-item.selected)").locator(".ow-history-more").click()
                    history.locator(".ow-history-menu").get_by_role("button",name=re.compile("Yeniden adlandır")).click()
                    history.get_by_label("Yeni sohbet başlığı").fill("Menu QA Sohbet")
                    history.get_by_role("button",name="Başlığı kaydet").click()
                    expect(history.get_by_role("button",name="Menu QA Sohbet seçenekleri")).to_be_visible()
                    history_action(page,"Menu QA Sohbet","Sabitle")
                    history.get_by_role("button",name="Menu QA Sohbet seçenekleri").click()
                    expect(history.locator(".ow-history-menu").get_by_role("button",name="Sabitlemeyi kaldır")).to_be_visible()
                    page.keyboard.press("Escape")
                    expect(history.locator(".ow-history-menu")).to_have_count(0)
                    history_action(page,"Menu QA Sohbet","Sohbet özetini düzenle")
                    dialog=page.get_by_role("dialog",name="Sohbet özetini düzenle")
                    editor=dialog.get_by_label("Onaylı sohbet özeti")
                    expect(editor).to_be_enabled()
                    editor.fill("Menü kabulü")
                    dialog.get_by_role("button",name="Özeti kaydet").click()
                    expect(dialog).not_to_be_visible()
                    history_action(page,"Menu QA Sohbet","Sohbet özetini düzenle")
                    expect(dialog.get_by_label("Onaylı sohbet özeti")).to_have_value("Menü kabulü")
                    dialog.get_by_role("button",name="Vazgeç").click()

                    create_project(page,"Menu QA İki")
                    history_action(page,"Menu QA Sohbet","Projeye taşı")
                    dialog=page.get_by_role("dialog",name="Sohbeti projeye taşı")
                    dialog.get_by_label("Hedef proje").select_option(label="Menu QA İki")
                    dialog.get_by_role("button",name="Taşı",exact=True).click()
                    expect(dialog).not_to_be_visible()
                    page.get_by_role("button",name="Menu QA İki proje ana sayfasını aç").click()
                    expect(page.get_by_role("heading",name="Menu QA İki")).to_be_visible()
                    expect(page.locator(".nova-project-home-chat-list").get_by_text("Menu QA Sohbet",exact=True)).to_be_visible()
                    history.get_by_role("button",name="Menu QA Sohbet seçenekleri").click()
                    with page.expect_download() as download:
                        history.locator(".ow-history-menu").get_by_role("button",name=re.compile("JSON dışa aktar")).click()
                    exported=json.loads(Path(download.value.path()).read_text())
                    require("Menü denetimi gerçek veritabanı" in json.dumps(exported,ensure_ascii=False),"exported message missing")
                    history_action(page,"Menu QA Sohbet","Arşivle")
                    expect(history.get_by_role("button",name="Menu QA Sohbet seçenekleri")).to_have_count(0)
                    history.get_by_role("button",name=re.compile("Arşivlenmiş sohbetler")).click()
                    expect(history.get_by_role("button",name="Menu QA Sohbet seçenekleri")).to_be_visible()
                    history_action(page,"Menu QA Sohbet","Arşivden çıkar")
                    history.get_by_role("button",name=re.compile("Aktif sohbetler")).click()
                    expect(history.get_by_role("button",name="Menu QA Sohbet seçenekleri")).to_be_visible()

                    check("search, project list, sidebar controls, deletion scope")
                    page.get_by_role("button",name="Sohbetlerde ara",exact=True).click()
                    page.get_by_label("Sohbet geçmişinde ara").fill("gerçek veritabanı")
                    page.get_by_role("button",name="Ara",exact=True).click()
                    results=page.get_by_label("Mesaj arama sonuçları")
                    results.get_by_role("button").first.click()
                    expect(page.get_by_text("Menü denetimi gerçek veritabanı",exact=True)).to_be_visible()
                    page.keyboard.press("Escape")
                    page.get_by_role("button",name="Proje seçenekleri",exact=True).click()
                    page.get_by_role("button",name="Kenar çubuğunu düzenle",exact=False).click()
                    page.get_by_role("button",name=re.compile("Son sohbetleri göster")).click()
                    expect(history).to_have_count(0)
                    page.get_by_role("button",name=re.compile("Son sohbetleri göster")).click()
                    expect(history).to_be_visible()
                    page.keyboard.press("Escape")
                    page.get_by_role("button",name="Proje seçenekleri",exact=True).click()
                    page.get_by_role("button",name="Sohbetleri sıralama ölçütü",exact=False).click()
                    page.get_by_role("button",name=re.compile("Ada göre")).click()
                    page.get_by_role("button",name="Proje seçenekleri",exact=True).click()
                    page.get_by_role("button",name="Tüm projeleri görüntüle").click()
                    expect(page.get_by_role("heading",name="Projeler",exact=True,level=2)).to_be_visible()
                    page.locator(".nova-project-index-card").filter(has_text="Menu QA İki").click()
                    project_action(page,"Projeyi sil")
                    dialog=page.get_by_role("dialog",name="Projeyi sil")
                    expect(dialog.get_by_text("sohbet silinmeyecek",exact=False)).to_be_visible()
                    dialog.get_by_role("button",name="Projeyi sil",exact=True).click()
                    expect(dialog).not_to_be_visible()
                    expect(history.get_by_role("button",name="Menu QA Sohbet seçenekleri")).to_be_visible()
                    history_action(page,"Menu QA Sohbet","Sohbeti sil")
                    dialog=page.get_by_role("alertdialog",name="Sohbet silinsin mi?")
                    dialog.get_by_role("button",name="Vazgeç").click()
                    expect(history.get_by_role("button",name="Menu QA Sohbet seçenekleri")).to_be_visible()
                    history_action(page,"Menu QA Sohbet","Sohbeti sil")
                    # A failed response must be visible inside the confirmation,
                    # even when the main area is a project rather than chat.
                    page.route("**/api/conversations/delete",lambda route:route.fulfill(status=503,content_type="application/json",body='{"ok":false}'))
                    dialog.get_by_role("button",name="Sohbeti sil").click()
                    expect(dialog.get_by_role("alert")).to_contain_text("Sohbet silinemedi")
                    page.unroute("**/api/conversations/delete")
                    dialog.get_by_role("button",name="Sohbeti sil").click()
                    expect(dialog).not_to_be_visible()
                    expect(history.get_by_role("button",name="Menu QA Sohbet seçenekleri")).to_have_count(0)
                    check("mobile navigation")
                    page.locator(".ow-new-chat").click()
                    expect(page.locator(".nova-home")).to_be_visible()
                    page.set_viewport_size({"width":390,"height":740})
                    page.get_by_role("button",name="Sohbet menüsünü aç").click()
                    expect(page.locator(".ow-sidebar")).to_have_class(re.compile("mobile-open"))
                    page.get_by_title("Hesap menüsünü aç").click()
                    page.get_by_role("menuitem",name="Ayarlar",exact=True).click()
                    expect(page.get_by_role("navigation",name="Ayar bölümleri")).to_be_visible()
                    page.get_by_role("button",name="Sohbete dön",exact=False).click()
                    expect(page.locator(".nova-home")).to_be_visible()
                finally:
                    context.close()
        finally:
            browser.close()
    print("PASS: actual Chromium + loopback API menu audit; AI fixture only")
    return 0


if __name__=="__main__":
    raise SystemExit(main())
