# Dosya Yolu: REPO_ROOT/tools/verify_memory_browser_smoke.py
# Amac: Mevcut izinli proje hafizasi panelinin gercek tarayici kabul testi
# Modul - Python Test
# Version: 0.1.0
# Aciklama: Gercek SQLite ve HTTP; sentetik Windows kimlik gozlemi ve host onayi
# Bagimli Oldugu Katman: View | Controller | Service | Repository

"""Browser acceptance with isolated repositories and a synthetic Windows identity."""
import argparse
from dataclasses import replace
from pathlib import Path

from playwright.sync_api import sync_playwright, expect

from services.project_memory import Kind
from services.project_memory_named import slot_identity
from tools.test_web_workspace import WorkspaceMemoryGrantHttpTests
from tools.verify_browser_smoke import pair
from tools.verify_product_smoke import require
from tools.webui_assets import load_webui_assets


def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--chromium", required=True, type=Path)
    args=parser.parse_args()
    chromium=args.chromium.resolve(strict=True)
    root=Path(__file__).resolve().parents[1]
    # All authority/identity data are synthetic; no real user's Windows account.
    fixture=WorkspaceMemoryGrantHttpTests()
    fixture.browser_assets=load_webui_assets(root/"webui/dist")
    fixture.browser_port=8766
    fixture.setUp()
    try:
        with sync_playwright() as driver:
            browser=driver.chromium.launch(executable_path=str(chromium),headless=True)
            try:
                _,code=fixture.server.issue_workspace_pairing()
                context,page=pair(browser,code)
                try:
                    expect(page.get_by_role("button",name="Hafıza",exact=True)).to_have_count(0)
                    expect(page.get_by_text("Admin Paneli",exact=True)).to_have_count(0)
                finally:
                    context.close()
                rid,_=slot_identity(fixture.member.project_id,fixture.principal.principal_id,Kind.USER,"theme")
                fixture.grant=replace(fixture.grant,create_slots=frozenset({"user/theme"}),
                    correct_ids=frozenset({fixture.a.record_id,rid}),
                    forget_ids=frozenset({fixture.a.record_id,rid}))
                _,code=fixture.server.issue_workspace_pairing(memory_grant=fixture.grant,approve_memory=fixture.approve)
                context,page=pair(browser,code)
                try:
                    page.get_by_role("button",name="Hafıza",exact=True).click()
                    panel=page.get_by_role("region",name="Proje hafızası")
                    expect(panel).to_be_visible()
                    expect(page.get_by_text("Admin Paneli",exact=True)).to_have_count(0)
                    def row(record_id):
                        return panel.locator(".nova-memory-item").filter(has_text=record_id)
                    expect(row(fixture.a.record_id)).to_have_count(1)
                    expect(row(fixture.b.record_id)).to_have_count(1)
                    expect(panel.get_by_text("fixture detail",exact=True)).to_have_count(0)
                    row(fixture.b.record_id).get_by_role("button",name="Detayı göster").click()
                    expect(panel.get_by_role("alert")).to_contain_text("hafıza yetkisi")
                    expect(panel.get_by_text("fixture second record",exact=True)).to_have_count(0)
                    row(fixture.a.record_id).get_by_role("button",name="Detayı göster").click()
                    expect(panel.get_by_text("fixture detail",exact=True)).to_be_visible()
                    page.once("dialog",lambda dialog:dialog.accept())
                    row(fixture.a.record_id).get_by_role("button",name="Düzenle").click()
                    panel.get_by_label("Yeni metin").fill("Tarayıcıdan düzeltilen bilgi")
                    panel.get_by_role("button",name="Değişikliği kaydet").click()
                    expect(panel.get_by_text("Hafıza kaydedildi.",exact=True)).to_be_visible()
                    require(fixture.repo.get(fixture.member.project_id,fixture.a.record_id).revision==2,"revision")
                    panel.get_by_label("Hafıza yuvası").select_option("user/theme")
                    panel.get_by_label("Hatırlanacak bilgi").fill("Tarayıcıdan yeni tercih")
                    page.once("dialog",lambda dialog:dialog.accept())
                    panel.get_by_role("button",name="Hafıza ekle").click()
                    expect(row(rid)).to_have_count(1)
                    require(fixture.repo.get(fixture.member.project_id,rid).draft.text=="Tarayıcıdan yeni tercih","create")
                    panel.get_by_label("İçerikte ara").fill("Tarayıcıdan yeni")
                    panel.get_by_role("button",name="Hafızada ara").click()
                    expect(row(rid)).to_have_count(1)
                    expect(row(fixture.b.record_id)).to_have_count(0)
                    row(rid).get_by_role("button",name="Detayı göster").click()
                    expect(panel.get_by_text("Tarayıcıdan yeni tercih",exact=True)).to_be_visible()
                    # Discard a destructive confirmation, then approve it on a second click.
                    page.once("dialog",lambda dialog:dialog.dismiss())
                    row(rid).get_by_role("button",name="Unuttur").click()
                    require(fixture.repo.get(fixture.member.project_id,rid) is not None,"cancelled forget")
                    page.once("dialog",lambda dialog:dialog.accept())
                    row(rid).get_by_role("button",name="Unuttur").click()
                    expect(row(rid)).to_have_count(0)
                    require(fixture.repo.get(fixture.member.project_id,rid) is None,"forget")
                    # Revoke without new pairing; failed read refreshes the existing auth proof.
                    fixture.server.revoke_workspace_memory()
                    panel.get_by_role("button",name="Başa dön / yenile").click()
                    expect(page.get_by_role("button",name="Hafıza",exact=True)).to_have_count(0)
                    expect(panel).to_have_count(0)
                    expect(page.locator(".app-shell")).to_be_visible()
                finally:
                    context.close()
            finally:
                browser.close()
    finally:
        fixture.doCleanups()
    print("PASS: real browser memory gate, metadata/detail separation, create/correct/search/confirmed forget, live revocation; synthetic Windows identity only")
    return 0


if __name__=="__main__":
    raise SystemExit(main())
