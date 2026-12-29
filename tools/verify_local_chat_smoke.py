# Dosya Yolu: REPO_ROOT/tools/verify_local_chat_smoke.py
# Amac: Kanonik CLI, React ve gercek loopback model HTTP kontrati
# Modul - Python Test
# Version: 0.1.1
# Aciklama: Izole state; sentetik Ollama sunucusu, gercek AI degil
# Bagimli Oldugu Katman: CLI | Controller | Provider | Repository

"""Real browser and canonical CLI using a disposable synthetic Ollama HTTP server."""
import argparse
import os
from pathlib import Path
import sys
import tempfile

from playwright.sync_api import sync_playwright, expect
from tools.verify_browser_smoke import pair
from tools.verify_product_smoke import require, running_runtime
from services.assistant_prompt import chat_system_prompt
from tools.test_workspace_local_chat import synthetic_server, MODEL


def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--binary", required=True, type=Path)
    parser.add_argument("--chromium", required=True, type=Path)
    parser.add_argument("--selection", action="store_true", help="Explicit paired-session model selection")
    parser.add_argument("--qualified-models", action="store_true", help="Exercise bare and long HF GGUF inventory labels")
    args=parser.parse_args()
    if args.qualified_models and not args.selection:
        parser.error("--qualified-models requires --selection")
    require(sys.platform.startswith("linux"), "Linux browser smoke only")
    binary,chromium=(value.resolve(strict=True) for value in (args.binary,args.chromium))
    root=Path(__file__).resolve().parents[1]
    require((root/"webui/dist/index.html").is_file(),"build WebUI first")
    # Binds exclusively, never touches an installed running Ollama service.
    with tempfile.TemporaryDirectory(prefix="nova10-local-chat-") as state, synthetic_server(11434) as (provider,_), sync_playwright() as driver:
        env=dict(os.environ,XDG_DATA_HOME=state,NOVA10_WEBUI_ENABLED="1",NOVA10_WEBUI_OLLAMA_MODEL=MODEL)
        env.pop("NOVA10_WEBUI_MEMORY_GRANT",None)
        env.pop("NOVA10_WEBUI_MEMORY_STORAGE",None)
        env.pop("NOVA10_WEBUI_CHAT_FIXTURE",None)
        provider.extra_tags=[{"name":"other:latest","digest":"b"*64}]
        chosen=MODEL
        if args.qualified_models:
            chosen="hf.co/example/"+("Model-"*18)+"GGUF:Q4_K_M"
            require(len(chosen)>128,"long qualified tag fixture")
            provider.extra_tags=[{"name":chosen,"model":chosen,"digest":"b"*64}]
            provider.tag={"name":"gemma4","model":"gemma4:latest","digest":"a"*64}
            provider.model=chosen
        if args.selection:
            env.pop("NOVA10_WEBUI_OLLAMA_MODEL",None)
        browser=driver.chromium.launch(executable_path=str(chromium),headless=True)
        try:
            with running_runtime(binary,root,env) as code:
                context,page=pair(browser,code)
                try:
                    if args.selection:
                        require(provider.tag_reads == 0, "no implicit inventory")
                        page.get_by_title("Hesap menüsünü aç").click()
                        page.get_by_role("menuitem",name="Ayarlar",exact=True).click()
                        expect(page.get_by_text("Etkin model: Yok",exact=True)).to_be_visible()
                        page.get_by_role("button",name="Kurulu modelleri listele").click()
                        select=page.get_by_label("Yerel model seç")
                        expect(select.locator("option")).to_have_count(3)
                        if args.qualified_models:
                            expect(select.locator("option",has_text="gemma4")).to_have_count(1)
                        select.select_option(chosen)
                        page.get_by_role("button",name="Bu oturum için etkinleştir").click()
                        expect(page.get_by_text("Etkin model: "+chosen,exact=True)).to_be_visible()
                        require(provider.requests == [], "activation must not infer")
                    page.locator(".ow-new-chat").click()
                    field=page.get_by_label("Nova10'a soru sor")
                    for question,count in (("Merhaba Türkiye",2),("İkinci soru",4)):
                        field.fill(question)
                        field.press("Enter")
                        expect(page.get_by_text(f"Sentetik Ollama HTTP: {count} mesaj.",exact=True)).to_be_visible()
                finally:
                    context.close()
            require(len(provider.requests)==2 and all(req["model"]==chosen for req in provider.requests),"exact provider call count and model identity")
            require(provider.requests[1]["messages"]==[
                {"role":"system","content":chat_system_prompt(model=chosen)},
                {"role":"user","content":"Merhaba Türkiye"},
                {"role":"assistant","content":"Sentetik Ollama HTTP: 2 mesaj."},
                {"role":"user","content":"İkinci soru"}],"authoritative server history")
            with running_runtime(binary,root,env) as code:
                context,page=pair(browser,code)
                try:
                    if args.selection:
                        reads=provider.tag_reads
                        page.get_by_title("Hesap menüsünü aç").click()
                        page.get_by_role("menuitem",name="Ayarlar",exact=True).click()
                        expect(page.get_by_text("Etkin model: Yok",exact=True)).to_be_visible()
                        require(provider.tag_reads==reads,"restart must not read inventory")
                    page.locator(".ow-conversations").get_by_text("Yeni sohbet",exact=True).click()
                    for text in ("Merhaba Türkiye","İkinci soru","Sentetik Ollama HTTP: 2 mesaj.","Sentetik Ollama HTTP: 4 mesaj."):
                        expect(page.get_by_text(text,exact=True)).to_have_count(1)
                finally:
                    context.close()
            require(len(provider.requests)==2,"restart must not replay requests")
        finally:
            browser.close()
    print("PASS: real canonical CLI, React browser, two synthetic Ollama HTTP turns and restart; NOT actual model inference")
    return 0


if __name__=="__main__":
    raise SystemExit(main())
