# Dosya Yolu: REPO_ROOT/tools/verify_browser_smoke.py
# Amac: Derlenmis WebUI'nin kanonik Nova10 uzerinden gercek tarayici kabulunu sinamak
# Modul - Python Test
# Version: 0.1.1
# Aciklama: Izole Linux Playwright, sadece gercek loopback, sentetik veri
# Bagimli Oldugu Katman: CLI | View | Controller | Repository
"""Optional Linux browser smoke: requires Playwright, a qualified Chromium and a built CLI."""
import argparse
import os
from pathlib import Path
import sys
import tempfile

from playwright.sync_api import sync_playwright, expect
from tools.verify_product_smoke import require, running_runtime

ORIGIN = "http://127.0.0.1:8766"


def pair(browser, code):
    context = browser.new_context()
    # Browser QA is local only; reject all external resource requests.
    context.route("**/*", lambda route: route.continue_() if
                  route.request.url.startswith(ORIGIN + "/") else route.abort())
    page = context.new_page()
    page.set_default_timeout(10000)
    page.goto(ORIGIN, wait_until="domcontentloaded")
    expect(page.get_by_role("heading", name="Tarayıcıyı eşleştir")).to_be_visible()
    try:
        page.get_by_label("Eşleme kodu").fill(code)
        page.get_by_role("button", name="Eşleştir", exact=True).click()
        expect(page.locator(".app-shell")).to_be_visible()
    except Exception:
        context.close()
        raise RuntimeError("browser pairing failed") from None
    return context, page


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--binary", required=True, type=Path)
    parser.add_argument("--chromium", required=True, type=Path)
    parser.add_argument("--fixture-chat", action="store_true")
    args = parser.parse_args()
    require(sys.platform.startswith("linux"), "Linux browser smoke only")
    binary, chromium = (value.resolve(strict=True) for value in (args.binary, args.chromium))
    root = Path(__file__).resolve().parents[1]
    require((root / "webui/dist/index.html").is_file(), "build WebUI first")
    with tempfile.TemporaryDirectory(prefix="nova10-browser-smoke-") as temp, sync_playwright() as driver:
        env = dict(os.environ, XDG_DATA_HOME=temp, NOVA10_WEBUI_ENABLED="1")
        env.pop("NOVA10_WEBUI_MEMORY_GRANT", None)
        env.pop("NOVA10_WEBUI_MEMORY_STORAGE", None)
        env.pop("NOVA10_WEBUI_CHAT_FIXTURE", None)
        env.pop("NOVA10_WEBUI_OLLAMA_MODEL", None)
        if args.fixture_chat:
            env["NOVA10_WEBUI_CHAT_FIXTURE"] = "1"
        browser = driver.chromium.launch(executable_path=str(chromium), headless=True)
        try:
            with running_runtime(binary, root, env) as code:
                context, page = pair(browser, code)
                try:
                    expect(page.get_by_text("Admin Paneli", exact=True)).to_have_count(0)
                    page.get_by_role("button", name="Yeni proje oluştur", exact=True).click()
                    dialog = page.get_by_role("dialog", name="Proje oluştur")
                    expect(dialog).to_be_visible()
                    expect(dialog.get_by_text("Yerel SQLite", exact=True)).to_be_visible()
                    dialog.get_by_label("Proje adı").fill("Tarayıcı QA Projesi")
                    dialog.get_by_role("button", name="Proje oluştur", exact=True).click()
                    expect(dialog).not_to_be_visible()
                    expect(page.get_by_text("Tarayıcı QA Projesi", exact=True).first).to_be_visible()
                    page.locator(".ow-new-chat").click()
                    if args.fixture_chat:
                        expect(page.get_by_text("Test modu: gerçek AI yanıtı değildir.", exact=False)).to_be_visible()
                        field = page.get_by_label("Nova10'a soru sor")
                        for question, count in (("Merhaba Türkiye", 0), ("İkinci soru", 2)):
                            field.fill(question)
                            field.press("Enter")
                            expect(page.get_by_text(f"Kayıtlı önceki mesaj: {count}.", exact=False)).to_be_visible()
                    else:
                        expect(page.get_by_text("Sohbet kaydı hazır. Model bağlantısı henüz etkin değil.")).to_be_visible()
                    expect(page.locator(".ow-conversations").get_by_text("Yeni sohbet", exact=True)).to_be_visible()
                    # A reload loses in-memory proof: the old cookie is not sufficient.
                    page.reload(wait_until="domcontentloaded")
                    expect(page.get_by_role("heading", name="Tarayıcıyı eşleştir")).to_be_visible()
                    expect(page.locator(".app-shell")).to_have_count(0)
                finally:
                    context.close()
            with running_runtime(binary, root, env) as code:
                context, page = pair(browser, code)
                try:
                    expect(page.get_by_text("Tarayıcı QA Projesi", exact=True).first).to_be_visible()
                    expect(page.locator(".ow-conversations").get_by_text("Yeni sohbet", exact=True)).to_be_visible()
                    if args.fixture_chat:
                        page.locator(".ow-conversations").get_by_text("Yeni sohbet", exact=True).click()
                        expect(page.get_by_text("Merhaba Türkiye", exact=True)).to_be_visible()
                        expect(page.get_by_text("İkinci soru", exact=True)).to_be_visible()
                        expect(page.get_by_text("Kayıtlı önceki mesaj:", exact=False)).to_have_count(2)
                    page.get_by_title("Hesap menüsünü aç").click()
                    page.get_by_role("menuitem", name="Oturumu kapat").click()
                    expect(page.get_by_role("heading", name="Tarayıcıyı eşleştir")).to_be_visible()
                finally:
                    context.close()
        finally:
            browser.close()
    print("PASS: real Chromium login, projects, saved conversation, restart persistence, reload denial and logout")
    if args.fixture_chat:
        print("PASS: explicitly enabled fixture (not AI), two browser turns, authoritative history, durable messages")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
