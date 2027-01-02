# Dosya Yolu: REPO_ROOT/tools/verify_postgresql_windows_qa.py
# Amac: Sabit Windows portable PostgreSQL sentetik QA; urun kurulumu degil.
# Modul - Python QA | BURAK DEV STANDARD
"""Extract verified official inputs into a disposable CI fixture only."""
import hashlib
import json
import os
from pathlib import Path
import platform
import re
import shutil
import subprocess
import tempfile
import urllib.request

from tools.postgresql_qa_diagnostics import safe_child_codes, read_fixture_failure_detail
from tools.windows_qa_package import pinned_inputs, obtain_inputs, extract_verified_zip

ROOT = Path(__file__).resolve().parents[1]
from tools.portable_postgresql import (
    PortablePostgreSQLInstaller, PortablePostgreSQLError, PG_URL, PG_SHA, ARCHIVE_SIZE,
    PINS, BIN_DLLS, INVENTORY_SHA, INVENTORY_COUNT,
)

from tools.portable_postgresql_driver import (
    PortablePostgreSQLDriver, DRIVER_SHA, DRIVER_BYTES)


def require(ok, code):
    if not ok:
        raise RuntimeError(code)



def expected_preferences_receipt():
    """Exact Windows qualification receipt; every performed gate is mandatory."""
    expected_ocr={"selected_pdf_owner_browser_native":"PASS","selected_pdf_native_cli_transport":"PASS","knowledge_ocr_preview_http_native":"PASS","knowledge_ocr_browser_windows_native":"PASS","ocr_intake_png_browser":"PASS","ocr_intake_pdf_browser":"PASS","office_preview_owner_browser_fixture":"PASS"}
    return {**expected_ocr,"selected_pdf_owner_repository_scope":"PASS","selected_pdf_owner_dispatch":"PASS","research_owner_http":"PASS","research_owner_revoke":"PASS","research_no_persistence":"PASS","research_native_peer_http_fixture":"PASS","research_owner_browser_fixture":"PASS","research_native_peer_browser_fixture":"PASS","research_page_preview_http":"PASS","research_page_preview_browser_fixture":"PASS","dataset_local_preview_browser":"PASS","dataset_local_builder_browser":"PASS","dataset_local_backup_browser":"PASS","parts_intake_local_browser":"PASS","calendar_repository_parity":"PASS","calendar_owner_scope":"PASS","calendar_durable_reopen":"PASS","calendar_signed_due_and_dst":"PASS","calendar_revoke_rollback":"PASS","calendar_backup_roundtrip":"PASS","calendar_backup_scope":"PASS","calendar_backup_digest":"PASS","calendar_backup_restore_role":"PASS","calendar_backup_rollback":"PASS","calendar_owner_tasks_browser":"PASS","calendar_owner_backup_browser":"PASS","calendar_owner_signed_time_browser":"PASS","calendar_product_schema_host_fixture":"PASS","calendar_product_independent_restore_fixture":"PASS","calendar_product_export_browser":"PASS","calendar_owner_notice_browser":"PASS","calendar_repeat_repository_parity":"PASS","calendar_series_repository_v2_parity":"PASS","calendar_product_series_schema_fixture":"PASS","calendar_product_series_http_fixture":"PASS","calendar_product_series_browser":"PASS","maintenance_owner_probe_fixture":"PASS","maintenance_owner_http_fixture":"PASS","maintenance_owner_browser_fixture":"PASS","maintenance_advice_owner_http_fixture":"PASS","maintenance_advice_owner_browser_fixture":"PASS","maintenance_telemetry_repository_fixture":"PASS","maintenance_telemetry_role_scope_fixture":"PASS","maintenance_role_vault_fixture":"PASS","maintenance_role_acl_fixture":"PASS","maintenance_history_owner_http_fixture":"PASS","maintenance_history_owner_browser_fixture":"PASS","maintenance_history_export_browser_fixture":"PASS","maintenance_schedule_repository_fixture":"PASS","maintenance_schedule_atomic_fixture":"PASS","maintenance_scheduler_role_vault_fixture":"PASS","maintenance_scheduler_role_acl_fixture":"PASS","maintenance_scheduler_owner_http_fixture":"PASS","maintenance_scheduler_owner_browser_fixture":"PASS","maintenance_system_run_fixture":"PASS","maintenance_system_host_fixture":"PASS","maintenance_system_owner_browser_fixture":"PASS","calendar_owner_repeat_browser":"PASS","http_preferences_parity":"PASS","http_preferences_scope":"PASS",
                "http_preferences_rollback":"PASS","http_preferences_routes":6,
                "http_resources_parity":"PASS","http_resources_scope":"PASS","http_resources_rollback":"PASS",
                "http_resource_routes":26,"http_history_parity":"PASS","http_history_scope":"PASS",
                "http_history_rollback":"PASS","http_total_routes":30,
                "http_backup_parity":"PASS","http_backup_scope":"PASS","http_backup_rollback":"PASS","http_backup_routes":3,
                "http_chat_parity":"PASS","http_chat_scope":"PASS","http_chat_replay":"PASS","http_chat_cancel":"PASS",
                "http_chat_revoke":"PASS","http_chat_stop_restart":"PASS","http_chat_routes":3, "status":"PASS", "settings_fields":5, "project_limit":100,
                "owners":2, "writer_lock":"PASS", "revoked_write_rollback":"PASS",
                "delete_project":"PASS", "delete_attachment_guards":"PASS",
                "delete_detach_rollback":"PASS", "conversation_metadata":"PASS", "conversation_limit":200,
                "conversation_cross_owner":"PASS", "conversation_rollback":"PASS", "conversation_read":"PASS",
                "history_bounds":"PASS", "history_owner_revoke":"PASS", "historical_job_refs":"PASS", "job_reserve_fail":"PASS", "job_replay_owner_rollback":"PASS", "job_finish_atomic":"PASS", "job_finish_owner_rollback":"PASS", "chat_delete_cascade":"PASS", "chat_delete_owner_rollback":"PASS", "job_interrupt_owner":"PASS", "note_crud":"PASS", "note_limits":"PASS", "note_owner_rollback":"PASS", "file_crud":"PASS", "file_limits":"PASS", "file_owner_rollback":"PASS", "selected_attachment_snapshot":"PASS", "selected_attachment_revoke":"PASS", "selected_attachment_metadata":"PASS", "template_crud":"PASS", "template_limits":"PASS", "template_owner_rollback":"PASS", "fixture_receipt_read":"PASS", "fixture_job_exclusion":"PASS", "fixture_owner_rollback":"PASS", "work_job_read":"PASS", "work_job_order_limit":"PASS", "work_job_owner_revoke":"PASS", "message_search_literal":"PASS", "message_search_limit":"PASS", "message_search_owner_revoke":"PASS", "fork_plan_parity":"PASS", "fork_plan_boundary":"PASS", "fork_plan_owner_readonly":"PASS", "fork_write":"PASS", "fork_write_owner_rollback":"PASS", "fork_write_chain":"PASS", "fork_sql_boundary":"PASS", "summary_save_parity":"PASS", "summary_owner_rollback":"PASS", "summary_source_history":"PASS", "data_port_contract":"PASS", "data_port_scope":"PASS", "data_port_service":"PASS", "data_port_methods":27, "job_port_parity":"PASS", "job_port_replay":"PASS", "job_port_fence":"PASS", "job_port_owner_rollback":"PASS", "backup_export_exact":"PASS", "backup_export_scope":"PASS", "backup_export_limits":"PASS", "backup_export_sqlite_restore":"PASS", "backup_inspect_parity":"PASS", "backup_inspect_scope":"PASS", "backup_inspect_digest":"PASS", "backup_inspect_read_only":"PASS", "backup_restore_exact":"PASS", "backup_restore_role":"PASS", "backup_restore_scope":"PASS", "backup_restore_rollback":"PASS", "message_crud":"NOT_RUN",
                "full_relational_crud":"NOT_RUN",
                "product_adapter":"NOT_RUN",
                "knowledge_repository_parity":"PASS","knowledge_owner_scope":"PASS",
                "knowledge_revision_backup_roundtrip":"PASS","knowledge_final_owner_rollback":"PASS",
                "knowledge_role_and_context":"PASS","knowledge_reopen":"PASS",
                "knowledge_owner_writer_lock":"PASS",
                "knowledge_http_parity":"PASS","knowledge_http_scope":"PASS",
                "knowledge_http_native_revoke":"PASS","knowledge_http_cancel_logout":"PASS",
                "knowledge_http_prebody":"PASS","knowledge_http_durable_revoke":"PASS",
                "knowledge_http_storage_failure":"PASS","knowledge_ocr_preview_http_synthetic":"PASS"}


