# Dosya Yolu: REPO_ROOT/tools/verify_postgresql_windows_qa.py
# Amac: Sabit Windows portable PostgreSQL sentetik QA; urun kurulumu degil.
# Modul - Python QA | BURAK DEV STANDARD
"""Extract verified official inputs into a disposable CI fixture only."""
import hashlib
import json
import os
from pathlib import Path
import platform
import shutil
import stat
import subprocess
import tempfile
import urllib.request
import zipfile

from tools.postgresql_qa_diagnostics import safe_child_codes
from tools.windows_qa_package import clean_relative, plain, pinned_inputs, obtain_inputs, extract_verified_zip

ROOT = Path(__file__).resolve().parents[1]
PG_URL = "https://get.enterprisedb.com/postgresql/postgresql-17.12-4-windows-x64-binaries.zip"
PG_SHA = "a8cc32b7b87f849fe02f53a07a08f5f3fea1941bd607d347f1454e0502806a08"
DRIVER_URL = "https://files.pythonhosted.org/packages/fb/b2/6d06a808607fd17bd53f2ea5af1f743b59ec798b3619d4fec29e6804f826/psycopg-3.3.11-py3-none-any.whl"
DRIVER_SHA = "df7bcaeacddfe33dd05bf8d83b1ea575af3a1f79346f6a675f5f78d32eccc94e"
PINS = {
    "initdb.exe": "b38ead7c99f2a118f7b3cc8476fef6ffb8036701f23172194703659470d7f4de",
    "libpq.dll": "a443a5e6fea650de4640de3afb0aa4d167304c9ea87de40cefc274aad4e9e39b",
    "pg_ctl.exe": "8e0765a8c6261363febec1e8223b2459681b4f195c8980e6ce1417b7171d39c1",
    "pg_dump.exe": "44af4a2db82ef381524990da57d9fd34e680c5f71e28a3836076aac8a5f8529a",
    "pg_restore.exe": "b0fae58ca028bf4e291b7708e5ab8144f1fc2c75154e5eaf0b025c1dab8785e3",
    "postgres.exe": "5add888b6226f47f8d9f33993eb85dc1131844fc8acd0ffb261d4a5482dc472c",
    "psql.exe": "7c3c515e018de705626393b5cf26d9b0687226f4f7d0fc830e5a8661a4a3084d",
}
# Static PE closure of the seven pinned bin inputs (system/CRT DLLs are OS-owned).
BIN_DLLS = {"icudt67.dll", "icuin67.dll", "icuuc67.dll", "libcrypto-3-x64.dll",
            "libiconv-2.dll", "libintl-9.dll", "liblz4.dll", "libpq.dll",
            "libssl-3-x64.dll", "libxml2.dll", "libzstd.dll", "zlib1.dll"}
NOTICES = {"server_license.txt", "commandlinetools_3rd_party_licenses.txt"}


def require(ok, code):
    if not ok:
        raise RuntimeError(code)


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


def wanted(name):
    parts = name.split("/")
    if len(parts) < 2 or parts[0] != "pgsql":
        return False
    if len(parts) == 2:
        return parts[1] in NOTICES
    if parts[1] == "bin":
        return len(parts) == 3 and (parts[2] in PINS or parts[2] in BIN_DLLS)
    # Retain server extension and locale files; not pgAdmin/StackBuilder.
    return parts[1] == "share" or (parts[1] == "lib" and parts[-1].lower().endswith(".dll"))


