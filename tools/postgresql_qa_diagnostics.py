# Dosya Yolu: REPO_ROOT/tools/postgresql_qa_diagnostics.py
# Amac: Sabit PostgreSQL fixture hatalarini gizli veri cikarmadan siniflandir.
# Modul - Python QA | BURAK DEV STANDARD
"""Closed vocabulary for synthetic native subprocess diagnostics.

Never return subprocess text, paths, SQL, passwords, user names or arbitrary
numbers other than the actual subprocess exit code.
"""
import re

# Phrases derived from PG17 initdb/restricted_token.c and fixed OS errors.
FAILURE_PATTERNS = {
    "TOKEN": r"could not (?:re-execute with|create|open process) (?:restricted )?token|could not allocate sids|could not start process for command",
    "PERMISSION": r"permission denied|access is denied|access denied|could not change permissions|cannot be run as root|administrative privileges",
    "BINARY": r"program .* is needed by .* but was not found|was not the same version|not recognized as an internal or external command",
    "INPUT": r"corrupted installation|input file location must be an absolute path|does not belong to postgresql|file .* does not exist|not a regular file",
    "LOCALE": r"invalid locale|encoding mismatch|not a valid server encoding|requires unsupported encoding|could not find suitable encoding|locale .* requires encoding",
    "PASSWORD_FILE": r"could not read password|password file .* is empty|must specify a password",
    "AUTH_METHOD": r"invalid authentication method",
    "DLL": r"could not load library|specified module could not be found|entry point .* could not be located|missing dll",
    "SHARED_MEMORY": r"could not (?:create|attach to|map) .*shared memory|no suitable shared memory|could not select.*configuration",
    "PROCESS": r"could not execute command|child process exited|subprocess .* failed|could not get exit code",
    "DISK": r"no space left on device|disk full|not enough space",
    "LISTEN": r"could not bind|address already in use|could not create any tcp/ip sockets",
    "FILE_IO": r"could not (?:create|open|write|access|close) (?:directory|file)",
}
PHASES = {
    "USER": "the files belonging to this database system",
    "LOCALE": "the database cluster will be initialized",
    "DIRECTORY": "creating subdirectories",
    "SHMEM": "selecting dynamic shared memory implementation",
    "CONNECTIONS": "selecting default max_connections",
    "BUFFERS": "selecting default shared_buffers",
    "TIMEZONE": "selecting default time zone",
    "CONFIG": "creating configuration files",
    "BOOTSTRAP": "running bootstrap script",
    "POST_BOOTSTRAP": "performing post-bootstrap initialization",
    "SYNC": "syncing data to disk",
}
EXIT_CLASSES = {
    0xC0000135: "DLL_NOT_FOUND",
    0xC0000139: "DLL_ENTRY_POINT",
    0xC000007B: "INVALID_IMAGE",
    0xC0000022: "ACCESS_DENIED",
    0xC0000005: "ACCESS_VIOLATION",
}
COMMANDS = {"postgres", "initdb", "pg_ctl", "psql", "pg_dump", "pg_restore"}
QA_CODES = frozenset((
    "PG_PREF_A_PRESERVED PG_PREF_B_ATTACHMENT PG_PREF_B_DEFAULT PG_PREF_B_EMPTY PG_PREF_B_ISOLATED "
    "PG_PREF_B_LOCKED PG_PREF_B_SAME_ID PG_PREF_CREATE PG_PREF_DEFAULT PG_PREF_DELETE_A "
    "PG_PREF_DELETE_B_LIST PG_PREF_DELETE_B_PRESERVE PG_PREF_DELETE_COUNT PG_PREF_DELETE_DETACH PG_PREF_DELETE_NOT_BLOCKED "
    "PG_PREF_DELETE_REASON PG_PREF_DELETE_ROLLBACK PG_PREF_DELETE_ROLLBACK_PROJECT PG_PREF_DELETE_SQLITE_DETACH PG_PREF_FILL "
    "PG_PREF_LIMIT PG_PREF_LOCK_MISSING PG_PREF_NEGATIVE PG_PREF_ORDER PG_PREF_PATCH "
    "PG_PREF_PROJECT_ROLLBACK PG_PREF_REVOKE_ROLLBACK PG_PREF_ROLE PG_PREF_SETTINGS PG_PREF_SETTINGS_ROLLBACK "
    "PG_PREF_UNSCOPED PG_CONV_A_LIST PG_CONV_B_LIST PG_CONV_CREATE PG_CONV_SAME_ID PG_CONV_PATCH "
    "PG_CONV_ORIGIN_RESET PG_CONV_ROLLBACK PG_CONV_FILL PG_CONV_LIMIT PG_CONV_UNSCOPED PG_CONV_B_PRESERVED "
    "PG_HISTORY_EMPTY PG_HISTORY_BOUNDARY PG_HISTORY_PARITY PG_HISTORY_B PG_HISTORY_REVOKE PG_HISTORY_UNSCOPED "
    "PG_JOB_RESERVE PG_JOB_REPLAY PG_JOB_READ PG_JOB_OWNER PG_JOB_REVOKE PG_JOB_FAIL PG_JOB_TERMINAL PG_FINISH_PARITY PG_FINISH_ATOMIC PG_FINISH_REVOKE PG_FINISH_IDS PG_FINISH_REPLAY PG_FINISH_OWNER PG_RECOVER_OWNER PG_RECOVER_REVOKE PG_RECOVER_PARITY PG_CHAT_DELETE_REVOKE PG_CHAT_DELETE_CASCADE PG_CHAT_DELETE_OWNER PG_CHAT_DELETE_LINEAGE PG_CHAT_DELETE_PARITY PG_NOTE_PARITY PG_NOTE_REVOKE PG_NOTE_OWNER PG_NOTE_LIMIT PG_FILE_PARITY PG_FILE_REVOKE PG_FILE_OWNER PG_FILE_LIMIT PG_ATTACH_PARITY PG_ATTACH_SCOPE PG_ATTACH_EXCERPT PG_ATTACH_REPLAY PG_ATTACH_METADATA PG_TEMPLATE_PARITY PG_TEMPLATE_ORDER PG_TEMPLATE_OWNER PG_TEMPLATE_REVOKE PG_TEMPLATE_LIMIT PG_FIXTURE_CREATE PG_FIXTURE_RECEIPT PG_FIXTURE_HISTORY PG_FIXTURE_ROLLBACK PG_FIXTURE_UNSCOPED PG_FIXTURE_OWNER PG_WORK_PARITY PG_WORK_LIST PG_WORK_READ PG_WORK_OWNER PG_WORK_LIMIT PG_WORK_ORDER PG_WORK_CASCADE PG_SEARCH_PARITY PG_SEARCH_OWNER PG_SEARCH_LIMIT PG_SEARCH_SCOPE PG_SEARCH_FIXTURE PG_SEARCH_LITERAL PG_SEARCH_EXCERPT PG_SEARCH_REVOKE PG_FORK_PLAN PG_FORK_WINDOW PG_FORK_READONLY PG_FORK_LIMIT PG_FORK_WRITE PG_FORK_CHAIN PG_FORK_SQL_BOUNDARY PG_SUMMARY_PARITY PG_SUMMARY_ROLLBACK PG_SUMMARY_HISTORY PG_HTTP_LOGIN PG_HTTP_PARITY PG_HTTP_SCOPE PG_HTTP_ROLLBACK PG_HTTP_RESOURCE_SCOPE PG_HTTP_RESOURCE_ROLLBACK PG_HTTP_HISTORY_PARITY PG_HTTP_HISTORY_SCOPE PG_HTTP_HISTORY_ROLLBACK PG_HTTP_BACKUP_PARITY PG_HTTP_BACKUP_SCOPE PG_HTTP_BACKUP_ROLLBACK PG_DATA_PORT_CONTRACT PG_DATA_PORT_SCOPE PG_DATA_PORT_SERVICE PG_DATA_PORT_COVERAGE PG_JOB_PORT_PARITY PG_JOB_PORT_REPLAY PG_JOB_PORT_FENCE PG_JOB_PORT_ROLLBACK PG_BACKUP_EXPORT_EXACT PG_BACKUP_EXPORT_ORDER PG_BACKUP_EXPORT_SCOPE PG_BACKUP_SQLITE_RESTORE PG_BACKUP_REVOKE PG_BACKUP_BUSY PG_BACKUP_INSPECT_PARITY PG_BACKUP_INSPECT_SCOPE PG_BACKUP_INSPECT_DIGEST PG_BACKUP_INSPECT_READ_ONLY PG_BACKUP_INSPECT_BUSY PG_BACKUP_RESTORE_ROLE PG_BACKUP_RESTORE_ROLLBACK PG_BACKUP_RESTORE_EXACT PG_BACKUP_RESTORE_SCOPE PG_BACKUP_RESTORE_INJECTED PG_OWNER_PREF_BIND PG_PREF_ADMISSION_REQUIRED "
    "PG_DRIVER_AB PG_DRIVER_BODY PG_DRIVER_BUSY PG_DRIVER_CLOSED PG_DRIVER_CROSS_FK "
    "PG_DRIVER_CROSS_UPDATE PG_DRIVER_DEFAULT_DENY PG_DRIVER_ID PG_DRIVER_LIBPQ_HASH "
    "PG_DRIVER_LIBPQ_ORIGIN PG_DRIVER_PARAMETER PG_DRIVER_PIN PG_DRIVER_POISON_ACCEPTED "
    "PG_DRIVER_POISON_ERROR PG_DRIVER_POISON_NOT_CLOSED PG_DRIVER_PRIVATE_LIB_REQUIRED "
    "PG_DRIVER_REUSE_AFTER_FAILURE PG_DRIVER_REVOKE PG_DRIVER_ROLLBACK_REVOKE PG_DRIVER_STALE_CONTEXT "
    "PG_DRIVER_UNBOUND PG_OWNER_ADMISSION_ACCEPTED PG_OWNER_BIND_A PG_OWNER_BIND_B PG_OWNER_DENIED "
    "PG_OWNER_DRIVER_REQUIRED PG_OWNER_FINAL_OBSERVATION_NOT_TESTED PG_OWNER_FINAL_OBSERVATION_ROLLBACK "
    "PG_OWNER_FORMAT PG_OWNER_LOGOUT PG_OWNER_MUTATION_NOT_LOCKED PG_OWNER_PERSISTENCE PG_OWNER_REENROLL "
    "PG_OWNER_REPAIR_A PG_OWNER_RESTORE_FIXTURE PG_OWNER_REVOKED PG_OWNER_ROLE_ESCALATION "
    "PG_OWNER_UNSCOPED PG_OWNER_WRITE PG_QA_ASSERT_BOOTSTRAP PG_QA_ASSERT_DATA PG_QA_ASSERT_SYSTEM "
    "PG_QA_ASSERT_bootstrap PG_QA_ASSERT_data PG_QA_ASSERT_system PG_QA_ATOMIC_ROLLBACK PG_QA_CITATION "
    "PG_QA_CLEANUP PG_QA_CLUSTER_SCOPE PG_QA_DUPLICATE PG_QA_EXACT_IMPORT PG_QA_EXPECTED_23503 PG_QA_EXPECTED_23505 "
    "PG_QA_EXPECTED_23514 PG_QA_EXPECTED_42501 PG_QA_EXPORT PG_QA_EXPORT_B PG_QA_IMPORT_PREVIEW_CHANGED "
    "PG_QA_IMPORT_VALIDATION PG_QA_INITDB_FAIL PG_QA_PG_CTL_FAIL PG_QA_PG_DUMP_FAIL PG_QA_PG_RESTORE_FAIL "
    "PG_QA_POSTGRES_FAIL PG_QA_PREVIEW_CHANGED_ACCEPTED PG_QA_PREVIEW_ERROR PG_QA_PREVIEW_MUTATED "
    "PG_QA_PREVIEW_READONLY PG_QA_PSQL_FAIL PG_QA_REBIND PG_QA_RESTORE PG_QA_ROOTLESS_LINUX_REQUIRED "
    "PG_QA_COMMAND_OUTPUT_LIMIT PG_QA_PHASE PG_QA_NATIVE_UNCLASSIFIED "
    "PG_QA_COMMAND_TIMEOUT_POSTGRES_VERSION PG_QA_COMMAND_TIMEOUT_INITDB_SHOW PG_QA_COMMAND_TIMEOUT_INITDB_INIT "
    "PG_QA_COMMAND_TIMEOUT_PG_CTL_START PG_QA_COMMAND_TIMEOUT_PG_CTL_STOP PG_QA_COMMAND_TIMEOUT_PSQL "
    "PG_QA_COMMAND_TIMEOUT_PG_DUMP PG_QA_COMMAND_TIMEOUT_PG_RESTORE "
    "PG_QA_SCOPE_EMPTY PG_QA_SCOPE_RESET PG_QA_SCHEMA PG_QA_SHOW_WROTE_DATA PG_QA_WINDOWS_FIXTURE_REQUIRED PG_STAGE_CHANGED_ACCEPTED "
    "PG_STAGE_CHANGED_ERROR PG_STAGE_CONNECTION_REOPEN PG_STAGE_COUNT PG_STAGE_CROSS_OWNER_FK_ACCEPTED "
    "PG_STAGE_DRIVER_REQUIRED PG_STAGE_EXACT PG_STAGE_ISOLATION PG_STAGE_LATE_FAILURE_NOT_OBSERVED "
    "PG_STAGE_NOT_EMPTY PG_STAGE_OWNER_B_LEAK PG_STAGE_PARTIAL_WRITE PG_STAGE_PREVIEW_CHANGED "
    "PG_STAGE_REOPEN_A PG_STAGE_REPEAT_ACCEPTED PG_STAGE_REPEAT_ERROR PG_STAGE_RESTORE_SHA "
    "PG_STAGE_RESTORE_UNSCOPED PG_STAGE_ROW_LIMIT PG_STAGE_SCHEMA_DRIFT PG_STAGE_SOURCE_CHANGED "
    "PG_STAGE_SQLITE_ROUNDTRIP PG_STAGE_STALE PG_STAGE_SYSTEM_READ_ACCEPTED PG_STAGE_TABLE "
    "PG_STAGE_UNSCOPED PG_STAGE_UNSCOPED_AFTER "
).split())


