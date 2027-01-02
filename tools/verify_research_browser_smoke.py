# Dosya Yolu: REPO_ROOT/tools/verify_research_browser_smoke.py
# Amac: Gercek WebUI + loopback HTTP ile gec yanit ve iptal regresyonu.
# Modul - Python Test | BURAK DEV STANDARD
# Bagimli Oldugu Katman: Workspace | View | Controller
"""Isolated browser with synthetic provider; never contacts live web search."""
import argparse
import re
from pathlib import Path
from tempfile import TemporaryDirectory
from threading import Event
from types import SimpleNamespace
from unittest.mock import Mock

from playwright.sync_api import sync_playwright, expect
from controllers.web_workspace_controller import WebWorkspaceController
from repositories.sqlite_workspace import SQLiteWorkspace
from services.web_workspace_chat import WorkspaceLocalChat
from services.web_workspace_data import WorkspaceData
from services.web_workspace_research import WorkspaceResearch
from services.web_workspace_session import WorkspaceSession
from tools.control_plane_http_server import ControlPlaneHttpServer
from tools.webui_assets import load_webui_assets

ROOT=Path(__file__).resolve().parents[1]
KEY="qa-synthetic-research-key"
RESULT={"results":[{"title":"Synthetic research source","url":"https://example.com/qa",
                    "content":"Untrusted <script>text only</script>"}]}


def run(chromium):
    with TemporaryDirectory(prefix="nova10-research-browser-") as tmp,sync_playwright() as driver:
        repo=SQLiteWorkspace(Path(tmp)/"workspace.db");repo.initialize()
        transport=Mock(return_value=RESULT)
        research=WorkspaceResearch(transport)
        controller=WebWorkspaceController(WorkspaceSession(),load_webui_assets(ROOT/"webui/dist"),
            WorkspaceData(repo),local_chat=WorkspaceLocalChat(repo,None),research_access=research)
        native=Mock();native.handle.return_value=SimpleNamespace(status_code=401,body={"ok":False},request_id="fixture")
        server=ControlPlaneHttpServer(native,"127.0.0.1",0,3,16384,web_workspace=controller)
        server.start()
        release,entered=Event(),Event()
        try:
            origin,code=server.issue_workspace_pairing()
            browser=driver.chromium.launch(executable_path=str(chromium.resolve(strict=True)),headless=True)
            try:
                context=browser.new_context()
                context.route("**/*",lambda route:route.continue_() if route.request.url.startswith(origin) else route.abort())
                page=context.new_page()
                page.set_default_timeout(10000)
                page.goto(origin,wait_until="domcontentloaded")
                page.get_by_label("Eşleme kodu").fill(code)
                page.get_by_role("button",name="Eşleştir",exact=True).click()
                expect(page.locator(".app-shell")).to_be_visible()
                page.get_by_role("button",name="Web araştırması",exact=True).click()
                panel=page.get_by_role("region",name="Web araştırması",exact=True)
                def configure():
                    panel.get_by_label("Ollama arama API anahtarı").fill(KEY)
                    panel.get_by_role("button",name="Bu oturum için yapılandır").click()
                    expect(panel.get_by_label("Arama sorgusu")).to_be_visible()
                configure()
                transport.assert_not_called()
                panel.get_by_label("Arama sorgusu").fill("Normal QA query")
                panel.get_by_role("button",name="Sorguyu Ollama'ya gönder").click()
                expect(panel.get_by_role("link",name="Synthetic research source")).to_have_attribute("href","https://example.com/qa")
                transport.assert_called_once_with(KEY,"Normal QA query")
                draft=page.get_by_label("Nova10'a soru sor")
                draft.fill("Review source")
                panel.get_by_role("button",name="Kaynağı taslağa ekle").click()
                expect(draft).to_have_value(re.compile("Review source.*https://example.com/qa",re.S))
                panel.get_by_role("button",name="Web araştırmasını kapat").click()
                expect(panel.get_by_label("Ollama arama API anahtarı")).to_be_visible()
                draft.fill("Unchanged draft")
                def slow(*_):
                    entered.set()
                    if not release.wait(10):
                        raise RuntimeError("synthetic test deadline")
                    return RESULT
                transport.side_effect=slow
                configure()
                panel.get_by_label("Arama sorgusu").fill("Slow QA query")
                panel.get_by_role("button",name="Sorguyu Ollama'ya gönder").click()
                # Keep routing callbacks pumping while the blocked request enters.
                for _ in range(30):
                    if entered.is_set():break
                    page.wait_for_timeout(100)
                assert entered.is_set()
                revoke=panel.get_by_role("button",name="Web araştırmasını kapat")
                expect(revoke).to_be_enabled()
                revoke.click()
                expect(panel.get_by_label("Ollama arama API anahtarı")).to_be_visible(timeout=4000)
                assert not release.is_set()
                release.set()
                research._worker.join(2)
                assert not research._worker.is_alive()
                expect(panel.get_by_role("link",name="Synthetic research source")).to_have_count(0)
                expect(draft).to_have_value("Unchanged draft")
                transport.side_effect=None
                configure()
                panel.get_by_label("Arama sorgusu").fill("Retry QA query")
                panel.get_by_role("button",name="Sorguyu Ollama'ya gönder").click()
                expect(panel.get_by_role("link",name="Synthetic research source")).to_be_visible()
                assert transport.call_count==3
                assert repo.backup_snapshot()["messages"]==[]
                context.close()
            finally:
                browser.close()
        finally:
            release.set()
            server.stop()
    print("PASS: actual paired React/HTTP, explicit query, slow-provider revoke, no late source, unchanged draft, retry; synthetic web provider")