def extract_pg(archive, dest):
    require(digest(archive) == PG_SHA and archive.stat().st_size == 386261230, "PG_QA_ARCHIVE_PIN")
    dest.mkdir()
    seen = set()
    spellings = {}
    inventory = {}
    with zipfile.ZipFile(archive) as z:
        infos = z.infolist()
        require(len(infos) == 22222 and sum(i.file_size for i in infos) == 1007679298
                and z.testzip() is None, "PG_QA_ARCHIVE_INTEGRITY")
        for info in infos:
            if info.is_dir() or not wanted(info.filename):
                continue
            relative = clean_relative(info.filename)
            name = relative.as_posix()
            require(name.casefold() not in seen, "PG_QA_DUPLICATE")
            seen.add(name.casefold())
            require(stat.S_IFMT(info.external_attr >> 16) in (0, stat.S_IFREG)
                    and not info.flag_bits & 1 and info.file_size <= 128 * 1024 * 1024,
                    "PG_QA_SPECIAL_FILE")
            for parent in (relative, *relative.parents):
                part = parent.as_posix()
                require(spellings.setdefault(part.casefold(), part) == part, "PG_QA_CASE_COLLISION")
            target = dest.joinpath(*relative.parts)
            target.parent.mkdir(parents=True, exist_ok=True)
            require(target.parent.resolve() == target.parent and plain(target.parent), "PG_QA_REDIRECT")
            with z.open(info) as src, target.open("xb") as out:
                shutil.copyfileobj(src, out)
            require(target.stat().st_size == info.file_size, "PG_QA_LENGTH")
            inventory[name] = digest(target)
    require(all(inventory.get("pgsql/bin/" + key) == value for key, value in PINS.items()),
            "PG_QA_BINARY_PIN")
    require(all("pgsql/bin/" + x in inventory for x in BIN_DLLS), "PG_QA_DLL_CLOSURE")
    require(all("pgsql/" + x in inventory for x in NOTICES), "PG_QA_NOTICES")
    return inventory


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
        cluster = base / "cluster-fixture"
        cluster.mkdir()
        require(shutil.disk_usage(base).free >= 3 * 1024**3, "PG_QA_DISK")
        archive = base / "pg.zip"
        fetch(PG_URL, PG_SHA, 386261230, archive)
        inventory = extract_pg(archive, base / "server")
        pg = base / "server" / "pgsql"
        binary = pg / "bin"
        sources = pinned_inputs(ROOT / "scripts/windows-qa-inputs.json")
        inputs = obtain_inputs({k: sources[k] for k in ("cpython", "tzdata", "PyYAML")}, base / "download")
        runtime = base / "python"
        extract_verified_zip(inputs["cpython"], runtime)
        site = runtime / "site-packages"
        wheel = base / "psycopg.whl"
        fetch(DRIVER_URL, DRIVER_SHA, 229589, wheel)
        extract_verified_zip(wheel, site, wheel=True)
        for key in ("tzdata", "PyYAML"):
            extract_verified_zip(inputs[key], site, wheel=True)
        # No global site packages, profile environment or PATH modification.
        (runtime / "python314._pth").write_text("python314.zip\n.\nsite-packages\n" +
                                                str(ROOT) + "\n" + str(ROOT / "tools") + "\n",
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
        # Diagnostics are not proof of the native fixture; retain the full gate.
        from tools.postgresql_windows_fixture_process import invoke_fixed_fixture, safe_last_phase
        (base / "native-stdio").mkdir()
        code = invoke_fixed_fixture(base, ROOT, env)
        if code:
            error = base / "native-error.txt"
            codes = safe_child_codes("RuntimeError: " + error.read_text(encoding="ascii")) if error.is_file() else ("PG_QA_NATIVE_UNCLASSIFIED",)
            raise RuntimeError("PG_QA_NATIVE_FAILED " + ",".join(codes) + " PHASE_" + safe_last_phase(base/"native-phase.txt")) from None
        require(safe_last_phase(base/"native-phase.txt") == "COMPLETE", "PG_QA_NATIVE_PHASE_INCOMPLETE")
        receipt = json.loads((base/"native-result.json").read_text(encoding="utf-8"))
        require(loader["initdb_version"]["status"] == "PASS" and all(
            v["status"] == "PASS" and v.get("origin") == "PASS"
            for v in loader["private_dlls"].values()), "PG_QA_LOADER_CUSTODY")
        require(receipt["windows_portable"] == "PASS" and receipt["fixture_only"] is True
                and loader["restricted_read"]["status"] == "PASS"
                and len(receipt["checks"]) == 8 and all(
                    v == "PASS" or isinstance(v, dict) and v.get("status") == "PASS"
                    for v in receipt["checks"].values()), "PG_QA_NATIVE_RECEIPT")
        preferences = receipt["checks"].get("workspace_preferences_parity", {})
        require(preferences == {"http_preferences_parity":"PASS","http_preferences_scope":"PASS",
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
                "knowledge_http_storage_failure":"PASS"}, "PG_QA_PREFERENCES_RECEIPT")
        receipt.update(source_commit=sha, source_tree=tree, archive_sha256=PG_SHA,
                       inventory_sha256=hashlib.sha256(json.dumps(inventory, sort_keys=True).encode()).hexdigest(),
                       inventory_count=len(inventory), driver_sha256=DRIVER_SHA, loader_diagnostic=loader, qa_only=True,
                       native_user_identity="NOT_RUN", release_authorized=False,
                       native_process_custody="PASS", native_file_stdio="PASS")
        out = Path(os.environ["RUNNER_TEMP"]) / "nova10-postgresql-qa-receipt.json"
        with out.open("x", encoding="utf-8") as f:
            json.dump(receipt, f, ensure_ascii=False, indent=2)
        print("POSTGRESQL_WINDOWS_FIXED_QA_PASS")


if __name__ == "__main__":
    main()