def failure_codes(command, returncode, stdout, stderr, phase=None):
    if command not in COMMANDS or type(returncode) is not int:
        raise ValueError("PG_QA_DIAGNOSTIC_INPUT")
    # Output size bounded; match only fixed phrases, never copy the text.
    text = (stdout[-65536:] + "\n" + stderr[-65536:]).lower()
    code = returncode & 0xFFFFFFFF
    out = [f"PG_QA_{command.upper()}_FAIL", f"PG_DIAG_EXIT_{code:08X}"]
    if code in EXIT_CLASSES:
        out.append("PG_DIAG_" + EXIT_CLASSES[code])
    if phase == "version":
        out.append("PG_DIAG_PREFLIGHT_VERSION")
    elif phase == "show":
        out.append("PG_DIAG_PREFLIGHT_SHOW")
    elif phase == "init":
        out.append("PG_DIAG_FULL_INIT")
    out.extend("PG_DIAG_" + k for k, pattern in FAILURE_PATTERNS.items()
               if re.search(pattern, text, re.DOTALL))
    out.extend("PG_DIAG_PHASE_" + k for k, marker in PHASES.items() if marker in text)
    # Only recognized Windows status values, not arbitrary values from logs.
    if re.search(r"error code (?:5|1314|1316|1326)(?![0-9])", text):
        for known in (5, 1314, 1316, 1326):
            if re.search(rf"error code {known}(?![0-9])", text):
                out.append(f"PG_DIAG_WINERR_{known}")
    return tuple(out)


