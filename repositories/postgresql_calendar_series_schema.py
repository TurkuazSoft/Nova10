# Dosya Yolu: REPO_ROOT/repositories/postgresql_calendar_series_schema.py
# Amac: Kalici seri icin mevcut urun semasinda ayri ve tam dogrulanabilir DDL adayi
# Modul - Python Repository | Version: 0.1.0
"""Explicit schema extension only; no old-host access or user-data activation."""
from hashlib import sha256
import json
from repositories.calendar_series_repository import PG_SERIES,_create_series_schema
from repositories.postgresql_calendar_schema import _signature,product_calendar_state
from services.calendar_series import SERIES_FIELDS

FUNCTION="data.calendar_candidate_series_guard()"
DENIED="PG_CALENDAR_SERIES_SCHEMA_REFUSED"
# Pinned canonical PG17 catalog receipts; generated only from disposable fixture.
BASE_SHA="851c96f7296048f20a5540c283e40acae03f0b99f607a612b93d3d45e44c9346"
RESTORE_SHA="f47249a25961aca84ca1e4c08fa668c3734dc37d66fe0541e6dcd4e7214eb91f"


def _require(ok):
    if not ok:raise PermissionError(DENIED)


def _digest(c):
    # Existing calendar table signature contract is not changed. Verify the
    # series table and its exact revision trigger's full definition and ACL.
    result=_signature(c,PG_SERIES)
    result.append(c.execute("""SELECT tgname,tgenabled,pg_get_triggerdef(oid,false),tgfoid::regprocedure::text
      FROM pg_trigger WHERE tgrelid=%s::regclass AND NOT tgisinternal ORDER BY tgname COLLATE "C" """,(PG_SERIES,)).fetchall())
    result.append(c.execute("""SELECT pg_get_functiondef(oid),pg_get_userbyid(proowner),prosecdef,proconfig
      FROM pg_proc WHERE oid=%s::regprocedure""",(FUNCTION,)).fetchall())
    result.append(c.execute("""SELECT pg_get_userbyid(a.grantor),CASE WHEN a.grantee=0 THEN 'PUBLIC' ELSE pg_get_userbyid(a.grantee)::text END,
      a.privilege_type,a.is_grantable FROM pg_proc p CROSS JOIN LATERAL aclexplode(p.proacl) a
      WHERE p.oid=%s::regprocedure ORDER BY 1,2,3,4""",(FUNCTION,)).fetchall())
    return sha256(json.dumps(result,ensure_ascii=True,separators=(",",":")).encode("ascii")).hexdigest()


def product_calendar_series_state(admin):
    with admin.transaction():
        admin.execute("SET LOCAL search_path=pg_catalog")
        table,fn=admin.execute("SELECT to_regclass(%s),to_regprocedure(%s)",(PG_SERIES,FUNCTION)).fetchone()
        count=admin.execute("""SELECT count(*) FROM pg_proc p JOIN pg_namespace n ON n.oid=p.pronamespace
          WHERE n.nspname='data' AND p.proname='calendar_candidate_series_guard'""").fetchone()
        if table is None and fn is None and count==(0,):return "absent"
        _require(table is not None and fn is not None and count==(1,))
        actual=_digest(admin)
        if actual==BASE_SHA:return "data"
        if actual==RESTORE_SHA:return "restore"
        raise PermissionError(DENIED)


# @dev-id NOVA10-CALENDAR-016
# @purpose Explicit custody-bound extension of the already validated calendar schema.
# @reason An unknown/partial descriptor table, trigger or restore grant must never be adopted.
# @contract No legacy data edits, no production host activation, exact predecessor and final custody.
def ensure_product_calendar_series_schema(admin,*,custody,restore=False):
    _require(callable(custody) and type(restore) is bool)
    custody()
    _require(admin.execute("""SELECT current_database(),current_user,session_user,
        pg_catalog.host(inet_server_addr()),rolsuper FROM pg_catalog.pg_roles WHERE rolname=current_user""").fetchone()
        in (("nova10","nova10_bootstrap","nova10_bootstrap","127.0.0.1",True),
            ("nova10","nova10_qa_bootstrap","nova10_qa_bootstrap","127.0.0.1",True)))
    with admin.transaction():
        admin.execute("SELECT pg_catalog.pg_advisory_xact_lock(1852798561,2)")
        base=product_calendar_state(admin)
        _require(base in ("data","restore") and (not restore or base=="restore"))
        from repositories.postgresql_restore_grants import _state
        legacy=_state(admin)
        before=product_calendar_series_state(admin)
        if before=="absent":
            _create_series_schema(admin,qa=False)
            admin.execute("RESET ROLE")
            _require(product_calendar_series_state(admin)=="data")
        if restore and before!="restore":
            admin.execute("SET LOCAL ROLE nova10_owner")
            admin.execute(f"GRANT SELECT(owner_id,{','.join(SERIES_FIELDS)}), INSERT(owner_id,{','.join(SERIES_FIELDS)}) ON {PG_SERIES} TO nova10_restore")
            admin.execute("RESET ROLE")
            _require(product_calendar_series_state(admin)=="restore")
        _require(product_calendar_state(admin)==base and _state(admin)==legacy)
        custody()
        return "created" if before=="absent" else "extended" if restore and before=="data" else "existing"
