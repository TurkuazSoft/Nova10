# Dosya Yolu: REPO_ROOT/tools/verify_postgresql_owner_boundary.py
# Amac: Sentetik verilerle gercek PostgreSQL sahiplik ve geri yukleme QA
# Modul - Python QA
# Version: 0.1.0
# Aciklama: Urun adapteri veya kullanici DB migration araci degildir
# Bagimli Oldugu Katman: Repository | QA
"""Run a disposable loopback-only PostgreSQL cluster with explicit local binaries.

This is a feasibility gate, not a product adapter or user-data import tool.
The data-role credentials and owner context belong to a trusted server only.
RLS with a custom GUC does NOT protect against a stolen data-role password
or arbitrary SQL execution by that role.
"""
import argparse
from contextlib import nullcontext
import hashlib
import json
import os
from pathlib import Path
import secrets
import socket
import subprocess
import tempfile
import uuid

A = "10000000-0000-0000-0000-000000000001"
B = "10000000-0000-0000-0000-000000000002"
C1 = "20000000-0000-0000-0000-000000000001"
C2 = "20000000-0000-0000-0000-000000000002"
M1 = "30000000-0000-0000-0000-000000000001"
M2 = "30000000-0000-0000-0000-000000000002"
C3 = "20000000-0000-0000-0000-000000000003"
C4 = "20000000-0000-0000-0000-000000000004"
M3 = "30000000-0000-0000-0000-000000000003"
M4 = "30000000-0000-0000-0000-000000000004"


def require(condition, code):
    if not condition:
        raise RuntimeError(code)


def validated_import(bundle):
    """Fixture's bounded, owner-free, relation-checked import contract."""
    if type(bundle) is not dict or set(bundle) != {"schema", "conversations", "messages"} or bundle["schema"] != 1:
        raise ValueError("IMPORT_SHAPE")
    conversations, messages = bundle["conversations"], bundle["messages"]
    if type(conversations) is not list or type(messages) is not list or len(conversations) > 32 or len(messages) > 128:
        raise ValueError("IMPORT_LIMIT")
    ids = set()
    for row in conversations:
        if type(row) is not dict or set(row) != {"id", "label"}:
            raise ValueError("IMPORT_SHAPE")
        if type(row["id"]) is not str or str(uuid.UUID(row["id"])) != row["id"] or row["id"] in ids:
            raise ValueError("IMPORT_ID")
        if type(row["label"]) is not str or not 1 <= len(row["label"].encode()) <= 256 or "\x00" in row["label"]:
            raise ValueError("IMPORT_VALUE")
        ids.add(row["id"])
    message_ids = set()
    for row in messages:
        if type(row) is not dict or set(row) != {"id", "conversation_id", "body", "citation"}:
            raise ValueError("IMPORT_SHAPE")
        if type(row["id"]) is not str or str(uuid.UUID(row["id"])) != row["id"] or row["id"] in message_ids:
            raise ValueError("IMPORT_ID")
        if type(row["conversation_id"]) is not str or row["conversation_id"] not in ids:
            raise ValueError("IMPORT_REFERENCE")
        if type(row["body"]) is not str or not 1 <= len(row["body"].encode()) <= 16384 or "\x00" in row["body"]:
            raise ValueError("IMPORT_VALUE")
        citation = row["citation"]
        # Synthetic opaque citation fixture, never a current access grant.
        if citation is not None and (type(citation) is not dict or set(citation) != {"source", "page"} or
                type(citation["source"]) is not str or len(citation["source"]) != 64 or
                any(ch not in "0123456789abcdef" for ch in citation["source"]) or
                type(citation["page"]) is not int or not 1 <= citation["page"] <= 10000):
            raise ValueError("IMPORT_CITATION")
        message_ids.add(row["id"])
    encoded = json.dumps(bundle, ensure_ascii=False, separators=(",", ":")).encode()
    if len(encoded) > 262144:
        raise ValueError("IMPORT_LIMIT")
    # Hex literal only; values never interpolate into SQL syntax.
    return encoded