def run_local_candidate(chromium):
    # Test-only host consent, deliberately not from the browser or any
    # ambient admin grant. The fixture receives exactly one explicit query.
    from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
    from threading import Thread
    from urllib.parse import parse_qs
    import json
    requests=[]
    class Provider(BaseHTTPRequestHandler):
        def do_POST(self):
            body=self.rfile.read(int(self.headers["Content-Length"]))
            requests.append((self.path,dict(self.headers),body))
            self.send_response(200)
            self.send_header("Content-Type","application/json")
            self.end_headers()
            self.wfile.write(json.dumps(RESULT).encode())
        def log_message(self,*_):
            pass
    upstream=ThreadingHTTPServer(("127.0.0.1",0),Provider)
    Thread(target=upstream.serve_forever,daemon=True).start()
    try:
        with TemporaryDirectory(prefix="nova10-searxng-browser-") as tmp,sync_playwright() as driver:
            repo=SQLiteWorkspace(Path(tmp)/"workspace.db");repo.initialize()
            baseline=repo.backup_snapshot()
            transport=Mock(return_value=RESULT)
            research=WorkspaceResearch(transport,admitted_local_port=upstream.server_address[1])
            controller=WebWorkspaceController(WorkspaceSession(),load_webui_assets(ROOT/"webui/dist"),
                WorkspaceData(repo),local_chat=WorkspaceLocalChat(repo,None),research_access=research)
            native=Mock();native.handle.return_value=SimpleNamespace(status_code=401,body={"ok":False},request_id="fixture")
            server=ControlPlaneHttpServer(native,"127.0.0.1",0,3,16384,web_workspace=controller)
            server.start()
            try:
                origin,code=server.issue_workspace_pairing()
                browser=driver.chromium.launch(executable_path=str(chromium.resolve(strict=True)),headless=True)
                try:
                    context=browser.new_context()
                    context.route("**/*",lambda route:route.continue_() if route.request.url.startswith(origin) else route.abort())
                    page=context.new_page()
                    page.set_default_timeout(10000)
                    page.goto(origin,wait_until="domcontentloaded")
                    page.get_by_label("Eşleme kodu").fill(code)
                    page.get_by_role("button",name="Eşleştir",exact=True).click()
                    expect(page.locator(".app-shell")).to_be_visible()
                    page.get_by_role("button",name="Web araştırması",exact=True).click()
                    panel=page.get_by_role("region",name="Web araştırması",exact=True)
                    select=panel.get_by_role("button",name="Bu oturum için SearXNG seç")
                    expect(select).to_be_visible()
                    select.click()
                    expect(panel.get_by_label("Arama sorgusu")).to_be_visible()
                    assert not requests
                    query="Türkçe OEM ön kapı"
                    panel.get_by_label("Arama sorgusu").fill(query)
                    panel.get_by_role("button",name="Sorguyu SearXNG’ye gönder").click()
                    expect(panel.get_by_role("link",name="Synthetic research source")).to_be_visible()
                    assert len(requests)==1
                    path,headers,raw=requests[0]
                    assert path=="/search" and parse_qs(raw.decode("ascii"))=={"q":[query],"format":["json"]}
                    assert "Cookie" not in headers and "Authorization" not in headers
                    transport.assert_not_called()
                    # Rotate the same provider in a second trusted session action.
                    # The old citation must not be appended even before the poll.
                    draft=page.get_by_label("Nova10'a soru sor")
                    draft.fill("Keep this draft")
                    research.configure(research._binding,{"provider":"searxng-local","confirm":True})
                    panel.get_by_role("button",name="Kaynağı taslağa ekle").click(timeout=3000)
                    expect(panel.get_by_role("link",name="Synthetic research source")).to_have_count(0)
                    expect(draft).to_have_value("Keep this draft")
                    assert len(requests)==1
                    panel.get_by_label("Arama sorgusu").fill(query)
                    panel.get_by_role("button",name="Sorguyu SearXNG’ye gönder").click()
                    expect(panel.get_by_role("link",name="Synthetic research source")).to_be_visible()
                    panel.get_by_role("button",name="Kaynağı taslağa ekle").click()
                    expect(draft).to_have_value(re.compile("Keep this draft.*https://example.com/qa",re.S))
                    assert len(requests)==2
                    # Closing the UI must discard displayed results, not start another search.
                    page.get_by_role("button",name="Web araştırması",exact=True).click()
                    page.get_by_role("button",name="Web araştırması",exact=True).click()
                    expect(panel.get_by_label("Arama sorgusu")).to_be_visible()
                    expect(panel.get_by_role("link",name="Synthetic research source")).to_have_count(0)
                    panel.get_by_label("Arama sorgusu").fill(query)
                    panel.get_by_role("button",name="Sorguyu SearXNG’ye gönder").click()
                    expect(panel.get_by_role("link",name="Synthetic research source")).to_be_visible()
                    # Actual server withdrawal while the panel remains open must clear the
                    # result and local option without waiting for the user to reopen it.
                    research.withdraw_local_provider()
                    expect(panel.get_by_label("Ollama arama API anahtarı")).to_be_visible(timeout=10000)
                    expect(panel.get_by_role("link",name="Synthetic research source")).to_have_count(0)
                    expect(select).to_have_count(0)
                    assert len(requests)==3 and repo.backup_snapshot()==baseline
                    context.close()
                finally:
                    browser.close()
            finally:
                server.stop()
    finally:
        upstream.shutdown()
        upstream.server_close()
    print("PASS: actual paired React/HTTP, host-admitted local provider, exact query, revoke and withdrawal; synthetic SearXNG protocol")


if __name__=="__main__":
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--chromium",type=Path,required=True)
    args=parser.parse_args()
    run(args.chromium)
    run_local_candidate(args.chromium)
