# Dosya Yolu: REPO_ROOT/repositories/maintenance_telemetry_repository.py
# Amac: Kullanicidan ayri sistem telemetry deposu, SQLite ve PG fixture paritesi
# Modul - Python Repository | Version: 0.1.0
"""Explicit owner-history candidate. No normal product startup or automatic write."""
from contextlib import contextmanager
from services.maintenance_telemetry import (MaintenanceTelemetryRecord,TelemetryAppend,TelemetryConflict,
    TelemetryFull,MAX_RECORDS,TELEMETRY_FIELDS,DENIED,FULL)
from services.signed_time_session import MAX_DISPLAY_WIDTH

SQLITE_TABLE="owner_maintenance_telemetry"
PG_TABLE="system.owner_maintenance_telemetry"
QA_ROLE="nova10_maintenance_qa"
# Fixed, independent system telemetry writer lock. Never shares user task locks.
LOCK_ID=7194512027010201
FIELDS=",".join(TELEMETRY_FIELDS)
ALL_FIELDS="seq,"+FIELDS

# SQL checks prevent null/number/status or retention bypass at the typed table
# boundary. Fingerprint semantic consistency is checked on all app reads/writes.
def _ddl(table,*,pg):
    hex32=("record_id ~ '^[0-9a-f]{32}$'" if pg else "length(record_id)=32 AND record_id NOT GLOB '*[^0-9a-f]*'")
    hex64=("fingerprint ~ '^[0-9a-f]{64}$'" if pg else "length(fingerprint)=64 AND fingerprint NOT GLOB '*[^0-9a-f]*'")
    big="bigint" if pg else "integer"
    plain="text" if pg else "text"
    metrics=("logical_cpus IS NULL AND cpu_percent IS NULL AND ram_total_mib IS NULL AND ram_available_mib IS NULL AND "
             "disk_total_mib IS NULL AND disk_free_mib IS NULL")
    measured=("logical_cpus IS NOT NULL AND cpu_percent IS NOT NULL AND ram_total_mib IS NOT NULL AND "
              "ram_available_mib IS NOT NULL AND disk_total_mib IS NOT NULL AND disk_free_mib IS NOT NULL AND "
              "logical_cpus BETWEEN 1 AND 65535 AND cpu_percent BETWEEN 0 AND 100 AND "
              "ram_total_mib BETWEEN 1 AND 4398046511104 AND ram_available_mib BETWEEN 0 AND ram_total_mib AND "
              "disk_total_mib BETWEEN 1 AND 4398046511104 AND disk_free_mib BETWEEN 0 AND disk_total_mib")
    return f"""CREATE TABLE {table} (
        seq integer NOT NULL PRIMARY KEY CHECK(seq BETWEEN 1 AND {MAX_RECORDS}),
        record_id {plain} NOT NULL UNIQUE CHECK({hex32}),
        utc_lower {big}, utc_upper {big},
        logical_cpus integer,cpu_percent integer,
        ram_total_mib {big},ram_available_mib {big},disk_total_mib {big},disk_free_mib {big},
        database_status {plain} NOT NULL,latency_ms integer,
        engine {plain} NOT NULL CHECK(engine IN ('ready','starting','not_started','unavailable','not_run')),
        fingerprint {plain} NOT NULL CHECK({hex64}),
        CHECK((utc_lower IS NULL AND utc_upper IS NULL) OR
              (utc_lower IS NOT NULL AND utc_upper IS NOT NULL AND utc_lower BETWEEN -1000000000000 AND 1000000000000
               AND utc_upper BETWEEN -1000000000000 AND 1000000000000 AND utc_upper-utc_lower BETWEEN 1 AND {MAX_DISPLAY_WIDTH+2})),
        CHECK(({metrics}) OR ({measured})),
        CHECK((database_status='ready' AND latency_ms IS NOT NULL AND latency_ms BETWEEN 0 AND 30000)
           OR (database_status='unavailable' AND latency_ms IS NULL))
    )"""
SQLITE_DDL=_ddl(SQLITE_TABLE,pg=False)
PG_DDL=_ddl(PG_TABLE,pg=True)


def _require(condition):
    if not condition:raise PermissionError(DENIED)


def _sqlite_check(c):
    # No user-workspace reuse or attached database. Exact dedicated table,
    # only its automatically created SQLite indexes may coexist.
    _require(not c.in_transaction and len(c.execute("PRAGMA database_list").fetchall())==1)
    rows=c.execute("SELECT type,name,sql FROM sqlite_master WHERE name NOT LIKE 'sqlite_autoindex_%' ORDER BY name").fetchall()
    return rows


def initialize_sqlite_candidate(c):
    """Explicit empty fixture/dedicated store only; never create in user DB."""
    rows=_sqlite_check(c)
    if not rows:
        c.execute(SQLITE_DDL)
    _require(_sqlite_check(c)==[("table",SQLITE_TABLE,SQLITE_DDL)])


