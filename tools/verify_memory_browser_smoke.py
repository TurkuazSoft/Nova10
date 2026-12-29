# Dosya Yolu: REPO_ROOT/tools/verify_memory_browser_smoke.py
# Amac: Mevcut izinli proje hafizasi panelinin gercek tarayici kabul testi
# Modul - Python Test
# Version: 0.2.0
# Aciklama: Gercek SQLite ve HTTP; sentetik Windows kimlik gozlemi ve host onayi
# Bagimli Oldugu Katman: View | Controller | Service | Repository

"""Browser acceptance with isolated repositories and a synthetic Windows identity."""
import argparse
from contextlib import contextmanager
from dataclasses import replace
from pathlib import Path
import os
import tempfile
from unittest.mock import patch

from tools.smoke_run_receipt import GATES, PreflightError, SmokeRunReceipt


@contextmanager
def enrollment_runtime():
    """Actual composition, existing HTTP server and SQLite; only Windows observation synthetic."""
    from tools.application_paths import default_config_directory
    from tools.operator_cli_composition_root import OperatorCliCompositionRoot
    from tools.runtime_composition_root import RuntimeCompositionRoot
    from tools.runtime_readiness import verify_observation_ready
    config = default_config_directory()
    composition = RuntimeCompositionRoot().build(config, enable_webui=True, workspace_memory_storage=True)
    started = False
    try:
        status = composition.controller.start()
        started = True
        host, port = composition.control_plane_server.start()
        verify_observation_ready(OperatorCliCompositionRoot().build_client(
            config, bound_address=(host, port)), status)
        yield composition
    finally:
        try:
            composition.control_plane_server.stop()
        finally:
            if started:
                composition.controller.stop()


def verify_first_use(browser, checkpoint=lambda _:None):
    from playwright.sync_api import expect
    from services.project_memory import Kind
    from services.project_memory_named import slot_identity
    from services.project_memory_session import WindowsAccountObservation
    from tools.test_local_memory_enrollment import Terminal
    from tools.verify_browser_smoke import pair
    from tools.verify_product_smoke import require
    from tools.workspace_memory_handoff import confirm_memory_grant, prepare_memory_scope
    observation = WindowsAccountObservation("c" * 64, (71, 0), 1)
    with tempfile.TemporaryDirectory(prefix="nova10-memory-first-use-") as state, \
            patch.dict(os.environ, {"XDG_DATA_HOME": state}), \
            patch("tools.runtime_composition_root.read_windows_account", return_value=observation):
        for key in ("NOVA10_WEBUI_CHAT_FIXTURE", "NOVA10_WEBUI_OLLAMA_MODEL",
                    "NOVA10_WEBUI_MEMORY_GRANT", "NOVA10_WEBUI_MEMORY_STORAGE"):
            os.environ.pop(key, None)
        output = Terminal()
        checkpoint("enrollment.start")
        with enrollment_runtime() as composition:
            # Normal pairing never acquires the new memory capability.
            _,code = composition.control_plane_server.issue_workspace_pairing()
            context,page=pair(browser,code)
            try:
                expect(page.get_by_role("button",name="Hafıza",exact=True)).to_have_count(0)
            finally:
                context.close()
            checkpoint("enrollment.scope")
            grant = prepare_memory_scope(composition, "enroll",
                source=Terminal("EVET\n1\nuser/theme\n\n"), output=output,
                is_stopping=lambda:False)
            rid,_=slot_identity(grant.project_id,grant.principal_id,Kind.USER,"theme")
            # Durable identity creation is not consent to a browser grant.
            try:
                composition.control_plane_server.issue_workspace_pairing(
                    memory_grant=grant, approve_memory=lambda scope:confirm_memory_grant(
                        scope, source=Terminal("HAYIR\n"), output=output))
            except PermissionError:
                pass
            else:
                raise RuntimeError("rejected grant unexpectedly issued")
            checkpoint("enrollment.pair-and-create")
            _,code=composition.control_plane_server.issue_workspace_pairing(
                memory_grant=grant, approve_memory=lambda scope:confirm_memory_grant(
                    scope, source=Terminal("EVET\n"), output=output))
            context = browser.new_context()
            origin = "http://127.0.0.1:8766/"
            context.route("**/*",lambda route:route.continue_() if route.request.url.startswith(origin) else route.abort())
            page=context.new_page()
            try:
                page.goto(origin+"#nova10-pair="+code,wait_until="domcontentloaded")
                expect(page.locator(".app-shell")).to_be_visible()
                require(page.url==origin,"pairing fragment not removed")
                page.get_by_role("button",name="Hafıza",exact=True).click()
                panel=page.get_by_role("region",name="Proje hafızası")
                expect(panel).to_be_visible()
                expect(page.get_by_text("Admin Paneli",exact=True)).to_have_count(0)
                panel.get_by_label("Hafıza yuvası").select_option("user/theme")
                panel.get_by_label("Hatırlanacak bilgi").fill("İlk kurulum sonrası tercih")
                page.once("dialog",lambda dialog:dialog.accept())
                panel.get_by_role("button",name="Hafıza ekle").click()
                expect(panel.locator(".nova-memory-item").filter(has_text=rid)).to_have_count(1)
                require(composition.project_memory_repository.get(grant.project_id,rid).draft.text
                        == "İlk kurulum sonrası tercih","first use persistence")
            finally:
                context.close()
        checkpoint("enrollment.restart")
        with enrollment_runtime() as composition:
            # Existing account and exact project retained after restart; fresh
            # scope/approval are required, not an implicit old browser grant.
            again=prepare_memory_scope(composition, "enroll",
                source=Terminal("1\n*\n*\n*\n*\n\n\n"), output=output,
                is_stopping=lambda:False)
            require((again.principal_id,again.project_id)==(grant.principal_id,grant.project_id),
                    "first use enrollment identity changed")
            _,code=composition.control_plane_server.issue_workspace_pairing(
                memory_grant=again, approve_memory=lambda scope:confirm_memory_grant(
                    scope, source=Terminal("EVET\n"), output=output))
            context,page=pair(browser,code)
            try:
                page.get_by_role("button",name="Hafıza",exact=True).click()
                panel=page.get_by_role("region",name="Proje hafızası")
                row=panel.locator(".nova-memory-item").filter(has_text=rid)
                row.get_by_role("button",name="Detayı göster").click()
                expect(panel.get_by_text("İlk kurulum sonrası tercih",exact=True)).to_be_visible()
                expect(page.get_by_text("Admin Paneli",exact=True)).to_have_count(0)
                checkpoint("enrollment.revoke")
                row.get_by_role("button",name="Detayı kapat").click()
                with page.expect_response(lambda response:response.url.endswith("/api/memories/revoke")
                        and response.status==200):
                    panel.get_by_role("button",name="Hafıza erişimini kapat").click()
                expect(page.get_by_role("button",name="Hafıza",exact=True)).to_have_count(0)
                expect(page.locator(".app-shell")).to_be_visible()
                require(composition.project_memory_repository.get(grant.project_id,rid).draft.text
                        == "İlk kurulum sonrası tercih","revocation removed data")
                # No native/OS credentials are provided by the synthetic observer.

            finally:
                context.close()
        require(observation.sid_sha256 not in output.getvalue(),"raw account digest leaked")