def safe_child_codes(stderr):
    """Parse exactly one emitted diagnostic line or a fixed QA exception code."""
    # The interpreter traceback also repeats source expressions; do not
    # accidentally accept raw stderr patterns or incomplete PG_QA_ prefixes.
    patterns = re.findall(r"^RuntimeError: (PG_[A-Za-z0-9_]+(?:,PG_[A-Za-z0-9_]+)*)$", stderr, re.M)
    if not patterns:
        return ("PG_DIAG_UNCLASSIFIED",)
    known = {"PG_DIAG_" + x for x in FAILURE_PATTERNS}
    known |= {"PG_DIAG_PHASE_" + x for x in PHASES}
    known |= {"PG_DIAG_" + x for x in EXIT_CLASSES.values()}
    known |= {"PG_DIAG_PREFLIGHT_VERSION", "PG_DIAG_PREFLIGHT_SHOW", "PG_DIAG_FULL_INIT"}
    known |= {f"PG_DIAG_WINERR_{x}" for x in (5, 1314, 1316, 1326)}
    out = []
    for token in patterns[-1].split(","):
        if token in known or re.fullmatch(r"PG_DIAG_EXIT_[0-9A-F]{8}", token):
            out.append(token)
        elif token in QA_CODES:
            out.append(token)
    return tuple(out) or ("PG_DIAG_UNCLASSIFIED",)