def validate_preferences_receipt(preferences):
    require(preferences == expected_preferences_receipt(), "PG_QA_PREFERENCES_RECEIPT")

def digest(path):
    with path.open("rb") as stream:
        return hashlib.file_digest(stream, "sha256").hexdigest()


def fetch(url, sha, count, dest):
    with urllib.request.urlopen(url, timeout=90) as src, dest.open("xb") as out:
        size = 0
        while chunk := src.read(1024 * 1024):
            size += len(chunk)
            require(size <= count, "PG_QA_DOWNLOAD_SIZE")
            out.write(chunk)
    require(size == count and digest(dest) == sha, "PG_QA_DOWNLOAD_PIN")


def validate_loader_receipt(row):
    # Child output is published only after exact shape and vocabulary checks.
    from tools.postgresql_windows_loader_probe import SYSTEM_DLLS
    require(type(row) is dict and set(row) == {"schema", "initdb_version", "private_dlls",
            "system_only_dlls", "restricted_read"} and row["schema"] == "nova10.pg-windows-loader.v1",
            "PG_QA_LOADER_SHAPE")
    def entry(item, *, origin=False):
        require(type(item) is dict and set(item) in ({"status", "winerror"},
                {"status", "winerror", "origin"} if origin else {"status", "winerror"})
                and item["status"] in {"PASS", "FAIL"} and type(item["winerror"]) is int
                and 0 <= item["winerror"] <= 0xFFFFFFFF
                and ("origin" not in item or item["origin"] in {"PASS", "FAIL"}),
                "PG_QA_LOADER_ENTRY")
    version = row["initdb_version"]
    require(type(version) is dict and set(version) == {"status", "codes"} and
            version["status"] in {"PASS", "FAIL"} and type(version["codes"]) is list
            and len(version["codes"]) <= 32 and all(type(x) is str for x in version["codes"])
            and (not version["codes"] or list(safe_child_codes("RuntimeError: " + ",".join(version["codes"]))) == version["codes"]),
            "PG_QA_LOADER_VERSION")
    for key, names, origin in (("private_dlls", BIN_DLLS, True), ("system_only_dlls", set(SYSTEM_DLLS), False)):
        require(type(row[key]) is dict and set(row[key]) == names, "PG_QA_LOADER_MODULES")
        for item in row[key].values(): entry(item, origin=origin)
    access = row["restricted_read"]
    require(type(access) is dict, "PG_QA_LOADER_ACCESS")
    if access.get("status") == "NOT_RUN":
        require(set(access) == {"status", "stage", "winerror"} and access["stage"] in {
            "open_own_token", "fixed_sid", "restrict_own_token", "restricted_impersonation"} and
            type(access["winerror"]) is int and 0 <= access["winerror"] <= 0xFFFFFFFF,
            "PG_QA_LOADER_ACCESS")
    else:
        require(set(access) == {"status", "targets"} and access["status"] in {"PASS", "FAIL"}
                and type(access["targets"]) is dict and set(access["targets"]) == BIN_DLLS | set(PINS) | {"bin", "share", "cluster"},
                "PG_QA_LOADER_ACCESS")
        for item in access["targets"].values(): entry(item)

