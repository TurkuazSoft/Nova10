# Dosya Yolu: REPO_ROOT/tools/test_postgresql_qa_diagnostics.py
# Amac: PostgreSQL native QA hata kaniti ve arindirma regresyonlari.
# Modul - Python Test | BURAK DEV STANDARD
import unittest
from tools.postgresql_qa_diagnostics import failure_codes, safe_child_codes

class PostgreSQLDiagnosticsTests(unittest.TestCase):
    def test_native_token_and_phase(self):
        codes = failure_codes("initdb", 1,
            'The files belonging to this database system will be owned by user "private".',
            'could not re-execute with restricted token: error code 1314\nC:\\private\\db SecretPassword', "show")
        self.assertEqual(codes, ("PG_QA_INITDB_FAIL", "PG_DIAG_EXIT_00000001",
                                 "PG_DIAG_PREFLIGHT_SHOW", "PG_DIAG_TOKEN",
                                 "PG_DIAG_PHASE_USER", "PG_DIAG_WINERR_1314"))

    def test_init_phase_and_dll_status(self):
        codes = failure_codes("initdb", -1073741515, "running bootstrap script ...",
                              "C:\\private\\model SecretPassword", "init")
        self.assertEqual(codes, ("PG_QA_INITDB_FAIL", "PG_DIAG_EXIT_C0000135",
                                 "PG_DIAG_DLL_NOT_FOUND", "PG_DIAG_FULL_INIT",
                                 "PG_DIAG_PHASE_BOOTSTRAP"))

    def test_safe_traceback(self):
        self.assertEqual(safe_child_codes('source "PG_QA_"\nRuntimeError: PG_QA_INITDB_FAIL,PG_DIAG_EXIT_00000001,PG_DIAG_TOKEN\n'),
                         ("PG_QA_INITDB_FAIL", "PG_DIAG_EXIT_00000001", "PG_DIAG_TOKEN"))
        self.assertEqual(safe_child_codes("private PG_QA_SECRET random"), ("PG_DIAG_UNCLASSIFIED",))
        self.assertEqual(safe_child_codes("RuntimeError: PG_QA_INITDB_FAIL,C:\\private"), ("PG_DIAG_UNCLASSIFIED",))
        self.assertEqual(safe_child_codes("RuntimeError: PG_QA_INITDB_FAIL,PG_DIAG_SECRET,PG_QA_SECRET"), ("PG_QA_INITDB_FAIL",))
        self.assertEqual(safe_child_codes("RuntimeError: PG_DRIVER_LIBPQ_ORIGIN"), ("PG_DRIVER_LIBPQ_ORIGIN",))
        self.assertEqual(safe_child_codes("RuntimeError: PG_QA_ASSERT_data"), ("PG_QA_ASSERT_data",))

    def test_maintenance_browser_stage_is_safe_exact(self):
        from tools.postgresql_maintenance_access_qa import _maintenance_stage
        for code in ("PG_MAINTENANCE_BROWSER_RESULT_REGION","PG_MAINTENANCE_NATIVE_FIXTURE","PG_MAINTENANCE_HTTP_FIXTURE"):
            with self.assertRaisesRegex(RuntimeError,"^"+code+"$"):
                with _maintenance_stage(code):raise AssertionError("private location")
            self.assertEqual(safe_child_codes("RuntimeError: "+code),(code,))
        self.assertEqual(safe_child_codes("RuntimeError: PG_MAINTENANCE_SECRET"),("PG_DIAG_UNCLASSIFIED",))

    def test_unclassified_fixed_fixture_has_bounded_source_chain_without_messages(self):
        import json
        from pathlib import Path
        from tools.postgresql_qa_diagnostics import fixture_failure_detail,read_fixture_failure_detail
        root=Path(__file__).resolve().parents[1]
        try:
            try:
                raise ValueError("secret D:\\private\\data and password")
            except ValueError:
                raise RuntimeError("PG_QA_CLEANUP") from None
        except RuntimeError as exc:
            detail=fixture_failure_detail(exc,root)
        encoded=json.dumps(detail,ensure_ascii=True).encode("ascii")
        self.assertNotIn(b"secret",encoded);self.assertNotIn(b"private",encoded)
        self.assertEqual([x["kind"] for x in detail["chain"]],["RuntimeError","ValueError"])
        self.assertEqual(detail["chain"][0]["codes"],["PG_QA_CLEANUP"])
        self.assertTrue(all(x["frames"] for x in detail["chain"]))
        self.assertTrue(all(f["source"]=="tools/test_postgresql_qa_diagnostics.py" and f["line"]>0
                            for x in detail["chain"] for f in x["frames"]))
        self.assertEqual(read_fixture_failure_detail(encoded,root),detail)
        for raw in (b"x"*8193,encoded.replace(b"RuntimeError",b"SecretType"),
                    encoded.replace(b"tools/test_postgresql_qa_diagnostics.py",b"../secret.py"),
                    encoded.replace(b"PG_QA_CLEANUP",b"PG_PRIVATE_CODE"),
                    encoded.replace(b'"schema":',b'"schema":"shadow","schema":'),
                    json.dumps({"schema":"nova10.pg-fixture-failure.v1","chain":[]}).encode()):
            self.assertIsNone(read_fixture_failure_detail(raw,root))

    def test_native_failure_phase_tail_retains_pre_cleanup_markers(self):
        from pathlib import Path
        from tempfile import TemporaryDirectory
        from tools.postgresql_windows_fixture_process import safe_phase_tail,safe_last_phase
        with TemporaryDirectory() as t:
            path=Path(t)/"phase.txt"
            path.write_text("OWNER_ADMISSION\nPRODUCT_IDENTITY\nPG_CTL_STOP\n",encoding="ascii")
            self.assertEqual(safe_phase_tail(path),["OWNER_ADMISSION","PRODUCT_IDENTITY","PG_CTL_STOP"])
            self.assertEqual(safe_last_phase(path),"PG_CTL_STOP")
            path.write_text("OWNER_ADMISSION\nSECRET_RAW_PATH\n",encoding="ascii")
            self.assertEqual(safe_phase_tail(path),[])

    def test_loader_receipt_allowlist(self):
        from copy import deepcopy
        from tools.verify_postgresql_windows_qa import BIN_DLLS, PINS, validate_loader_receipt
        from tools.postgresql_windows_loader_probe import SYSTEM_DLLS, DLL_PINS
        self.assertEqual(set(DLL_PINS), BIN_DLLS)
        entry = {"status": "PASS", "winerror": 0}
        receipt = {"schema": "nova10.pg-windows-loader.v1",
                    "initdb_version": {"status": "FAIL", "codes": list(failure_codes(
                        "initdb", -1073741515, "", "", "version"))},
                    "private_dlls": {n: {**entry, "origin": "PASS"} for n in BIN_DLLS},
                    "system_only_dlls": {n: dict(entry) for n in SYSTEM_DLLS},
                    "restricted_read": {"status": "PASS", "targets":
                        {n: dict(entry) for n in BIN_DLLS | set(PINS) | {"bin", "share", "cluster"}}}}
        validate_loader_receipt(receipt)
        for mutate in (
            lambda x: x["private_dlls"].update({"C:\\private.dll": entry}),
            lambda x: x["private_dlls"]["libpq.dll"].update({"path": "secret"}),
            lambda x: x["initdb_version"]["codes"].append("PG_DIAG_SECRET"),
            lambda x: x["restricted_read"]["targets"]["bin"].update({"winerror": "secret"}),
        ):
            changed = deepcopy(receipt)
            mutate(changed)
            with self.assertRaises(RuntimeError):
                validate_loader_receipt(changed)

    def test_fixed_loader_sibling_cluster_not_legacy_parent_offset(self):
        import tempfile
        from pathlib import Path
        from tools.postgresql_windows_loader_probe import fixed_loader_targets
        from tools.portable_postgresql import PortablePostgreSQLInstaller
        with tempfile.TemporaryDirectory() as t:
            base=Path(t).resolve()
            binary=PortablePostgreSQLInstaller(base/"app-root").install_dir/"pgsql"/"bin"
            binary.mkdir(parents=True)
            (binary.parent/"share").mkdir()
            cluster=base/"cluster-fixture";cluster.mkdir()
            targets=fixed_loader_targets(base,binary,cluster)
            self.assertEqual(targets["cluster"],cluster)
            self.assertEqual(targets["bin"],binary)
            old=binary.parents[2]/"cluster-fixture";old.mkdir()
            with self.assertRaisesRegex(RuntimeError,"PG_QA_LOADER_SCOPE"):
                fixed_loader_targets(base,binary,old)
            with self.assertRaisesRegex(RuntimeError,"PG_QA_LOADER_SCOPE"):
                fixed_loader_targets(base,base/"wrong"/"bin",cluster)

    def test_acl_grant_only_owned_empty_root(self):
        import tempfile
        from pathlib import Path
        from tools.postgresql_windows_stage_acl import stage_grant_args
        with tempfile.TemporaryDirectory() as t:
            parent = Path(t).resolve()
            base = parent / "nova10-pg-native-private"
            base.mkdir()
            sid = "S-1-5-21-1-2-3-1001"
            self.assertEqual(stage_grant_args(base, parent, sid, parent)[2:],
                             ["/grant:r", "*" + sid + ":(OI)(CI)F"])
            for bad in ("S-1-5-32-544", "Everyone", "S-1-1-0"):
                with self.assertRaises(RuntimeError):
                    stage_grant_args(base, parent, bad, parent)
            with self.assertRaises(RuntimeError):
                stage_grant_args(parent, parent, sid, parent)
            (base / "existing").write_text("never modify existing data")
            with self.assertRaises(RuntimeError):
                stage_grant_args(base, parent, sid, parent)

    def test_owned_fixture_phase_and_scope(self):
        from pathlib import Path
        import tempfile
        from tools.postgresql_windows_fixture_process import safe_last_phase, fixture_argv,FIXTURE_TIMEOUT_MS
        with tempfile.TemporaryDirectory() as t:
            base=Path(t).resolve()
            marker=base/"native-phase.txt"
            marker.write_text("INITDB_SHOW\nPG_CTL_START\n",encoding="ascii")
            self.assertEqual(safe_last_phase(marker),"PG_CTL_START")
            self.assertEqual(FIXTURE_TIMEOUT_MS,360000)
            marker.write_text("OWNER_ADMISSION\nPRODUCT_IDENTITY\nMAINTENANCE_ADVICE_BROWSER\n",encoding="ascii")
            self.assertEqual(safe_last_phase(marker),"MAINTENANCE_ADVICE_BROWSER")
            marker.write_text("INITDB_SHOW\nprivate SQL\n",encoding="ascii")
            self.assertEqual(safe_last_phase(marker),"UNKNOWN")
            self.assertEqual(safe_child_codes("RuntimeError: PG_QA_COMMAND_TIMEOUT_PG_CTL_START"),
                             ("PG_QA_COMMAND_TIMEOUT_PG_CTL_START",))
            with self.assertRaises(RuntimeError):
                fixture_argv(base,base)
            (base/"python").mkdir()
            (base/"python/python.exe").touch()
            from tools import portable_postgresql as pg
            from unittest.mock import patch
            import hashlib,json
            (base/"app-root").mkdir()
            installer=pg.PortablePostgreSQLInstaller(base/"app-root")
            (installer.install_dir/"pgsql/bin").mkdir(parents=True)
            (installer.install_dir/"pgsql/share").mkdir()
            payload=installer.install_dir/"pgsql/share/fixture"
            payload.write_bytes(b"fixed")
            inventory={"pgsql/share/fixture":hashlib.sha256(b"fixed").hexdigest()}
            pin=pg.inventory_digest(inventory)
            (installer.install_dir/pg.MARKER).write_text(json.dumps({
                "version":pg.VERSION,"archive_sha256":pg.PG_SHA,"inventory_sha256":pin,"count":1
            }),encoding="utf-8")
            (base/"tools").mkdir()
            (base/"tools/postgresql_windows_fixture_entry.py").touch()
            with self.assertRaises(RuntimeError):
                fixture_argv(base,base)
            with patch.multiple(pg,INVENTORY_COUNT=1,INVENTORY_SHA=pin,PINS={},BIN_DLLS=set(),NOTICES=set()):
                argv=fixture_argv(base,base)
            self.assertIn(str(installer.install_dir/"pgsql/bin"),argv)
            self.assertEqual(argv[:5],[str(base/"python/python.exe"),"-B","-X","utf8","-m"])
            self.assertIn("--windows-portable-fixture",argv)
            self.assertIn("--preferences-parity",argv)

    @unittest.skipUnless(__import__("os").name=="posix","POSIX synthetic inherited file regression")
    def test_file_capture_returns_without_descendant_eof(self):
        import os,sys,tempfile,time
        from pathlib import Path
        from tools.postgresql_windows_fixture_process import _file_backed_call
        # A synthetic child retains inherited file stdout. Direct parent exit
        # should return while child is still running, not wait for pipe EOF.
        with tempfile.TemporaryDirectory() as t:
            marker=Path(t)/"done"
            code=("import subprocess,sys;"
                  "subprocess.Popen([sys.executable,'-c',"
                  "'import time,pathlib,sys; time.sleep(1.5); pathlib.Path(sys.argv[1]).write_text(\"done\")',"
                  "sys.argv[1]]); print('ready')")
            result=_file_backed_call([sys.executable,"-c",code,str(marker)],None,os.environ,t,5)
            self.assertEqual(result.returncode,0)
            self.assertEqual(result.stdout.strip(),"ready")
            self.assertFalse(marker.exists())
            deadline=time.monotonic()+5
            while not marker.exists() and time.monotonic()<deadline:
                time.sleep(.05)
            self.assertTrue(marker.exists())

    def test_file_capture_matches_subprocess_text_mode_newlines(self):
        import os, subprocess, sys, tempfile
        from tools.postgresql_windows_fixture_process import _file_backed_call
        # Fixed synthetic psql-style rows. Windows CRT emits CRLF to text
        # stdout; old subprocess.run(encoding=...) normalizes it.
        raw="A: Türkçe OEM 9807289880\r\n0\r\nB: separate fixture\r\n0\r\n".encode("utf-8")
        err=b"ERROR:  42501: fixture\r\n"
        script=f"import sys;sys.stdout.buffer.write({raw!r});sys.stderr.buffer.write({err!r})"
        argv=[sys.executable,"-c",script]
        old=subprocess.run(argv,capture_output=True,encoding="utf-8",check=True)
        with tempfile.TemporaryDirectory() as t:
            observed=_file_backed_call(argv,None,os.environ,t,5)
        self.assertEqual(observed.stdout,old.stdout)
        self.assertEqual(observed.stderr,old.stderr)
        self.assertEqual(observed.stdout.strip(),"A: Türkçe OEM 9807289880\n0\nB: separate fixture\n0")
        self.assertEqual(safe_child_codes("RuntimeError: PG_QA_SCOPE_RESET"),("PG_QA_SCOPE_RESET",))
        # Serialized data must not be altered by normalizing transport lines.
        from tools.postgresql_windows_fixture_process import _decode_text_stream
        import json
        source={"body":"A\r\nB\rC"}
        wire=(json.dumps(source)+"\r\n").encode()
        self.assertEqual(json.loads(_decode_text_stream(wire)),source)

    def test_http_candidate_exact_route_scope(self):
        from tools.postgresql_workspace_http_qa import route_mode
        key="a"*32
        project="/api/projects/"+key
        conv="/api/conversations/"+key
        task="/api/tasks/"+key
        template="/api/prompt-templates/"+key
        notes,files=project+"/notes",project+"/files"
        note,file=notes+"/"+key,files+"/"+key
        reads=[("GET",path) for path in ("/api/settings","/api/projects","/api/conversations",
                 "/api/tasks","/api/prompt-templates",conv,conv+"/export",task,task+"/export",
                 notes,note,files,file)]+[("POST","/api/conversations/search")]
        writes=[("PATCH",path) for path in ("/api/settings",project,conv,template,note)]
        writes += [("POST",path) for path in ("/api/projects","/api/projects/delete","/api/conversations",
                   "/api/conversations/delete","/api/conversations/continue","/api/prompt-templates",
                   template+"/delete",notes,note+"/delete",files,file+"/delete")]
        self.assertEqual(len(set(reads+writes)),30)
        for method,path in reads:
            self.assertIs(route_mode(method,path),False)
        for method,path in writes:
            self.assertIs(route_mode(method,path),True)
        for method,path in (("POST","/api/settings"),("GET","/api/projects/delete"),
                            ("GET",project),("PATCH","/api/projects/"+"a"*31),("PATCH",project+"/"),
                            ("GET",note+"/delete"),("PATCH",file),("GET",template),("GET","/api/tasks/native"),
                            ("POST",task),("GET","/api/chat"),("POST","/api/chat"),
                            ("POST","/api/workspace/backup/restore"),("POST","/api/research/search"),
                            ("GET","/api/settings?owner=foreign"),("DELETE","/api/projects")):
            self.assertIsNone(route_mode(method,path))

    def test_http_backup_exact_inspection_error(self):
        import json
        from unittest.mock import Mock
        from tools.postgresql_workspace_http_qa import BackupHttpCandidate
        from repositories.workspace_repository import WorkspaceConflict
        from services.web_workspace_session import WorkspaceSession
        class DriverError(Exception):
            pass
        restore=Mock()
        restore.apply.side_effect=WorkspaceConflict("BACKUP_INSPECTION_REQUIRED")
        c=BackupHttpCandidate(WorkspaceSession(),Mock(),DriverError,Mock(),restore)
        response=c._dispatch_workspace_data("POST","/api/workspace/backup/restore",
            {"Content-Type":"application/json"},b"{}",None)
        self.assertEqual(response.status,409)
        self.assertEqual(json.loads(response.body),{"ok":False,"error":"BACKUP_INSPECTION_REQUIRED"})
        restore.apply.assert_called_once_with(None,None,b"{}",None,confirm=True)

    def test_closed_vocabulary_winsock_status_only(self):
        self.assertEqual(safe_child_codes(
            "RuntimeError: PG_QA_JOB_ABORT_CONNECT_ERROR,PG_DIAG_WSA_10013"),
            ("PG_QA_JOB_ABORT_CONNECT_ERROR","PG_DIAG_WSA_10013"))
        self.assertEqual(safe_child_codes(
            "RuntimeError: PG_QA_JOB_ABORT_CONNECT_ERROR,PG_DIAG_WSA_54321"),
            ("PG_QA_JOB_ABORT_CONNECT_ERROR",))

    def test_reject_non_fixed_command(self):
        with self.assertRaises(ValueError):
            failure_codes("arbitrary", 1, "", "")

if __name__ == "__main__":
    unittest.main()