def verify_existing_memory(root, chromium, checkpoint=lambda _:None):
    from playwright.sync_api import sync_playwright, expect
    from services.project_memory import Kind
    from services.project_memory_named import slot_identity
    from tools.test_web_workspace import WorkspaceMemoryGrantHttpTests
    from tools.verify_browser_smoke import pair
    from tools.verify_product_smoke import require
    from tools.webui_assets import load_webui_assets
    # All authority/identity data are synthetic; no real user's Windows account.
    fixture=WorkspaceMemoryGrantHttpTests()
    fixture.browser_assets=load_webui_assets(root/"webui/dist")
    fixture.browser_port=8766
    try:
        checkpoint("legacy.setup")
        fixture.setUp()
        with sync_playwright() as driver:
            browser=driver.chromium.launch(executable_path=str(chromium),headless=True)
            try:
                checkpoint("legacy.ordinary-pairing")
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
                checkpoint("legacy.scoped-pairing")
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
                    checkpoint("legacy.detail-permission")
                    row(fixture.b.record_id).get_by_role("button",name="Detayı göster").click()
                    expect(panel.get_by_role("alert")).to_contain_text("hafıza yetkisi")
                    expect(panel.get_by_text("fixture second record",exact=True)).to_have_count(0)
                    row(fixture.a.record_id).get_by_role("button",name="Detayı göster").click()
                    expect(panel.get_by_text("fixture detail",exact=True)).to_be_visible()
                    checkpoint("legacy.correct")
                    page.once("dialog",lambda dialog:dialog.accept())
                    row(fixture.a.record_id).get_by_role("button",name="Düzenle").click()
                    panel.get_by_label("Yeni metin").fill("Tarayıcıdan düzeltilen bilgi")
                    panel.get_by_role("button",name="Değişikliği kaydet").click()
                    expect(panel.get_by_text("Hafıza kaydedildi.",exact=True)).to_be_visible()
                    require(fixture.repo.get(fixture.member.project_id,fixture.a.record_id).revision==2,"revision")
                    checkpoint("legacy.create")
                    panel.get_by_label("Hafıza yuvası").select_option("user/theme")
                    panel.get_by_label("Hatırlanacak bilgi").fill("Tarayıcıdan yeni tercih")
                    page.once("dialog",lambda dialog:dialog.accept())
                    panel.get_by_role("button",name="Hafıza ekle").click()
                    expect(row(rid)).to_have_count(1)
                    require(fixture.repo.get(fixture.member.project_id,rid).draft.text=="Tarayıcıdan yeni tercih","create")
                    checkpoint("legacy.search")
                    panel.get_by_label("İçerikte ara").fill("Tarayıcıdan yeni")
                    panel.get_by_role("button",name="Hafızada ara").click()
                    expect(row(rid)).to_have_count(1)
                    expect(row(fixture.b.record_id)).to_have_count(0)
                    row(rid).get_by_role("button",name="Detayı göster").click()
                    expect(panel.get_by_text("Tarayıcıdan yeni tercih",exact=True)).to_be_visible()
                    # Discard a destructive confirmation, then approve it on a second click.
                    checkpoint("legacy.forget")
                    page.once("dialog",lambda dialog:dialog.dismiss())
                    row(rid).get_by_role("button",name="Unuttur").click()
                    require(fixture.repo.get(fixture.member.project_id,rid) is not None,"cancelled forget")
                    page.once("dialog",lambda dialog:dialog.accept())
                    row(rid).get_by_role("button",name="Unuttur").click()
                    expect(row(rid)).to_have_count(0)
                    require(fixture.repo.get(fixture.member.project_id,rid) is None,"forget")
                    # Removing the row is not proof the asynchronous post-forget
                    # search finished: navigate() clears the page immediately.
                    # Wait for the actual empty results and enabled refresh
                    # before deliberately revoking the grant. Otherwise the
                    # in-flight search may already revoke the UI before click.
                    expect(panel.get_by_text("Bu kapsamda görüntülenebilir kayıt yok.",exact=True)).to_be_visible()
                    refresh=panel.get_by_role("button",name="Başa dön / yenile")
                    expect(refresh).to_be_enabled()
                    # Revoke without new pairing; failed read refreshes the existing auth proof.
                    checkpoint("legacy.revoke")
                    fixture.server.revoke_workspace_memory()
                    with page.expect_response(lambda response:
                            response.status == 403 and response.url.endswith(("/api/memories/search","/api/memories/list"))):
                        refresh.click()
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


