# Dosya Yolu: REPO_ROOT/tools/postgresql_local_setup.py
# Amac: Kanonik Windows portable PostgreSQL ilk kurulum ve yerel hesap kaydı.
# Modul - Python Host | BURAK DEV STANDARD
"""Explicit foreground setup; never opens, migrates or changes the SQLite store.

The portable runtime and this dedicated OS user data directory are separate.
A complete existing cluster may be checked and reused. A partial cluster is
not initialized, repaired, removed or treated as a new database.
"""
from contextlib import contextmanager
from pathlib import Path
import os
import secrets
import socket
import sys

from repositories.postgresql_product_identity import LOGIN_ROLES, enroll_new_owner
from services.project_memory_session import WindowsAccountObservation
from tools.portable_postgresql import (
    PortablePostgreSQLInstaller, directory, plain, require)
from tools.portable_postgresql_driver import (
    PortablePostgreSQLDriver, load_windows_driver, require_loaded_driver)
from tools.postgresql_cluster_layout import (
    PreparedCluster, open_prepared_cluster)
from tools.postgresql_windows_job import WindowsPostgresJob
from tools.postgresql_windows_private_root import (
    create_private_directory, private_root_lease)
from tools.postgresql_windows_provision import (
    prepare_owned_windows_cluster, initialize_owned_database)
from tools.postgresql_workspace_host import _connect_fixed
from tools.postgresql_role_vault import read_role_password
from tools.windows_memory_account import read_windows_account

DATA_NAME = "Nova10-PostgreSQL-QA"
REFUSED = "PG_LOCAL_SETUP_REFUSED"


def _confirm(source, output, prompt):
    require(source.isatty() and output.isatty(), REFUSED)
    print(prompt + " EVET yaz: ", end="", file=output, flush=True)
    return source.readline(16) in ("EVET\n", "EVET\r\n")


def _fresh_port():
    # The native job independently requires exclusive free loopback custody.
    # The temporary port selection is not proof of admission.
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as candidate:
        candidate.bind(("127.0.0.1", 0))
        return candidate.getsockname()[1]


@contextmanager
def _owned_setup_job(app_root, prepared, *, observe_now, before, fixture=False):
    """Revalidate the stopped receipt under its own lease, then start owned Job.

    WindowsPostgresJob reacquires runtime then data lease and rechecks the
    exact stopped receipt and same DPAPI vault before spawning. A competing
    process or replaced receipt is refused rather than adopted.
    """
    require(type(prepared) is PreparedCluster and type(fixture) is bool
            and prepared.bootstrap_role == (
                "nova10_qa_bootstrap" if fixture else "nova10_bootstrap"), REFUSED)
    require(isinstance(before, WindowsAccountObservation) and observe_now() == before, REFUSED)
    with private_root_lease(prepared.root):
        require(open_prepared_cluster(prepared.root) == prepared, REFUSED)
        password = prepared.read_bootstrap()
    require(observe_now() == before, REFUSED)
    job = WindowsPostgresJob(app_root, prepared, _fresh_port())
    try:
        require(observe_now() == before, REFUSED)
        require_loaded_driver(job.assert_workspace_target(prepared))
        yield job, password
    finally:
        password = None
        # No fall-back PID kill, recovery or removal of existing data. Graceful
        # stop uses the native job's custody and kill-on-close error handling.
        job.stop()


