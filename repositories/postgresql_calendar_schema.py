# Dosya Yolu: REPO_ROOT/repositories/postgresql_calendar_schema.py
# Amac: Urun rol yapisinda takvim semasi icin sinirli, dogrulanabilir surum kapisi
# Modul - Python Repository | Version: 0.1.0
# Aciklama: Var olan aktif veriye dokunmadan yalniz acik custody ile yeni tablo/ACL.
# Bagimli Oldugu Katman: PostgreSQLCalendarRepository | Product restore grants
import hashlib
import json

from repositories.postgresql_calendar_repository import TABLE, _create_calendar_schema
from services.scheduler_calendar import FIELDS

DENIED="PG_CALENDAR_SCHEMA_REFUSED"
# Canonical PostgreSQL 17 catalog receipt for the exact fixed DDL.
BASE_SHA="c89ccb2c8fded2cdaedb9a196afb6b8c2de7366c5edc1c8fc906c8544bc35de5"
RESTORE_SHA="021388c70b7234adb0fd5cb03759277f7efccc8693bcea6cf057b1677172eda7"


def _require(ok):
    if not ok:raise PermissionError(DENIED)


def _signature(c):
    """Catalog only. No data/credentials; search_path must be pg_catalog."""
    result=[]
    def rows(sql):
        result.append(c.execute(sql,(TABLE,)).fetchall())
    rows("""SELECT relkind,relpersistence,relrowsecurity,relforcerowsecurity,
        pg_get_userbyid(relowner),relispartition FROM pg_class WHERE oid=%s::regclass""")
    rows("""SELECT a.attnum,a.attname,format_type(a.atttypid,a.atttypmod),a.attnotnull,
        a.attidentity,a.attgenerated,a.attisdropped,co.collname,pg_get_expr(d.adbin,d.adrelid)
        FROM pg_attribute a LEFT JOIN pg_attrdef d ON d.adrelid=a.attrelid AND d.adnum=a.attnum
        LEFT JOIN pg_collation co ON co.oid=a.attcollation
        WHERE a.attrelid=%s::regclass AND a.attnum>0 ORDER BY a.attnum""")
    rows("""SELECT conname,contype,convalidated,condeferrable,condeferred,pg_get_constraintdef(oid,false)
        FROM pg_constraint WHERE conrelid=%s::regclass ORDER BY conname COLLATE "C" """)
    rows("""SELECT pg_get_indexdef(indexrelid),indisvalid,indisready
        FROM pg_index WHERE indrelid=%s::regclass ORDER BY pg_get_indexdef(indexrelid) COLLATE "C" """)
    rows("""SELECT polname,polpermissive,polcmd,
        ARRAY(SELECT CASE WHEN r=0 THEN 'PUBLIC' ELSE pg_get_userbyid(r)::text END FROM unnest(polroles) r ORDER BY 1),
        pg_get_expr(polqual,polrelid),pg_get_expr(polwithcheck,polrelid)
        FROM pg_policy WHERE polrelid=%s::regclass ORDER BY polname COLLATE "C" """)
    rows("""SELECT pg_get_userbyid(a.grantor),CASE WHEN a.grantee=0 THEN 'PUBLIC' ELSE pg_get_userbyid(a.grantee)::text END,
        a.privilege_type,a.is_grantable FROM pg_class t CROSS JOIN LATERAL aclexplode(t.relacl) a
        WHERE t.oid=%s::regclass ORDER BY 1,2,3,4""")
    rows("""SELECT col.attname,pg_get_userbyid(a.grantor),CASE WHEN a.grantee=0 THEN 'PUBLIC' ELSE pg_get_userbyid(a.grantee)::text END,
        a.privilege_type,a.is_grantable FROM pg_attribute col CROSS JOIN LATERAL aclexplode(col.attacl) a
        WHERE col.attrelid=%s::regclass ORDER BY 1,2,3,4,5""")
    rows("""SELECT tgname FROM pg_trigger WHERE tgrelid=%s::regclass AND NOT tgisinternal ORDER BY 1""")
    rows("""SELECT rulename FROM pg_rewrite WHERE ev_class=%s::regclass ORDER BY 1""")
    rows("""SELECT inhparent::regclass::text FROM pg_inherits WHERE inhrelid=%s::regclass ORDER BY 1""")
    return result


def _digest(c):
    return hashlib.sha256(json.dumps(_signature(c),ensure_ascii=True,separators=(",",":")).encode("ascii")).hexdigest()


def product_calendar_state(admin):
    with admin.transaction():
        admin.execute("SET LOCAL search_path=pg_catalog")
        if admin.execute("SELECT to_regclass(%s)",(TABLE,)).fetchone()==(None,):return "absent"
        actual=_digest(admin)
        if actual==BASE_SHA:return "data"
        if actual==RESTORE_SHA:return "restore"
        raise PermissionError(DENIED)


# @dev-id NOVA10-CALENDAR-008
# @purpose Explicit idempotent product-layout calendar extension under existing bootstrap custody.
# @reason Never adopt partial or tampered DDL, or overwrite existing calendar/user data.
# @contract Shared DDL, exact versioned catalog/ACL receipts, rollback on final custody loss.
def ensure_product_calendar_schema(admin,*,custody,restore=False):
    _require(callable(custody) and type(restore) is bool)
    custody()
    _require(admin.execute("""SELECT current_database(),current_user,session_user,
        pg_catalog.host(inet_server_addr()),rolsuper FROM pg_catalog.pg_roles WHERE rolname=current_user""").fetchone()
        in (("nova10","nova10_bootstrap","nova10_bootstrap","127.0.0.1",True),
            ("nova10","nova10_qa_bootstrap","nova10_qa_bootstrap","127.0.0.1",True)))
    with admin.transaction():
        admin.execute("SELECT pg_catalog.pg_advisory_xact_lock(1852798561,2)")
        before=product_calendar_state(admin)
        if before=="absent":
            _create_calendar_schema(admin,qa=False)
            admin.execute("RESET ROLE")
            _require(product_calendar_state(admin)=="data")
        if before=="restore":
            from repositories.postgresql_restore_grants import ensure_product_restore_grants
            _require(ensure_product_restore_grants(admin,custody=custody)=="existing")
        if restore and before!="restore":
            from repositories.postgresql_restore_grants import ensure_product_restore_grants
            # Reuse the existing narrow legacy restore grant and schema check.
            ensure_product_restore_grants(admin,custody=custody)
            admin.execute("SET LOCAL ROLE nova10_owner")
            admin.execute(f"GRANT SELECT(owner_id,{','.join(FIELDS)}), INSERT(owner_id,{','.join(FIELDS)}) ON {TABLE} TO nova10_restore")
            admin.execute("RESET ROLE")
            _require(product_calendar_state(admin)=="restore")
            _require(ensure_product_restore_grants(admin,custody=custody)=="existing")
        custody()
        return "created" if before=="absent" else "extended" if restore and before=="data" else "existing"
