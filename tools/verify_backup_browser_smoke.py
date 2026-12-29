# Dosya Yolu: REPO_ROOT/tools/verify_backup_browser_smoke.py
# Amac: Gercek Chromium kaynak/ hedef Nova10 yedek aktarimi ve yeniden baslatma.
# Modul - Python Test | Version: 0.1.0
import argparse
import os
from pathlib import Path
import tempfile

from playwright.sync_api import expect, sync_playwright
from tools.verify_browser_smoke import pair
from tools.verify_menu_browser_smoke import create_project
from tools.verify_product_smoke import running_runtime, require
from services.workspace_backup import parse_bundle

def open_backup(page):
    page.get_by_title("Hesap menüsünü aç").click()
    page.get_by_role("menuitem",name="Ayarlar",exact=True).click()
    page.get_by_role("navigation",name="Ayar bölümleri").get_by_text("Veriler",exact=True).click()
    return page.get_by_role("region",name="Çalışma alanı yedeği")

def download(page):
    with page.expect_download() as d:
        page.get_by_role("button",name="Yedeği indir").click()
    return Path(d.value.path()).read_bytes()

def main():
    p=argparse.ArgumentParser();p.add_argument("--binary",type=Path,required=True);p.add_argument("--chromium",type=Path,required=True);a=p.parse_args()
    root=Path(__file__).resolve().parents[1]
    with tempfile.TemporaryDirectory(prefix="nova10-backup-browser-") as tmp,sync_playwright() as driver:
        source=Path(tmp)/"source";target=Path(tmp)/"target";source.mkdir();target.mkdir()
        env=dict(os.environ,NOVA10_WEBUI_ENABLED="1",NOVA10_WEBUI_CHAT_FIXTURE="1")
        for key in ("NOVA10_WEBUI_MEMORY_GRANT","NOVA10_WEBUI_MEMORY_STORAGE","NOVA10_WEBUI_OLLAMA_MODEL","NOVA10_WEBUI_TASK_GRANT","NOVA10_WEBUI_SKILL_GRANT"):
            env.pop(key,None)
        browser=driver.chromium.launch(executable_path=str(a.chromium.resolve(strict=True)),headless=True)
        try:
            with running_runtime(a.binary.resolve(strict=True),root,dict(env,XDG_DATA_HOME=str(source))) as code:
                ctx,page=pair(browser,code,context_options={"viewport":{"width":1280,"height":900}})
                try:
                    create_project(page,"Yedek QA")
                    page.get_by_role("tab",name="Kaynaklar").click()
                    page.get_by_label("Dosya seç").set_input_files({"name":"örnek.txt","mimeType":"text/plain","buffer":"Çığış yedek".encode()})
                    page.get_by_role("button",name="Projeye kopyala").click()
                    expect(page.get_by_text("örnek.txt",exact=True)).to_be_visible()
                    page.get_by_role("tab",name="Sohbetler").click()
                    page.locator("#nova-project-quick-prompt").fill("Yedek QA sohbet mesajı")
                    page.get_by_role("button",name="Projeye mesaj gönder").click()
                    expect(page.get_by_text("Kayıtlı önceki mesaj: 0.",exact=False)).to_be_visible()
                    panel=open_backup(page)
                    expect(panel).to_be_visible()
                    raw=download(page)
                    rows,counts,_=parse_bundle(raw)
                    require(counts["projects"]==1 and counts["project_files"]==1 and counts["messages"]==2,"BACKUP_BROWSER_SOURCE_COUNTS")
                    require(download(page)==raw,"BACKUP_BROWSER_SOURCE_CHANGED")
                    print("PASS: source UI export exact bytes",flush=True)
                finally:ctx.close()
            with running_runtime(a.binary.resolve(strict=True),root,dict(env,XDG_DATA_HOME=str(target))) as code:
                ctx,page=pair(browser,code,context_options={"viewport":{"width":1280,"height":900}})
                try:
                    panel=open_backup(page)
                    input=panel.get_by_label("Nova10 yedek dosyası")
                    input.set_input_files({"name":"bad.json","mimeType":"application/json","buffer":b"{}"})
                    panel.get_by_role("button",name="Yedeği doğrula").click()
                    expect(panel.get_by_role("alert")).to_be_visible()
                    input.set_input_files({"name":"nova10-workspace.json","mimeType":"application/json","buffer":raw})
                    panel.get_by_role("button",name="Yedeği doğrula").click()
                    expect(panel.get_by_role("heading",name="Yedek doğrulandı")).to_be_visible()
                    expect(panel.get_by_text("Proje dosyası: 1",exact=True)).to_be_visible()
                    # Restoring is a separate user action; dry run left target empty.
                    require(parse_bundle(download(page))[1]["projects"]==0,"BACKUP_BROWSER_DRY_RUN_MUTATED")
                    panel.get_by_role("button",name="Geri yüklemeyi onayla").click()
                    expect(panel.get_by_text("Geri yükleme tamamlandı.",exact=True)).to_be_visible()
                    require(download(page)==raw,"BACKUP_BROWSER_ROUND_TRIP")
                    input.set_input_files({"name":"nova10-workspace.json","mimeType":"application/json","buffer":raw})
                    panel.get_by_role("button",name="Yedeği doğrula").click()
                    expect(panel.get_by_text("Mevcut kayıt veya farklı ayarlar bulundu; geri yükleme engellendi.")).to_be_visible()
                    expect(panel.get_by_role("button",name="Geri yüklemeyi onayla")).to_have_count(0)
                    require(download(page)==raw,"BACKUP_BROWSER_NONEMPTY_MODIFIED")
                    page.get_by_role("button",name="Sohbete dön",exact=False).click()
                    page.get_by_role("button",name="Yedek QA proje ana sayfasını aç",exact=True).click()
                    page.get_by_role("tab",name="Kaynaklar").click()
                    expect(page.get_by_text("örnek.txt",exact=True)).to_be_visible()
                    page.get_by_role("button",name="Önizle").click()
                    expect(page.locator(".nova-file-preview pre")).to_have_text("Çığış yedek")
                    print("PASS: staged restore, nonempty denial, refreshed project UI",flush=True)
                finally:ctx.close()
            with running_runtime(a.binary.resolve(strict=True),root,dict(env,XDG_DATA_HOME=str(target))) as code:
                ctx,page=pair(browser,code)
                try:
                    panel=open_backup(page);expect(panel).to_be_visible()
                    require(download(page)==raw,"BACKUP_BROWSER_RESTART")
                    print("PASS: actual runtime restart and exact backup",flush=True)
                finally:ctx.close()
        finally:browser.close()
if __name__=="__main__":main()
