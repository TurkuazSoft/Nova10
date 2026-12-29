# Dosya Yolu: REPO_ROOT/tools/verify_browser_smoke.py
# Amac: Derlenmis WebUI'nin kanonik Nova10 uzerinden gercek tarayici kabulunu sinamak
# Modul - Python Test
# Version: 0.2.0
# Aciklama: Izole Linux Playwright, sadece gercek loopback, sentetik veri
# Bagimli Oldugu Katman: CLI | View | Controller | Repository
"""Optional Linux browser smoke: requires Playwright, a qualified Chromium and a built CLI."""
import argparse
from datetime import datetime
import json
import os
from pathlib import Path
import re
import sys
import tempfile
from urllib.parse import quote, unquote
from zoneinfo import ZoneInfo

from playwright.sync_api import sync_playwright, expect
from tools.verify_product_smoke import require, running_runtime

ORIGIN = "http://127.0.0.1:8766"


def pair(browser, code, *, context_options=None, before_goto=None):
    context = browser.new_context(**(context_options or {}))
    # Browser QA is local only; reject all external resource requests.
    context.route("**/*", lambda route: route.continue_() if
                  route.request.url.startswith(ORIGIN + "/") else route.abort())
    page = context.new_page()
    page.set_default_timeout(10000)
    if before_goto is not None:
        before_goto(page)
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


def local_time(hour, minute, second=0):
    return datetime(2026, 12, 28, hour, minute, second, tzinfo=ZoneInfo("Europe/Istanbul"))


def selected_appearance(context):
    cookies = [c for c in context.cookies() if c["name"] == "nova10_appearance"]
    require(len(cookies) == 1, "appearance cookie missing")
    return json.loads(unquote(cookies[0]["value"]))


def expect_appearance_cookie(page, expected):
    # Applying a theme happens in a layout effect; the independent cookie
    # write is a passive effect. Wait for it rather than racing the mutation.
    page.wait_for_function("""expected => {
      const entry=document.cookie.split(';').map(v=>v.trim()).find(v=>v.startsWith('nova10_appearance='));
      if (!entry) return false;
      try {
        const actual=JSON.parse(decodeURIComponent(entry.slice('nova10_appearance='.length)));
        return Object.entries(expected).every(([key,value])=>actual[key]===value);
      } catch { return false; }
    }""",arg=expected)


def expect_theme(page, theme):
    expected = {"light": "#F5F5F7", "dark": "#202020", "turkuaz": "#E9FBF9"}
    expect(page.locator("html")).to_have_attribute("data-theme", theme)
    actual = page.locator("html").evaluate(
        "(el) => getComputedStyle(el).getPropertyValue('--nova-canvas').trim().toUpperCase()")
    require(actual == expected[theme], "effective palette differs from pinned token")


def contrast_ratio(foreground, background):
    def luminance(value):
        match=re.fullmatch(r"rgb\((\d+),\s*(\d+),\s*(\d+)\)",value)
        require(match is not None,"expected opaque RGB")
        channels=[int(n)/255 for n in match.groups()]
        linear=[n/12.92 if n<=0.04045 else ((n+0.055)/1.055)**2.4 for n in channels]
        return 0.2126*linear[0]+0.7152*linear[1]+0.0722*linear[2]
    a,b=sorted((luminance(foreground),luminance(background)))
    return (b+0.05)/(a+0.05)


def set_test_time(page, hour, minute, second=0):
    page.clock.set_system_time(local_time(hour, minute, second))
    page.evaluate("window.dispatchEvent(new Event('focus'))")