def main():
    require(platform.system() == "Windows" and platform.machine().upper() == "AMD64",
            "PG_QA_WINDOWS_ONLY")
    sha = subprocess.check_output(["git", "rev-parse", "HEAD"], text=True, cwd=ROOT).strip()
    tree = subprocess.check_output(["git", "rev-parse", "HEAD^{tree}"], text=True, cwd=ROOT).strip()
    require(os.environ.get("GITHUB_ACTIONS") == "true" and
            os.environ.get("GITHUB_REPOSITORY") == "TurkuazSoft/Nova10" and
            os.environ.get("EXPECTED_PG_SOURCE") == sha and
            not subprocess.check_output(["git", "status", "--porcelain", "-z"], cwd=ROOT),
            "PG_QA_EXACT_SOURCE")
    from tools.postgresql_windows_stage_acl import grant_new_stage
    runner_temp = Path(os.environ["RUNNER_TEMP"]).resolve(strict=True)
    with tempfile.TemporaryDirectory(prefix="nova10-pg-native-", dir=runner_temp) as temp:
        base = Path(temp).resolve(strict=True)
        grant_new_stage(base, runner_temp)
        # Create the exact empty cluster workspace under the inherited direct
        # SID grant before starting the embedded interpreter; no global temp
        # staging under a different ACL.
        from tools.postgresql_windows_private_root import (create_private_directory,
            PrivateDirectory, private_root_lease)
        cluster=create_private_directory(base,"cluster-fixture")
        # Native ACL proof on a different empty, disposable probe. Existing
        # unprotected root is refused without modifying sentinel or ACL.
        unprotected=base/"unprotected-pg-test"
        unprotected.mkdir()
        sentinel=unprotected/"keep.txt"
        sentinel.write_bytes(b"preserve")
        try:
            with PrivateDirectory(unprotected):
                raise RuntimeError("PG_QA_ROOT_UNPROTECTED_ACCEPTED")
        except PortablePostgreSQLError as exc:
            require(str(exc) in {"PG_ROOT_OWNER","PG_ROOT_DACL_PROTECTED","PG_ROOT_DACL_EXACT"},
                    "PG_QA_ROOT_UNPROTECTED_REASON")
        require(sentinel.read_bytes()==b"preserve","PG_QA_ROOT_UNPROTECTED_MUTATION")
        protected_probe=create_private_directory(base,"cluster")
        with private_root_lease(protected_probe):
            try:
                with private_root_lease(protected_probe):
                    raise RuntimeError("PG_QA_ROOT_LEASE_ACCEPTED")
            except PortablePostgreSQLError as exc:
                require(str(exc)=="PG_ROOT_LEASE_BUSY","PG_QA_ROOT_LEASE_REASON")
            try:
                protected_probe.rename(base/"unexpected-pg-rename")
            except OSError:
                pass
            else:
                (base/"unexpected-pg-rename").rename(protected_probe)
                raise RuntimeError("PG_QA_ROOT_RENAME_ACCEPTED")
        require(protected_probe.is_dir(),"PG_QA_ROOT_RENAME_MUTATION")
        require(shutil.disk_usage(base).free >= 3 * 1024**3, "PG_QA_DISK")
        archive = base / "pg.zip"
        fetch(PG_URL, PG_SHA, ARCHIVE_SIZE, archive)
        app_root = base / "app-root"
        app_root.mkdir()
        installer = PortablePostgreSQLInstaller(app_root)
        installed = installer.prepare(archive=archive)
        require(installer.prepare() == installed and installed.inventory_sha256 == INVENTORY_SHA
                and installed.file_count == INVENTORY_COUNT, "PG_QA_RUNTIME_REUSE")
        binary = installed.binary_dir
        # Extra untracked bytes must be rejected; never silently replace the install.
        probe = installed.root / "untracked-probe.txt"
        probe.write_bytes(b"preserve")
        try:
            installer.prepare()
        except PortablePostgreSQLError:
            require(probe.read_bytes() == b"preserve", "PG_QA_RUNTIME_OVERWRITE")
        else:
            raise RuntimeError("PG_QA_RUNTIME_TAMPER_ACCEPTED")
        finally:
            probe.unlink()
        require(installer.verify() == installed, "PG_QA_RUNTIME_REVERIFY")
        sources = pinned_inputs(ROOT / "scripts/windows-qa-inputs.json")
        inputs = obtain_inputs({k: sources[k] for k in ("cpython", "tzdata", "PyYAML")}, base / "download")
        runtime = base / "python"
        extract_verified_zip(inputs["cpython"], runtime)
        site = runtime / "site-packages"
        driver = PortablePostgreSQLDriver(app_root)
        # Explicit isolated QA acquisition via the real app-local installer.
        wheel = driver.prepare(allow_download=True)
        require(driver.prepare()==wheel and wheel.stat().st_size==DRIVER_BYTES
                and digest(wheel)==DRIVER_SHA,"PG_QA_DRIVER_REUSE")
        original=wheel.read_bytes()
        damaged=original[:-1]+bytes([original[-1]^1])
        wheel.write_bytes(damaged)
        try:
            try:
                driver.prepare(allow_download=True)
            except PortablePostgreSQLError:
                require(wheel.read_bytes()==damaged,"PG_QA_DRIVER_TAMPER_MUTATION")
            else:
                raise RuntimeError("PG_QA_DRIVER_TAMPER_ACCEPTED")
        finally:
            wheel.write_bytes(original) # disposable QA corruption only
        require(driver.verify()==wheel,"PG_QA_DRIVER_REVERIFY")
        for key in ("tzdata", "PyYAML"):
            extract_verified_zip(inputs[key], site, wheel=True)
        # The hosted native OCR browser gate is required for this candidate.
        # No global site packages, profile environment or PATH modification.
        browser = Path(os.environ.get("NOVA10_OCR_BROWSER_QA", "")).resolve(strict=True)
        browser_sha = os.environ.get("NOVA10_OCR_BROWSER_SHA", "")
        browser_version = os.environ.get("NOVA10_OCR_BROWSER_VERSION", "")
        require(os.environ.get("NOVA10_OCR_QA_PACKAGE") and browser.is_file()
                and browser == (Path(os.environ["ProgramFiles"])/"Google/Chrome/Application/chrome.exe").resolve(strict=True)
                and re.fullmatch(r"[a-f0-9]{64}",browser_sha) and digest(browser)==browser_sha
                and re.fullmatch(r"\d+\.\d+\.\d+\.\d+",browser_version),
                "PG_OCR_BROWSER_PREFLIGHT")
        from tools.postgresql_ocr_browser_inputs import stage
        browser_site=stage(base,fetch)
        (runtime / "python314._pth").write_text("python314.zip\n.\nsite-packages\n" +
                                                str(ROOT) + "\n" + str(ROOT / "tools") + "\n"+str(browser_site)+"\n",
                                                encoding="utf-8")
        env = {k: v for k, v in os.environ.items() if not k.upper().startswith(("PG", "PYTHON"))}
        env.update(PATH=str(binary) + os.pathsep + str(Path(os.environ["SystemRoot"]) / "System32"),
                   PSYCOPG_IMPL="python", NOVA10_PG_FIXED_QA="synthetic-only",
                   NOVA10_PG_FIXTURE_ROOT=str(cluster), PYTHONUTF8="1")
        diagnostic = subprocess.run([str(runtime / "python.exe"), "-B", "-X", "utf8",
            "-m", "tools.postgresql_windows_loader_probe", str(binary)], env=env, cwd=base,
            capture_output=True, encoding="utf-8", timeout=90)
        require(diagnostic.returncode == 0, "PG_QA_LOADER_DIAGNOSTIC_FAILED")
        loader = json.loads(diagnostic.stdout)
        validate_loader_receipt(loader)
        print("PG_LOADER_DIAGNOSTIC " + json.dumps(loader, sort_keys=True), flush=True)
        # Fail before starting a known-inaccessible native stage. This is a
        # precondition, not a replacement for the full native acceptance.
        require(loader["restricted_read"]["status"]=="PASS","PG_QA_LOADER_RESTRICTED_ACCESS")
        # Diagnostics are not proof of the native fixture; retain the full gate.
        from tools.postgresql_windows_fixture_process import invoke_fixed_fixture, safe_last_phase, safe_phase_tail
        (base / "native-stdio").mkdir()
        code = invoke_fixed_fixture(base, ROOT, env)
        if code:
            error = base / "native-error.txt"
            codes = safe_child_codes("RuntimeError: " + error.read_text(encoding="ascii")) if error.is_file() else ("PG_QA_NATIVE_UNCLASSIFIED",)
            detail_path=base/"native-error-details.json"
            detail=None
            if detail_path.is_file():
                with detail_path.open("rb") as stream:
                    detail=read_fixture_failure_detail(stream.read(8193),ROOT)
            print("PG_NATIVE_FAILURE_DETAIL "+json.dumps({"exit_code":code & 0xFFFFFFFF,
                  "phase_tail":safe_phase_tail(base/"native-phase.txt"),"detail":detail},sort_keys=True),flush=True)
            raise RuntimeError("PG_QA_NATIVE_FAILED " + ",".join(codes) + " PHASE_" + safe_last_phase(base/"native-phase.txt")) from None
        require(safe_last_phase(base/"native-phase.txt") == "COMPLETE", "PG_QA_NATIVE_PHASE_INCOMPLETE")
        receipt = json.loads((base/"native-result.json").read_text(encoding="utf-8"))
        require(loader["initdb_version"]["status"] == "PASS" and all(
            v["status"] == "PASS" and v.get("origin") == "PASS"
            for v in loader["private_dlls"].values()), "PG_QA_LOADER_CUSTODY")
        require(receipt["windows_portable"] == "PASS" and receipt["fixture_only"] is True
                and loader["restricted_read"]["status"] == "PASS"
                and receipt["separate_pgdata_provision"]=="PASS" and receipt["native_same_cluster_restart"]=="PASS"
                and receipt["native_loopback_scram_only"]=="PASS"
                and receipt["native_bootstrap_vault_roundtrip"]=="PASS"
                and receipt["native_bootstrap_vault_negative"]=="PASS"
                and receipt["native_managed_job_lifecycle"]=="PASS"
                and receipt["native_managed_job_port_refusal"]=="PASS"
                and receipt["native_managed_job_abnormal_cleanup"]=="PASS"
                and receipt["native_managed_job_abort_port_state"] in {"FREE","TIME_WAIT_NOT_REUSABLE"}
                and receipt["native_refusal_probe_control"]=="PASS"
                and receipt["native_managed_job_held_root_leases"]=="PASS"
                and receipt["product_identity_schema_fixture"]=="PASS"
                and receipt["product_data_schema_fixture"]=="PASS"
                and receipt["product_workspace_host_fixture"]=="PASS"
                and receipt["product_workspace_host_restart"]=="PASS"
                and receipt["native_driver_load_from_wheel"]=="PASS"
                and receipt["native_fresh_init"]=="PASS"
                and receipt["native_fresh_init_refusal"]=="PASS"
                and receipt["native_fresh_database"]=="PASS"
                and receipt["native_fresh_database_refusal"]=="PASS"
                and receipt["native_setup_reopen"]=="PASS"
                and receipt["native_setup_enrollment"]=="PASS"
                and receipt["native_local_workspace"]=="PASS"
                and receipt["native_tray_owner_continuity_fixture"]=="PASS"
                and receipt["native_calendar_foreground_fixture"]=="PASS"
                and receipt["native_calendar_series_foreground_fixture"]=="PASS"
                and receipt["native_maintenance_foreground_fixture"]=="PASS"
                and receipt["native_product_role_vault_roundtrip"]=="PASS"
                and receipt["native_product_role_vault_negative"]=="PASS"
                and receipt["native_product_role_vault_restart"]=="PASS"
                and receipt["native_maintenance_role_restart_fixture"]=="PASS"
                and receipt["native_maintenance_scheduler_role_restart_fixture"]=="PASS"
                and receipt["native_maintenance_system_owner_restart_fixture"]=="PASS"
                and len(receipt["checks"]) == 8 and all(
                    v == "PASS" or isinstance(v, dict) and v.get("status") == "PASS"
                    for v in receipt["checks"].values()), "PG_QA_NATIVE_RECEIPT")
        preferences = receipt["checks"].get("workspace_preferences_parity", {})
        validate_preferences_receipt(preferences)
        require(digest(browser)==browser_sha,"PG_OCR_BROWSER_CHANGED")
        receipt["ocr_browser"]={"browser_sha256":browser_sha,"browser_version":browser_version,
                                "playwright_version":"1.62.0","native_qa_only":True}
        receipt.update(native_private_root_acl="PASS",native_private_root_negative="PASS",
                       native_private_root_lease="PASS",
                       source_commit=sha, source_tree=tree, archive_sha256=PG_SHA,
                       inventory_sha256=installed.inventory_sha256,
                       inventory_count=installed.file_count, portable_runtime_install="PASS", portable_runtime_reuse="PASS", portable_runtime_tamper_refused="PASS", driver_sha256=DRIVER_SHA,
                       portable_driver_install="PASS",portable_driver_reuse="PASS",
                       portable_driver_tamper_refused="PASS",loader_diagnostic=loader, qa_only=True,
                       native_user_identity="NOT_RUN", release_authorized=False,
                       native_process_custody="PASS", native_file_stdio="PASS")
        out = Path(os.environ["RUNNER_TEMP"]) / "nova10-postgresql-qa-receipt.json"
        with out.open("x", encoding="utf-8") as f:
            json.dump(receipt, f, ensure_ascii=False, indent=2)
        print("POSTGRESQL_WINDOWS_FIXED_QA_PASS")


if __name__ == "__main__":
    main()
