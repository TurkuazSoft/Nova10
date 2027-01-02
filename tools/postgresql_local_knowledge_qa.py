# Dosya Yolu: REPO_ROOT/tools/postgresql_local_knowledge_qa.py
# Amac: Gerçek PG ve native PDF belge yönetimi kabulü.
# Modul - Python QA | BURAK DEV STANDARD
import base64
import hashlib
import time

SOURCE_SHA="33643e390a3bb99243fb8b8bb2e6ba5d5f82d36a500b53bade800849bf9347f0"


def need(ok,code):
    if not ok:
        raise RuntimeError(code)


def verify_native_knowledge(url,h,source,request,*,lookup_enabled=False):
    need(len(source)==615 and hashlib.sha256(source).hexdigest()==SOURCE_SHA,
         "QA_PG_KNOWLEDGE_FIXTURE")
    me,_=request(url,"GET","/api/auth/me",200,headers=h)
    need("knowledge.manage" in me["permissions"] and
         ("knowledge.lookup" in me["permissions"])==lookup_enabled and "admin.panel.view" not in me["permissions"],
         "QA_PG_KNOWLEDGE_SCOPE")
    def call(path,body=None,expected=200):
        return request(url,"GET" if body is None else "POST","/api/knowledge/"+path,expected,body,h)[0]
    def collection(label):
        return call("collections/create",{"label":label,"confirm":True},201)["collection"]["id"]
    def done():
        end=time.monotonic()+100
        while time.monotonic()<end:
            job=call("status")["job"]
            if job["phase"]=="completed":
                need(job["result"]["ocr_performed"] is False,"QA_PG_KNOWLEDGE_OCR")
                return
            need(job["phase"] not in ("failed","cancelled"),"QA_PG_KNOWLEDGE_PARSE")
            time.sleep(.3)
        raise RuntimeError("QA_PG_KNOWLEDGE_TIMEOUT")
    ident=collection("Native PG PDF")
    request(url,"POST","/api/knowledge/ingest",202,{"collection":ident,"name":"qa-catalog.pdf",
        "source_sha256":SOURCE_SHA,"confirm":True,"data_base64":base64.b64encode(source).decode()},h)
    done()
    docs=call("documents",{"collection":ident})["documents"]
    need(len(docs)==1 and docs[0]["sha256"]==SOURCE_SHA and docs[0]["text_pages"]==1
         and docs[0]["ocr_performed"] is False,"QA_PG_KNOWLEDGE_INGEST")
    found=call("search",{"collection":ident,"query":"9807289880"})["matches"]
    need(len(found)==1 and found[0]["page"]==1,"QA_PG_KNOWLEDGE_SEARCH")
    fields={"collection":ident,"sha256":SOURCE_SHA,"page":1}
    original=call("page",fields)["page"]
    need("9807289880" in original["original_text"] and original["revision"]==0,
         "QA_PG_KNOWLEDGE_PAGE")
    text=original["text"].replace("9807289880","9807289881")
    corrected=call("correct",{**fields,"text":text,"expected_sha256":original["text_sha"],"confirm":True})["page"]
    preview=call("page",fields)["page"]
    need(corrected["revision"]==1 and corrected["original_sha"]==original["original_sha"]
         and preview["text"]==text and preview["original_text"]==original["original_text"],
         "QA_PG_KNOWLEDGE_REVISION")
    need(len(call("search",{"collection":ident,"query":"9807289881"})["matches"])==1,
         "QA_PG_KNOWLEDGE_CORRECTED_SEARCH")
    def export(c):
        return request(url,"POST","/api/knowledge/backup/export",200,
                       {"collection":c,"sha256":SOURCE_SHA,"confirm":True},h,raw=True)[0]
    backup=export(ident)
    target=collection("Native PG PDF restore")
    restore_headers={**h,"Content-Type":"application/octet-stream",
        "X-Nova10-Knowledge-Collection":target,
        "X-Nova10-Knowledge-SHA256":hashlib.sha256(backup).hexdigest(),
        "X-Nova10-Knowledge-Confirm":"yes"}
    request(url,"POST","/api/knowledge/backup/restore",202,backup,restore_headers)
    done()
    need(export(target)==backup and export(ident)==backup,"QA_PG_KNOWLEDGE_RESTORE")
    request(url,"POST","/api/knowledge/backup/restore",400,backup,restore_headers)
    if not lookup_enabled:call("lookup/grant",{"collection":ident,"confirm":True},403)
    return ident,target,backup


