# Dosya Yolu: REPO_ROOT/tools/verify_coding_owner_browser.py
# Amac: Gercek WebUI kullanici onayi, kayit ve native konuk sonucunu sinar
"""Isolated browser acceptance. Actual native run unless explicitly UI-only."""
import argparse
import hashlib
import json
from pathlib import Path
import tempfile
from types import SimpleNamespace
from unittest.mock import Mock

from playwright.sync_api import sync_playwright,expect
from controllers.web_workspace_controller import WebWorkspaceController
from repositories.sqlite_workspace import SQLiteWorkspace
from services.coding_run_owner import CodingRunOwner,InstalledCodingCandidate
from services.coding_workspace import CodingWorkspace
from services.web_workspace_chat import WorkspaceLocalChat
from services.web_workspace_data import WorkspaceData,_now
from services.web_workspace_session import WorkspaceSession
from tools.control_plane_http_server import ControlPlaneHttpServer
from tools.webui_assets import load_webui_assets


def require(value,code):
    if not value:raise RuntimeError(code)


def main():
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument("--package",type=Path,required=True)
    p.add_argument("--chromium",type=Path,required=True)
    p.add_argument("--ui-only",action="store_true",help="local UI fixture only; never actual native acceptance")
    args=p.parse_args()
    root=args.package.resolve(strict=True);chromium=args.chromium.resolve(strict=True)
    with tempfile.TemporaryDirectory(prefix="nova10-owner-browser-") as temp,sync_playwright() as driver:
        repo=SQLiteWorkspace(Path(temp)/"workspace.db");repo.initialize()
        data=WorkspaceData(repo);cid=data.create_conversation({"mode":"Ask"})["id"]
        data.patch_conversation(cid,{"title":"Owner bridge QA"})
        source="print('browser owner', 23*19)\n"
        content="```nova10-files\n"+json.dumps({"files":[{"path":"main.py","source":source}]})+"\n```"
        repo.record_fixture_turn(cid,"a"*32,"b"*64,"QA code",lambda h,q:content,_now())
        service=CodingWorkspace(root,repo)
        if args.ui_only:
            bridge=Mock()
            bridge.status.return_value={"runtime_sha256":"a"*64,"adapter_sha256":"b"*64}
            bridge.run.return_value={"kind":"EXIT","exit_code":0,"stdout":"browser owner 437\n","stderr":"","stdout_bytes":18,"stderr_bytes":0,"fuel":100}
        else:bridge=InstalledCodingCandidate(root)
        runner=CodingRunOwner(service,bridge)
        controller=WebWorkspaceController(WorkspaceSession(),load_webui_assets(Path(__file__).resolve().parents[1]/"webui/dist"),data,
            local_chat=WorkspaceLocalChat(repo,None),coding_workspace=service,coding_runner=runner)
        native=Mock();native.handle.return_value=SimpleNamespace(status_code=401,body={"ok":False},request_id="fixture")
        server=ControlPlaneHttpServer(native,"127.0.0.1",0,2,16384,web_workspace=controller)
        server.start()
        try:
            url,code=server.issue_workspace_pairing();origin=url.rstrip("/")
            browser=driver.chromium.launch(executable_path=str(chromium),headless=True)
            try:
                context=browser.new_context()
                context.route("**/*",lambda route:route.continue_() if route.request.url.startswith(origin+"/") else route.abort())
                page=context.new_page();page.set_default_timeout(15000)
                page.goto(origin,wait_until="domcontentloaded")
                page.get_by_label("Eşleme kodu").fill(code)
                page.get_by_role("button",name="Eşleştir",exact=True).click()
                expect(page.locator(".app-shell")).to_be_visible()
                page.get_by_text("Owner bridge QA",exact=True).first.click()
                bundle=page.locator(".ow-code-wrap").filter(has_text="nova10-files").last
                expect(bundle.get_by_role("button",name="Dosya paketini hazırla")).to_be_visible()
                bundle.get_by_role("button",name="Dosya paketini hazırla").click()
                bundle.get_by_role("button",name="Dosya değişikliklerini önizle").click()
                expect(bundle.get_by_text("1 dosya · Çalıştırma: yapılmadı",exact=True)).to_be_visible()
                require(not (root/"workspace/coding"/cid).exists(),"BROWSER_QA_PREVIEW_WROTE")
                bundle.get_by_role("button",name="Yeni revizyonu kaydet").click()
                expect(bundle.get_by_text("Dosya paketi kaydedildi",exact=True)).to_be_visible()
                saved=list((root/"workspace/coding"/cid).glob("*/manifest.json"))
                require(len(saved)==1,"BROWSER_QA_REVISION_COUNT")
                folder=saved[0].parent
                before={x.relative_to(folder).as_posix():hashlib.sha256(x.read_bytes()).hexdigest() for x in folder.rglob("*") if x.is_file()}
                panel=bundle.get_by_role("region",name="İzole Python testi")
                expect(panel).to_be_visible()
                panel.get_by_label("Test revizyonu").select_option(folder.name)
                panel.get_by_role("button",name="Testi önizle").click()
                expect(panel.get_by_text(source.strip(),exact=True)).to_be_visible(timeout=30000)
                if args.ui_only:bridge.run.assert_not_called()
                panel.get_by_role("button",name="Onayla ve izole testi çalıştır").click()
                expect(panel.get_by_text("Test tamamlandı",exact=True)).to_be_visible(timeout=90000)
                expect(panel.get_by_text("browser owner 437",exact=True)).to_be_visible()
                expect(panel.get_by_role("button",name="Onayla ve izole testi çalıştır")).to_have_count(0)
                require(before=={x.relative_to(folder).as_posix():hashlib.sha256(x.read_bytes()).hexdigest() for x in folder.rglob("*") if x.is_file()},"BROWSER_QA_SOURCE_CHANGED")
                print("NOVA10_OWNER_BROWSER_PASS",json.dumps({"native_execution":"NOT_RUN_UI_ONLY" if args.ui_only else "real-native",
                    "browser_sha256":hashlib.sha256(chromium.read_bytes()).hexdigest(),"source_unchanged":True,
                    "explicit_click":True,"product_authority":False,"distribution_ready":False}),flush=True)
            finally:browser.close()
        finally:server.stop()


if __name__=="__main__":
    main()
