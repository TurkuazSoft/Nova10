# Dosya Yolu: REPO_ROOT/tools/verify_skills_browser_smoke.py
# Amac: Gercek Chromium, paired workspace and synthetic owner status.
# Modul - Python Test | Version: 0.1.0
import argparse
from pathlib import Path
import tempfile

from playwright.sync_api import sync_playwright, expect
from tools.verify_browser_smoke import pair
from tools.verify_product_smoke import require
from tools.test_workspace_skills import SkillFixture,ROOT
from tools.webui_assets import load_webui_assets
from services.web_workspace_skills import SkillScopeGrant,AURA_CAP

def main():
    parser=argparse.ArgumentParser();parser.add_argument("--chromium",type=Path,required=True);args=parser.parse_args()
    with tempfile.TemporaryDirectory(prefix="nova10-skills-browser-") as tmp,sync_playwright() as pw:
        fixture=SkillFixture(tmp)
        server=fixture.server(port=8766,assets=load_webui_assets(ROOT/"webui/dist"))
        server.start()
        browser=pw.chromium.launch(executable_path=str(args.chromium.resolve(strict=True)),headless=True)
        try:
            _,code=server.issue_workspace_pairing()
            ctx,page=pair(browser,code)
            try:
                page.get_by_role("navigation",name="Nova10 bölümleri").get_by_role("button",name="Beceriler",exact=True).click()
                expect(page.locator(".nova-skill-card")).to_have_count(5)
                expect(page.get_by_text("Yerel sahip onayı yok; hiçbir beceri seçili değil.")).to_be_visible()
                expect(page.get_by_role("button",name="Oturum kapsamına ekle")).to_have_count(0)
            finally:ctx.close()
            _,code=server.issue_workspace_pairing(skill_grant=SkillScopeGrant("owner",AURA_CAP),approve_skills=lambda _:True)
            ctx,page=pair(browser,code)
            try:
                page.get_by_role("navigation",name="Nova10 bölümleri").get_by_role("button",name="Beceriler",exact=True).click()
                expect(page.get_by_role("button",name="Oturum kapsamına ekle")).to_be_visible()
                page.get_by_role("button",name="Oturum kapsamına ekle").click()
                expect(page.get_by_text("Oturum kapsamında seçili",exact=True)).to_be_visible()
                page.get_by_role("button",name="Kapsamdan kaldır").click()
                expect(page.get_by_text("Oturum kapsamında seçili değil",exact=True)).to_be_visible()
                page.get_by_role("button",name="Oturum kapsamına ekle").click()
                expect(page.get_by_text("Oturum kapsamında seçili",exact=True)).to_be_visible()
                fixture.adapters.unregister("nova9.reference.aura-windows")
                page.get_by_role("button",name="Durumu yenile").click()
                expect(page.get_by_text("Doğrulanmış AURA çalışanı hazır değil.")).to_be_visible()
                expect(page.get_by_role("button",name="Kapsamdan kaldır")).to_have_count(0)
                fixture.adapters.register("nova9.reference.aura-windows",fixture.adapter)
                page.get_by_role("button",name="Durumu yenile").click()
                expect(page.get_by_text("Oturum kapsamında seçili değil",exact=True)).to_be_visible()
                server.revoke_workspace_skills()
                page.get_by_role("button",name="Durumu yenile").click()
                expect(page.get_by_text("Yerel sahip onayı yok; hiçbir beceri seçili değil.")).to_be_visible()
                expect(page.get_by_role("button",name="Oturum kapsamına ekle")).to_have_count(0)
                require(not fixture.adapter.mock_calls,"SKILLS_FIXTURE_EXECUTED")
                print("PASS: real Chromium and SQLite registry; synthetic owner/worker scope selection, provider loss and revocation; no execution",flush=True)
            finally:ctx.close()
        finally:browser.close();server.stop()
if __name__=="__main__":main()