def preview_import(bundle):
    encoded = validated_import(bundle)
    return {"sha256": hashlib.sha256(encoded).hexdigest(), "conversations": len(bundle["conversations"]),
            "messages": len(bundle["messages"])}


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--bin", type=Path, required=True)
    p.add_argument("--share", type=Path, required=True)
    p.add_argument("--library-dir", type=Path)
    p.add_argument("--windows-portable-fixture", action="store_true",
                   help="Only a pinned, disposable Windows CI fixture; no live runtime")
    p.add_argument("--python-driver", action="store_true",
                   help="Explicit isolated Psycopg 3.3.11 and private libpq QA")
    p.add_argument("--workspace-stage", action="store_true",
                   help="Schema14 synthetic source backup roundtrip, requires --python-driver")
    p.add_argument("--owner-admission", action="store_true",
                   help="Synthetic native owner enrollment and session lock, requires --python-driver")
    p.add_argument("--preferences-parity", action="store_true")
    ns = p.parse_args()
    require(not ns.preferences_parity or ns.owner_admission, "PG_PREF_ADMISSION_REQUIRED")
    require(not ns.owner_admission or ns.python_driver, "PG_OWNER_DRIVER_REQUIRED")
    require(not ns.workspace_stage or ns.python_driver, "PG_STAGE_DRIVER_REQUIRED")
    binary, share = ns.bin.resolve(strict=True), ns.share.resolve(strict=True)
    windows = ns.windows_portable_fixture
    if windows:
        require(os.name == "nt" and os.environ.get("NOVA10_PG_FIXED_QA") == "synthetic-only"
                and os.environ.get("GITHUB_ACTIONS") == "true"
                and os.environ.get("GITHUB_REPOSITORY") == "TurkuazSoft/Nova10"
                and ns.library_dir is not None and ns.library_dir.resolve(strict=True) == binary,
                "PG_QA_WINDOWS_FIXTURE_REQUIRED")
    else:
        require(os.name == "posix" and os.geteuid() != 0, "PG_QA_ROOTLESS_LINUX_REQUIRED")
    env = {k: v for k, v in os.environ.items() if not k.startswith("PG") and k not in ("LD_PRELOAD", "LD_LIBRARY_PATH")}
    if ns.library_dir and not windows:
        env["LD_LIBRARY_PATH"] = str(ns.library_dir.resolve(strict=True))
    env.update(PGHOST="127.0.0.1", PGDATABASE="postgres", PGCLIENTENCODING="UTF8",
               LC_ALL="C" if windows else "C.UTF-8")
    if windows:
        env["PATH"] = str(binary) + os.pathsep + str(Path(os.environ["SystemRoot"]) / "System32")
    native_driver_load="NOT_RUN"
    if ns.python_driver:
        require(ns.library_dir is not None, "PG_DRIVER_PRIVATE_LIB_REQUIRED")
        if windows:
            from tools.portable_postgresql_driver import require_loaded_driver
            require_loaded_driver(ns.library_dir.resolve(strict=True))
            native_driver_load="PASS"
        else:
            from postgresql_driver_qa import verify_driver
            verify_driver(ns.library_dir.resolve(strict=True))
    roles = {r: "nova10_qa_" + r for r in ("bootstrap", "system", "data")}
    passwords = {r: secrets.token_hex(32) for r in roles}
    checks = {}
    product_identity="NOT_RUN"
    product_workspace_host="NOT_RUN"
    product_workspace_host_restart="NOT_RUN"
    role_vault_roundtrip=role_vault_negative=role_vault_restart="NOT_RUN"
    maintenance_role_restart="NOT_RUN"
    maintenance_scheduler_role_restart="NOT_RUN"
    maintenance_system_owner_restart="NOT_RUN"

    def mark_phase(label):
        if windows:
            from tools.postgresql_windows_fixture_process import PHASES
            require(label in PHASES, "PG_QA_PHASE")
            with (Path.cwd() / "native-phase.txt").open("a",encoding="ascii") as f:
                f.write(label + "\n")

    refusal_probe_control="NOT_RUN"
    if windows:
        from tools.postgresql_windows_job import verify_refusal_probe_control
        mark_phase("TCP_PROBE_CONTROL")
        refusal_probe_control=verify_refusal_probe_control()

    def call(args, *, environment=env, sql=None):
        argv=[str(binary / (args[0] + ".exe" if windows else args[0])), *args[1:]]
        if not windows:
            return subprocess.run(argv, input=sql, encoding="utf-8", capture_output=True,
                                  env=environment, timeout=45, check=False)
        label={"postgres":"POSTGRES_VERSION","initdb":"INITDB_SHOW" if "--show" in args else "INITDB_INIT",
               "pg_ctl":"PG_CTL_STOP" if args[-1]=="stop" else "PG_CTL_START",
               "psql":"PSQL","pg_dump":"PG_DUMP","pg_restore":"PG_RESTORE"}[args[0]]
        mark_phase(label)
        # File-backed stdio avoids Windows pipe reader threads waiting for EOF
        # on handles inherited by a long-lived postmaster. Job custody covers
        # every child if a command or the overall fixture times out.
        from tools.postgresql_windows_fixture_process import _file_backed_call
        try:
            return _file_backed_call(argv, sql, environment, Path.cwd()/"native-stdio", 45)
        except subprocess.TimeoutExpired:
            raise RuntimeError("PG_QA_COMMAND_TIMEOUT_"+label) from None

    def run(args, *, sql=None, phase=None):
        result = call(args, sql=sql)
        if result.returncode != 0 and windows:
            from tools.postgresql_qa_diagnostics import failure_codes
            raise RuntimeError(",".join(failure_codes(args[0], result.returncode,
                                                       result.stdout, result.stderr, phase)))
        require(result.returncode == 0, "PG_QA_" + args[0].upper() + "_FAIL")
        return result.stdout.strip()

    def db(sql, role="bootstrap", database="nova10_qa"):
        e = {**env, "PGUSER": roles[role], "PGPASSWORD": passwords[role], "PGDATABASE": database}
        return call(["psql", "-X", "-qAt", "-v", "ON_ERROR_STOP=1", "-v", "VERBOSITY=verbose"], environment=e, sql=sql)

    def expect(sql, value, role="bootstrap", database="nova10_qa", *, assertion=None):
        result = db(sql, role, database)
        if result.returncode != 0 and windows:
            from tools.postgresql_qa_diagnostics import failure_codes
            raise RuntimeError(",".join(failure_codes("psql", result.returncode, result.stdout, result.stderr)))
        require(result.returncode == 0 and result.stdout.strip() == value,
                assertion or "PG_QA_ASSERT_" + role)

    def deny(sql, state, role="data"):
        result = db(sql, role)
        require(result.returncode != 0 and f"ERROR:  {state}:" in result.stderr, "PG_QA_EXPECTED_" + state)

    def scoped(owner, sql, end="COMMIT"):
        return f"BEGIN; SET LOCAL nova10.owner_id='{owner}'; {sql}; {end};"

    def export(owner, database="nova10_qa"):
        result = db(scoped(owner, """SELECT jsonb_build_object('schema',1,
            'conversations',coalesce((SELECT jsonb_agg(jsonb_build_object('id',id,'label',label) ORDER BY id) FROM data.conversations),'[]'::jsonb),
            'messages',coalesce((SELECT jsonb_agg(jsonb_build_object('id',id,'conversation_id',conversation_id,'body',body,'citation',citation) ORDER BY id) FROM data.messages),'[]'::jsonb))"""), "data", database)
        require(result.returncode == 0, "PG_QA_EXPORT")
        return json.loads(result.stdout.strip())

    def import_sql(owner, bundle, approved_digest):
        encoded = validated_import(bundle)
        require(hashlib.sha256(encoded).hexdigest() == approved_digest, "PG_QA_IMPORT_PREVIEW_CHANGED")
        value = f"convert_from(decode('{encoded.hex()}','hex'),'UTF8')::jsonb"
        return scoped(owner, f"""INSERT INTO data.conversations(owner_id,id,label)
          SELECT current_setting('nova10.owner_id')::uuid,id,label FROM jsonb_to_recordset(({value})->'conversations') AS c(id uuid,label text);
          INSERT INTO data.messages(owner_id,id,conversation_id,body,citation)
          SELECT current_setting('nova10.owner_id')::uuid,id,conversation_id,body,citation FROM jsonb_to_recordset(({value})->'messages') AS m(id uuid,conversation_id uuid,body text,citation jsonb)""")

    version = run(["postgres", "--version"])
    if windows:
        # The wrapper owns and deletes this exact empty fresh fixture. It
        # has a new protected current-user/SYSTEM-only native directory ACL.
        cluster = Path(os.environ["NOVA10_PG_FIXTURE_ROOT"]).resolve(strict=True)
        base = Path.cwd().resolve(strict=True)
        from tools.windows_qa_package import plain
        from tools.portable_postgresql import PortablePostgreSQLInstaller
        installed = PortablePostgreSQLInstaller(base / "app-root").verify()
        require(cluster == base / "cluster-fixture" and binary == installed.binary_dir
                and cluster.is_dir() and plain(cluster) and not any(cluster.iterdir()),
                "PG_QA_CLUSTER_SCOPE")
        directory = nullcontext(cluster)
    else:
        directory = tempfile.TemporaryDirectory(prefix="nova10-pg-qa-")
    with directory as tmp:
        root = Path(tmp)
        from tools.postgresql_cluster_layout import (prepare_fresh_cluster, open_prepared_cluster, BOOTSTRAP_VAULT, PortablePostgreSQLError)
        def fixed_init(args, target):
            run(args, phase="init")
        native_fresh_init="NOT_RUN"
        native_fresh_init_refusal="NOT_RUN"
        if windows:
            from tools.postgresql_windows_provision import prepare_owned_windows_cluster
            mark_phase("INITDB_INIT")
            prepared=prepare_owned_windows_cluster(base/"app-root",root,
                        password=passwords["bootstrap"],fixture=True)
            native_fresh_init="PASS"
            # A second call cannot reinitialize or overwrite the owned cluster.
            original=(prepared.pgdata/BOOTSTRAP_VAULT).read_bytes()
            try:
                prepare_owned_windows_cluster(base/"app-root",root,
                            password=secrets.token_hex(32),fixture=True)
            except PortablePostgreSQLError as exc:
                require(str(exc)=="PG_LAYOUT_EXISTING","PG_QA_INIT_EXISTING_REFUSAL")
            else:
                raise RuntimeError("PG_QA_INIT_EXISTING_REFUSAL")
            require(open_prepared_cluster(root)==prepared and
                    (prepared.pgdata/BOOTSTRAP_VAULT).read_bytes()==original,
                    "PG_QA_INIT_EXISTING_REFUSAL")
            native_fresh_init_refusal="PASS"
        else:
            prepared = prepare_fresh_cluster(root, share, bootstrap_role=roles["bootstrap"],
                                             password=passwords["bootstrap"], windows=False,
                                             run_init=fixed_init, protect_bootstrap=False)
        require(not any(root.glob(".cluster-stage-*")), "PG_QA_CLUSTER_STAGE_CLEANUP")
        vault_roundtrip="NOT_RUN"
        vault_negative="NOT_RUN"
        if windows:
            from tools.postgresql_bootstrap_vault import unseal_bootstrap
            import uuid
            # Real current-user DPAPI, not a fake encryptor. Staged protected
            # metadata must be committed with the cluster before first use.
            prepared=open_prepared_cluster(root)
            vault=prepared.pgdata/BOOTSTRAP_VAULT
            sealed=vault.read_bytes()
            require(passwords["bootstrap"].encode("ascii") not in sealed and
                    prepared.read_bootstrap()==passwords["bootstrap"], "PG_QA_VAULT_ROUNDTRIP")
            for identity, role, raw in (
                (str(uuid.uuid4()),roles["bootstrap"],sealed),
                (prepared.cluster_id,"nova10_bootstrap",sealed),
                (prepared.cluster_id,roles["bootstrap"],sealed[:-1]),
            ):
                try:
                    unseal_bootstrap(identity,role,raw)
                except PortablePostgreSQLError:
                    pass
                else:
                    raise RuntimeError("PG_QA_VAULT_TRANSPLANT")
            # Exact fixture only: change one ciphertext byte, never repair an
            # existing user's credential or accept a different ciphertext.
            vault.write_bytes(sealed[:-1]+bytes([sealed[-1]^1]))
            try:
                try:
                    open_prepared_cluster(root)
                except PortablePostgreSQLError:
                    pass
                else:
                    raise RuntimeError("PG_QA_VAULT_TAMPER")
            finally:
                vault.write_bytes(sealed)
            vault_negative="PASS"
            vault_roundtrip="PASS"
            # Use only the freshly reopened credential to establish SCRAM.
            passwords["bootstrap"]=prepared.read_bootstrap()
        with socket.socket() as s:
            s.bind(("127.0.0.1", 0))
            port = s.getsockname()[1]
        env.update(PGPORT=str(port), PGUSER=roles["bootstrap"], PGPASSWORD=passwords["bootstrap"])
        owned_job=None
        job_custody="NOT_RUN"
        job_negative="NOT_RUN"
        job_leases="NOT_RUN"
        if windows:
            from tools.postgresql_windows_job import WindowsPostgresJob
            # An occupied loopback port must fail before any pg_ctl start.
            # Exact private fixture only, no process/port takeover.
            with socket.socket() as occupied:
                occupied.setsockopt(socket.SOL_SOCKET,socket.SO_EXCLUSIVEADDRUSE,1)
                occupied.bind(("127.0.0.1",0))
                occupied.listen(1)
                busy_port=occupied.getsockname()[1]
                try:
                    WindowsPostgresJob(base/"app-root",prepared,busy_port)
                except PortablePostgreSQLError as exc:
                    require(str(exc)=="PG_JOB_PORT_BUSY","PG_QA_JOB_PORT_NEGATIVE")
                else:
                    raise RuntimeError("PG_QA_JOB_PORT_NEGATIVE")
                prepared.verify_stopped()
                with socket.create_connection(("127.0.0.1",busy_port),timeout=3):
                    conn,_=occupied.accept()
                    conn.close()
            job_negative="PASS"
        try:
            if windows:
                mark_phase("PG_CTL_START")
                owned_job=WindowsPostgresJob(base/"app-root",prepared,port)
                owned_job.assert_running()
                from tools.postgresql_windows_private_root import private_root_lease
                for leased in (prepared.root,base/"app-root"/"runtime"/"postgresql"):
                    try:
                        with private_root_lease(leased):
                            raise RuntimeError("PG_QA_JOB_ROOT_LEASE_ACCEPTED")
                    except PortablePostgreSQLError as exc:
                        require(str(exc)=="PG_ROOT_LEASE_BUSY","PG_QA_JOB_ROOT_LEASE_REASON")
                job_leases="PASS"
            else:
                run(prepared.start_args(port,windows=windows))
            system_identifier = db("SELECT system_identifier FROM pg_control_system();", database="postgres")
            require(system_identifier.returncode==0 and system_identifier.stdout.strip().isdigit(),
                    "PG_QA_CLUSTER_IDENTITY")
            expect("SHOW listen_addresses;", "127.0.0.1",database="postgres")
            expect("SHOW password_encryption;", "scram-sha-256",database="postgres")
            expect("SELECT type||':'||address||':'||auth_method FROM pg_hba_file_rules WHERE error IS NULL;",
                   "host:127.0.0.1:scram-sha-256",database="postgres")
            invalid = call(["psql","-X","-qAt","-w","-c","SELECT 1"],
                           environment={**env,"PGPASSWORD":secrets.token_hex(32)})
            require(invalid.returncode!=0 and not invalid.stdout.strip(), "PG_QA_CLUSTER_AUTH_DENIAL")
            run(["psql", "-X", "-q", "-v", "ON_ERROR_STOP=1"], sql="CREATE DATABASE nova10_qa;")
            result = db(f"""
REVOKE ALL ON SCHEMA public FROM PUBLIC;
CREATE ROLE nova10_qa_owner NOLOGIN NOSUPERUSER NOBYPASSRLS;
CREATE ROLE {roles['system']} LOGIN NOSUPERUSER NOBYPASSRLS PASSWORD '{passwords['system']}';
CREATE ROLE {roles['data']} LOGIN NOSUPERUSER NOBYPASSRLS PASSWORD '{passwords['data']}';
CREATE SCHEMA system AUTHORIZATION nova10_qa_owner;
CREATE SCHEMA data AUTHORIZATION nova10_qa_owner;
SET ROLE nova10_qa_owner;
CREATE TABLE system.accounts(id uuid PRIMARY KEY,label text NOT NULL);
CREATE TABLE system.settings(key text PRIMARY KEY,value jsonb NOT NULL);
CREATE TABLE data.conversations(owner_id uuid NOT NULL REFERENCES system.accounts(id),id uuid NOT NULL,label text NOT NULL,PRIMARY KEY(owner_id,id));
CREATE TABLE data.messages(owner_id uuid NOT NULL,id uuid NOT NULL,conversation_id uuid NOT NULL,body text NOT NULL,citation jsonb,
 PRIMARY KEY(owner_id,id),FOREIGN KEY(owner_id,conversation_id) REFERENCES data.conversations(owner_id,id));
CREATE INDEX ON data.messages(owner_id,conversation_id,id);
INSERT INTO system.accounts VALUES ('{A}','A'),('{B}','B');
INSERT INTO system.settings VALUES ('ocr.enabled','false'::jsonb);
INSERT INTO data.conversations VALUES ('{A}','{C1}','A chat'),('{B}','{C2}','B chat');
INSERT INTO data.messages VALUES ('{A}','{M1}','{C1}','A: Türkçe OEM 9807289880','{{"source":"{"a"*64}","page":1}}'),('{B}','{M2}','{C2}','B: separate fixture',NULL);
ALTER TABLE data.conversations ENABLE ROW LEVEL SECURITY;
ALTER TABLE data.messages ENABLE ROW LEVEL SECURITY;
CREATE POLICY owner_conversations ON data.conversations TO nova10_qa_data USING (owner_id = NULLIF(current_setting('nova10.owner_id',true),'')::uuid) WITH CHECK (owner_id = NULLIF(current_setting('nova10.owner_id',true),'')::uuid);
CREATE POLICY owner_messages ON data.messages TO nova10_qa_data USING (owner_id = NULLIF(current_setting('nova10.owner_id',true),'')::uuid) WITH CHECK (owner_id = NULLIF(current_setting('nova10.owner_id',true),'')::uuid);
ALTER TABLE data.conversations FORCE ROW LEVEL SECURITY;
ALTER TABLE data.messages FORCE ROW LEVEL SECURITY;
GRANT USAGE ON SCHEMA system TO nova10_qa_system;
GRANT SELECT ON system.accounts,system.settings TO nova10_qa_system;
GRANT USAGE ON SCHEMA data TO nova10_qa_data;
GRANT SELECT,INSERT,UPDATE,DELETE ON data.conversations,data.messages TO nova10_qa_data;
RESET ROLE;
""")
            require(result.returncode == 0, "PG_QA_SCHEMA")
            expect("SELECT COUNT(*) FROM data.messages;", "0", "data", assertion="PG_QA_SCOPE_EMPTY")
            expect(scoped(A, "SELECT body FROM data.messages") + "SELECT COUNT(*) FROM data.messages;" +
                   scoped(B, "SELECT body FROM data.messages", "ROLLBACK") + "SELECT COUNT(*) FROM data.messages;",
                   "A: Türkçe OEM 9807289880\n0\nB: separate fixture\n0", "data", assertion="PG_QA_SCOPE_RESET")
            expect("SELECT COUNT(*) FROM system.settings;", "1", "system")
            deny("SELECT * FROM data.messages;", "42501", "system")
            deny("SELECT * FROM system.settings;", "42501")
            deny("ALTER TABLE data.messages DISABLE ROW LEVEL SECURITY;", "42501")
            deny("SET ROLE nova10_qa_owner;", "42501")
            checks["separate_roles_and_context_reset"] = "PASS"
            if ns.python_driver:
                mark_phase("PYTHON_DRIVER")
                from postgresql_driver_qa import exercise_driver
                exercise_driver(port=port, role=roles["data"], password=passwords["data"],
                                owner_a=A, owner_b=B, message_a=M1, message_new=M3,
                                conversation_b=C2)
                checks["real_python_driver_parameter_scope_revoke_poison"] = "PASS"
            else:
                checks["real_python_driver_parameter_scope_revoke_poison"] = "NOT_RUN"

            if ns.workspace_stage:
                mark_phase("WORKSPACE_STAGE")
                from postgresql_workspace_stage_qa import exercise_stage
                stage_receipt = exercise_stage(root=root, port=port,
                    bootstrap_role=roles["bootstrap"], bootstrap_password=passwords["bootstrap"],
                    role=roles["data"], password=passwords["data"],
                    system_role=roles["system"], system_password=passwords["system"], owner_a=A, owner_b=B)
                checks["schema14_workspace_roundtrip"] = {"status":"PASS","tables":stage_receipt["tables"],
                                                          "rows":stage_receipt["rows"]}
            else:
                checks["schema14_workspace_roundtrip"] = "NOT_RUN"

            if ns.owner_admission:
                mark_phase("OWNER_ADMISSION")
                from postgresql_workspace_owner_qa import exercise_owner
                prefs=exercise_owner(port=port,bootstrap_role=roles["bootstrap"],bootstrap_password=passwords["bootstrap"],
                               data_role=roles["data"],data_password=passwords["data"],
                               owner_a=A,owner_b=B,message_a=M1,preferences=ns.preferences_parity)
                if ns.preferences_parity:
                    checks["workspace_preferences_parity"]=prefs
                from postgresql_product_identity_qa import exercise_product_identity
                role_vault_roundtrip,role_vault_negative,product_workspace_host,calendar_receipt=exercise_product_identity(
                    port=port,bootstrap_role=roles["bootstrap"],bootstrap_password=passwords["bootstrap"],
                    cluster_id=prepared.cluster_id if windows else None,
                    job=owned_job if windows else None,prepared=prepared,phase=mark_phase)
                product_identity="PASS"
                if ns.preferences_parity:checks["workspace_preferences_parity"].update(calendar_receipt)
                checks["durable_native_owner_admission"] = "PASS"
            else:
                checks["durable_native_owner_admission"] = "NOT_RUN"

            # Other owner's primary key is not a valid FK target under A.
            deny(scoped(A, f"INSERT INTO data.messages VALUES ('{A}','{M3}','{C2}','cross',NULL)"), "23503")
            deny(scoped(A, f"INSERT INTO data.messages VALUES ('{B}','{M3}','{C2}','cross',NULL)"), "42501")
            deny(scoped(A, f"UPDATE data.messages SET owner_id='{B}' WHERE id='{M1}'"), "42501")
            expect(scoped(A, f"WITH changed AS (UPDATE data.messages SET body='bad' WHERE id='{M2}' RETURNING id) SELECT count(*) FROM changed"), "0", "data")
            expect(scoped(A, f"WITH deleted AS (DELETE FROM data.messages WHERE id='{M2}' RETURNING id) SELECT count(*) FROM deleted"), "0", "data")
            expect(scoped(A, "SELECT c.label||':'||m.body FROM data.conversations c JOIN data.messages m USING(owner_id) WHERE c.id=m.conversation_id"), "A chat:A: Türkçe OEM 9807289880", "data")
            expect(scoped(A, f"INSERT INTO data.conversations VALUES ('{A}','{C3}','temporary')"), "", "data")
            expect(scoped(A, f"INSERT INTO data.messages VALUES ('{A}','{M3}','{C3}','test',NULL)"), "", "data")
            expect(scoped(A, f"WITH changed AS (UPDATE data.messages SET body='updated' WHERE id='{M3}' RETURNING body) SELECT body FROM changed"), "updated", "data")
            expect(scoped(A, f"WITH removed AS (DELETE FROM data.messages WHERE id='{M3}' RETURNING id) SELECT count(*) FROM removed"), "1", "data")
            expect(scoped(A, f"WITH removed AS (DELETE FROM data.conversations WHERE id='{C3}' RETURNING id) SELECT count(*) FROM removed"), "1", "data")
            deny(f"INSERT INTO data.conversations VALUES ('{A}','{C3}','unscoped');", "42501")
            # Even an administrative insert cannot attach A's message to B's conversation.
            deny(f"INSERT INTO data.messages VALUES ('{A}','{M3}','{C2}','cross',NULL);", "23503", "bootstrap")
            checks["composite_foreign_key_and_owner_crud"] = "PASS"
            before_a, before_b = export(A), export(B)
            require(before_a["messages"][0]["citation"] == {"source": "a"*64, "page": 1}, "PG_QA_CITATION")
            require(before_b["messages"][0]["body"] == "B: separate fixture", "PG_QA_EXPORT_B")
            # Export only one's own scope: identical logical IDs can exist in separate owners.
            preview_a = preview_import(before_a)
            require(preview_a["conversations"] == preview_a["messages"] == 1 and export(A) == before_a and export(B) == before_b, "PG_QA_PREVIEW_READONLY")
            expect(import_sql(B, before_a, preview_a["sha256"]), "", "data")
            require(export(A) == before_a and len(export(B)["messages"]) == 2, "PG_QA_REBIND")
            deny(import_sql(B, before_a, preview_a["sha256"]), "23505")
            require(len(export(B)["messages"]) == 2, "PG_QA_DUPLICATE")
            fixture = {"schema": 1, "conversations": [{"id": C3, "label": "Imported"}],
                       "messages": [{"id": M3, "conversation_id": C3, "body": "Türkçe 'quote' ; SELECT 1", "citation": None}]}
            preview = preview_import(fixture)
            changed = {**fixture, "messages": [{**fixture["messages"][0], "body": "changed after preview"}]}
            try:
                import_sql(A, changed, preview["sha256"])
            except RuntimeError as exc:
                require(str(exc) == "PG_QA_IMPORT_PREVIEW_CHANGED", "PG_QA_PREVIEW_ERROR")
            else:
                raise RuntimeError("PG_QA_PREVIEW_CHANGED_ACCEPTED")
            require(export(A) == before_a, "PG_QA_PREVIEW_MUTATED")
            expect(import_sql(A, fixture, preview["sha256"]), "", "data")
            a_after = export(A)
            require(a_after["messages"][-1] == fixture["messages"][0], "PG_QA_EXACT_IMPORT")
            # First conversation insert succeeds but following duplicate message rolls it back.
            collision = {"schema": 1, "conversations": [{"id": C4, "label": "rollback"}],
                         "messages": [{"id": M3, "conversation_id": C4, "body": "duplicate", "citation": None}]}
            deny(import_sql(A, collision, preview_import(collision)["sha256"]), "23505")
            require(export(A) == a_after and len(export(B)["messages"]) == 2, "PG_QA_ATOMIC_ROLLBACK")
            for invalid in [
                {**fixture, "owner_id": B},
                {**fixture, "messages": [{**fixture["messages"][0], "owner_id": B}]},
                {**fixture, "messages": [{**fixture["messages"][0], "conversation_id": C2}]},
                {**fixture, "messages": [{**fixture["messages"][0], "citation": {"grant": True}}]},
            ]:
                try:
                    validated_import(invalid)
                except ValueError:
                    continue
                raise RuntimeError("PG_QA_IMPORT_VALIDATION")
            checks["owner_free_typed_export_import_atomic_rollback"] = "PASS"
            saved_a, saved_b = export(A), export(B)
            run(["pg_dump", "-Fc", "-f", str(root / "both-schema.dump"), "nova10_qa"])
            run(["psql", "-X", "-q", "-v", "ON_ERROR_STOP=1"], sql="CREATE DATABASE nova10_qa_restore;")
            run(["pg_restore", "--exit-on-error", "-d", "nova10_qa_restore", str(root / "both-schema.dump")])
            require(export(A, "nova10_qa_restore") == saved_a and export(B, "nova10_qa_restore") == saved_b, "PG_QA_RESTORE")
            expect("SELECT count(*) FROM system.settings;", "1", "system", "nova10_qa_restore")
            expect("SELECT count(*) FROM data.messages;", "0", "data", "nova10_qa_restore")
            if ns.workspace_stage:
                mark_phase("DUMP_RESTORE_VERIFY")
                from postgresql_workspace_stage_qa import verify_restored_stage
                verify_restored_stage(port=port,role=roles["data"],password=passwords["data"],
                                      owner_a=A,owner_b=B,expected=stage_receipt)
                checks["schema14_workspace_roundtrip"]["dump_restore"]="PASS"
            checks["consistent_system_data_dump_restore"] = "PASS"
            # Real stopped/restarted same cluster, not a fresh fixture or
            # simulated repository restart. Existing roles/data remain.
            if windows:
                mark_phase("PG_CTL_STOP")
                owned_job.stop()
                owned_job=None
            else:
                run(["pg_ctl","-D",str(prepared.pgdata),"-m","fast","-w","stop"])
            prepared=open_prepared_cluster(root)
            if windows:
                recovered=prepared.read_bootstrap()
                require(recovered==passwords["bootstrap"], "PG_QA_VAULT_RESTART")
                passwords["bootstrap"]=recovered
                env["PGPASSWORD"]=recovered
                # Internal loopback port may change on restart; never seize a
                # foreign listener or mistake TCP TIME_WAIT for data loss.
                with socket.socket() as next_socket:
                    next_socket.bind(("127.0.0.1",0))
                    port=next_socket.getsockname()[1]
                env["PGPORT"]=str(port)
            if windows:
                mark_phase("PG_CTL_START")
                owned_job=WindowsPostgresJob(base/"app-root",prepared,port)
                owned_job.assert_running()
            else:
                run(prepared.start_args(port,windows=windows))
            expect("SELECT system_identifier FROM pg_control_system();",
                   system_identifier.stdout.strip(),database="postgres")
            require(export(A)==saved_a and export(B)==saved_b, "PG_QA_CLUSTER_RESTART_DATA")
            expect("SELECT count(*) FROM system.settings;", "1", "system")
            expect("SELECT count(*) FROM data.messages;", "0", "data")
            if windows and ns.owner_admission:
                from postgresql_product_identity_qa import verify_product_role_vault_restart, verify_workspace_host_restart
                role_vault_restart=verify_product_role_vault_restart(port=port,bootstrap_role=roles["bootstrap"],
                    bootstrap_password=passwords["bootstrap"],cluster_id=prepared.cluster_id)
                product_workspace_host_restart=verify_workspace_host_restart(job=owned_job,prepared=prepared,
                    bootstrap_password=passwords["bootstrap"])
                from tools.postgresql_maintenance_role_qa import verify_maintenance_role_restart
                maintenance_role_restart,maintenance_scheduler_role_restart,maintenance_system_owner_restart=verify_maintenance_role_restart(owned_job,prepared,passwords["bootstrap"])
            cluster_restart="PASS"
        finally:
            if windows:
                # Windows never falls back to an unowned pg_ctl/PID stop.
                if owned_job is not None:
                    mark_phase("PG_CTL_STOP")
                    owned_job.stop()
                    job_custody="PASS"
            elif (root / "db" / "postmaster.pid").is_file():
                run(["pg_ctl", "-D", str(root / "db"), "-m", "fast", "-w", "stop"])
            require(not (root / "db" / "postmaster.pid").exists(), "PG_QA_CLEANUP")
        native_setup_reopen="NOT_RUN"
        native_setup_enrollment="NOT_RUN"
        native_local_workspace="NOT_RUN"
        native_tray_owner_continuity="NOT_RUN"
        if windows:
            from services.project_memory_session import WindowsAccountObservation
            from tools.postgresql_local_setup import _owned_setup_job, _ensure_owner
            native_obs=WindowsAccountObservation("a"*64,(1,2),1)
            # Reopen the same already accepted cluster through the actual
            # setup host; existing enrollment must require no second write.
            mark_phase("PG_CTL_START")
            with _owned_setup_job(base/"app-root",prepared,observe_now=lambda:native_obs,
                                  before=native_obs,fixture=True) as (setup_job,setup_password):
                def unexpected_approval():
                    raise RuntimeError("PG_QA_SETUP_EXISTING")
                require(_ensure_owner(setup_job,prepared,setup_password,
                                     observe_now=lambda:native_obs,before=native_obs,
                                     approve=unexpected_approval,fixture=True)=="existing",
                        "PG_QA_SETUP_EXISTING")
                from tools.postgresql_local_workspace_qa import verify_local_workspace
                tray_report={}
                native_local_workspace=verify_local_workspace(setup_job,prepared,setup_password,report=tray_report)
                native_tray_owner_continuity=tray_report["tray_owner_continuity_fixture"]
            require(open_prepared_cluster(root)==prepared,"PG_QA_SETUP_EXISTING")
            native_setup_reopen="PASS"
        job_abnormal="NOT_RUN"
        native_calendar_foreground="NOT_RUN"
        native_calendar_series_foreground="NOT_RUN"
        native_maintenance_foreground="NOT_RUN"
        fresh_database="NOT_RUN"
        fresh_database_refusal="NOT_RUN"
        abort_port_state="NOT_RUN"
        if windows:
            # A different disposable cluster tests force-close semantics. No
            # real data, existing users or normal-restart evidence modified.
            from tools.portable_ollama_process import loopback_port_free
            from tools.postgresql_windows_private_root import create_private_directory
            abnormal_root=create_private_directory(base,"job-abort-fixture")
            mark_phase("INITDB_INIT")
            abnormal_password=secrets.token_hex(32)
            abnormal=prepare_owned_windows_cluster(base/"app-root",abnormal_root,
                    password=abnormal_password,fixture=True)
            with socket.socket() as fresh:
                fresh.bind(("127.0.0.1",0))
                abort_port=fresh.getsockname()[1]
            mark_phase("PG_CTL_START")
            abort_job=WindowsPostgresJob(base/"app-root",abnormal,abort_port)
            try:
                abort_job.assert_running()
                from tools.postgresql_windows_provision import initialize_owned_database
                from tools.postgresql_workspace_host import _connect_fixed
                from tools.postgresql_role_vault import cluster_system_id
                system_id=initialize_owned_database(abort_job,abnormal,abnormal_password,fixture=True)
                fresh_database="PASS"
                try:
                    initialize_owned_database(abort_job,abnormal,abnormal_password,fixture=True)
                except PortablePostgreSQLError as exc:
                    require(str(exc)=="PG_INIT_DATABASE_REFUSED","PG_QA_INIT_DATABASE_REFUSAL")
                else:
                    raise RuntimeError("PG_QA_INIT_DATABASE_REFUSAL")
                with _connect_fixed(abort_port,roles["bootstrap"],abnormal_password,
                                    lambda:abort_job.assert_workspace_target(abnormal)) as admin:
                    require(cluster_system_id(admin)==system_id and
                            admin.execute("SELECT count(*) FROM system.accounts").fetchone()==(0,) and
                            admin.execute("SELECT count(*) FROM system.role_vault").fetchone()==(5,),
                            "PG_QA_INIT_DATABASE_REFUSAL")
                fresh_database_refusal="PASS"
                # Actual setup enrollment: cancellation performs no write;
                # approved synthetic owner is then reused with original ID.
                obs=WindowsAccountObservation("e"*64,(7,8),3)
                def count_accounts():
                    with _connect_fixed(abort_port,roles["bootstrap"],abnormal_password,
                                        lambda:abort_job.assert_workspace_target(abnormal)) as con:
                        return con.execute("SELECT id::text FROM system.accounts ORDER BY id").fetchall()
                def enroll(approve):
                    return _ensure_owner(abort_job,abnormal,abnormal_password,
                        observe_now=lambda:obs,before=obs,approve=approve,fixture=True)
                require(enroll(lambda:False)=="cancelled" and count_accounts()==[],
                        "PG_QA_SETUP_ENROLLMENT")
                require(enroll(lambda:True)=="created","PG_QA_SETUP_ENROLLMENT")
                accounts=count_accounts()
                require(len(accounts)==1 and enroll(unexpected_approval)=="existing"
                        and count_accounts()==accounts, "PG_QA_SETUP_ENROLLMENT")
                native_setup_enrollment="PASS"
                from tools.postgresql_local_workspace_qa import verify_native_calendar_foreground,verify_native_calendar_series_foreground
                native_calendar_foreground=verify_native_calendar_foreground(abort_job,abnormal,abnormal_password,obs)
                native_calendar_series_foreground=verify_native_calendar_series_foreground(abort_job,abnormal,abnormal_password,obs)
                from tools.postgresql_maintenance_access_qa import verify_native_maintenance
                native_maintenance_foreground=verify_native_maintenance(abort_job,abnormal,abnormal_password,obs)
            finally:
                abort_job.abort()
            # The owned Job is drained. Require an independent actual refusal
            # and a fresh exact TCP table/exclusive-bind classification.
            from tools.postgresql_windows_job import verify_aborted_port
            mark_phase("TCP_PROBE_ABORT")
            abort_port_state=verify_aborted_port(abort_port)
            # No stale PID deletion, no restart/recovery of this crash fixture.
            job_abnormal="PASS"
    mark_phase("COMPLETE")
    print(json.dumps({"schema": "nova10.postgresql-owner-boundary.qa.v1", "postgres": version,
                      "checks": checks, "fixture_only": True, "product_adapter": "NOT_RUN",
                      "windows_portable": "PASS" if windows else "NOT_RUN", "user_data": "NOT_RUN",
                      "separate_pgdata_provision":"PASS","native_same_cluster_restart":cluster_restart,
                      "native_loopback_scram_only":"PASS",
                      "native_bootstrap_vault_roundtrip":vault_roundtrip,
                      "native_bootstrap_vault_negative":vault_negative,
                      "native_managed_job_lifecycle":job_custody,
                      "native_managed_job_port_refusal":job_negative,
                      "native_managed_job_abnormal_cleanup":job_abnormal,
                      "native_managed_job_abort_port_state":abort_port_state,
                      "native_refusal_probe_control":refusal_probe_control,
                      "native_managed_job_held_root_leases":job_leases,
                      "product_identity_schema_fixture":product_identity,
                      "product_data_schema_fixture":product_identity,
                      "product_workspace_host_fixture":product_workspace_host,
                      "product_workspace_host_restart":product_workspace_host_restart,
                      "native_driver_load_from_wheel":native_driver_load,
                      "native_fresh_init":native_fresh_init,
                      "native_fresh_init_refusal":native_fresh_init_refusal,
                      "native_fresh_database":fresh_database,
                      "native_fresh_database_refusal":fresh_database_refusal,
                      "native_setup_reopen":native_setup_reopen,
                      "native_setup_enrollment":native_setup_enrollment,
                      "native_local_workspace":native_local_workspace,"native_tray_owner_continuity_fixture":native_tray_owner_continuity,"native_calendar_foreground_fixture":native_calendar_foreground,"native_calendar_series_foreground_fixture":native_calendar_series_foreground,
                      "native_maintenance_foreground_fixture":native_maintenance_foreground,
                      "product_model_selection_synthetic":"PASS" if ns.owner_admission and not windows else "NOT_RUN",
                      "product_knowledge_management_synthetic":"PASS" if ns.owner_admission and not windows else "NOT_RUN",
                      "product_selected_context_synthetic":"PASS" if ns.owner_admission and not windows else "NOT_RUN",
                      "product_catalog_pull_synthetic":"PASS" if ns.owner_admission and not windows else "NOT_RUN",
                      "product_workspace_restore_scope":"PASS" if ns.owner_admission and not windows else "NOT_RUN",
                      "native_product_role_vault_roundtrip":role_vault_roundtrip,
                      "native_product_role_vault_negative":role_vault_negative,
                      "native_maintenance_role_restart_fixture":maintenance_role_restart,
                      "native_maintenance_scheduler_role_restart_fixture":maintenance_scheduler_role_restart,
                      "native_maintenance_system_owner_restart_fixture":maintenance_system_owner_restart,
                      "native_product_role_vault_restart":role_vault_restart}, ensure_ascii=False))


if __name__ == "__main__":
    main()