SELECTED_PDF_SHA="e2520f9420388b8edd30ea550c334d76a05a029467cfd21621e244e6689b6fc8"
SELECTED_PDF_BYTES=18579
SELECTED_TEXT=("OEM 9807289880","Türkçe: Ön kapı sağ çıtası","İngilizce: FRONT RIGHT DOOR TRIM")


# @dev-id NOVA10-QA-PDFOCR-001
# @purpose Exercise the existing owner HTTP route using all three actual packaged runtimes.
# @reason A fixed parser receipt or separate debug host is insufficient for this package gate.
# @contract Fixed public fixture, exact current page/revision, preview-only, no user data.
def verify_packaged_selected_ocr(url,h,source,request,*,engine_sha,renderer_sha):
    need(type(source) is bytes and len(source)==SELECTED_PDF_BYTES
         and hashlib.sha256(source).hexdigest()==SELECTED_PDF_SHA,"QA_PG_SELECTED_SOURCE_PIN")
    def call(path,body=None,expected=200,*,headers=None,raw=False):
        return request(url,"GET" if body is None else "POST","/api/knowledge/"+path,
                       expected,body,h if headers is None else headers,raw=raw)[0]
    def done(ident,operation):
        until=time.monotonic()+110
        while time.monotonic()<until:
            job=call("status")["job"]
            need(job is not None and job["job_id"]==ident and job["operation"]==operation,
                 "QA_PG_SELECTED_JOB_ID")
            if job["phase"]=="completed":return job["result"]
            need(job["phase"] not in ("failed","cancelled"),"QA_PG_SELECTED_JOB_FAILED")
            time.sleep(.25)
        raise RuntimeError("QA_PG_SELECTED_JOB_TIMEOUT")
    me,_=request(url,"GET","/api/auth/me",200,headers=h)
    need({"knowledge.manage","knowledge.ocr.preview","knowledge.ocr.pdf_preview"}<=set(me["permissions"])
         and "admin.panel.view" not in me["permissions"],"QA_PG_SELECTED_OWNER_PERMISSION")
    print("QA_PG_SELECTED_PHASE_INGEST",flush=True)
    collection=call("collections/create",{"label":"Packaged selected PDF OCR","confirm":True},201)["collection"]["id"]
    job=call("ingest",{"collection":collection,"name":"selected-qa.pdf","source_sha256":SELECTED_PDF_SHA,
                       "confirm":True,"data_base64":base64.b64encode(source).decode("ascii")},202)
    parsed=done(job["job_id"],"ingest")
    need(parsed["pages"]==3 and parsed["text_pages"]==1 and parsed["state"]=="partial_text"
         and parsed["ocr_performed"] is False,"QA_PG_SELECTED_NATIVE_PARSER")
    fields={"collection":collection,"sha256":SELECTED_PDF_SHA}
    textpage=call("page",{**fields,"page":1})["page"]
    scan=call("page",{**fields,"page":2})["page"]
    need(textpage["original_text"]=="SOURCE TEXT" and scan["original_text"]==scan["text"]==""
         and scan["revision"]==0,"QA_PG_SELECTED_NATIVE_PAGE")
    def export():return call("backup/export",{**fields,"confirm":True},raw=True)
    backup=export()
    selection={**fields,"page":2,"expected_sha256":scan["text_sha"],"expected_revision":0,"confirm":True}
    print("QA_PG_SELECTED_PHASE_REFUSALS",flush=True)
    call("ocr/pdf-preview",selection,403,headers={**h,"X-Nova10-CSRF":"bad"})
    for change in ({"confirm":False},{"expected_revision":1},{"page":1,"expected_sha256":textpage["text_sha"]},
                   {"page":4},{"data_base64":"bad"}):
        call("ocr/pdf-preview",{**selection,**change},400)
    print("QA_PG_SELECTED_PHASE_NATIVE_RASTER_OCR",flush=True)
    job=call("ocr/pdf-preview",selection,202)
    result=done(job["job_id"],"ocr_pdf_preview")
    need(result["input_kind"]=="pdf" and result["source_sha256"]==SELECTED_PDF_SHA
         and result["page"]==2 and result["page_count"]==3 and result["width"]==2000 and result["height"]==850
         and result["engine_sha256"]==engine_sha and result["raster"]["renderer_sha256"]==renderer_sha
         and result["raster"]["dpi"]==200 and result["original_page_sha"]==scan["original_sha"]
         and result["text_revision"]==0 and result["prior_text_sha256"]==scan["text_sha"]
         and result["verified"] is False and result["persisted"] is False
         and result["text_sha256"]==hashlib.sha256(result["text"].encode()).hexdigest()
         and tuple(result["text"].splitlines())==SELECTED_TEXT,"QA_PG_SELECTED_NATIVE_PROVENANCE")
    need(export()==backup and call("page",{**fields,"page":2})["page"]==scan
         and call("search",{"collection":collection,"query":"9807289880"})["matches"]==[],
         "QA_PG_SELECTED_NOT_PERSISTED")
    print("QA_PG_SELECTED_PHASE_DISCARD",flush=True)
    need(call("cancel",{"job_id":job["job_id"],"confirm":True})["cancelled"],"QA_PG_SELECTED_DISCARD")
    discarded=call("status")["job"]
    need(discarded["phase"]=="cancelled" and "result" not in discarded and export()==backup,
         "QA_PG_SELECTED_DISCARD_UNCHANGED")
    return collection,backup,selection


