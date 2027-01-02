# Dosya Yolu: REPO_ROOT/tools/postgresql_knowledge_qa.py
# Amac: Gercek PostgreSQL ile owner-scope bilgi tabani adapter kabul testi.
# Modul - Python QA | BURAK DEV STANDARD
"""Disposable existing PostgreSQL CI, synthetic parser receipt only."""
import json
import os
from pathlib import Path
from tempfile import TemporaryDirectory
import secrets

from repositories.postgresql_knowledge import PostgreSQLKnowledgeStore, create_knowledge_schema, TABLES
from repositories.sqlite_knowledge import SQLiteKnowledge
from tools.test_pdf_document_contract import SOURCE, SHA, fixture
from tools.postgresql_workspace_preferences_qa import require

ROLE = "nova10_qa_knowledge"
A = "a" * 32
B = "b" * 32
C = "c" * 32
D = "d" * 32


def exercise_knowledge(*, admin, params, data, admission, session, pair, set_observation,
                       obs_a, obs_b, owner_a, owner_b, set_final_observation_loss):
    import psycopg
    password=secrets.token_hex(32)
    admin.execute(f"CREATE ROLE {ROLE} LOGIN NOSUPERUSER NOBYPASSRLS NOINHERIT PASSWORD '{password}'")
    create_knowledge_schema(admin, qa=True)
    admin.execute(f"INSERT INTO {TABLES[0]}(owner_id) VALUES (%s),(%s)",(owner_a,owner_b))
    native=json.dumps(fixture()).encode()

    with TemporaryDirectory(prefix="nova10-pg-knowledge-") as temp, \
            psycopg.connect(**params,user=ROLE,password=password) as conn:
        store=PostgreSQLKnowledgeStore(conn,admission,role=ROLE)
        sqlite=SQLiteKnowledge(Path(temp)/"knowledge.db")
        sqlite.initialize()
        set_observation(obs_a)
        token,proof=pair()
        def call(method,*args,write=False):
            run=session.run_bound_write if write else session.run_bound
            return run(token,proof,lambda binding:getattr(store.bind(binding),method)(*args))
        def compare(method,*args,write=False):
            got=call(method,*args,write=write)
            expected=getattr(sqlite,method)(*args)
            require(got==expected,"PG_KNOWLEDGE_PARITY_"+method.upper())
            return got
        def denied(operation, kind=PermissionError, code=None):
            try:
                operation()
            except kind as exc:
                if code is not None:
                    require(code in str(exc),"PG_KNOWLEDGE_ERROR_CODE")
            else:
                raise RuntimeError("PG_KNOWLEDGE_UNEXPECTED_SUCCESS")

        compare("create_collection",A,"Türkçe Parçalar",write=True)
        compare("create_collection",B,"Diğer",write=True)
        compare("list_collections")
        compare("add_document",A,"catalog.pdf",SOURCE,native,write=True)
        compare("add_document",A,"duplicate.pdf",SOURCE,native,write=True)
        compare("list_documents",A)
        compare("list_documents",B)
        hit=compare("search",A,"9807289880")[0]
        compare("preview_page",A,SHA,1)
        scan=compare("preview_page",A,SHA,3)
        selected=compare("selected_ocr_page",A,SHA,3,scan["text_sha"],0)
        require(selected.source==SOURCE and selected.page_count==3,"PG_SELECTED_OCR_SOURCE")
        denied(lambda:call("selected_ocr_page",A,SHA,1,hit["text_sha"],0),ValueError,"OCR_TEXT_PAGE")
        denied(lambda:call("selected_ocr_page",A,SHA,3,scan["text_sha"],1),ValueError,"PAGE_CHANGED")
        compare("correct_page",A,SHA,1,"OEM 123456789 Türkçe",hit["text_sha"],write=True)
        page=compare("preview_page",A,SHA,1)
        compare("correct_page",A,SHA,1,"OEM 987654321",page["text_sha"],write=True)
        backup=compare("export_document",A,SHA)
        require(owner_a.encode() not in backup and A.encode() not in backup,"PG_KNOWLEDGE_BACKUP_SCOPE")
        # Exercise the actual owner service against the real FORCE RLS
        # store. Fixed RGB/receipt transport only, not a native qualification.
        from unittest.mock import Mock
        from services.knowledge_owner import KnowledgeOwner
        from tools.test_knowledge_owner import SelectedRasterBridge,SelectedOcrBridge,SELECTED_SHA
        raster=SelectedRasterBridge();ocr=SelectedOcrBridge();ocr.arm()
        preview_owner=KnowledgeOwner(store,Mock(),session,ocr_bridge=ocr,raster_bridge=raster)
        try:
            fields={"collection":A,"sha256":SHA,"page":3,"expected_sha256":scan["text_sha"],
                    "expected_revision":0,"confirm":True}
            from controllers.postgresql_workspace_controller import PostgreSQLWorkspaceController
            from controllers.web_workspace_controller import KNOWLEDGE_PDF_OCR_PREVIEW_PATH
            controller=PostgreSQLWorkspaceController(session,Mock(),psycopg.Error,backup=Mock(),
                local_admission=admission,knowledge_owner=preview_owner)
            origin="http://127.0.0.1:12345"
            headers={"Origin":origin,"Host":"127.0.0.1:12345","Cookie":"nova10_workspace_session="+token,
                "X-Nova10-CSRF":proof,"Content-Type":"application/json"}
            def route(method,path,body=None,h=headers,code=200):
                response=controller.handle(method,path,h,b"" if body is None else json.dumps(body).encode(),origin=origin)
                require(response.status==code,"PG_SELECTED_OCR_HTTP_"+str(response.status)+"_EXPECTED_"+str(code))
                return json.loads(response.body)
            me=route("GET","/api/auth/me")
            require("knowledge.ocr.pdf_preview" in me["permissions"] and "admin.panel.view" not in me["permissions"],
                    "PG_SELECTED_OCR_HTTP_ADMISSION")
            png_only=PostgreSQLWorkspaceController(session,Mock(),psycopg.Error,backup=Mock(),
                local_admission=admission,knowledge_owner=KnowledgeOwner(store,Mock(),session,ocr_bridge=ocr))
            answer=png_only.handle("POST",KNOWLEDGE_PDF_OCR_PREVIEW_PATH,headers,json.dumps(fields).encode(),origin=origin)
            require(answer.status==403,"PG_SELECTED_OCR_HTTP_PNG_ONLY")
            require("knowledge.ocr.pdf_preview" not in json.loads(png_only.handle(
                "GET","/api/auth/me",headers,b"",origin=origin).body)["permissions"],"PG_SELECTED_OCR_HTTP_PNG_STATUS")
            route("POST",KNOWLEDGE_PDF_OCR_PREVIEW_PATH,fields,h={**headers,"X-Nova10-CSRF":"bad"},code=403)
            for change in ({"confirm":False},{"expected_revision":1},{"page":1},{"path":"bad"},{"data_base64":"bad"}):
                route("POST",KNOWLEDGE_PDF_OCR_PREVIEW_PATH,{**fields,**change},code=400)
            require(raster.calls==0,"PG_SELECTED_OCR_HTTP_INVALID_STARTED")
            job=route("POST",KNOWLEDGE_PDF_OCR_PREVIEW_PATH,fields,code=202)
            preview_owner._thread.join(8)
            require(not preview_owner._thread.is_alive(),"PG_SELECTED_OCR_WORKER_TIMEOUT")
            completed=route("GET","/api/knowledge/status")["job"]
            require(completed["job_id"]==job["job_id"] and completed["phase"]=="completed",
                    "PG_SELECTED_OCR_OWNER_JOB")
            result=completed["result"]
            require(result["source_sha256"]==SHA and result["page"]==3 and result["page_count"]==3
                    and result["raster"]["sha256"]==SELECTED_SHA and result["original_page_sha"]==scan["original_sha"]
                    and not result["verified"] and not result["persisted"] and ocr.calls==1,
                    "PG_SELECTED_OCR_OWNER_PREVIEW")
            require(compare("export_document",A,SHA)==backup,"PG_SELECTED_OCR_OWNER_UNCHANGED")
            require(route("POST","/api/knowledge/cancel",{"job_id":job["job_id"],"confirm":True})["cancelled"],
                    "PG_SELECTED_OCR_OWNER_CANCEL")
            require("result" not in route("GET","/api/knowledge/status")["job"],
                    "PG_SELECTED_OCR_OWNER_DISCARD")
        finally:
            raster.release.set();ocr.release.set()
            require(preview_owner.stop(),"PG_SELECTED_OCR_OWNER_STOP")

        compare("restore_document",B,backup,native,write=True)
        require(compare("export_document",B,SHA)==backup,"PG_KNOWLEDGE_RESTORE_DIGEST")
        denied(lambda:call("restore_document",B,backup,native,write=True),ValueError,"ALREADY_EXISTS")
        denied(lambda:call("correct_page",A,SHA,1,"stale",hit["text_sha"],write=True),ValueError,"PAGE_CHANGED")
        compare("create_collection",C,"Yalnız A",write=True)

        old_binding=session.run_bound(token,proof,lambda binding:binding)
        set_observation(obs_b)
        denied(lambda:call("list_collections"))
        token,proof=pair()
        require(call("list_collections")==(),"PG_KNOWLEDGE_B_EMPTY")
        denied(lambda:call("preview_page",C,SHA,1),ValueError,"COLLECTION_MISSING")
        denied(lambda:call("selected_ocr_page",C,SHA,3,scan["text_sha"],0),ValueError,"COLLECTION_MISSING")
        denied(lambda:store.bind(old_binding).selected_ocr_page(A,SHA,3,scan["text_sha"],0))
        call("create_collection",A,"B farklı",write=True)
        call("add_document",A,"b.pdf",SOURCE,native,write=True)
        require(call("search",A,"9807289880")[0]["name"]=="b.pdf","PG_KNOWLEDGE_B_SCOPE")
        require(call("search",A,"987654321")==(),"PG_KNOWLEDGE_B_NO_A_REVISION")
        denied(lambda:store.bind(old_binding).list_collections())
        b_backup=call("export_document",A,SHA)
        set_observation(obs_a)
        token,proof=pair()
        require(call("export_document",A,SHA)==backup,"PG_KNOWLEDGE_A_UNCHANGED")
        require(call("search",A,"987654321")[0]["revision"]==2,"PG_KNOWLEDGE_A_REVISION")

        # A failed final native observation after the actual SQL INSERT must
        # roll back the entire restore, including pages and revision chain.
        call("create_collection",D,"Rollback",write=True)
        set_final_observation_loss(3)
        try:
            denied(lambda:call("restore_document",D,backup,native,write=True))
        finally:
            set_final_observation_loss(None)
        require(call("list_documents",D)==(),"PG_KNOWLEDGE_RESTORE_ROLLBACK")
        require(call("export_document",A,SHA)==backup,"PG_KNOWLEDGE_SOURCE_UNCHANGED")
        require(call("restore_document",D,backup,native,write=True)["revisions"]==2,"PG_KNOWLEDGE_RETRY")
        require(call("export_document",D,SHA)==backup,"PG_KNOWLEDGE_RETRY_EXACT")

        # Two physical connections: the same owner's per-owner writer
        # guard is locked, but another owner's guard remains independent.
        with psycopg.connect(**params,user=ROLE,password=password) as competing:
            def verify_writer(binding):
                with store.transaction(binding,write=True):
                    try:
                        with competing.transaction():
                            competing.execute("SET LOCAL lock_timeout='150ms'")
                            competing.execute("SELECT set_config('nova10.owner_id',%s,true)",(owner_a,))
                            competing.execute(f"SELECT owner_id FROM {TABLES[0]} FOR UPDATE")
                    except psycopg.errors.LockNotAvailable:
                        pass
                    else:
                        raise RuntimeError("PG_KNOWLEDGE_WRITER_NOT_LOCKED")
                    with competing.transaction():
                        competing.execute("SET LOCAL lock_timeout='150ms'")
                        competing.execute("SELECT set_config('nova10.owner_id',%s,true)",(owner_b,))
                        require(competing.execute(f"SELECT owner_id::text FROM {TABLES[0]} FOR UPDATE").fetchone()==(owner_b,),
                                "PG_KNOWLEDGE_SEPARATE_WRITER")
            session.run_bound_write(token,proof,verify_writer)

        # The dedicated role cannot read system data, write originals or
        # assume the table-owner role; absence of owner context reads no rows.
        for table in TABLES:
            require(conn.execute(f"SELECT count(*) FROM {table}").fetchone()==(0,),"PG_KNOWLEDGE_UNSCOPED")
        for query in ("SELECT * FROM system.accounts", "SET ROLE nova10_qa_owner",
                      f"UPDATE {TABLES[2]} SET name='tamper'", f"DELETE FROM {TABLES[4]}",
                      f"ALTER TABLE {TABLES[1]} DISABLE ROW LEVEL SECURITY"):
            denied(lambda:conn.execute(query),psycopg.errors.InsufficientPrivilege)
        with conn.transaction():
            conn.execute("SELECT set_config('nova10.owner_id',%s,true)",(owner_a,))
            denied(lambda:conn.execute(f"INSERT INTO {TABLES[1]}(owner_id,id,label) VALUES (%s,%s,%s)",
                                       (owner_b,B,"forged")),psycopg.errors.InsufficientPrivilege)
            # Transaction abort is expected, context manager rolls back.
        set_observation(obs_b)
        token,proof=pair()
        require(call("export_document",A,SHA)==b_backup,"PG_KNOWLEDGE_B_UNCHANGED")
        set_observation(obs_a)
        token,proof=pair()

    # Exercise the real existing HTTP controller and worker with a separate
    # connection/session, not a separate product entry point.
    from tools.postgresql_knowledge_http_qa import verify_knowledge_http
    with psycopg.connect(**params,user=ROLE,password=password) as http_connection:
        def set_b_active(active):
            admin.execute("UPDATE system.workspace_owner_enrollments SET active=%s,revision=revision+1 WHERE owner_id=%s",
                          (active,owner_b))
        def poison_connection():
            http_connection.execute("SELECT set_config('nova10.owner_id',%s,false)",(owner_b,))
        http_receipt=verify_knowledge_http(PostgreSQLKnowledgeStore(http_connection,admission,role=ROLE),
            admission,set_observation,obs_a,obs_b,A,C,backup,b_backup,set_b_active,poison_connection)
    # Explicit developer browser run, never an ordinary setup/CI startup.
    # Real PG data/knowledge ports, fixed public PNG and real pinned Linux OCR.
    if os.environ.get("NOVA10_OCR_BROWSER_QA"):
        from tools.verify_postgresql_ocr_browser import verify_ocr_browser
        with psycopg.connect(**params,user=ROLE,password=password) as browser_connection:
            http_receipt.update(verify_ocr_browser(
                PostgreSQLKnowledgeStore(browser_connection,admission,role=ROLE),data,admission,
                set_observation,obs_a,obs_b,Path(os.environ["NOVA10_OCR_BROWSER_QA"]),
                Path(os.environ["NOVA10_OCR_BROWSER_TESSDATA"]) if os.name=="posix" else None))
        set_observation(obs_b)
        token,proof=pair()
        with psycopg.connect(**params,user=ROLE,password=password) as b_check:
            b_store=PostgreSQLKnowledgeStore(b_check,admission,role=ROLE)
            require(session.run_bound(token,proof,lambda b:b_store.bind(b).export_document(A,SHA))==b_backup,
                    "PG_OCR_BROWSER_B_UNCHANGED")
    set_observation(obs_a)
    token,proof=pair()

    # Reopen actual connection, same enrollment, identical persisted bytes.
    with psycopg.connect(**params,user=ROLE,password=password) as reopened:
        store=PostgreSQLKnowledgeStore(reopened,admission,role=ROLE)
        require(session.run_bound(token,proof,lambda binding:store.bind(binding).export_document(A,SHA))==backup,
                "PG_KNOWLEDGE_REOPEN")
        # A pre-existing session-level owner context poisons the connection.
        reopened.execute("SELECT set_config('nova10.owner_id',%s,false)",(owner_b,))
        denied(lambda:session.run_bound(token,proof,lambda binding:store.bind(binding).list_collections()),
               RuntimeError,"CONTEXT_STALE")
        require(reopened.closed,"PG_KNOWLEDGE_POISON_CLOSED")
    return {"knowledge_repository_parity":"PASS","knowledge_owner_scope":"PASS",
            "knowledge_revision_backup_roundtrip":"PASS","knowledge_final_owner_rollback":"PASS",
            "knowledge_role_and_context":"PASS","knowledge_reopen":"PASS",
            "knowledge_owner_writer_lock":"PASS","selected_pdf_owner_repository_scope":"PASS","selected_pdf_owner_dispatch":"PASS",**http_receipt}
