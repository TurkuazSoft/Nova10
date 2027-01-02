# Dosya Yolu: REPO_ROOT/tools/postgresql_local_restore_qa.py
# Amac: Gerçek owner-bound PG çalışma alanı yedek geri yükleme kabulü.
# Modul - Python QA | BURAK DEV STANDARD
import hashlib
from services.project_memory_session import WindowsAccountObservation
from tools.postgresql_local_model_qa import request,login,need
from tools.postgresql_local_workspace import workspace_listener


def restore_http(url,h,raw):
    """Explicit byte-bound preview and one-use restore to empty owner only."""
    headers={**h,"Content-Type":"application/json"}
    inspect="/api/workspace/backup/inspect"
    apply="/api/workspace/backup/restore"
    me,_=request(url,"GET","/api/auth/me",200,headers=h)
    need("workspace.backup" in me["permissions"] and
         "admin.panel.view" not in me["permissions"],"QA_PG_RESTORE_SCOPE")
    request(url,"POST",inspect,403,raw,{**headers,"X-Nova10-CSRF":"bad"})
    request(url,"POST",apply,409,raw,headers)
    preview,_=request(url,"POST",inspect,200,raw,headers)
    need(preview["restore_ready"] and preview["sha256"]==hashlib.sha256(raw).hexdigest()
         and preview["receipt"],"QA_PG_RESTORE_PREVIEW")
    receipt={**headers,"X-Nova10-Backup-Receipt":preview["receipt"]}
    request(url,"POST",apply,409,raw+b" ",receipt)
    request(url,"POST",apply,409,raw,receipt)
    preview,_=request(url,"POST",inspect,200,raw,headers)
    receipt={**headers,"X-Nova10-Backup-Receipt":preview["receipt"]}
    result,_=request(url,"POST",apply,200,raw,receipt)
    need(result["restored"]==preview["counts"],"QA_PG_RESTORE_COUNTS")
    exported,_=request(url,"GET","/api/workspace/backup/export",200,headers=h,raw=True)
    need(exported==raw,"QA_PG_RESTORE_EXACT")
    request(url,"POST",apply,409,raw,receipt)
    preview,_=request(url,"POST",inspect,200,raw,headers)
    need(preview["restore_ready"] is False and preview["receipt"] is None,"QA_PG_RESTORE_OVERWRITE")


def verify_restore_linux(port,passwords,admin):
    """Real PG schema/ACL upgrade, owner C restore and exact A preservation."""
    from repositories.postgresql_restore_grants import ensure_product_restore_grants
    from repositories.postgresql_product_identity import enroll_new_owner
    from tools.postgresql_workspace_host import _open_workspace_roles
    import psycopg
    a=WindowsAccountObservation("a"*64,(1,2),1)
    c=WindowsAccountObservation("c"*64,(5,6),3)
    state=[a]
    custody=lambda:None
    # Existing no-grant cluster, explicit trusted fixture enablement.
    calls=0
    def revoked():
        nonlocal calls
        calls+=1
        if calls==2:raise PermissionError("QA_PG_RESTORE_SCOPE_REVOKED")
    try:ensure_product_restore_grants(admin,custody=revoked)
    except PermissionError:pass
    else:raise RuntimeError("QA_PG_RESTORE_GRANT_ROLLBACK")
    need(calls==2,"QA_PG_RESTORE_GRANT_ROLLBACK")
    need(ensure_product_restore_grants(admin,custody=custody)=="created","QA_PG_RESTORE_GRANTS")
    need(ensure_product_restore_grants(admin,custody=custody)=="existing","QA_PG_RESTORE_GRANTS")
    # Unexpected ACL is refused, never silently repaired. Only our test
    # injection is removed after proving the rejection.
    admin.execute("GRANT SELECT ON data.knowledge_collections TO nova10_restore")
    try:
        try:ensure_product_restore_grants(admin,custody=custody)
        except PermissionError:pass
        else:raise RuntimeError("QA_PG_RESTORE_ACL_REFUSAL")
        need(admin.execute("SELECT has_table_privilege('nova10_restore','data.knowledge_collections','SELECT')").fetchone()==(True,),
             "QA_PG_RESTORE_ACL_REFUSAL")
    finally:admin.execute("REVOKE SELECT ON data.knowledge_collections FROM nova10_restore")
    need(ensure_product_restore_grants(admin,custody=custody)=="existing","QA_PG_RESTORE_GRANTS")
    enroll_new_owner(admin,c,"Fixture C",fixture=True)
    with psycopg.connect(host="127.0.0.1",port=port,dbname="nova10",user="nova10_restore",
                         password=passwords["nova10_restore"],autocommit=True) as role:
        # Column-level restore permissions are not table-wide or system access.
        for sql in ("SELECT * FROM system.accounts","SELECT * FROM data.knowledge_collections",
                    "SELECT * FROM data.preference_candidate_job_read"):
            try:role.execute(sql)
            except psycopg.errors.InsufficientPrivilege:pass
            else:raise RuntimeError("QA_PG_RESTORE_ROLE")
        need(role.execute("SELECT id FROM data.preference_candidate_projects").fetchall()==[],
             "QA_PG_RESTORE_UNBOUND")
    with _open_workspace_roles(port,passwords.__getitem__,observe=lambda:state[0],
                               custody=custody,enable_restore=True) as host:
        with workspace_listener(host,{}) as url:
            h=login(url,host)
            raw,_=request(url,"GET","/api/workspace/backup/export",200,headers=h,raw=True)
            state[0]=c
            request(url,"POST","/api/workspace/backup/inspect",403,raw,
                    {**h,"Content-Type":"application/json"})
            hc=login(url,host);restore_http(url,hc,raw)
            state[0]=a
            h=login(url,host)
            saved,_=request(url,"GET","/api/workspace/backup/export",200,headers=h,raw=True)
            need(saved==raw,"QA_PG_RESTORE_SOURCE")
    return "PASS"