def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--chromium", required=True, type=Path)
    parser.add_argument("--expected-head")
    parser.add_argument("--expected-chromium-sha256")
    parser.add_argument("--receipt-dir", type=Path)
    args=parser.parse_args()
    chromium=args.chromium.resolve()
    root=Path(__file__).resolve().parents[1]
    try:
        evidence=SmokeRunReceipt(root, args.receipt_dir or root/"data/qa-receipts",
            expected_head=args.expected_head, expected_chromium_sha256=args.expected_chromium_sha256)
    except (OSError, PreflightError):
        print("NOT_RUN: NOVA10_QA_REPORT_PATH_INVALID")
        return 2
    try:
        evidence.preflight(chromium)
    except PreflightError as exc:
        evidence.finalize("NOT_RUN",error_code=str(exc))
        print(f"NOT_RUN: {exc}; receipt {evidence.path}")
        return 2
    except Exception:
        evidence.finalize("NOT_RUN",error_code="NOVA10_QA_PREFLIGHT_UNKNOWN")
        print(f"NOT_RUN: NOVA10_QA_PREFLIGHT_UNKNOWN; receipt {evidence.path}")
        return 2
    try:
        with evidence.gate(GATES[0],"Actual browser scoped memory read, write, search and revocation"):
            verify_existing_memory(root,chromium,evidence.step)
        with evidence.gate(GATES[1],"Actual composition first use, distinct consent and restart persistence"):
            from playwright.sync_api import sync_playwright
            with sync_playwright() as driver:
                browser=driver.chromium.launch(executable_path=str(chromium),headless=True)
                try:
                    verify_first_use(browser,evidence.step)
                finally:
                    browser.close()
            print("PASS: actual runtime first-use enrollment, separate terminal consent, browser create, restart persistence and revoke; synthetic Windows identity only")
        evidence.verify_inputs_unchanged(chromium)
    except Exception:
        evidence.finalize("FAIL",error_code="NOVA10_QA_GATE_FAILED" if evidence.stage in GATES
                          else "NOVA10_QA_POSTFLIGHT_FAILED")
        print(f"FAIL: {evidence.stage}; receipt {evidence.path}")
        return 1
    evidence.finalize("PASS")
    print(f"Receipt: {evidence.path}")
    return 0


if __name__=="__main__":
    raise SystemExit(main())