class _TelemetryRepository:
    def __init__(self,c,guard):
        _require(callable(guard));self._con=c;self._guard=guard

    def _check(self):
        _require(self._guard() is True)

    def _decode(self,row):
        if row is None:return None
        seq=row[0]
        _require(type(seq) is int and 1<=seq<=MAX_RECORDS)
        return seq,MaintenanceTelemetryRecord(*row[1:])

    def _one(self,c,key):
        return self._decode(c.execute(f"SELECT {ALL_FIELDS} FROM {self.table} WHERE record_id={self.param}",(key,)).fetchone())

    def list_records(self):
        with self._transaction() as c:
            rows=[self._decode(row) for row in c.execute(
                f"SELECT {ALL_FIELDS} FROM {self.table} ORDER BY seq LIMIT {MAX_RECORDS+1}").fetchall()]
            _require(len(rows)<=MAX_RECORDS and [seq for seq,row in rows]==list(range(1,len(rows)+1)))
            return rows

    def append(self,record):
        _require(type(record) is MaintenanceTelemetryRecord)
        with self._transaction() as c:
            return self._append_in_transaction(c,record)

    def _append_in_transaction(self,c,record):
        _require(type(record) is MaintenanceTelemetryRecord)
        count,last=c.execute(f"SELECT count(*),max(seq) FROM {self.table}").fetchone()
        _require(type(count) is int and 0<=count<=MAX_RECORDS and (last or 0)==count)
        old=self._one(c,record.record_id)
        if old is not None:
            if old[1]!=record:raise TelemetryConflict("MAINTENANCE_TELEMETRY_ID_CONFLICT")
            return TelemetryAppend(old[0],False,False)
        if count==MAX_RECORDS:raise TelemetryFull(FULL)
        previous=c.execute(f"SELECT fingerprint FROM {self.table} WHERE seq={self.param}",(count,)).fetchone() if count else None
        seq=count+1
        placeholders=",".join([self.param]*(len(TELEMETRY_FIELDS)+1))
        _require(c.execute(f"INSERT INTO {self.table}({ALL_FIELDS}) VALUES ({placeholders})",(seq,*record.values)).rowcount==1)
        # Stores each explicit sample, dedups only identical operation IDs;
        # fingerprint change can later drive an owner notice, never action.
        return TelemetryAppend(seq,True,previous is None or previous[0]!=record.fingerprint)


class SQLiteMaintenanceTelemetry(_TelemetryRepository):
    table=SQLITE_TABLE;param="?"
    def __init__(self,c,guard):
        super().__init__(c,guard)
        _require(_sqlite_check(c)==[("table",SQLITE_TABLE,SQLITE_DDL)])

    @contextmanager
    def _transaction(self):
        self._check();_require(not self._con.in_transaction)
        self._con.execute("BEGIN IMMEDIATE")
        try:
            self._check()
            yield self._con
            self._check()
            self._con.commit()
        except BaseException:
            self._con.rollback()
            raise


class PostgreSQLMaintenanceTelemetry(_TelemetryRepository):
    """Dedicated QA or explicitly admitted native owner candidate, no normal startup."""
    table=PG_TABLE;param="%s"
    def __init__(self,c,guard,*,fixture=False,role_candidate=False,owner_foreground=False,_schedule_candidate=False):
        from psycopg.pq import TransactionStatus
        super().__init__(c,guard)
        self._status=TransactionStatus
        _require((fixture is True or (owner_foreground is True and role_candidate is True)) and type(role_candidate) is bool and type(_schedule_candidate) is bool
                 and (not _schedule_candidate or role_candidate is True) and c.info.dbname=="nova10" and c.autocommit and c.info.transaction_status==TransactionStatus.IDLE)
        _require(c.execute("""SELECT current_user,session_user,rolcanlogin,rolsuper,rolinherit,
            rolcreaterole,rolcreatedb,rolreplication,rolbypassrls FROM pg_catalog.pg_roles
            WHERE rolname=current_user""").fetchone()==(("nova10_maintenance_scheduler",)*2 if _schedule_candidate else ("nova10_maintenance",)*2 if role_candidate else (QA_ROLE,QA_ROLE))+(True,False,False,False,False,False,False))
        _require(c.execute("""SELECT count(*) FROM pg_catalog.pg_auth_members m JOIN pg_catalog.pg_roles r
            ON r.oid=m.member OR r.oid=m.roleid WHERE r.rolname=current_user""").fetchone()==(0,))

    @contextmanager
    def _transaction(self):
        self._check()
        _require(self._con.autocommit and self._con.info.transaction_status==self._status.IDLE)
        with self._con.transaction():
            self._con.execute("SET LOCAL search_path=pg_catalog")
            self._con.execute("SELECT pg_advisory_xact_lock(%s)",(LOCK_ID,))
            self._check()
            yield self._con
            self._check()