def verify_appearance(context, page, checkpoint=lambda _:None):
    """Actual UI/authority; only the browser's clock and OS preference are controlled."""
    checkpoint("appearance.default-and-boundary")
    expect_theme(page, "dark")
    expect_appearance_cookie(page,{"selection":"auto","method":"time"})
    require(selected_appearance(context) == {"selection":"auto","method":"time",
        "lightStart":"07:00","darkStart":"19:00"}, "default automatic preference")
    field = page.get_by_label("Nova10'a soru sor")
    field.fill("Tema geçişinde korunan taslak")
    field.focus()
    field.evaluate("(el) => el.setSelectionRange(4,8)")
    set_test_time(page, 6, 59, 58)
    page.clock.fast_forward(2200)
    expect_theme(page, "light")
    expect(field).to_be_focused()
    expect(field).to_have_value("Tema geçişinde korunan taslak")
    require(field.evaluate("(el) => [el.selectionStart,el.selectionEnd]") == [4,8],
            "automatic transition changed selection")

    checkpoint("appearance.ordinary-account")
    account = page.get_by_title("Hesap menüsünü aç")
    account.click()
    expect(page.get_by_role("menuitem",name="Ayarlar",exact=True)).to_be_enabled()
    menuitem=page.get_by_role("menuitem",name="Tema ve Görünüm",exact=True)
    menuitem.focus()
    menuitem.press("Enter")
    dialog=page.get_by_role("dialog",name="Tema ve Görünüm")
    expect(dialog).to_be_visible()
    expect(dialog.get_by_role("button",name="Kapat",exact=True)).to_be_focused()
    page.keyboard.press("Tab")
    expect(dialog.get_by_role("button",name=re.compile(r"^Otomatik \(Varsayılan\)"))).to_be_focused()
    page.set_viewport_size({"width":390,"height":740})
    box=dialog.bounding_box()
    require(box is not None and box["width"]<=390 and box["height"]<=740, "mobile dialog exceeded viewport")
    page.set_viewport_size({"width":1280,"height":900})

    checkpoint("appearance.manual-palettes")
    for label,theme in (("Turkuaz","turkuaz"),("Açık","light"),("Koyu","dark")):
        button=dialog.get_by_role("button",name=re.compile(r"^"+label+" "))
        button.focus()
        button.press("Enter")
        expect(button).to_have_attribute("aria-pressed","true")
        expect(button).to_be_focused()
        expect_theme(page,theme)
        colors=button.evaluate("""el=>({background:getComputedStyle(el).backgroundColor,
          label:getComputedStyle(el.querySelector('strong')).color,
          detail:getComputedStyle(el.querySelector('small')).color,
          outline:getComputedStyle(el).outlineStyle})""")
        require(contrast_ratio(colors["label"],colors["background"])>=4.5 and
                contrast_ratio(colors["detail"],colors["background"])>=4.5,
                "rendered theme option contrast")
        require(colors["outline"]!="none","keyboard focus outline missing")
        expect_appearance_cookie(page,{"selection":theme})
        require(selected_appearance(context)["selection"]==theme,"manual cookie selection")

    checkpoint("appearance.system-and-fallback")
    automatic=dialog.get_by_role("button",name=re.compile(r"^Otomatik \(Varsayılan\)"))
    automatic.click()
    method=dialog.get_by_label("Otomatik yöntem")
    method.select_option("system")
    expect_appearance_cookie(page,{"selection":"auto","method":"system"})
    page.emulate_media(color_scheme="dark")
    expect_theme(page,"dark")
    page.emulate_media(color_scheme="light")
    expect_theme(page,"light")
    # Unsupported media query is a synthetic OS adapter fixture only.
    set_test_time(page,23,0)
    page.evaluate("""() => {
      const original=window.matchMedia;
      window.__nova10QaRestoreMedia=()=>{window.matchMedia=original;delete window.__nova10QaRestoreMedia};
      window.matchMedia=(query)=>query.includes('prefers-color-scheme')?
        {matches:false,media:query,addEventListener:()=>{},removeEventListener:()=>{}}:
        original.call(window,query);
      window.dispatchEvent(new Event('focus'));
    }""")
    expect_theme(page,"dark")
    expect(dialog.get_by_text("Sistem teması okunamadı.",exact=False)).to_be_visible()
    require(selected_appearance(context)["method"]=="system","fallback overwrote system preference")
    page.evaluate("window.__nova10QaRestoreMedia();window.dispatchEvent(new Event('focus'))")
    expect_theme(page,"light")
    expect(dialog.get_by_text("Sistem teması okunamadı.",exact=False)).to_have_count(0)
    dialog.get_by_role("button",name=re.compile(r"^Koyu ")).click()
    page.emulate_media(color_scheme="dark")
    page.emulate_media(color_scheme="light")
    page.clock.fast_forward(15000)
    expect_theme(page,"dark")

    checkpoint("appearance.overnight-and-invalid")
    automatic.click()
    method.select_option("time")
    dialog.get_by_label("Açık tema başlangıcı").fill("20:00")
    dialog.get_by_label("Koyu tema başlangıcı").fill("06:00")
    dialog.get_by_role("button",name="Geçiş saatlerini kaydet").click()
    expect_appearance_cookie(page,{"lightStart":"20:00","darkStart":"06:00"})
    set_test_time(page,23,0)
    expect_theme(page,"light")
    set_test_time(page,6,0)
    expect_theme(page,"dark")
    dialog.get_by_label("Koyu tema başlangıcı").fill("20:00")
    dialog.get_by_role("button",name="Geçiş saatlerini kaydet").click()
    expect(dialog.get_by_role("alert")).to_contain_text("Önceki ayar korundu")
    require(selected_appearance(context)["darkStart"]=="06:00", "invalid schedule overwrote stored setting")
    dialog.get_by_role("button",name="Görünümü varsayılana dön").click()
    expect(automatic).to_have_attribute("aria-pressed","true")
    expect(dialog.get_by_label("Açık tema başlangıcı")).to_have_value("07:00")
    expect(dialog.get_by_label("Koyu tema başlangıcı")).to_have_value("19:00")
    expect_appearance_cookie(page,{"selection":"auto","method":"time","lightStart":"07:00","darkStart":"19:00"})
    require(selected_appearance(context)["method"]=="time", "reset did not restore default time method")
    set_test_time(page,12,0)
    expect_theme(page,"light")
    checkpoint("appearance.accessibility-preferences")
    page.emulate_media(forced_colors="active",reduced_motion="reduce")
    expect(automatic).to_be_visible()
    expect(dialog.get_by_role("button",name="Görünümü varsayılana dön")).to_be_enabled()
    require(page.evaluate("matchMedia('(forced-colors: active)').matches && matchMedia('(prefers-reduced-motion: reduce)').matches"),
            "platform accessibility fixture did not activate")
    page.emulate_media(forced_colors="none",reduced_motion="no-preference")

    checkpoint("appearance.dismiss-and-persistence")
    # Persist an automatic custom schedule through the upcoming real reload.
    dialog.get_by_label("Açık tema başlangıcı").fill("20:00")
    dialog.get_by_label("Koyu tema başlangıcı").fill("06:00")
    dialog.get_by_role("button",name="Geçiş saatlerini kaydet").click()
    expect_appearance_cookie(page,{"lightStart":"20:00","darkStart":"06:00"})
    set_test_time(page,21,0)
    expect_theme(page,"light")
    page.keyboard.press("Escape")
    expect(dialog).to_have_count(0)
    expect(account).to_be_focused()
    expect(field).to_have_value("Tema geçişinde korunan taslak")
    expect(page.get_by_text("Admin Paneli",exact=True)).to_have_count(0)
    field.fill("")


