# Dosya Yolu: REPO_ROOT/tools/verify_knowledge_browser_smoke.py
# Amac: Mevcut management ekranı gerçek React+HTTP, sabit sentetik PDF.
# Modul - Python QA | BURAK DEV STANDARD
"""Browser fixture only; actual PDF native host separately verified on Windows."""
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
from repositories.sqlite_knowledge import SQLiteKnowledge
from services.knowledge_owner import KnowledgeOwner
from services.web_workspace_chat import WorkspaceLocalChat
from services.web_workspace_data import WorkspaceData
from services.web_workspace_session import WorkspaceSession
from tools.control_plane_http_server import ControlPlaneHttpServer
from tools.verify_browser_smoke import pair
from tools.test_workspace_local_chat import synthetic_server, MODEL
from tools.verify_pdf_text_qa import pdf_fixture
from tools.webui_assets import load_webui_assets

ROOT=Path(__file__).resolve().parents[1]


def run(chromium):
    with tempfile.TemporaryDirectory(prefix="nova10-knowledge-browser-") as temp,sync_playwright() as driver,synthetic_server() as (ollama,model_port):
        root=Path(temp).resolve()
        source=pdf_fixture(["OEM 9807289880","OEM 1610428480",None])
        fixture=root/"catalog.pdf";fixture.write_bytes(source)
        sha=hashlib.sha256(source).hexdigest()
        receipt={"ok":True,"schema":"nova10.pdf-text.v1","state":"partial_text","source_sha256":sha,
                 "parser_version":"7.4.2","page_count":3,"text_pages":2,"ocr_performed":False,
                 "pages":[{"page":1,"state":"text","text":"OEM 9807289880"},
                          {"page":2,"state":"text","text":"OEM 1610428480"},
                          {"page":3,"state":"no_extractable_text","text":""}]}
        workspace=SQLiteWorkspace(root/"workspace.db");workspace.initialize()
        repo=SQLiteKnowledge(root/"knowledge.db");repo.initialize()
        session=WorkspaceSession()
        bridge=Mock()
        def extract(data,cancel,allowed):
            if data!=source or cancel.is_set() or not allowed():
                raise RuntimeError("BROWSER_QA_SOURCE")
            return json.dumps(receipt).encode()
        bridge.extract.side_effect=extract
        owner=KnowledgeOwner(repo,bridge,session)
        controller=WebWorkspaceController(session,load_webui_assets(ROOT/"webui/dist"),WorkspaceData(workspace),
                  local_chat=WorkspaceLocalChat(workspace,None,selection_port=model_port),portable_runtime=Mock(),knowledge_owner=owner)
        native=Mock();native.handle.return_value=SimpleNamespace(status_code=401,body={"ok":False},request_id="fixture")
        server=ControlPlaneHttpServer(native,"127.0.0.1",8766,3,16384,web_workspace=controller)
        server.start()
        try:
            _,code=server.issue_workspace_pairing()
            browser=driver.chromium.launch(executable_path=str(chromium.resolve(strict=True)),headless=True)
            try:
                context,page=pair(browser,code)
                try:
                    page.get_by_role("button",name="Yönetim Merkezi",exact=True).click()
                    nav=page.get_by_role("navigation",name="Yönetim bölümleri")
                    expect(nav.get_by_text("Kullanıcılar",exact=True)).to_have_count(0)
                    nav.get_by_text("Bilgi Tabanı",exact=True).click()
                    panel=page.get_by_label("Yerel PDF bilgi tabanı",exact=True)
                    expect(panel).to_be_visible()
                    panel.get_by_label("Yeni koleksiyon").fill("Otomotiv QA")
                    panel.get_by_role("button",name="Koleksiyon oluştur").click()
                    expect(panel.get_by_label("Koleksiyon",exact=True)).to_contain_text("Otomotiv QA")
                    panel.get_by_label("PDF dosyası").set_input_files(str(fixture))
                    expect(panel.get_by_text("SHA-256: "+sha,exact=True)).to_be_visible()
                    bridge.extract.assert_not_called()
                    panel.get_by_role("button",name="Seçilen PDF'yi işle ve kaydet").click()
                    expect(panel.get_by_text("catalog.pdf",exact=True)).to_be_visible(timeout=15000)
                    expect(panel.get_by_text("2/3 metinli sayfa",exact=False)).to_be_visible()
                    bridge.extract.assert_called_once()
                    panel.get_by_label("OEM kodunu birebir ara").fill("9807289880")
                    panel.get_by_role("button",name="Ara",exact=True).click()
                    expect(panel.get_by_text("catalog.pdf · Sayfa 1 · 9807289880",exact=True)).to_be_visible()
                    panel.get_by_role("button",name="Kaynağı göster").click()
                    expect(panel.get_by_label("Güncel metin · Revizyon 0")).to_have_value("OEM 9807289880")
                    panel.get_by_label("Güncel metin · Revizyon 0").fill("OEM 1234567")
                    panel.get_by_role("button",name="Düzeltmeyi kaydet").click()
                    expect(panel.get_by_label("Güncel metin · Revizyon 1")).to_have_value("OEM 1234567")
                    panel.get_by_text("Orijinal metin (değişmez)",exact=True).click()
                    expect(panel.get_by_text("OEM 9807289880",exact=True).first).to_be_visible()
                    with page.expect_download() as download_info:
                        panel.get_by_role("button",name="Belge yedeğini indir").click()
                    backup=root/"backup.json"
                    download_info.value.save_as(str(backup))
                    original=repo.list_collections()[0]["id"]
                    assert backup.read_bytes()==repo.export_document(original,sha)
                    panel.get_by_label("Yeni koleksiyon").fill("Restore QA")
                    panel.get_by_role("button",name="Koleksiyon oluştur").click()
                    expect(panel.get_by_label("Koleksiyon",exact=True)).to_contain_text("Restore QA")
                    target=next(c["id"] for c in repo.list_collections() if c["label"]=="Restore QA")
                    panel.get_by_label("Koleksiyon",exact=True).select_option(target)
                    panel.get_by_label("Belge yedek dosyası").set_input_files(str(backup))
                    expect(panel.get_by_text("Yedek SHA-256: "+hashlib.sha256(backup.read_bytes()).hexdigest(),exact=True)).to_be_visible()
                    expect(panel.get_by_text("Hedef: Restore QA",exact=True)).to_be_visible()
                    assert repo.list_documents(target)==()
                    panel.get_by_role("button",name="Yedeği doğrula ve seçilen koleksiyona geri yükle").click()
                    expect(panel.get_by_text("catalog.pdf",exact=True)).to_be_visible(timeout=15000)
                    expect(panel.get_by_text("2/3 metinli sayfa · 1 düzeltme",exact=True)).to_be_visible()
                    assert repo.export_document(target,sha)==backup.read_bytes()
                    assert bridge.extract.call_count==2
                    # New scope is explicit and separate from management.
                    page.get_by_role("button",name="Restore QA koleksiyonunu sohbete aç").click()
                    expect(panel.get_by_text("İzinli: Restore QA",exact=True)).to_be_visible()
                    before=workspace.list_conversations()
                    page.get_by_role("button",name="← Sohbete dön",exact=True).click()
                    page.get_by_role("button",name="Model seç",exact=True).click()
                    model_panel=page.get_by_label("Sohbet modeli paneli")
                    model_panel.get_by_role("button",name="Kurulu modelleri listele").click()
                    model_panel.get_by_label("Yerel model seç").select_option(MODEL)
                    model_panel.get_by_role("button",name="Bu oturum için etkinleştir").click()
                    expect(page.get_by_label("Yerel model",exact=True)).to_have_value(MODEL)
                    page.get_by_role("button",name="Bilgi tabanında OEM ara",exact=True).click()
                    search=page.get_by_label("Sohbet OEM araması",exact=True)
                    expect(search.get_by_text("Restore QA",exact=True)).to_be_visible()
                    draft=page.get_by_label("Nova10'a soru sor")
                    draft.fill("Korunacak taslak")
                    search.get_by_label("OEM kodu (birebir)").fill("1234567")
                    search.get_by_role("button",name="Kaynaklarda ara").click()
                    expect(search.get_by_text("1234567 · catalog.pdf · Sayfa 1",exact=True)).to_be_visible()
                    expect(search.get_by_text("Kullanıcı düzeltmesi, revizyon 1 (üretici doğrulaması değil)",exact=True)).to_be_visible()
                    expect(draft).to_have_value("Korunacak taslak")
                    assert workspace.list_conversations()==before and not ollama.requests
                    search.get_by_role("button",name="Bu kaynağı sonraki yerel mesaja seç").click()
                    expect(page.get_by_text("Seçilen kaynak: catalog.pdf · Sayfa 1 · 1234567",exact=True)).to_be_visible()
                    assert not ollama.requests
                    ollama.behavior="length"
                    page.get_by_role("button",name="Mesajı gönder",exact=True).click()
                    expect(page.get_by_text("Sentetik Ollama HTTP: 2 mesaj.",exact=False).first).to_be_visible(timeout=15000)
                    expect(page.get_by_text("Yanıt yarıda kaldı.",exact=True)).to_be_visible()
                    expect(page.get_by_role("button",name="Devam etme isteği hazırla",exact=True)).to_be_visible()
                    draft.fill("Mevcut taslak")
                    page.get_by_role("button",name="Devam etme isteği hazırla",exact=True).click()
                    expect(draft).to_have_value("Mevcut taslak")
                    draft.fill("")
                    page.get_by_role("button",name="Devam etme isteği hazırla",exact=True).click()
                    expect(draft).to_have_value("Kaldığın yerden devam et. Önceki yanıtı tekrarlama.")
                    assert len(ollama.requests)==1
                    draft.fill("")
                    citation=page.locator(".nova-knowledge-citation")
                    expect(citation.get_by_text("Belge kaynağı · sayfa 1 · revizyon 1",exact=True)).to_be_visible()
                    expect(citation.get_by_text(sha,exact=False)).to_be_visible()
                    assert "epoch" not in citation.inner_text()
                    page.set_viewport_size({"width":1440,"height":900})
                    studio=page.get_by_label("Studio paneli",exact=True)
                    expect(studio).to_be_visible()
                    expect(studio.get_by_text("PDF · 1234567",exact=True)).to_be_visible()
                    expect(studio.get_by_text("Sayfa 1 · Revizyon 1 · Mesaj 2",exact=True)).to_be_visible()
                    assert "epoch" not in studio.inner_text() and sha not in studio.inner_text()

                    assert len(ollama.requests)==1 and "1234567" in ollama.requests[0]["messages"][-1]["content"]
                    assert "Korunacak taslak" in ollama.requests[0]["messages"][-1]["content"]
                    page.get_by_role("button",name="Yönetim Merkezi",exact=True).click()
                    page.get_by_role("navigation",name="Yönetim bölümleri").get_by_text("Bilgi Tabanı",exact=True).click()
                    panel=page.get_by_label("Yerel PDF bilgi tabanı",exact=True)
                    panel.get_by_role("button",name="Sohbet iznini kaldır").click()
                    expect(panel.get_by_text("İzinli koleksiyon yok.",exact=True)).to_be_visible()
                    page.get_by_role("button",name="← Sohbete dön",exact=True).click()
                    page.get_by_role("button",name="Bilgi tabanında OEM ara",exact=True).click()
                    expect(page.get_by_text("Yönetim Merkezinden bir koleksiyona sohbet izni ver.",exact=True)).to_be_visible()
                    expect(studio.get_by_text("PDF · 1234567",exact=True)).to_be_visible()
                    expect(studio.get_by_text("Güncel erişim izni değildir",exact=False)).to_be_visible()
                    assert len(ollama.requests)==1
                    page.locator(".ow-new-chat").click()
                    expect(studio.get_by_text("PDF · 1234567",exact=True)).to_have_count(0)
                    expect(studio.get_by_text("Bu sohbetin kayıtlı kaynak etiketi yok.",exact=True)).to_be_visible()
                    assert len(ollama.requests)==1
                    page.set_viewport_size({"width":390,"height":844})
                    if not page.evaluate("document.documentElement.scrollWidth <= window.innerWidth"):
                        raise RuntimeError("KNOWLEDGE_BROWSER_MOBILE_OVERFLOW")
                    print("KNOWLEDGE_BROWSER_QA_PASS synthetic=true scope=true selected=true edit=true source=true backup_restore=true scoped_lookup=true selected_context=true cutoff_warning=true continuation_draft_only=true")
                finally:context.close()
            finally:browser.close()
        finally:server.stop()


if __name__=="__main__":
    parser=argparse.ArgumentParser();parser.add_argument("--chromium",type=Path,required=True)
    run(parser.parse_args().chromium)
