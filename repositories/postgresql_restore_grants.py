# Dosya Yolu: REPO_ROOT/repositories/postgresql_restore_grants.py
# Amac: Açık yerel onayla sabit PostgreSQL restore rolü için en dar ACL.
# Modul - Python Repository | BURAK DEV STANDARD
"""Only the trusted native bootstrap after explicit workspace opt-in.

No table/row migration, role creation, broad grants, repair, or ordinary
data role change. An incomplete/foreign ACL is refused rather than repaired.
"""
from repositories.postgresql_workspace_backup_port import _PROJECTIONS
from repositories.postgresql_workspace_preferences import JOB_READ_TABLE
from services.workspace_backup import TABLES

PRODUCT_RESTORE_ROLE="nova10_restore"
REFUSED="WORKSPACE_RESTORE_GRANTS_REFUSED"


def _require(ok):
    if not ok:raise PermissionError(REFUSED)


def _columns():
    expected=set()
    for table,columns in TABLES.items():
        relation,_=_PROJECTIONS[table]
        schema,name=relation.split(".")
        selection=("owner_id",*columns)
        if table=="chat_jobs":selection+=("job_order",)
        for col in selection:
            expected.add((schema,name,col,"SELECT",False))
        for col in (columns[1:] if table=="workspace_settings" else selection):
            expected.add((schema,name,col,"UPDATE" if table=="workspace_settings" else "INSERT",False))
    return expected


def _state(c):
    role=PRODUCT_RESTORE_ROLE
    row=c.execute("""SELECT rolcanlogin,rolinherit,rolsuper,rolcreaterole,rolcreatedb,
        rolreplication,rolbypassrls FROM pg_catalog.pg_roles WHERE rolname=%s""",(role,)).fetchone()
    _require(row==(True,False,False,False,False,False,False))
    _require(c.execute("""SELECT count(*) FROM pg_catalog.pg_auth_members m
        JOIN pg_catalog.pg_roles r ON r.oid=m.member OR r.oid=m.roleid WHERE r.rolname=%s""",(role,)).fetchone()==(0,))
    def acl(query):
        return set(c.execute(query,(role,)).fetchall())
    schemas=acl("""SELECT n.nspname,a.privilege_type,a.is_grantable
        FROM pg_catalog.pg_namespace n CROSS JOIN LATERAL pg_catalog.aclexplode(n.nspacl) a
        JOIN pg_catalog.pg_roles r ON r.oid=a.grantee WHERE r.rolname=%s""")
    _require(not acl("""SELECT n.nspname,t.relname,a.privilege_type,a.is_grantable
        FROM pg_catalog.pg_class t JOIN pg_catalog.pg_namespace n ON n.oid=t.relnamespace
        CROSS JOIN LATERAL pg_catalog.aclexplode(t.relacl) a
        JOIN pg_catalog.pg_roles r ON r.oid=a.grantee WHERE r.rolname=%s"""))
    _require(not acl("""SELECT n.nspname,p.proname,a.privilege_type,a.is_grantable
        FROM pg_catalog.pg_proc p JOIN pg_catalog.pg_namespace n ON n.oid=p.pronamespace
        CROSS JOIN LATERAL pg_catalog.aclexplode(p.proacl) a
        JOIN pg_catalog.pg_roles r ON r.oid=a.grantee WHERE r.rolname=%s"""))
    columns=acl("""SELECT n.nspname,t.relname,col.attname,a.privilege_type,a.is_grantable
        FROM pg_catalog.pg_attribute col JOIN pg_catalog.pg_class t ON t.oid=col.attrelid
        JOIN pg_catalog.pg_namespace n ON n.oid=t.relnamespace
        CROSS JOIN LATERAL pg_catalog.aclexplode(col.attacl) a
        JOIN pg_catalog.pg_roles r ON r.oid=a.grantee WHERE r.rolname=%s""")
    # Current exact product tables, all FORCE RLS, fixed owner. No extra
    # policy applying to PUBLIC or restore (except our terminal-only policy).
    terminal=[]
    for relation,_ in _PROJECTIONS.values():
        schema,name=relation.split(".")
        _require(c.execute("""SELECT relrowsecurity,relforcerowsecurity,
            pg_catalog.pg_get_userbyid(relowner) FROM pg_catalog.pg_class WHERE oid=%s::regclass""",
            (relation,)).fetchone()==(True,True,"nova10_owner"))
        policies=c.execute("""SELECT policyname,permissive,roles::text,cmd,qual,with_check
            FROM pg_catalog.pg_policies WHERE schemaname=%s AND tablename=%s
            AND ('public'=ANY(roles) OR %s=ANY(roles)) ORDER BY policyname""",
            (schema,name,role)).fetchall()
        owner=[x for x in policies if x[0]=="owner_only"]
        _require(len(owner)==1 and owner[0][1:4]==("PERMISSIVE","{public}","ALL")
                 and owner[0][4]==owner[0][5])
        # Exact canonical deparse of the shared schema's owner expression.
        expression="".join(owner[0][4].split()) if owner[0][4] else ""
        _require(expression=="(owner_id=(NULLIF(current_setting('nova10.owner_id'::text,true),''::text))::uuid)")
        other=[x for x in policies if x[0]!="owner_only"]
        if relation==JOB_READ_TABLE:
            terminal=other
        else:_require(not other)
    from repositories.postgresql_calendar_schema import product_calendar_state,TABLE
    from services.scheduler_calendar import FIELDS
    calendar_columns=set()
    if product_calendar_state(c)=="restore":
        schema,name=TABLE.split(".")
        calendar_columns={(schema,name,k,privilege,False) for k in ("owner_id",*FIELDS) for privilege in ("SELECT","INSERT")}
    from repositories.postgresql_calendar_series_schema import product_calendar_series_state,PG_SERIES
    from services.calendar_series import SERIES_FIELDS
    if product_calendar_series_state(c)=="restore":
        _require(product_calendar_state(c)=="restore")
        schema,name=PG_SERIES.split(".")
        calendar_columns|={(schema,name,k,privilege,False) for k in ("owner_id",*SERIES_FIELDS) for privilege in ("SELECT","INSERT")}
    if not terminal:
        # Calendar-only restore is not legacy restore. Schema usage without
        # exact calendar columns is a partial grant, never adopted.
        expected_schemas={("data","USAGE",False)} if calendar_columns else set()
        _require(schemas==expected_schemas and columns==calendar_columns)
        return "absent"
    _require(schemas=={("data","USAGE",False)} and columns==(_columns()|calendar_columns) and len(terminal)==1)
    name,permissive,roles,cmd,qual,check=terminal[0]
    _require((name,permissive,roles,cmd,qual)==("restore_terminal_only","RESTRICTIVE","{nova10_restore}","INSERT",None)
             and "".join(check.split())=="(status=ANY(ARRAY['completed'::text,'failed'::text]))")
    return "ready"