def verify_personal_settings(page, *, persisted=False):
    """Real React navigation and SQLite under ordinary pairing, no admin."""
    field = page.get_by_label("Nova10'a soru sor")
    initial_draft = field.input_value()
    field.fill("Ayarlar arasında korunan taslak")
    page.get_by_title("Hesap menüsünü aç").click()
    page.get_by_role("menuitem",name="Ayarlar",exact=True).click()
    expect(page.locator(".ow-sidebar")).to_be_hidden()
    nav = page.get_by_role("navigation",name="Ayar bölümleri")
    expect(nav).to_be_visible()
    if page.get_by_label("Yerel model seç").count():
        expect(page.get_by_label("Yerel model seç")).to_be_disabled()
        expect(page.get_by_role("button",name="Bu oturum için etkinleştir")).to_be_disabled()
    else:
        expect(page.get_by_text("Bu çalışma modunda model seçimi kullanılamaz.")).to_be_visible()
    expect(nav.get_by_text("SMTP",exact=True)).to_have_count(0)
    expect(page.get_by_text("Admin Paneli",exact=True)).to_have_count(0)
    nav.get_by_text("Hesap",exact=True).click()
    display = page.get_by_label("Görünen ad")
    expect(display).to_have_value("QA Yerel" if persisted else "")
    expect(page.get_by_label("Mevcut parola")).to_have_count(0)
    expect(page.get_by_text("Yerel masaüstü oturumu parola gerektirmez. Ayrı hesap parolası yönetimi etkin değil.")).to_be_visible()
    expect(page.get_by_text("E-posta kurtarma isteğe bağlıdır; bu yerel oturumda etkin değil.")).to_be_visible()
    if not persisted:
        display.fill("QA Yerel")
        page.get_by_role("button",name="Adı kaydet").click()
        expect(page.get_by_text("Tercih yerel çalışma alanına kaydedildi.")).to_be_visible()
    nav.get_by_text("Arayüz",exact=True).click()
    scale = page.get_by_label("Arayüz ölçeği")
    bubbles = page.get_by_label("Mesaj balonlarını aç")
    expect(scale).to_have_value("125" if persisted else "100")
    if not persisted:
        scale.select_option("125")
        expect(page.get_by_text("Tercih yerel çalışma alanına kaydedildi.")).to_be_visible()
        bubbles.click()
        expect(page.get_by_text("Tercih yerel çalışma alanına kaydedildi.")).to_be_visible()
    expect(bubbles).to_be_checked()
    expect(page.locator(".app-shell")).to_have_class(re.compile(r"ow-chat-bubbles"))
    require(page.locator("html").evaluate("(el)=>el.style.getPropertyValue('--nova-ui-scale')")=="1.25",
            "saved scale not applied")
    nav.get_by_text("Kişiselleştirme",exact=True).click()
    expect(page.get_by_role("heading",name="Hafıza erişimi kapalı")).to_be_visible()
    expect(page.get_by_text(".\\nova10.exe --memory",exact=True)).to_be_visible()
    expect(page.get_by_role("button",name="Hafıza erişimini kapat")).to_have_count(0)
    page.get_by_role("button",name="Sohbete dön",exact=False).click()
    expect(field).to_have_value("Ayarlar arasında korunan taslak")
    field.fill(initial_draft)