def _ensure_owner(job, prepared, password, *, observe_now, before, approve, fixture=False):
    """Existing complete product cluster only; native account approval is separate."""
    require(type(job) is WindowsPostgresJob and type(prepared) is PreparedCluster
            and type(fixture) is bool and isinstance(before, WindowsAccountObservation), REFUSED)
    role = "nova10_qa_bootstrap" if fixture else "nova10_bootstrap"
    require(prepared.bootstrap_role == role, REFUSED)

    def custody():
        require(observe_now() == before, REFUSED)
        return job.assert_workspace_target(prepared)

    require_loaded_driver(custody())
    credentials = {}
    try:
        # Opening an incomplete schema is not an invitation to repair it.
        # Validate all five vault entries and actual fixed-role connections
        # before revealing or changing the current account enrollment.
        with _connect_fixed(job.port, role, password, custody) as admin:
            credentials.update({r: read_role_password(admin, prepared.cluster_id, r, fixture=fixture)
                                for r in LOGIN_ROLES})
        for login in LOGIN_ROLES:
            with _connect_fixed(job.port, login, credentials.pop(login), custody):
                pass
    finally:
        credentials.clear()

    with _connect_fixed(job.port, role, password, custody) as admin:
        def lookup():
            return admin.execute(
                "SELECT owner_id::text,active FROM system.workspace_owner_enrollments WHERE sid_sha256=%s",
                (before.sid_sha256,)).fetchone()
        def verify_enrollment(row):
            from repositories.postgresql_workspace_preferences import SETTINGS_TABLE
            from repositories.postgresql_knowledge import TABLES
            require(row is not None and row[1] is True, REFUSED)
            for table, column in (("system.accounts","id"),(SETTINGS_TABLE,"owner_id"),
                                  (TABLES[0],"owner_id")):
                require(admin.execute(f"SELECT count(*) FROM {table} WHERE {column}=%s",
                                      (row[0],)).fetchone() == (1,), REFUSED)
            custody()
        existing = lookup()
        custody()
        if existing is not None:
            verify_enrollment(existing)
            return "existing"
        if approve() is not True:
            return "cancelled"
        custody()
        require(lookup() is None, REFUSED)
        enroll_new_owner(admin, before, "Yerel Windows hesabı", fixture=fixture,
                         custody=custody)
        custody()
        verify_enrollment(lookup())
        return "created"


def run_local_setup(*, source, output):
    """Only from the packaged canonical CLI's explicit interactive setup mode."""
    require(os.name == "nt" and source.isatty() and output.isatty()
            and sys.flags.isolated and sys.flags.no_site and sys.flags.ignore_environment, REFUSED)
    before = read_windows_account()
    require(isinstance(before, WindowsAccountObservation), REFUSED)
    app_root = Path(__file__).resolve().parents[2]
    from tools.portable_qa import configure_portable_environment
    # Validate the actual package and original OS user location without
    # enabling WebUI or mutating the caller's environment.
    state = configure_portable_environment(dict(os.environ), app_root=app_root)
    local = state.parent
    directory(local)
    root = local / DATA_NAME
    plain(root)
    fresh = not root.exists()
    if not fresh:
        directory(root)
    text = (
        "Nova10 PostgreSQL ayrı deneme deposu oluşturulacak. "
        "Gerekirse doğrulanmış PostgreSQL ve Psycopg yaklaşık 387 MB indirilecek. "
        "Mevcut SQLite verileri taşınmayacak veya silinmeyecek."
        if fresh else
        "Mevcut ayrı Nova10 PostgreSQL deneme deposu doğrulanacak. "
        "Veri aktarımı, onarım ya da yeniden kurulum yapılmayacak."
    )
    if not _confirm(source, output, text):
        return "cancelled"
    require(read_windows_account() == before, REFUSED)

    # Explicit selection allows only the two pinned optional dependencies.
    # An existing bad or partial install is refused, never overwritten.
    engine = PortablePostgreSQLInstaller(app_root)
    engine.prepare(allow_download=fresh)
    PortablePostgreSQLDriver(app_root).prepare(allow_download=fresh)
    load_windows_driver(app_root)
    require(read_windows_account() == before, REFUSED)

    if fresh:
        root = create_private_directory(local, DATA_NAME)
        prepared = prepare_owned_windows_cluster(app_root, root, password=secrets.token_hex(32))
    else:
        with private_root_lease(root):
            prepared = open_prepared_cluster(root)

    with _owned_setup_job(app_root, prepared, observe_now=read_windows_account,
                          before=before) as (job, password):
        if fresh:
            initialize_owned_database(job, prepared, password)
        result = _ensure_owner(
            job, prepared, password, observe_now=read_windows_account, before=before,
            approve=lambda: _confirm(source, output,
                "Yalnız mevcut Windows hesabı için boş bir PostgreSQL kullanıcı kaydı "
                "oluşturulsun mu? Bu kayıt yönetici veya tarayıcı erişimi vermez."))
    return result