def ensure_product_restore_grants(admin, *, custody):
    """Idempotent exact grant only; caller separately owns local cluster/job."""
    _require(callable(custody))
    custody()
    _require(admin.execute("""SELECT current_database(),current_user,session_user,
        pg_catalog.host(inet_server_addr()),rolsuper FROM pg_catalog.pg_roles WHERE rolname=current_user""").fetchone()
        in (("nova10","nova10_bootstrap","nova10_bootstrap","127.0.0.1",True),
            ("nova10","nova10_qa_bootstrap","nova10_qa_bootstrap","127.0.0.1",True)))
    with admin.transaction():
        admin.execute("SELECT pg_catalog.pg_advisory_xact_lock(1852798561,2)")
        if _state(admin)=="ready":
            custody()
            return "existing"
        role=PRODUCT_RESTORE_ROLE
        admin.execute("SET LOCAL ROLE nova10_owner")
        admin.execute(f"GRANT USAGE ON SCHEMA data TO {role}")
        for table,columns in TABLES.items():
            relation,_=_PROJECTIONS[table]
            selection=("owner_id",*columns)
            if table=="chat_jobs":selection+=("job_order",)
            admin.execute(f"GRANT SELECT({','.join(selection)}) ON {relation} TO {role}")
            if table=="workspace_settings":
                admin.execute(f"GRANT UPDATE({','.join(columns[1:])}) ON {relation} TO {role}")
            else:admin.execute(f"GRANT INSERT({','.join(selection)}) ON {relation} TO {role}")
        admin.execute(f"CREATE POLICY restore_terminal_only ON {JOB_READ_TABLE} AS RESTRICTIVE FOR INSERT TO {role} WITH CHECK (status IN ('completed','failed'))")
        admin.execute("RESET ROLE")
        _require(_state(admin)=="ready")
        custody()
    return "created"