def verify_scoped_knowledge_linux(port,passwords):
    """Real PG repository/controller/HTTP with explicitly synthetic PDF receipt."""
    import json
    from pathlib import Path
    from unittest.mock import patch
    from services.pdf_native_bridge import InstalledPdfCandidate
    from services.project_memory_session import WindowsAccountObservation
    from tools.verify_pdf_text_qa import knowledge_model_fixture
    from tools.postgresql_workspace_host import _open_workspace_roles
    from tools.postgresql_local_workspace import workspace_listener
    from tools.postgresql_local_model_qa import request,login
    source=knowledge_model_fixture()
    wire=json.dumps({"ok":True,"schema":"nova10.pdf-text.v1","state":"text_extracted",
                     "source_sha256":SOURCE_SHA,"parser_version":"7.4.2","page_count":1,
                     "text_pages":1,"ocr_performed":False,"pages":[
                     {"page":1,"state":"text","text":"OEM 9807289880 CODEWORD IS LANTERN"}]}).encode()
    before=WindowsAccountObservation("a"*64,(1,2),1)
    other=WindowsAccountObservation("b"*64,(3,4),2)
    current=[before]
    bridge=InstalledPdfCandidate(Path.cwd())
    def extract(payload,cancel,allowed):
        need(payload==source and allowed() and not cancel.is_set(),"QA_PG_KNOWLEDGE_SYNTHETIC")
        return wire
    with _open_workspace_roles(port,passwords.__getitem__,observe=lambda:current[0],custody=lambda:None) as host:
        with patch.object(bridge,"status",return_value=True),patch.object(bridge,"extract",side_effect=extract), \
                workspace_listener(host,{},pdf_bridge=bridge) as url:
            h=login(url,host)
            collection,target,backup=verify_native_knowledge(url,h,source,request)
            current[0]=other
            request(url,"GET","/api/knowledge/collections",403,headers=h)
            h2=login(url,host)
            request(url,"POST","/api/knowledge/documents",400,{"collection":collection},h2)
            current[0]=before
            h=login(url,host)
            stored,_=request(url,"POST","/api/knowledge/backup/export",200,
                             {"collection":target,"sha256":SOURCE_SHA,"confirm":True},h,raw=True)
            need(stored==backup,"QA_PG_KNOWLEDGE_SYNTHETIC_SCOPE")
    # Separate combined product scope. The first fixture above still proves
    # PDF-only cannot grant model access.
    from services.portable_ollama_runtime import PortableOllamaRuntime
    from services.web_workspace_ollama import LocalOllamaProvider
    from tools.test_workspace_local_chat import synthetic_server
    from tools.postgresql_local_context_qa import verify_context
    current[0]=before
    with synthetic_server() as (fake,synthetic_port), _open_workspace_roles(
            port,passwords.__getitem__,observe=lambda:current[0],custody=lambda:None) as host:
        runtime=PortableOllamaRuntime(Path.cwd())
        def factory(model=None,*,port=11434,guard=None,expected_digest=None):
            need(port==11434 and callable(guard),"QA_PG_CONTEXT_PROVIDER_SCOPE")
            return LocalOllamaProvider(model,port=synthetic_port,guard=guard,expected_digest=expected_digest)
        with patch.object(bridge,"status",return_value=True),patch.object(bridge,"extract",side_effect=extract), \
                patch.object(runtime,"require_ready",return_value=None), \
                patch("services.web_workspace_chat.LocalOllamaProvider",side_effect=factory), \
                workspace_listener(host,{},pdf_bridge=bridge,portable_runtime=runtime) as url:
            h=login(url,host)
            request(url,"POST","/api/models/local/list",200,{},h)
            request(url,"POST","/api/models/local/activate",200,{"model":fake.model,"confirm":True},h)
            verify_context(url,h,collection,fake.model,fake=fake)
    return "PASS"