def verify_legacy_appearance(browser):
    """Real browser cookie migration without issuing an extra pairing grant."""
    context=browser.new_context(timezone_id="Europe/Istanbul")
    try:
        context.route("**/*", lambda route: route.continue_() if
                      route.request.url.startswith(ORIGIN + "/") else route.abort())
        context.add_cookies([{"name":"nova10_appearance","value":"turkuaz","url":ORIGIN,"sameSite":"Strict"}])
        page=context.new_page()
        page.goto(ORIGIN,wait_until="domcontentloaded")
        expect(page.get_by_role("heading",name="Tarayıcıyı eşleştir")).to_be_visible()
        expect_theme(page,"turkuaz")
        expect_appearance_cookie(page,{"selection":"turkuaz"})
        require(selected_appearance(context)["selection"]=="turkuaz","legacy manual choice was not migrated")
    finally:
        context.close()


def verify_dst_appearance(browser):
    """Actual browser wall-clock resolver with simulated DST/resume and timezone."""
    context=browser.new_context()
    try:
        context.route("**/*", lambda route: route.continue_() if
                      route.request.url.startswith(ORIGIN + "/") else route.abort())
        custom={"selection":"auto","method":"time","lightStart":"03:00","darkStart":"04:00"}
        context.add_cookies([{"name":"nova10_appearance","value":quote(json.dumps(custom,separators=(",",":"))),
                              "url":ORIGIN,"sameSite":"Strict"}])
        page=context.new_page()
        cdp=context.new_cdp_session(page)
        cdp.send("Emulation.setTimezoneOverride",{"timezoneId":"America/New_York"})
        # 01:59 EST -> 03:01 EDT, real zone DST discontinuity.
        page.clock.install(time=datetime(2026,3,8,6,59,tzinfo=ZoneInfo("UTC")))
        page.goto(ORIGIN,wait_until="domcontentloaded")
        expect(page.get_by_role("heading",name="Tarayıcıyı eşleştir")).to_be_visible()
        expect_theme(page,"dark")
        require(page.evaluate("new Date().getHours()")==1,"DST fixture before boundary")
        page.clock.set_system_time(datetime(2026,3,8,7,1,tzinfo=ZoneInfo("UTC")))
        page.evaluate("window.dispatchEvent(new Event('pageshow'))")
        require(page.evaluate("new Date().getHours()")==3,"DST fixture after boundary")
        expect_theme(page,"light")
        # Emulate device timezone change on the existing page without reload.
        try:
            cdp.send("Emulation.setTimezoneOverride",{"timezoneId":"UTC"})
            page.evaluate("document.dispatchEvent(new Event('visibilitychange'))")
            require(page.evaluate("new Date().getHours()")==7,"timezone fixture changed local clock")
            expect_theme(page,"dark")
            require(selected_appearance(context)==custom,"clock change rewrote schedule")
        finally:
            cdp.detach()
    finally:
        context.close()


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--binary", required=True, type=Path)
    parser.add_argument("--chromium", required=True, type=Path)
    parser.add_argument("--fixture-chat", action="store_true")
    parser.add_argument("--theme", action="store_true", help="exercise appearance through ordinary pairing and fixture draft")
    args = parser.parse_args()
    if args.theme and not args.fixture_chat:
        parser.error("--theme requires --fixture-chat to exercise draft preservation")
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
                context, page = pair(browser, code, context_options={"timezone_id":"Europe/Istanbul",
                    "viewport":{"width":1280,"height":900}} if args.theme else None,
                    before_goto=(lambda p:p.clock.install(time=local_time(6,58))) if args.theme else None)
                try:
                    expect(page.get_by_text("Admin Paneli", exact=True)).to_have_count(0)
                    verify_personal_settings(page)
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
                        if args.theme:
                            verify_appearance(context,page,lambda step:print("CHECK:",step,flush=True))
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
                    if args.theme:
                        expect_theme(page,"light")
                        require(selected_appearance(context)=={"selection":"auto","method":"time",
                            "lightStart":"20:00","darkStart":"06:00"},"custom schedule not preserved after reload")
                        verify_legacy_appearance(browser)
                        print("CHECK: appearance.dst-resume-timezone",flush=True)
                        verify_dst_appearance(browser)
                finally:
                    context.close()
            with running_runtime(binary, root, env) as code:
                context, page = pair(browser, code)
                try:
                    verify_personal_settings(page,persisted=True)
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
    print("PASS: real Chromium login, personal settings save/restart/permissions, projects, saved conversation, restart persistence, reload denial and logout")
    if args.fixture_chat:
        print("PASS: explicitly enabled fixture (not AI), two browser turns, authoritative history, durable messages")
    if args.theme:
        print("PASS: actual browser automatic/manual/system/overnight appearance, unsupported-system fallback, invalid schedule, reset, keyboard/focus, rendered contrast, mobile bounds, accessibility media, DST/resume/timezone, draft/selection and reload persistence")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
