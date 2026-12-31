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

    def test_reject_non_fixed_command(self):
        with self.assertRaises(ValueError):
            failure_codes("arbitrary", 1, "", "")

if __name__ == "__main__":
    unittest.main()
