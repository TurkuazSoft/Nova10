# Dosya Yolu: REPO_ROOT/tools/verify_windows_console_session.py
# Amac: Windows yeni konsolda paket EXE parametresiz baslangic kabul testi
# Modul - Python Test
# Version: 0.1.0
# Aciklama: Explorer benzeri CREATE_NEW_CONSOLE ve yerel konsol ekran tamponu
# Bagimli Oldugu Katman: Test | CLI

"""A new Windows console and private screen reader; no physical desktop claim."""
from ctypes import wintypes as W
import ctypes as C
import json
import os
from pathlib import Path
import re
import socket
import subprocess
import sys
import time


VARIANT_FAILURE_CODES = frozenset({"PROVIDER_UNAVAILABLE", "PROVIDER_RESPONSE_INVALID",
    "MODEL_NO_FINAL_ANSWER", "MODEL_NOT_INSTALLED", "PERSISTENCE_UNAVAILABLE",
    "MESSAGE_CONTEXT_TOO_LONG", "JOB_INTERRUPTED", "CHAT_GENERATION_OPTIONS_DENIED"})

def variant_model_failure(status):
    code = status.get("error") if isinstance(status,dict) else None
    return "QA_DESKTOP_VARIANT_MODEL_FAILED_" + (code if isinstance(code,str) and code in VARIANT_FAILURE_CODES else "UNKNOWN")

# Native model variant acceptance runs after the real project-profile reply.
# Use operation-specific bounded client waits, as in the Reason QA. A single
# timed-out mutation is still a failed gate, never retried or inferred PASS.
VARIANT_QA_BUDGETS = {
    "PROFILE_HISTORY": 10, "TAG": 10, "SOURCE": 10,
    "FORK": 10, "EDIT": 10, "REGENERATE": 10, "COPY": 10,
    "STALE_DENY": 10, "CHAT_ADMIT": 20, "CHAT_STATUS": 10,
    "HISTORY": 10, "SOURCE_PRESERVED": 10,
}


def variant_qa_request(request, phase, method, path, status, body=None, headers=None):
    import http.client
    if phase not in VARIANT_QA_BUDGETS:
        raise ValueError("QA_DESKTOP_VARIANT_PHASE")
    try:
        result = request(method, path, status, body, headers,
                         timeout=VARIANT_QA_BUDGETS[phase])
    except TimeoutError:
        raise RuntimeError("QA_DESKTOP_VARIANT_"+phase+"_HTTP_TIMEOUT") from None
    except (OSError, http.client.HTTPException):
        raise RuntimeError("QA_DESKTOP_VARIANT_"+phase+"_HTTP_TRANSPORT") from None
    except RuntimeError:
        raise RuntimeError("QA_DESKTOP_VARIANT_"+phase+"_HTTP_STATUS") from None
    if phase != "CHAT_STATUS":
        print("QA_DESKTOP_VARIANT_PHASE_PASS", phase, flush=True)
    return result


def begin_reason_pull(request, model, headers):
    """One explicit admission; QA waits for all bounded owned-engine probes."""
    try:
        # The app checks owned Ollama, inventories tags (3s), disk and job
        # state before replying. The generic 4s HTTP QA timeout is shorter
        # than the combined checks on a busy runner. Never replay a POST.
        job, _ = request("POST", "/api/models/pulls", 202,
                         {"model": model, "confirm": True}, headers, timeout=20)
        return job
    except TimeoutError:
        raise RuntimeError("QA_DESKTOP_REASON_PULL_ADMISSION_HTTP_TIMEOUT") from None


def reason_pull_status(request, job_id, headers):
    try:
        progress, _ = request("GET", "/api/models/pulls/"+job_id, 200,
                              headers=headers, timeout=10)
        return progress
    except TimeoutError:
        raise RuntimeError("QA_DESKTOP_REASON_PULL_STATUS_HTTP_TIMEOUT") from None


# Fixed diagnostic labels and budgets. Activation performs multiple owned
# engine and digest probes (3s each), so the old generic 4s client deadline
# could expire while the server is still verifying the model. Never retry a
# mutating call, nor treat an HTTP timeout as a successful action.
REASON_QA_BUDGETS = {
    "LIST": 15, "ACTIVATE": 30, "CONVERSATION": 10,
    "CHAT_ADMIT": 20, "CHAT_STATUS": 10, "HISTORY": 10,
}


def reason_qa_request(request, phase, method, path, status, body=None, headers=None):
    if phase not in REASON_QA_BUDGETS:
        raise ValueError("QA_DESKTOP_REASON_PHASE")
    try:
        result = request(method, path, status, body, headers,
                         timeout=REASON_QA_BUDGETS[phase])
    except TimeoutError:
        # Fixed label only, no URL, request ID, body, or model output.
        raise RuntimeError("QA_DESKTOP_REASON_"+phase+"_HTTP_TIMEOUT") from None
    print("QA_DESKTOP_REASON_PHASE_PASS", phase, flush=True) if phase!="CHAT_STATUS" else None
    return result


# Fixed synthetic prompts, distinct explicit jobs, never replay one request.
# A small instruction model may legitimately stop early. The acceptance gate
# still requires a real provider length event through the normal product API.
ASK_CUTOFF_QA_PROMPTS = (
    "Write a detailed original story of at least 1000 words about a gardener discovering a mysterious seed. Begin the story immediately and keep writing descriptive paragraphs until all 1000 words are written.",
    "Write a full detailed guide of at least 1200 words explaining how to grow tomatoes in a garden. Include many paragraphs of detailed explanations; do not summarize or give a short answer.",
    "Write 100 separate lines, one unique sentence per line, describing a peaceful mountain village. Number every line from 1 to 100 and do not omit any lines.",
)


def cutoff_engine_diagnostic(model, question):
    """QA-only observation of the owned loopback engine, never a PASS substitute."""
    import http.client
    from services.assistant_prompt import chat_system_prompt
    payload = {"model":model,"messages":[{"role":"system","content":chat_system_prompt(model=model)},
        {"role":"user","content":question}],"stream":False,"options":{"temperature":0,"num_predict":128}}
    connection = http.client.HTTPConnection("127.0.0.1",11434,timeout=90)
    try:
        connection.request("POST","/api/chat",json.dumps(payload).encode("utf-8"),
                           {"Content-Type":"application/json"})
        result=connection.getresponse()
        raw=result.read(100001)
        if result.status!=200 or len(raw)>100000:
            return {"http_status":result.status,"receipt":"unavailable"}
        data=json.loads(raw)
        reason=data.get("done_reason")
        count=data.get("eval_count")
        message=data.get("message")
        value=message.get("content") if isinstance(message,dict) else None
        return {"reason":reason if reason in ("stop","length","load") else "unknown",
                "eval_count":count if type(count) is int and 0<=count<=100000 else None,
                "answer_bytes":len(value.encode("utf-8")) if isinstance(value,str) else None,
                "done":data.get("done") is True}
    except (OSError,ValueError,http.client.HTTPException):
        return {"receipt":"unavailable"}
    finally:
        connection.close()


def verify_ask_length_completion(request,model,headers,*,diagnostic=None):
    import uuid
    from tools.verify_windows_portable_desktop import require
    for attempt,question in enumerate(ASK_CUTOFF_QA_PROMPTS,1):
        record,_=request("POST","/api/conversations",201,{"mode":"Ask"},headers,timeout=10)
        cid=record["conversation"]["id"]
        rid=uuid.uuid4().hex
        request("POST","/api/chat",202,{"model":model,"mode":"Ask","conversation_id":cid,
            "request_id":rid,"messages":[{"role":"user","content":question}],
            "generation_options":{"temperature":0,"num_predict":128}},headers,timeout=20)
        deadline=time.monotonic()+95
        while time.monotonic()<deadline:
            partial,_=request("GET","/api/chat/"+rid,200,headers=headers,timeout=10)
            if partial["status"]=="completed":break
            if partial["status"]=="failed":raise RuntimeError("QA_DESKTOP_COMPLETION_MODEL_FAILED")
            time.sleep(.5)
        else:raise RuntimeError("QA_DESKTOP_COMPLETION_MODEL_TIMEOUT")
        answer=partial.get("answer")
        require(partial.get("provider")=="ollama-local" and type(answer) is str and bool(answer.strip()),
                "QA_DESKTOP_COMPLETION_INVALID_ANSWER")
        saved,_=request("GET","/api/conversations/"+cid,200,headers=headers,timeout=10)
        exported,_=request("GET","/api/conversations/"+cid+"/export",200,headers=headers,timeout=10)
        messages=saved["messages"]
        require(len(messages)==2 and messages[0]["content"]==question and messages[1]["content"]==answer
                and messages[1].get("completion_status")==partial.get("completion_status")
                and exported["export"]["messages"]==messages,"QA_DESKTOP_COMPLETION_PERSIST")
        status=partial.get("completion_status")
        require(status in (None,"length"),"QA_DESKTOP_COMPLETION_INVALID_STATUS")
        print("QA_DESKTOP_COMPLETION_ATTEMPT",json.dumps({"attempt":attempt,"length_observed":status=="length",
              "answer_bytes":len(answer.encode("utf-8"))}),flush=True)
        if status=="length":
            return {"actual_provider_cutoff":"PASS","exact_history_export":"PASS"}
        # A naturally stopped answer (or older provider without explicit reason)
        # must stay truthful. Diagnose with synthetic engine request only.
        if diagnostic is not None:
            observed=diagnostic(model,question)
            print("QA_DESKTOP_COMPLETION_ENGINE_DIAGNOSTIC",json.dumps(observed,sort_keys=True),flush=True)
    raise RuntimeError("QA_DESKTOP_COMPLETION_LENGTH_NOT_OBSERVED")


class COORD(C.Structure):
    _fields_ = [("X", W.SHORT), ("Y", W.SHORT)]


class SMALL_RECT(C.Structure):
    _fields_ = [("Left", W.SHORT), ("Top", W.SHORT),
                ("Right", W.SHORT), ("Bottom", W.SHORT)]


class CSBI(C.Structure):
    _fields_ = [("dwSize", COORD), ("dwCursorPosition", COORD),
                ("wAttributes", W.WORD), ("srWindow", SMALL_RECT),
                ("dwMaximumWindowSize", COORD)]


def console_operation(pid, operation):
    # Invoked only by the CI harness for the exact new test console PID.
    k = C.WinDLL("kernel32", use_last_error=True)
    def bind(name, restype, *args):
        f = getattr(k, name)
        f.restype, f.argtypes = restype, args
        return f
    free = bind("FreeConsole", W.BOOL)
    attach = bind("AttachConsole", W.BOOL, W.DWORD)
    free()
    if not attach(pid):
        return {"error":"QA_CONSOLE_ATTACH", "winerror":C.get_last_error()}
    h = None
    try:
        if operation == "visibility":
            hwnd = bind("GetConsoleWindow", W.HWND)()
            user = C.WinDLL("user32", use_last_error=True)
            visible = user.IsWindowVisible
            visible.argtypes, visible.restype = [W.HWND], W.BOOL
            return {"visible": bool(hwnd and visible(hwnd))}
        if operation == "stop":
            # Ignore Ctrl+C only in this helper, not the application.
            ignore = bind("SetConsoleCtrlHandler", W.BOOL, C.c_void_p, W.BOOL)
            generate = bind("GenerateConsoleCtrlEvent", W.BOOL, W.DWORD, W.DWORD)
            if not ignore(None, True) or not generate(0, 0):
                return {"error":"QA_CONSOLE_SIGNAL", "winerror":C.get_last_error()}
            return {"sent":True}
        open_file = bind("CreateFileW", W.HANDLE, W.LPCWSTR, W.DWORD, W.DWORD,
                         C.c_void_p, W.DWORD, W.DWORD, W.HANDLE)
        screen_info = bind("GetConsoleScreenBufferInfo", W.BOOL, W.HANDLE, C.POINTER(CSBI))
        read = bind("ReadConsoleOutputCharacterW", W.BOOL, W.HANDLE, W.LPWSTR,
                    W.DWORD, COORD, C.POINTER(W.DWORD))
        h = open_file("CONOUT$", 0x80000000, 3, None, 3, 0, None)
        if h == C.c_void_p(-1).value:
            h = None
            return {"error":"QA_CONSOLE_BUFFER_OPEN","winerror":C.get_last_error()}
        info = CSBI()
        if not screen_info(h, C.byref(info)):
            return {"error":"QA_CONSOLE_BUFFER_INFO","winerror":C.get_last_error()}
        width = int(info.dwSize.X)
        y = int(info.dwCursorPosition.Y)
        if not 1 <= width <= 2000 or y < 0:
            return {"error":"QA_CONSOLE_BUFFER_BOUNDS"}
        top = max(0, y - 60)
        length = width * (y - top + 1)
        buf = C.create_unicode_buffer(length + 1)
        n = W.DWORD()
        if not read(h, buf, length, COORD(0, top), C.byref(n)):
            return {"error":"QA_CONSOLE_BUFFER_READ","winerror":C.get_last_error()}
        raw = buf[:n.value]
        rows = [raw[i:i+width].rstrip() for i in range(0,len(raw),width)]
        # Printed solely to private parent pipe, never CI logs or receipts.
        return {"output":"\n".join(rows)}
    finally:
        if h:
            bind("CloseHandle", W.BOOL, W.HANDLE)(h)
        free()


def helper(pid, operation):
    completed = subprocess.run([sys.executable, "-I", "-B", str(Path(__file__).resolve()),
                                operation, str(pid)],
                               creationflags=subprocess.CREATE_NO_WINDOW,
                               stdout=subprocess.PIPE, stderr=subprocess.PIPE, timeout=6)
    if completed.returncode:
        return {"error":"QA_CONSOLE_HELPER_EXIT", "exit":completed.returncode}
    try:
        return json.loads(completed.stdout)
    except (ValueError, UnicodeError):
        return {"error":"QA_CONSOLE_HELPER_RESPONSE"}


def terminate_exact_tree(proc):
    if proc.poll() is None:
        subprocess.run(["taskkill", "/PID", str(proc.pid), "/T", "/F"],
                       stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, timeout=10)
        proc.wait(timeout=5)


def verify_new_console_transport(cwd, env):
    from tools.verify_windows_portable_desktop import require
    systemroot = env.get("SYSTEMROOT") or env.get("SystemRoot")
    require(bool(systemroot), "QA_DESKTOP_SYSTEM_ROOT")
    cmd = Path(systemroot) / "System32/cmd.exe"
    proc = subprocess.Popen([str(cmd), "/d", "/k", "echo QA_NEW_CONSOLE_PROBE_OK"],
                            cwd=cwd, env=env, creationflags=subprocess.CREATE_NEW_CONSOLE)
    try:
        deadline = time.monotonic() + 10
        last = {}
        while time.monotonic() < deadline and proc.poll() is None:
            last = helper(proc.pid, "capture")
            if "QA_NEW_CONSOLE_PROBE_OK" in last.get("output", ""):
                return "PASS"
            time.sleep(.15)
        print("QA_NEW_CONSOLE_PROBE", "error", last.get("error","NONE"),
              "winerror", last.get("winerror"), "bytes",len(last.get("output","")),
              "exit",proc.poll())
        raise RuntimeError("QA_DESKTOP_NEW_CONSOLE_PROBE_FAILED")
    finally:
        terminate_exact_tree(proc)


KNOWLEDGE_QA_BUDGETS={
    "CREATE":10,"INGEST":20,"PDF_STATUS":10,"GRANT":10,"LOOKUP":10,
    "CONVERSATION":10,"STALE_DENY":20,"CHAT_ADMIT":20,"CHAT_STATUS":10,
    "HISTORY":10,"REVOKE":10,"REVOKED_DENY":20,
}


def knowledge_qa_request(request,phase,method,path,status,body=None,headers=None):
    if phase not in KNOWLEDGE_QA_BUDGETS:raise ValueError("QA_DESKTOP_KNOWLEDGE_PHASE")
    try:
        result=request(method,path,status,body,headers,timeout=KNOWLEDGE_QA_BUDGETS[phase])
    except TimeoutError:
        raise RuntimeError("QA_DESKTOP_KNOWLEDGE_"+phase+"_HTTP_TIMEOUT") from None
    except RuntimeError:
        raise RuntimeError("QA_DESKTOP_KNOWLEDGE_"+phase+"_HTTP_STATUS") from None
    if phase not in ("PDF_STATUS","CHAT_STATUS"):
        print("QA_DESKTOP_KNOWLEDGE_PHASE_PASS",phase,flush=True)
    return result


def knowledge_ingest_payload(pdf_bytes, collection):
    """Fixed synthetic PDF: fail before sending if bytes were replaced."""
    import base64
    import hashlib
    from tools.verify_pdf_text_qa import KNOWLEDGE_MODEL_FIXTURE_SHA
    if type(pdf_bytes) is not bytes or hashlib.sha256(pdf_bytes).hexdigest()!=KNOWLEDGE_MODEL_FIXTURE_SHA:
        raise RuntimeError("QA_DESKTOP_KNOWLEDGE_FIXTURE_INVALID")
    return {"collection":collection,"name":"qa-catalog.pdf","source_sha256":KNOWLEDGE_MODEL_FIXTURE_SHA,
            "confirm":True,"data_base64":base64.b64encode(pdf_bytes).decode("ascii")}


def verify_selected_pdf_model_context(request, require, *, headers, status, knowledge_pdf_bytes, model_id):
    """Run one synthetic knowledge scenario, with no shared desktop QA locals."""
    import uuid

    require("knowledge.manage" in status["permissions"] and "knowledge.lookup" in status["permissions"],
            "QA_DESKTOP_PDF_COMPOSITION")
    require(knowledge_pdf_bytes is not None,"QA_DESKTOP_KNOWLEDGE_FIXTURE_MISSING")
    print("QA_DESKTOP_KNOWLEDGE_COMPOSITION_PASS",flush=True)
    entry,_=knowledge_qa_request(request,"CREATE","POST","/api/knowledge/collections/create",201,{"label":"QA OEM","confirm":True},headers)
    collection=entry["collection"]["id"]
    payload=knowledge_ingest_payload(knowledge_pdf_bytes,collection)
    pdf_sha=payload["source_sha256"]
    knowledge_qa_request(request,"INGEST","POST","/api/knowledge/ingest",202,payload,headers)
    deadline=time.monotonic()+100
    while time.monotonic()<deadline:
        pdf_job,_=knowledge_qa_request(request,"PDF_STATUS","GET","/api/knowledge/status",200,headers=headers)
        if pdf_job["job"]["phase"]=="completed":break
        if pdf_job["job"]["phase"]=="failed":raise RuntimeError("QA_DESKTOP_PDF_INGEST_FAILED")
        time.sleep(.3)
    else:raise RuntimeError("QA_DESKTOP_PDF_INGEST_TIMEOUT")
    granted,_=knowledge_qa_request(request,"GRANT","POST","/api/knowledge/lookup/grant",200,{"collection":collection,"confirm":True},headers)
    fields={"collection":collection,"epoch":granted["grant"]["epoch"],"query":"9807289880"}
    found,_=knowledge_qa_request(request,"LOOKUP","POST","/api/knowledge/lookup",200,fields,headers)
    require(len(found["matches"])==1,"QA_DESKTOP_KNOWLEDGE_MATCH")
    hit=found["matches"][0]
    selected={**fields,"confirm":True,"ref":{k:hit[k] for k in
        ("sha256","page","offset","original_page_sha","text_sha","revision")}}
    record,_=knowledge_qa_request(request,"CONVERSATION","POST","/api/conversations",201,{"mode":"Ask"},headers)
    cid=record["conversation"]["id"];rid=uuid.uuid4().hex
    question="What is the codeword in the selected OEM reference? Reply with just the codeword."
    job={"model":model_id,"mode":"Ask","conversation_id":cid,"request_id":rid,
         "messages":[{"role":"user","content":question}],"knowledge_selection":selected}
    knowledge_qa_request(request,"STALE_DENY","POST","/api/chat",400,{**job,"knowledge_selection":{**selected,"ref":{**selected["ref"],"text_sha":"0"*64}}},headers)
    knowledge_qa_request(request,"CHAT_ADMIT","POST","/api/chat",202,job,headers)
    deadline=time.monotonic()+100
    while time.monotonic()<deadline:
        result,_=knowledge_qa_request(request,"CHAT_STATUS","GET","/api/chat/"+rid,200,headers=headers)
        if result["status"]=="completed":break
        if result["status"]=="failed":raise RuntimeError("QA_DESKTOP_KNOWLEDGE_MODEL_FAILED")
        time.sleep(.5)
    else:raise RuntimeError("QA_DESKTOP_KNOWLEDGE_MODEL_TIMEOUT")
    answer=result.get("answer","")
    citation=result.get("knowledge_citation",{})
    require(result.get("provider")=="ollama-local" and bool(re.search(r"\blantern\b",answer,re.IGNORECASE))
         and citation.get("schema")=="nova10.knowledge-citation.v1"
         and citation.get("collection")==collection and citation.get("query")==selected["query"]
         and citation.get("ref")==selected["ref"] and citation["ref"]["sha256"]==pdf_sha
         and pdf_sha in citation.get("text","") and "sayfa 1" in citation.get("text","")
         and "epoch" not in citation and "excerpt" not in citation,"QA_DESKTOP_KNOWLEDGE_ACTUAL_MODEL")
    history,_=knowledge_qa_request(request,"HISTORY","GET","/api/conversations/"+cid,200,headers=headers)
    require(len(history["messages"])==2 and history["messages"][0]["content"]==question
         and history["messages"][1]["content"]==answer
         and history["messages"][1]["knowledge_citation"]==citation,"QA_DESKTOP_KNOWLEDGE_HISTORY")
    knowledge_qa_request(request,"REVOKE","POST","/api/knowledge/lookup/grant",200,{"collection":None,"confirm":True},headers)
    knowledge_qa_request(request,"REVOKED_DENY","POST","/api/chat",403,{**job,"request_id":uuid.uuid4().hex},headers)
    return {"actual_model_response":"PASS","native_pdf":"PASS",
         "exact_question":"PASS","server_citation":"PASS","stale_denied":"PASS","revoked_denied":"PASS"}


def verify_native_desktop(exe, cwd, env, *, prepare_engine=False, reuse_engine=False, download_model=False, import_source=None, backup_export=None, backup_restore=None, expect_coding_runtime=False, expect_pdf_runtime=False, hf_import_qa=False, hf_gguf_qa=None, hf_portable_converter_qa=False):
    from tools.verify_windows_portable_desktop import require, request, URL
    knowledge_pdf_bytes=None
    if expect_pdf_runtime:
        from tools.verify_pdf_text_qa import knowledge_model_fixture
        knowledge_pdf_bytes=knowledge_model_fixture()
        print("QA_DESKTOP_KNOWLEDGE_FIXTURE_PREFLIGHT_PASS",flush=True)
    require(os.name == "nt", "QA_DESKTOP_WINDOWS_REQUIRED")
    expected_state = Path(env["LOCALAPPDATA"]) / "Nova10-QA/Nova10"
    require(not expected_state.exists(), "QA_DESKTOP_STATE_NOT_FRESH")
    engine_root=Path(exe).parent/"runtime/ollama"
    engine_exe=engine_root/"runtime-v0.40.26"/"ollama.exe"
    before_mtime=engine_exe.stat().st_mtime_ns if engine_exe.is_file() else None
    if prepare_engine:
        require((before_mtime is not None)==reuse_engine, "QA_DESKTOP_OLLAMA_PRECONDITION")
        with socket.socket() as sock:
            sock.settimeout(.2)
            require(sock.connect_ex(("127.0.0.1",11434)) != 0, "QA_DESKTOP_OLLAMA_PORT_IN_USE")
    denied = subprocess.run([str(exe)], cwd=cwd, env=env, stdin=subprocess.DEVNULL,
                            stdout=subprocess.PIPE, stderr=subprocess.PIPE, timeout=30)
    require(denied.returncode != 0 and b"NOVA10_PORTABLE_INTERACTIVE_REQUIRED" in denied.stdout,
            "QA_DESKTOP_NONINTERACTIVE_DENIAL")
    require(not expected_state.exists(), "QA_DESKTOP_DENIED_STATE_WRITE")
    # Optional memory is a distinct explicit console mode, never a redirected
    # command or an inherited environment grant.
    if not any((prepare_engine,download_model,import_source,backup_export,backup_restore)):
        memory_denied=subprocess.run([str(exe),"--memory"],cwd=cwd,env=env,stdin=subprocess.DEVNULL,
                                     stdout=subprocess.PIPE,stderr=subprocess.PIPE,timeout=30)
        require(memory_denied.returncode!=0 and b"NOVA10_PORTABLE_INTERACTIVE_REQUIRED" in memory_denied.stdout,
                "QA_DESKTOP_MEMORY_NONINTERACTIVE_DENIAL")
        require(not expected_state.exists(),"QA_DESKTOP_MEMORY_DENIED_STATE_WRITE")
    # Explicit diagnostic mode retains the original console acceptance.
    # The no-argument application is verified separately through its native tray.
    proc = subprocess.Popen([str(exe), "--console"], cwd=cwd, env=env,
                            creationflags=subprocess.CREATE_NEW_CONSOLE)
    try:
        deadline = time.monotonic() + 35
        code = None
        last = {}
        while time.monotonic() < deadline and proc.poll() is None:
            last = helper(proc.pid, "capture")
            output = last.get("output", "")
            match = re.search(r"Tek kullanimlik esleme kodu:\s*([A-Za-z0-9_-]{43})", output)
            if match and "OBSERVATION_READY" in "".join(output.split()):
                code = match[1]
                break
            time.sleep(.15)
        if code is None:
            codes = sorted(set(re.findall(r"NOVA10_[A-Z0-9_]+", last.get("output", ""))))
            with socket.socket() as sock:
                sock.settimeout(.2)
                listening = sock.connect_ex(("127.0.0.1", 8766)) == 0
            print("QA_NEW_CONSOLE_READINESS", "codes", ",".join(codes),
                  "error", last.get("error","NONE"), "winerror",last.get("winerror"),
                  "bytes",len(last.get("output","")), "exit",proc.poll(),
                  "qa_state_exists",expected_state.is_dir(),"listener",listening)
            raise RuntimeError("QA_DESKTOP_NEW_CONSOLE_NOT_READY")
        html, _ = request("GET", "/", 200)
        require(b"/assets/" in html, "QA_DESKTOP_ASSETS_MISSING")
        before, _ = request("GET", "/api/auth/me", 200)
        require(not before["authenticated"], "QA_DESKTOP_PREAUTH")
        origin = {"Origin": URL}
        login, cookie = request("POST", "/api/auth/login", 200, {"code":code}, origin)
        require(cookie and login["csrf"], "QA_DESKTOP_PAIRING_PROOF")
        headers = {**origin, "Cookie":cookie.split(";", 1)[0], "X-Nova10-CSRF":login["csrf"]}
        status, _ = request("GET", "/api/auth/me", 200, headers=headers)
        require(status["authenticated"] and status["workspace_ready"], "QA_DESKTOP_SESSION")
        require("memory.view" not in status["permissions"] and not (expected_state/"memory").exists(),
                "QA_DESKTOP_MEMORY_DEFAULT_DENY")
        request("POST","/api/memories/revoke",403,{},headers)
        request("POST","/api/memories/list",403,{},headers)
        request("GET", "/api/projects", 403, headers={"Cookie":headers["Cookie"]})
        request("GET", "/api/models", 404, headers=headers)
        require({"settings.personal","models.select","models.portable","models.acquire"} <= set(status["permissions"]) and "admin.panel.view" not in status["permissions"],
                "QA_DESKTOP_SETTINGS_SCOPE")
        require("research.configure" in status["permissions"],"QA_DESKTOP_RESEARCH_PERMISSION")
        search_status,_=request("GET","/api/research/status",200,headers=headers)
        require(search_status=={"ok":True,"provider":"ollama-web-search","configured":False},"QA_DESKTOP_RESEARCH_DEFAULT_DENY")
        request("POST","/api/research/search",403,{"query":"Native QA probe","confirm":True},headers)
        request("POST","/api/research/configure",400,{"api_key":"native-dummy-not-a-real-key","confirm":False},headers)
        configured,_=request("POST","/api/research/configure",200,
            {"api_key":"native-dummy-not-a-real-key","confirm":True},headers)
        require(configured=={"ok":True,"provider":"ollama-web-search","configured":True},"QA_DESKTOP_RESEARCH_LOCAL_CONFIG")
        # Fake credential is never sent to provider. Exact live acceptance requires owner setup.
        request("POST","/api/research/search",400,{"query":"Native QA","confirm":False},headers)
        revoked,_=request("POST","/api/research/revoke",200,{"confirm":True},headers)
        require(revoked==search_status,"QA_DESKTOP_RESEARCH_REVOKE")
        request("POST","/api/research/search",403,{"query":"Native QA probe","confirm":True},headers)
        research_result={"default_denied":"PASS","explicit_ephemeral_configuration":"PASS","revocation":"PASS","live_provider":"NOT_RUN"}
        require("models.providers" in status["permissions"],"QA_DESKTOP_MODEL_PROVIDERS_PERMISSION")
        provider_status,_=request("GET","/api/model-providers/status",200,headers=headers)
        require([c["configured"] for c in provider_status["connections"]]==[False,False]
                and provider_status["download_available"] and provider_status["download_job"] is None and not provider_status["inference_available"],
                "QA_DESKTOP_PROVIDER_DEFAULT_DENY")
        request("POST","/api/model-providers/download",403,{"provider":"hf-hub","model":"BILGEM-AI/Bilge-9B-base","confirm":True},headers)
        request("POST","/api/model-providers/check",403,{"provider":"hf-hub","confirm":True},headers)
        for provider in ("hf-hub","hf-inference"):
            # Dummy keys deliberately never sent to provider.
            dummy="hf_native_fixture_"+provider.replace("-","_")+"_000000000"
            configured,_=request("POST","/api/model-providers/configure",200,
                {"provider":provider,"api_key":dummy,"confirm":True},headers)
            require(dummy not in json.dumps(configured),"QA_DESKTOP_PROVIDER_SECRET_DISCLOSURE")
        require([c["configured"] for c in configured["connections"]]==[True,True],
                "QA_DESKTOP_PROVIDER_INDEPENDENT_CONFIG")
        request("POST","/api/model-providers/access",403,{"provider":"hf-hub",
            "model":"BILGEM-AI/Bilge-9B-base","confirm":True},headers)
        revoked,_=request("POST","/api/model-providers/remove",200,{"provider":"hf-hub","confirm":True},headers)
        require([c["configured"] for c in revoked["connections"]]==[False,True],
                "QA_DESKTOP_PROVIDER_INDEPENDENT_REMOVE")
        revoked,_=request("POST","/api/model-providers/remove",200,{"provider":"hf-inference","confirm":True},headers)
        require(revoked==provider_status,"QA_DESKTOP_PROVIDER_REVOKE")
        model_provider_result={"independent_connections":"PASS","default_denied":"PASS",
                               "ephemeral_configuration":"PASS","live_provider":"NOT_RUN"}
        require("time.context" in status["permissions"],"QA_DESKTOP_TIME_CONTEXT_PERMISSION")
        time_status,_=request("GET","/api/time-context/status",200,headers=headers)
        require(time_status=={"ok":True,"configured":False,"source":"unavailable"},"QA_DESKTOP_TIME_CONTEXT_DEFAULT")
        request("POST","/api/time-context/sync",403,{"confirm":True},headers)
        request("POST","/api/time-context/configure",400,{"location":"QA","offset_minutes":180,"confirm":False},headers)
        timed,_=request("POST","/api/time-context/configure",200,{"location":"QA Istanbul","offset_minutes":180,"confirm":True},headers)
        require(timed["source"]=="unavailable" and not timed["network_enabled"] and timed["offset_minutes"]==180,
                "QA_DESKTOP_TIME_CONTEXT_LOCAL_ONLY")
        dual={"user":{"location":"QA Istanbul","timezone_kind":"iana","zone":"Europe/Istanbul","offset_minutes":None},
              "machine":{"location":"QA Frankfurt","timezone_kind":"iana","zone":"Europe/Berlin","offset_minutes":None},
              "remember":True,"confirm":True}
        configured_time,_=request("POST","/api/time-context/configure",200,dual,headers)
        require(configured_time["remembered"] and configured_time["source"]=="unavailable"
                and not configured_time["network_enabled"] and configured_time["user"]["zone"]=="Europe/Istanbul"
                and configured_time["machine"]["zone"]=="Europe/Berlin","QA_DESKTOP_TIME_CONTEXT_DUAL")
        profile_path=expected_state/"workspace"/"time-profile.json"
        require(json.loads(profile_path.read_text(encoding="utf-8"))=={"schema":1,"user":dual["user"],"machine":dual["machine"]},
                "QA_DESKTOP_TIME_CONTEXT_PROFILE")
        from services.time_context import LOCAL_CONTEXT_MODEL
        from uuid import uuid4
        local_record,_=request("POST","/api/conversations",201,{"mode":"Ask"},headers)
        local_cid=local_record["conversation"]["id"]
        def local_query(question,expected):
            rid=uuid4().hex
            fields={"model":LOCAL_CONTEXT_MODEL,"mode":"Ask","conversation_id":local_cid,
                    "request_id":rid,"messages":[{"role":"user","content":question}]}
            request("POST","/api/chat",202,fields,headers)
            deadline=time.monotonic()+10
            while time.monotonic()<deadline:
                answer,_=request("GET","/api/chat/"+rid,200,headers=headers)
                if answer.get("status")!="running":break
                time.sleep(.1)
            require(answer.get("status")=="completed" and answer.get("provider")=="local-time-context"
                    and expected in answer.get("answer",""),"QA_DESKTOP_LOCAL_CLOCK_RESPONSE")
            request("POST","/api/chat",202,fields,headers)
            again,_=request("GET","/api/chat/"+rid,200,headers=headers)
            require(again==answer,"QA_DESKTOP_LOCAL_CLOCK_REPLAY")
            return fields
        local_query("Neredeyim?","QA Istanbul")
        local_query("Sunucu nerede?","QA Frankfurt")
        local_fields=local_query("Saat kaç?","doğrulanamadı")
        request("POST","/api/chat",400,{**local_fields,"request_id":uuid4().hex,
                "messages":[{"role":"user","content":"Write a program"}]},headers)
        request("GET","/api/models",404,headers=headers)
        local_saved,_=request("GET","/api/conversations/"+local_cid,200,headers=headers)
        require(len(local_saved["messages"])==6,"QA_DESKTOP_LOCAL_CLOCK_PERSISTENCE")
        request("POST","/api/conversations/delete",200,{"id":local_cid,"confirm":True},headers)
        revoke_time,_=request("POST","/api/time-context/revoke",200,{"confirm":True},headers)
        require(revoke_time==time_status and not profile_path.exists(),"QA_DESKTOP_TIME_CONTEXT_REVOKE")
        time_context_result={"default_denied":"PASS","explicit_local_config":"PASS","dual_iana_profile":"PASS","persist_and_forget":"PASS","revoke":"PASS","live_network":"NOT_RUN","model_free_chat":"PASS"}

        from services.web_workspace_skills import REFERENCES
        require("skills.preview" in status["permissions"],"QA_DESKTOP_SKILLS_PERMISSION")
        catalog,_=request("GET","/api/skills",200,headers=headers)
        expected={pid:digest for pid,digest in REFERENCES.values()}
        require(len(catalog["skills"])==5 and sum(len(s["capabilities"]) for s in catalog["skills"])==9
                and {s["id"]:s["reference_sha256"] for s in catalog["skills"]}==expected,
                "QA_DESKTOP_SKILLS_CATALOG")
        require(all(s["reference_verified"] and s["registry_state"]=="NOT_REGISTERED"
                    and not s["adapter_registered"] and not s["worker_ready"] for s in catalog["skills"]),
                "QA_DESKTOP_SKILLS_REFERENCE_STATE")
        require(catalog["scope"]=={"owner_approved":False,"capability_id":None,"eligible_ready":False,
                 "selected":False,"execution_allowed":False,"lifecycle_available":False},"QA_DESKTOP_SKILLS_DEFAULT_DENY")
        request("GET","/api/skills",403,headers={"Cookie":headers["Cookie"]})
        request("POST","/api/skills/scope",403,{"capability_id":"windows.list","selected":True,"confirm":True},headers)
        request("POST","/api/skills/install",404,{"path":"not-permitted"},headers)
        again,_=request("GET","/api/skills",200,headers=headers)
        require(again==catalog,"QA_DESKTOP_SKILLS_UNCHANGED")
        skills_result={"catalog":"PASS","reference_integrity":"PASS","registry_default":"PASS",
                       "scope_default_denied":"PASS","proof_denied":"PASS","no_lifecycle":"PASS"}
        backup_result={}
        restored_rows=None
        if backup_restore is not None:
            from services.workspace_backup import parse_bundle
            raw_backup=backup_restore.read_bytes()
            restored_rows,counts,source_sha=parse_bundle(raw_backup)
            backup_url="/api/workspace/backup"
            request("POST",backup_url+"/restore",409,raw_backup,headers)
            inspection,_=request("POST",backup_url+"/inspect",200,raw_backup,headers)
            require(inspection["restore_ready"] and inspection["counts"]==counts and inspection["sha256"]==source_sha,
                    "QA_DESKTOP_BACKUP_DRY_RUN")
            initial,_=request("GET","/api/projects",200,headers=headers)
            require(initial["projects"]==[],"QA_DESKTOP_BACKUP_STAGING_CHANGED")
            restore_headers={**headers,"X-Nova10-Backup-Receipt":inspection["receipt"]}
            request("POST",backup_url+"/restore",409,raw_backup+b" ",restore_headers)
            inspection,_=request("POST",backup_url+"/inspect",200,raw_backup,headers)
            restore_headers={**headers,"X-Nova10-Backup-Receipt":inspection["receipt"]}
            restored,_=request("POST",backup_url+"/restore",200,raw_backup,restore_headers)
            require(restored["restored"]==counts,"QA_DESKTOP_BACKUP_RESTORE")
            exact,_=request("GET",backup_url+"/export",200,headers=headers,raw_response=True)
            require(exact==raw_backup,"QA_DESKTOP_BACKUP_ROUND_TRIP")
            denied,_=request("POST",backup_url+"/inspect",200,raw_backup,headers)
            require(not denied["restore_ready"] and denied["receipt"] is None,"QA_DESKTOP_BACKUP_NONEMPTY")
            request("POST",backup_url+"/restore",409,raw_backup,restore_headers)
            again,_=request("GET",backup_url+"/export",200,headers=headers,raw_response=True)
            require(again==raw_backup,"QA_DESKTOP_BACKUP_ORIGINAL_PRESERVED")
            backup_result={"dry_run":"PASS","changed_bytes_denied":"PASS","restore":"PASS",
                           "exact_round_trip":"PASS","nonempty_denied":"PASS","replay_denied":"PASS"}
        request("POST", "/api/models/local/activate", 403, {"model":"fake:latest","confirm":True}, headers)
        request("POST", "/api/chat", 403, {"prompt":"disabled"}, headers)
        request("GET", "/api/settings", 403, headers={"Cookie":headers["Cookie"]})
        prefs, _ = request("GET", "/api/settings", 200, headers=headers)
        require(prefs["settings"]["ui_scale"]==(125 if backup_restore is not None else 100), "QA_DESKTOP_SETTINGS_DEFAULT")
        prefs, _ = request("PATCH", "/api/settings", 200, {"ui_scale":125}, headers)
        require(prefs["settings"]["ui_scale"]==125, "QA_DESKTOP_SETTINGS_SAVE")
        request("PATCH", "/api/settings", 400, {"role":"admin"}, headers)
        request("GET", "/api/admin/users", 404, headers=headers)
        prefs, _ = request("GET", "/api/settings", 200, headers=headers)
        require(prefs["settings"]["ui_scale"]==125, "QA_DESKTOP_SETTINGS_READBACK")

        # Real packaged HTTP/SQLite resource acceptance. Synthetic bytes only.
        import base64, hashlib
        workspace_file_bytes=b"Nova10 native QA: selected text copy\n"+("Turkish Çığış "*2000).encode("utf-8")
        created,_=request("POST","/api/projects",201,{"name":"Native file QA"},headers)
        project=created["project"]["id"]
        other,_=request("POST","/api/projects",201,{"name":"Native file QA isolated"},headers)
        other_id=other["project"]["id"]
        file_path=f"/api/projects/{project}/files"
        candidate={"name":"qa.txt","content_base64":base64.b64encode(workspace_file_bytes).decode("ascii")}
        created,_=request("POST",file_path,201,candidate,headers)
        resource=created["file"]; file_id=resource["id"]
        require(resource["size"]==len(workspace_file_bytes) and resource["sha256"]==hashlib.sha256(workspace_file_bytes).hexdigest(),
                "QA_DESKTOP_FILE_METADATA")
        response,_=request("GET",file_path+"/"+file_id,200,headers=headers)
        require(base64.b64decode(response["file"]["content_base64"])==workspace_file_bytes,"QA_DESKTOP_FILE_BYTES")
        listed,_=request("GET",file_path,200,headers=headers)
        require(listed["files"]==[resource],"QA_DESKTOP_FILE_LIST")
        request("GET",f"/api/projects/{other_id}/files/{file_id}",404,headers=headers)
        request("GET",file_path,403,headers={"Cookie":headers["Cookie"]})
        request("POST",file_path,409,candidate,headers)
        request("POST",file_path,400,{**candidate,"name":"../bad.txt"},headers)
        request("POST","/api/projects/delete",409,{"id":project,"confirm":True},headers)
        to_remove,_=request("POST",file_path,201,{**candidate,"name":"remove.txt"},headers)
        remove_id=to_remove["file"]["id"]
        request("POST",file_path+"/"+remove_id+"/delete",400,{"confirm":False},headers)
        request("POST",file_path+"/"+remove_id+"/delete",200,{"confirm":True},headers)
        request("GET",file_path+"/"+remove_id,404,headers=headers)
        file_result={"selected_bytes":"PASS","metadata":"PASS","scope_refusal":"PASS",
                     "no_overwrite":"PASS","remove":"PASS","project_preserved":"PASS"}

        runtime, _ = request("GET", "/api/models/local/portable", 200, headers=headers)
        require(runtime["runtime"]["phase"]=="idle", "QA_DESKTOP_OLLAMA_IMPLICIT_START")
        inventory,_=request("GET","/api/models/local/installed",200,headers=headers)
        require(inventory=={"ok":True,"engine_ready":False,"models":[]},
                "QA_DESKTOP_INVENTORY_IDLE_UNKNOWN")
        request("POST", "/api/models/local/prepare", 403, {"confirm":True}, {"Cookie":headers["Cookie"],"Origin":URL})
        request("POST", "/api/models/local/prepare", 400, {"confirm":False}, headers)
        engine_result = {"implicit_start_denied":"PASS","actual_engine":"NOT_RUN"}
        if prepare_engine:
            request("POST", "/api/models/local/prepare", 202, {"confirm":True}, headers)
            deadline=time.monotonic()+600
            phases=set()
            while time.monotonic()<deadline:
                result,_=request("GET","/api/models/local/portable",200,headers=headers)
                snapshot=result["runtime"]
                phases.add(snapshot["phase"])
                if snapshot["phase"]=="ready":
                    break
                if snapshot["phase"]=="failed":
                    code=snapshot.get("error","")
                    safe=code if re.fullmatch(r"OLLAMA_[A-Z0-9_]+",str(code)) else "UNKNOWN"
                    raise RuntimeError("QA_DESKTOP_"+safe)
                time.sleep(1)
            else:
                raise RuntimeError("QA_DESKTOP_OLLAMA_PREPARE_TIMEOUT")
            require(engine_exe.is_file() and snapshot["version"]=="0.40.26","QA_DESKTOP_OLLAMA_RUNTIME")
            listed,_=request("POST","/api/models/local/list",200,{},headers)
            require(listed["models"]==[],"QA_DESKTOP_OLLAMA_EMPTY_MODELS")
            inventory,_=request("GET","/api/models/local/installed",200,headers=headers)
            require(inventory=={"ok":True,"engine_ready":True,"models":[]},
                    "QA_DESKTOP_INVENTORY_READY_EMPTY")
            require((engine_root/"models").is_dir(),"QA_DESKTOP_OLLAMA_MODEL_STORE")
            if reuse_engine:
                require("downloading" not in phases and engine_exe.stat().st_mtime_ns==before_mtime,
                        "QA_DESKTOP_OLLAMA_REUSE")
            same,_=request("POST","/api/models/local/prepare",202,{"confirm":True},headers)
            require(same["runtime"]["phase"]=="ready","QA_DESKTOP_OLLAMA_IDEMPOTENCE")
            engine_result={"implicit_start_denied":"PASS","actual_engine":"PASS","version":"0.40.26",
                           "empty_model_store":"PASS","installed_inventory_idle_and_empty":"PASS","reuse":reuse_engine,"phases":sorted(phases),
                           "model_download":"NOT_RUN"}
        else:
            require(not engine_root.exists(),"QA_DESKTOP_OLLAMA_IMPLICIT_WRITE")

        model_result={"actual_model":"NOT_RUN"}
        if download_model or import_source is not None:
            from services.local_model_catalog import BY_ID
            item=BY_ID["smollm2:135m"]
            catalog,_=request("GET","/api/models/catalog",200,headers=headers)
            require(any(m["id"]==item.id and m["digest"]==item.digest for m in catalog["models"]),
                    "QA_DESKTOP_MODEL_CATALOG")
            # P0.16: actual packaged catalog metadata and access boundaries.
            # Never download multi-GB optional Bilge weights in the default QA.
            entries={m["id"]:m for m in catalog["models"]}
            require(len(entries)==11,"QA_DESKTOP_BILGE_CATALOG")
            for official in ("BILGEM-AI/Bilge-9B-base","BILGEM-AI/Bilge-gemma3-27b-translate"):
                require(entries[official]["availability"]=="gated" and entries[official]["digest"] is None,
                        "QA_DESKTOP_BILGE_GATED")
                request("POST","/api/models/pulls",403,{"model":official,"confirm":True},headers)
            community=BY_ID["hf.co/merterbak/Kivilcim-Bilge-9B-Instruct-TR-GGUF:Q4_K_M"]
            require(entries[community.id]["digest"]==community.digest and
                    entries[community.id]["size_bytes"]==community.size_bytes and
                    entries[community.id]["availability"]=="download","QA_DESKTOP_BILGE_MANIFEST")
            request("POST","/api/models/pulls",400,{"model":community.id},headers)
            request("POST","/api/models/pulls",400,{"model":community.id,"confirm":True,"license_accepted":True},headers)
            nemotron=BY_ID["nemotron-3-nano:4b"]
            require(entries[nemotron.id]["digest"]==nemotron.digest and
                    entries[nemotron.id]["size_bytes"]==nemotron.size_bytes and
                    entries[nemotron.id]["availability"]=="download","QA_DESKTOP_NEMOTRON_MANIFEST")
            request("POST","/api/models/pulls",400,{"model":nemotron.id},headers)
            request("POST","/api/models/pulls",403,{"model":"nemotron-3-nano:30b-cloud","confirm":True},headers)
            request("POST","/api/models/pulls",400,{"model":item.id},headers)
            request("POST","/api/models/pulls",403,{"model":"https://example.invalid/x","confirm":True},headers)
            if import_source is not None:
                inspected,_=request("POST","/api/models/import/inspect",200,
                                    {"path":str(import_source),"confirm":True},headers)
                if not any(m["id"]==item.id and m["digest"]==item.digest for m in inspected["models"]):
                    print("QA_DESKTOP_IMPORT_SCAN",json.dumps(inspected.get("diagnostics",{}),sort_keys=True),
                          "candidates",len(inspected["models"]),flush=True)
                    raise RuntimeError("QA_DESKTOP_IMPORT_INSPECT")
                job,_=request("POST","/api/models/import",202,{"inspection_id":inspected["inspection_id"],
                              "model":item.id,"confirm":True},headers)
            else:
                job,_=request("POST","/api/models/pulls",202,{"model":item.id,"confirm":True},headers)
            jid=job["job_id"]
            deadline=time.monotonic()+300
            while time.monotonic()<deadline:
                result,_=request("GET","/api/models/pulls/"+jid,200,headers=headers)
                if result["status"]=="completed":
                    break
                if result["status"]=="failed":
                    code=result.get("error","")
                    raise RuntimeError("QA_DESKTOP_"+(code if re.fullmatch(r"MODEL_[A-Z0-9_]+|PORTABLE_OLLAMA_NOT_READY",str(code)) else "MODEL_PULL_FAILED"))
                time.sleep(.7)
            else:
                raise RuntimeError("QA_DESKTOP_MODEL_ACQUISITION_TIMEOUT")
            require(result["completed_bytes"]==result["total_bytes"] and result["error"] is None,
                    "QA_DESKTOP_MODEL_ACQUISITION_INTEGRITY")
            request("GET","/api/models",404,headers=headers)  # no implicit activation
            installed,_=request("POST","/api/models/local/list",200,{},headers)
            require(any(m["name"]==item.id for m in installed["models"]),"QA_DESKTOP_MODEL_NOT_INSTALLED")
            inventory,_=request("GET","/api/models/local/installed",200,headers=headers)
            require(inventory["engine_ready"] is True and inventory["models"]==installed["models"],
                    "QA_DESKTOP_INSTALLED_INVENTORY_MISMATCH")
            request("GET","/api/models",404,headers=headers)  # inventory did not activate
            request("POST","/api/models/local/activate",200,{"model":item.id,"confirm":True},headers)
            record,_=request("POST","/api/conversations",201,{"mode":"Ask"},headers)
            conversation=record["conversation"]["id"]
            import uuid
            rid=uuid.uuid4().hex
            request("POST","/api/chat",202,{"model":item.id,"mode":"Ask","conversation_id":conversation,
                "request_id":rid,"messages":[{"role":"user","content":"Say hello in one short sentence."}]},headers)
            deadline=time.monotonic()+95
            while time.monotonic()<deadline:
                answer,_=request("GET","/api/chat/"+rid,200,headers=headers)
                if answer["status"]=="completed":
                    break
                if answer["status"]=="failed":
                    raise RuntimeError("QA_DESKTOP_ACTUAL_MODEL_RESPONSE_FAILED")
                time.sleep(.5)
            else:
                raise RuntimeError("QA_DESKTOP_ACTUAL_MODEL_RESPONSE_TIMEOUT")
            require(answer.get("provider")=="ollama-local" and isinstance(answer.get("answer"),str)
                    and bool(answer["answer"].strip()),"QA_DESKTOP_ACTUAL_MODEL_RESPONSE_EMPTY")
            saved,_=request("GET","/api/conversations/"+conversation,200,headers=headers)
            require(len(saved["messages"])==2,"QA_DESKTOP_ACTUAL_MODEL_PERSISTENCE")
            model_result={"actual_model":"PASS","id":item.id,"catalog_digest":item.digest,
                          "acquisition":"import" if import_source is not None else "official_pull",
                          "installed_inventory_before_activation":"PASS","explicit_activation":"PASS","persisted_turn":"PASS",
                          "bilge_catalog_access_boundary":"PASS","bilge_actual_model":"NOT_RUN"}
            if download_model and import_source is None:
                model_result["ask_length_completion"]=verify_ask_length_completion(
                    request,item.id,headers,diagnostic=cutoff_engine_diagnostic)
                require("coding.save" in status["permissions"],"QA_DESKTOP_CODING_PERMISSION")
                coding=f"/api/conversations/{conversation}/coding/save"
                source="raise RuntimeError('must not execute')\n# Windows QA"
                fields={"name":"native.py","source":source,"confirm":True}
                request("POST",coding,400,{**fields,"name":"../outside.py"},headers)
                request("POST",coding,400,{**fields,"confirm":False},headers)
                request("POST",coding,403,fields,{"Origin":URL,"Cookie":headers["Cookie"]})
                file_record,_=request("POST",coding,201,fields,headers)
                artifact=file_record["artifact"]
                target=Path(exe).parent/artifact["relative_path"]
                require(target.is_relative_to(Path(exe).parent/"workspace/coding") and
                        target.read_bytes()==source.encode() and artifact["sha256"]==hashlib.sha256(source.encode()).hexdigest()
                        and artifact["check"]=={"kind":"syntax","status":"PASS"} and artifact["execution"]=="NOT_RUN",
                        "QA_DESKTOP_CODING_EXACT")
                invalid,_=request("POST",coding,201,{**fields,"source":"def broken("},headers)
                require(invalid["artifact"]["check"]["status"]=="FAIL" and
                        invalid["artifact"]["relative_path"]!=artifact["relative_path"] and target.read_bytes()==source.encode(),
                        "QA_DESKTOP_CODING_NO_OVERWRITE")
                model_result["coding_workspace"]={"exact_file":"PASS","syntax_only":"PASS","scope_denial":"PASS","immutable":"PASS","execution":"NOT_RUN"}
                bundle_api=f"/api/conversations/{conversation}/coding/bundle/"
                proposal={"proposal":json.dumps({"files":[{"path":"src/main.py","source":"raise RuntimeError('do not execute')\n"},
                            {"path":"config.json","source":'{"ok":true}'},{"path":"README.md","source":"old"}]}),"base_revision":None}
                request("POST",bundle_api+"preview",403,proposal,{"Origin":URL,"Cookie":headers["Cookie"]})
                request("POST",bundle_api+"preview",400,{"proposal":json.dumps({"files":[{"path":"../outside.py","source":"pass"}]}),"base_revision":None},headers)
                before_bundle=list((Path(exe).parent/"workspace/coding").glob("*/*/manifest.json"))
                preview,_=request("POST",bundle_api+"preview",200,proposal,headers)
                check=preview["preview"]
                require(len(check["files"])==3 and check["execution"]=="NOT_RUN"
                        and list((Path(exe).parent/"workspace/coding").glob("*/*/manifest.json"))==before_bundle,
                        "QA_DESKTOP_BUNDLE_PREVIEW")
                request("POST",bundle_api+"save",409,{**proposal,"preview_sha256":"a"*64,"confirm":True},headers)
                saved,_=request("POST",bundle_api+"save",201,{**proposal,"preview_sha256":check["preview_sha256"],"confirm":True},headers)
                first=saved["bundle"];old=Path(exe).parent/first["relative_path"];old_manifest=(old/"manifest.json").read_bytes()
                require(hashlib.sha256(old_manifest).hexdigest()==first["manifest_sha256"] and json.loads(old_manifest)==first["manifest"]
                        and (old/"files/src/main.py").read_bytes()==b"raise RuntimeError('do not execute')\n"
                        and (old/"files/config.json").read_bytes()==b'{"ok":true}',"QA_DESKTOP_BUNDLE_EXACT")
                revision={"proposal":json.dumps({"files":[{"path":"src/main.py","source":"print(4)\n"}],"remove":["README.md"]}),
                          "base_revision":first["revision"]}
                preview,_=request("POST",bundle_api+"preview",200,revision,headers)
                check=preview["preview"]
                require({x["path"]:x["change"] for x in check["changes"]}=={"src/main.py":"modified","config.json":"unchanged","README.md":"removed"},
                        "QA_DESKTOP_BUNDLE_DIFF")
                saved,_=request("POST",bundle_api+"save",201,{**revision,"preview_sha256":check["preview_sha256"],"confirm":True},headers)
                new=Path(exe).parent/saved["bundle"]["relative_path"]
                require((new/"files/src/main.py").read_bytes()==b"print(4)\n" and (new/"files/config.json").read_bytes()==b'{"ok":true}'
                        and not (new/"files/README.md").exists() and (old/"files/README.md").read_bytes()==b"old"
                        and (old/"manifest.json").read_bytes()==old_manifest,"QA_DESKTOP_BUNDLE_IMMUTABLE")
                revisions,_=request("GET",bundle_api+"list",200,headers=headers)
                require({x["revision"] for x in revisions["revisions"]}=={first["revision"],saved["bundle"]["revision"]}
                        and revisions["unavailable_count"]==0,"QA_DESKTOP_BUNDLE_HISTORY")
                model_result["coding_bundle"]={"preview_no_write":"PASS","exact_manifest":"PASS","scope_denial":"PASS",
                                                 "overlay_revision":"PASS","immutable_parent":"PASS","history":"PASS",
                                                 "execution":"NOT_RUN","actual_model_proposal":"NOT_RUN"}
                if expect_coding_runtime:
                    require("coding.run.qa" in status["permissions"],"QA_DESKTOP_CODING_NATIVE_PERMISSION")
                    run_api=f"/api/conversations/{conversation}/coding/run/"
                    current=saved["bundle"]
                    before_run={p.relative_to(new).as_posix():hashlib.sha256(p.read_bytes()).hexdigest()
                                for p in new.rglob("*") if p.is_file()}
                    selection={"revision":current["revision"],"manifest_sha256":current["manifest_sha256"]}
                    inspected,_=request("POST",run_api+"inspect",200,selection,headers)
                    require(inspected["entrypoints"]==["src/main.py"],"QA_DESKTOP_CODING_NATIVE_ENTRIES")
                    preview,_=request("POST",run_api+"preview",200,{**selection,"entrypoint":"src/main.py"},headers)
                    plan=preview["preview"]
                    require(plan["execution"]=="NOT_RUN" and plan["source"]=="print(4)\n","QA_DESKTOP_CODING_NATIVE_PREVIEW")
                    approval={"confirmation_token":plan["confirmation_token"],"run_plan_sha256":plan["run_plan_sha256"],"confirm":True}
                    request("POST",run_api+"confirm",403,approval,{"Origin":URL,"Cookie":headers["Cookie"]})
                    request("POST",run_api+"confirm",400,{**approval,"confirm":False},headers)
                    result,_=request("POST",run_api+"confirm",200,approval,headers,timeout=100)
                    observed=result["result"]
                    require(observed["kind"]=="EXIT" and observed["exit_code"]==0 and observed["stdout"]=="4\n"
                            and not observed["stderr"] and observed["run_plan_sha256"]==plan["run_plan_sha256"],
                            "QA_DESKTOP_CODING_NATIVE_OUTPUT")
                    request("POST",run_api+"confirm",409,approval,headers)
                    require(before_run=={p.relative_to(new).as_posix():hashlib.sha256(p.read_bytes()).hexdigest()
                                        for p in new.rglob("*") if p.is_file()},"QA_DESKTOP_CODING_NATIVE_SOURCE")
                    model_result["coding_native"]={"native_execution":"PASS","preview":"PASS","csrf":"PASS",
                                "confirmation":"PASS","replay":"PASS","source_unchanged":"PASS","stdout_bytes":2,
                                "runtime_sha256":plan["runtime_sha256"],"product_authority":False}
                else:
                    require("coding.run.qa" not in status["permissions"],"QA_DESKTOP_CODING_DEFAULT_DENY")
                # Real Reason acceptance uses an existing pinned catalogue entry.
                # This is isolated QA only, never automatic user model acquisition.
                inventory,_=request("GET","/api/models",200,headers=headers)
                require(inventory["models"][0].get("work_supported") is False,"QA_DESKTOP_WORK_UNQUALIFIED")
                require(inventory["models"][0].get("reason_supported") is False,
                        "QA_DESKTOP_REASON_UNSUPPORTED_METADATA")
                record,_=request("POST","/api/conversations",201,{"mode":"Reason"},headers)
                denied_conversation=record["conversation"]["id"]
                denied_rid=uuid.uuid4().hex
                request("POST","/api/chat",202,{"model":item.id,"mode":"Reason","conversation_id":denied_conversation,
                    "request_id":denied_rid,"messages":[{"role":"user","content":"QA unsupported model."}]},headers)
                rejected={}
                deadline=time.monotonic()+20
                while time.monotonic()<deadline:
                    rejected,_=request("GET","/api/chat/"+denied_rid,200,headers=headers)
                    if rejected["status"]!="running":break
                    time.sleep(.4)
                require(rejected.get("error")=="MODEL_REASON_UNSUPPORTED","QA_DESKTOP_REASON_UNSUPPORTED")
                rejected_history,_=request("GET","/api/conversations/"+denied_conversation,200,headers=headers)
                require(rejected_history["messages"]==[],"QA_DESKTOP_REASON_UNSUPPORTED_PERSISTENCE")

                reasoning=BY_ID["qwen3:1.7b"]
                require(entries[reasoning.id]["digest"]==reasoning.digest,"QA_DESKTOP_REASON_MANIFEST")
                print("QA_DESKTOP_REASON_MODEL_PULL",flush=True)
                pull=begin_reason_pull(request,reasoning.id,headers)
                print("QA_DESKTOP_REASON_PULL_ADMITTED",flush=True)
                deadline=time.monotonic()+420
                while time.monotonic()<deadline:
                    progress=reason_pull_status(request,pull["job_id"],headers)
                    if progress["status"]=="completed":break
                    if progress["status"]=="failed":raise RuntimeError("QA_DESKTOP_REASON_MODEL_PULL_FAILED")
                    time.sleep(.8)
                else:raise RuntimeError("QA_DESKTOP_REASON_MODEL_PULL_TIMEOUT")
                require(progress["completed_bytes"]==progress["total_bytes"] and progress["error"] is None,
                        "QA_DESKTOP_REASON_MODEL_INTEGRITY")
                print("QA_DESKTOP_REASON_PULL_INTEGRITY_PASS",flush=True)
                reason_qa_request(request,"LIST","POST","/api/models/local/list",200,{},headers)
                activated,_=reason_qa_request(request,"ACTIVATE","POST","/api/models/local/activate",200,
                    {"model":reasoning.id,"confirm":True},headers)
                require(activated["models"][0].get("reason_supported") is True,"QA_DESKTOP_REASON_CAPABILITY")
                record,_=reason_qa_request(request,"CONVERSATION","POST","/api/conversations",201,{"mode":"Reason"},headers)
                conversation=record["conversation"]["id"]
                rid=uuid.uuid4().hex
                reason_qa_request(request,"CHAT_ADMIT","POST","/api/chat",202,{"model":reasoning.id,"mode":"Reason","conversation_id":conversation,
                    "request_id":rid,"messages":[{"role":"user","content":"What is two plus three? Give a short final answer."}]},headers)
                deadline=time.monotonic()+185
                while time.monotonic()<deadline:
                    answer,_=reason_qa_request(request,"CHAT_STATUS","GET","/api/chat/"+rid,200,headers=headers)
                    if answer["status"]=="completed":break
                    if answer["status"]=="failed":
                        print("QA_DESKTOP_REASON_FAILURE",answer.get("error"),flush=True)
                        raise RuntimeError("QA_DESKTOP_REASON_ACTUAL_RESPONSE_FAILED")
                    time.sleep(.5)
                else:raise RuntimeError("QA_DESKTOP_REASON_ACTUAL_RESPONSE_TIMEOUT")
                require(answer.get("inference_mode")=="Reason" and answer.get("provider")=="ollama-local"
                        and bool(answer.get("answer","").strip()) and "thinking" not in answer,
                        "QA_DESKTOP_REASON_ACTUAL_RESPONSE")
                saved,_=reason_qa_request(request,"HISTORY","GET","/api/conversations/"+conversation,200,headers=headers)
                require(saved["conversation"]["mode"]=="Reason" and len(saved["messages"])==2
                        and saved["messages"][1]["content"]==answer["answer"]
                        and all("thinking" not in m for m in saved["messages"]),
                        "QA_DESKTOP_REASON_ACTUAL_PERSISTENCE")
                model_result["reason_model"]={"actual_reason":"PASS","id":reasoning.id,"manifest_digest":reasoning.digest,
                                             "unsupported_denied":"PASS","final_only_persisted":"PASS","capability":"PASS"}
                # Real Qwen under the immutable Nova10 identity + saved local
                # preference. Validate actual model output, never hardcode it.
                prompt_setting,_=request("PATCH","/api/settings",200,
                    {"assistant_prompt":"Türkçe ve kısa yanıt ver."},headers)
                require(prompt_setting["settings"]["assistant_prompt"]=="Türkçe ve kısa yanıt ver.","QA_DESKTOP_PROMPT_SAVE")
                record,_=request("POST","/api/conversations",201,{"mode":"Ask"},headers)
                identity_cid=record["conversation"]["id"];identity_rid=uuid.uuid4().hex
                request("POST","/api/chat",202,{"model":reasoning.id,"mode":"Ask","conversation_id":identity_cid,
                    "request_id":identity_rid,"messages":[{"role":"user","content":"Adın ne? Yalnızca adını yaz."}]},headers)
                deadline=time.monotonic()+95
                while time.monotonic()<deadline:
                    identity_answer,_=request("GET","/api/chat/"+identity_rid,200,headers=headers)
                    if identity_answer["status"]=="completed":break
                    if identity_answer["status"]=="failed":
                        print("QA_DESKTOP_IDENTITY_FAILURE",identity_answer.get("error"),flush=True)
                        raise RuntimeError("QA_DESKTOP_IDENTITY_RESPONSE_FAILED")
                    time.sleep(.5)
                else:raise RuntimeError("QA_DESKTOP_IDENTITY_RESPONSE_TIMEOUT")
                require(identity_answer.get("provider")=="ollama-local" and
                        "nova10" in identity_answer.get("answer","").casefold().replace(" ",""),
                        "QA_DESKTOP_IDENTITY_MODEL_RESPONSE")
                saved_identity,_=request("GET","/api/conversations/"+identity_cid,200,headers=headers)
                require(len(saved_identity["messages"])==2 and
                        [m["role"] for m in saved_identity["messages"]]==["user","assistant"],
                        "QA_DESKTOP_IDENTITY_PERSISTENCE")
                cleared,_=request("PATCH","/api/settings",200,{"assistant_prompt":""},headers)
                require(cleared["settings"]["assistant_prompt"]=="","QA_DESKTOP_PROMPT_RESET")
                model_result["assistant_identity"]={"actual_model_response":"PASS","model":reasoning.id,
                    "settings_save":"PASS","reset":"PASS","system_not_persisted":"PASS"}
                # Actual locally selected model reads only this explicitly
                # saved project summary, not a global memory or file.
                ctx_project,_=request("POST","/api/projects",201,{"name":"QA context project"},headers)
                ctx_pid=ctx_project["project"]["id"]
                request("PATCH","/api/projects/"+ctx_pid,200,
                    {"summary":"The test project's codeword is MAGENTA."},headers)
                ctx_record,_=request("POST","/api/conversations",201,
                    {"mode":"Ask","project_id":ctx_pid},headers)
                ctx_cid=ctx_record["conversation"]["id"];ctx_rid=uuid.uuid4().hex
                question="What is the test project's codeword? Reply with just the codeword."
                request("POST","/api/chat",202,{"model":reasoning.id,"mode":"Ask","conversation_id":ctx_cid,
                    "request_id":ctx_rid,"messages":[{"role":"user","content":question}]},headers)
                deadline=time.monotonic()+95
                while time.monotonic()<deadline:
                    ctx_answer,_=request("GET","/api/chat/"+ctx_rid,200,headers=headers)
                    if ctx_answer["status"]=="completed":break
                    if ctx_answer["status"]=="failed":
                        print("QA_DESKTOP_PROJECT_CONTEXT_FAILURE",ctx_answer.get("error"),flush=True)
                        raise RuntimeError("QA_DESKTOP_PROJECT_CONTEXT_RESPONSE_FAILED")
                    time.sleep(.5)
                else:raise RuntimeError("QA_DESKTOP_PROJECT_CONTEXT_RESPONSE_TIMEOUT")
                require(ctx_answer.get("provider")=="ollama-local" and
                        "magenta" in ctx_answer.get("answer","").casefold(),
                        "QA_DESKTOP_PROJECT_CONTEXT_ACTUAL_RESPONSE")
                ctx_saved,_=request("GET","/api/conversations/"+ctx_cid,200,headers=headers)
                require([m["role"] for m in ctx_saved["messages"]]==["user","assistant"]
                        and ctx_saved["messages"][0]["content"]==question
                        and ctx_saved["messages"][1]["content"]==ctx_answer["answer"],
                        "QA_DESKTOP_PROJECT_CONTEXT_PERSISTENCE")
                model_result["approved_project_context"]={"actual_model_response":"PASS","model":reasoning.id,
                    "reference_only":"PASS","system_not_persisted":"PASS"}
                # Keep the proven summary-only test unchanged. A separate
                # project/conversation qualifies instruction adherence without
                # conflating two distinct signals in one model response.
                profile_project,_=request("POST","/api/projects",201,{"name":"QA reply preference"},headers)
                profile_pid=profile_project["project"]["id"]
                instruction="When the user asks you to greet them, reply with the single word AQUA."
                request("PATCH","/api/projects/"+profile_pid,200,
                    {"instructions":instruction,"preferred_model":reasoning.id},headers)
                profiles,_=request("GET","/api/projects",200,headers=headers)
                profile=next(p for p in profiles["projects"] if p["id"]==profile_pid)
                require(profile["preferred_model"]==reasoning.id and profile["instructions"]==instruction,
                        "QA_DESKTOP_PROJECT_PROFILE")
                profile_chat,_=request("POST","/api/conversations",201,
                    {"mode":"Ask","project_id":profile_pid},headers)
                profile_cid=profile_chat["conversation"]["id"]; profile_rid=uuid.uuid4().hex
                profile_question="Please greet me using the saved project preference."
                request("POST","/api/chat",202,{"model":reasoning.id,"mode":"Ask","conversation_id":profile_cid,
                    "request_id":profile_rid,"messages":[{"role":"user","content":profile_question}]},headers)
                deadline=time.monotonic()+95
                while time.monotonic()<deadline:
                    profile_answer,_=request("GET","/api/chat/"+profile_rid,200,headers=headers)
                    if profile_answer["status"]=="completed": break
                    if profile_answer["status"]=="failed":
                        print("QA_DESKTOP_PROJECT_PROFILE_FAILURE",profile_answer.get("error"),flush=True)
                        raise RuntimeError("QA_DESKTOP_PROJECT_PROFILE_RESPONSE_FAILED")
                    time.sleep(.5)
                else: raise RuntimeError("QA_DESKTOP_PROJECT_PROFILE_RESPONSE_TIMEOUT")
                # Synthetic test token only; log booleans, never raw model output.
                profile_provider=profile_answer.get("provider")=="ollama-local"
                profile_match=bool(re.search(r"\baqua\b",profile_answer.get("answer",""),re.IGNORECASE))
                print("QA_DESKTOP_PROJECT_PROFILE_RESULT",json.dumps({"provider":profile_provider,"token_match":profile_match}),flush=True)
                require(profile_provider and profile_match,"QA_DESKTOP_PROJECT_PROFILE_ACTUAL_RESPONSE")
                profile_saved,_=variant_qa_request(request,"PROFILE_HISTORY","GET","/api/conversations/"+profile_cid,200,headers=headers)
                require([m["role"] for m in profile_saved["messages"]]==["user","assistant"]
                        and profile_saved["messages"][0]["content"]==profile_question
                        and profile_saved["messages"][1]["content"]==profile_answer["answer"],
                        "QA_DESKTOP_PROJECT_PROFILE_PERSISTENCE")
                model_result["project_profile"]={"actual_model_response":"PASS","verified_model_hint":"PASS","system_not_persisted":"PASS"}
                # Durable variants: copied history is lineage data, never a
                # second job receipt or automatic model invocation.
                variant_qa_request(request,"TAG","PATCH","/api/conversations/"+profile_cid,200,{"tags":["QA","Variant"]},headers)
                original,_=variant_qa_request(request,"SOURCE","GET","/api/conversations/"+profile_cid,200,headers=headers)
                variants={}
                for kind,index in (("fork",1),("edit",0),("regenerate",0)):
                    result,_=variant_qa_request(request,kind.upper(),"POST","/api/conversations/continue",201,
                        {"source_id":profile_cid,"kind":kind,"index":index,"expected_count":2},headers)
                    record=result["conversation"]
                    require(record["fork_source_id"]==profile_cid and record["fork_kind"]==kind
                            and record["project_id"]==profile_pid and record["tags"]==["QA","Variant"],
                            "QA_DESKTOP_VARIANT_LINEAGE")
                    branch,_=variant_qa_request(request,"COPY","GET","/api/conversations/"+record["id"],200,headers=headers)
                    expected=original["messages"] if kind=="fork" else []
                    require(branch["messages"]==expected and result["draft"]==("" if kind=="fork" else profile_question),
                            "QA_DESKTOP_VARIANT_COPY")
                    variants[kind]=record["id"]
                variant_qa_request(request,"STALE_DENY","POST","/api/conversations/continue",409,
                    {"source_id":profile_cid,"kind":"edit","index":0,"expected_count":4},headers)
                variant_rid=uuid.uuid4().hex
                variant_question="Reply with the single word GREEN."
                variant_qa_request(request,"CHAT_ADMIT","POST","/api/chat",202,{"model":reasoning.id,"mode":"Ask","conversation_id":variants["regenerate"],
                    "request_id":variant_rid,"messages":[{"role":"user","content":variant_question}]},headers)
                deadline=time.monotonic()+95
                while time.monotonic()<deadline:
                    variant_answer,_=variant_qa_request(request,"CHAT_STATUS","GET","/api/chat/"+variant_rid,200,headers=headers)
                    if variant_answer["status"]=="completed":break
                    if variant_answer["status"]=="failed":
                        raise RuntimeError(variant_model_failure(variant_answer))
                    time.sleep(.5)
                else: raise RuntimeError("QA_DESKTOP_VARIANT_MODEL_TIMEOUT")
                require(variant_answer.get("provider")=="ollama-local" and bool(variant_answer.get("answer","").strip()),
                        "QA_DESKTOP_VARIANT_REAL_MODEL")
                variant_saved,_=variant_qa_request(request,"HISTORY","GET","/api/conversations/"+variants["regenerate"],200,headers=headers)
                require(len(variant_saved["messages"])==2 and variant_saved["messages"][0]["content"]==variant_question
                        and variant_saved["messages"][1]["content"]==variant_answer["answer"],
                        "QA_DESKTOP_VARIANT_PERSISTENCE")
                again,_=variant_qa_request(request,"SOURCE_PRESERVED","GET","/api/conversations/"+profile_cid,200,headers=headers)
                require(again==original,"QA_DESKTOP_VARIANT_SOURCE_PRESERVED")
                model_result["conversation_variants"]={"lineage":"PASS","source_preserved":"PASS","tags":"PASS",
                    "explicit_actual_model":"PASS","draft_only_before_send":"PASS"}
                print("QA_DESKTOP_VARIANT_REAL_MODEL_AND_LINEAGE_PASS",flush=True)
                # Actual model reads an explicitly chosen synthetic text copy
                # in a new project. The question and summary do not contain token.
                file_project,_=request("POST","/api/projects",201,{"name":"QA attachment project"},headers)
                file_pid=file_project["project"]["id"]
                file_blob=b"The test document codeword is ORCHID."
                file_result_actual,_=request("POST","/api/projects/"+file_pid+"/files",201,
                    {"name":"codeword.txt","content_base64":base64.b64encode(file_blob).decode("ascii")},headers)
                selected_file=file_result_actual["file"]
                file_refs=[{"id":selected_file["id"],"sha256":selected_file["sha256"]}]
                file_chat,_=request("POST","/api/conversations",201,{"mode":"Ask","project_id":file_pid},headers)
                file_cid=file_chat["conversation"]["id"]
                file_q="What is the codeword in the selected document? Reply with just the codeword."
                attachment_job={"model":reasoning.id,"mode":"Ask","conversation_id":file_cid,
                    "request_id":uuid.uuid4().hex,"messages":[{"role":"user","content":file_q}],"file_refs":file_refs}
                request("POST","/api/chat",409,{**attachment_job,"conversation_id":profile_cid},headers)
                request("POST","/api/chat",409,{**attachment_job,"file_refs":[{**file_refs[0],"sha256":"a"*64}]},headers)
                request("POST","/api/chat",202,attachment_job,headers)
                deadline=time.monotonic()+95
                while time.monotonic()<deadline:
                    attached,_=request("GET","/api/chat/"+attachment_job["request_id"],200,headers=headers)
                    if attached["status"]=="completed":break
                    if attached["status"]=="failed":raise RuntimeError("QA_DESKTOP_ATTACHMENT_MODEL_FAILED")
                    time.sleep(.5)
                else:raise RuntimeError("QA_DESKTOP_ATTACHMENT_MODEL_TIMEOUT")
                attached_match=bool(re.search(r"\borchid\b",attached.get("answer",""),re.IGNORECASE))
                print("QA_DESKTOP_ATTACHMENT_RESULT",json.dumps({"provider":attached.get("provider")=="ollama-local","token_match":attached_match}),flush=True)
                require(attached.get("provider")=="ollama-local" and attached_match,"QA_DESKTOP_ATTACHMENT_ACTUAL_RESPONSE")
                file_saved,_=request("GET","/api/conversations/"+file_cid,200,headers=headers)
                require(len(file_saved["messages"])==2 and file_saved["messages"][0]["content"]==file_q
                        and file_saved["messages"][0]["file_refs"]==[{"id":selected_file["id"],"project_id":file_pid,
                            "name":"codeword.txt","sha256":selected_file["sha256"],"size":len(file_blob),
                            "excerpt_bytes":len(file_blob),"truncated":False}]
                        and file_saved["messages"][1]["content"]==attached["answer"],"QA_DESKTOP_ATTACHMENT_METADATA")
                model_result["file_attachments"]={"actual_model_response":"PASS","scoped_denial":"PASS",
                    "source_label":"PASS","question_exact":"PASS"}
                if expect_pdf_runtime:
                    model_result["knowledge_context"]=verify_selected_pdf_model_context(
                        request,require,headers=headers,status=status,
                        knowledge_pdf_bytes=knowledge_pdf_bytes,model_id=reasoning.id)
                # Project notes are explicitly selected, never automatic
                # memory. Verify independent note data in a real model reply.
                note_record,_=request("POST","/api/projects/"+file_pid+"/notes",201,
                    {"title":"QA note","body":"The selected note codeword is COBALT."},headers)
                note=note_record["note"]
                note_chat,_=request("POST","/api/conversations",201,{"mode":"Ask","project_id":file_pid},headers)
                note_cid=note_chat["conversation"]["id"]; note_rid=uuid.uuid4().hex
                note_q="What is the codeword in the selected note? Reply with just the codeword."
                request("POST","/api/chat",202,{"model":reasoning.id,"mode":"Ask","conversation_id":note_cid,
                    "request_id":note_rid,"messages":[{"role":"user","content":note_q}],
                    "note_refs":[{"id":note["id"],"sha256":note["sha256"]}]},headers)
                deadline=time.monotonic()+95
                while time.monotonic()<deadline:
                    note_answer,_=request("GET","/api/chat/"+note_rid,200,headers=headers)
                    if note_answer["status"]=="completed":break
                    if note_answer["status"]=="failed":raise RuntimeError("QA_DESKTOP_NOTE_MODEL_FAILED")
                    time.sleep(.5)
                else:raise RuntimeError("QA_DESKTOP_NOTE_MODEL_TIMEOUT")
                match=bool(re.search(r"\bcobalt\b",note_answer.get("answer",""),re.IGNORECASE))
                print("QA_DESKTOP_NOTE_RESULT",json.dumps({"provider":note_answer.get("provider")=="ollama-local","token_match":match}),flush=True)
                require(note_answer.get("provider")=="ollama-local" and match,"QA_DESKTOP_NOTE_ACTUAL_RESPONSE")
                note_saved,_=request("GET","/api/conversations/"+note_cid,200,headers=headers)
                require(note_saved["messages"][0]["content"]==note_q and note_saved["messages"][0]["note_refs"][0]["sha256"]==note["sha256"],
                        "QA_DESKTOP_NOTE_SOURCE")
                # Existing bounded continuation, explicit inference, then
                # separately approved summary with exact source answer hash.
                summary_branch,_=request("POST","/api/conversations/continue",201,
                    {"source_id":note_cid,"kind":"continue","index":1,"expected_count":2},headers)
                summary_cid=summary_branch["conversation"]["id"];summary_rid=uuid.uuid4().hex
                request("POST","/api/chat",202,{"model":reasoning.id,"mode":"Ask","conversation_id":summary_cid,
                    "request_id":summary_rid,"messages":[{"role":"user","content":"Summarize the visible conversation in one short sentence."}]},headers)
                deadline=time.monotonic()+95
                while time.monotonic()<deadline:
                    summary_result,_=request("GET","/api/chat/"+summary_rid,200,headers=headers)
                    if summary_result["status"]=="completed":break
                    if summary_result["status"]=="failed":raise RuntimeError("QA_DESKTOP_SUMMARY_MODEL_FAILED")
                    time.sleep(.5)
                else:raise RuntimeError("QA_DESKTOP_SUMMARY_MODEL_TIMEOUT")
                proposal=summary_result.get("answer","")
                require(summary_result.get("provider")=="ollama-local" and bool(proposal.strip()),"QA_DESKTOP_SUMMARY_REAL_MODEL")
                still,_=request("GET","/api/conversations/"+note_cid,200,headers=headers)
                require(still==note_saved,"QA_DESKTOP_SUMMARY_NOT_AUTO_SAVED")
                digest=hashlib.sha256(proposal.encode()).hexdigest()
                reviewed=proposal[:1200].strip()
                request("PATCH","/api/conversations/"+note_cid,200,{"summary":reviewed,
                    "summary_source_id":summary_cid,"summary_source_sha":digest},headers)
                approved,_=request("GET","/api/conversations/"+note_cid,200,headers=headers)
                require(approved["messages"]==note_saved["messages"] and approved["conversation"]["summary"]==reviewed
                        and approved["conversation"]["summary_origin"]["answer_sha256"]==digest
                        and approved["conversation"]["summary_origin"]["branch_id"]==summary_cid,"QA_DESKTOP_SUMMARY_APPROVAL")
                model_result["notes_compaction"]={"actual_note_response":"PASS","note_source":"PASS",
                    "actual_summary_draft":"PASS","approval_provenance":"PASS","history_preserved":"PASS"}
                parameter_record,_=request("POST","/api/conversations",201,{"mode":"Ask"},headers)
                parameter_cid=parameter_record["conversation"]["id"]
                parameter_id=uuid.uuid4().hex
                parameter_q="Give a short friendly greeting."
                parameter_fields={"model":reasoning.id,"mode":"Ask","conversation_id":parameter_cid,
                    "request_id":parameter_id,"messages":[{"role":"user","content":parameter_q}],
                    "generation_options":{"temperature":0.2,"top_p":0.9,"num_predict":1024}}
                request("POST","/api/chat",400,{**parameter_fields,"generation_options":{"num_ctx":999999}},headers)
                request("POST","/api/chat",400,{**parameter_fields,"mode":"Work"},headers)
                parameter_before,_=request("GET","/api/conversations/"+parameter_cid,200,headers=headers)
                require(not parameter_before["messages"],"QA_DESKTOP_GENERATION_DENIED_NO_TURN")
                request("POST","/api/chat",202,parameter_fields,headers)
                deadline=time.monotonic()+95
                while time.monotonic()<deadline:
                    parameter_result,_=request("GET","/api/chat/"+parameter_id,200,headers=headers)
                    if parameter_result["status"]=="completed":break
                    if parameter_result["status"]=="failed":raise RuntimeError("QA_DESKTOP_GENERATION_MODEL_FAILED")
                    time.sleep(.5)
                else:raise RuntimeError("QA_DESKTOP_GENERATION_MODEL_TIMEOUT")
                require(parameter_result.get("provider")=="ollama-local" and bool(parameter_result.get("answer","").strip()),
                        "QA_DESKTOP_GENERATION_REAL_MODEL")
                request("POST","/api/chat",202,parameter_fields,headers)
                request("POST","/api/chat",409,{**parameter_fields,"generation_options":{"temperature":0.3}},headers)
                parameter_saved,_=request("GET","/api/conversations/"+parameter_cid,200,headers=headers)
                require(len(parameter_saved["messages"])==2 and parameter_saved["messages"][0]["content"]==parameter_q,
                        "QA_DESKTOP_GENERATION_REPLAY")
                model_result["generation_options"]={"actual_model_response":"PASS","invalid_and_work_denied":"PASS",
                    "idempotent_replay":"PASS","question_exact":"PASS"}
                require(activated["models"][0].get("work_supported") is True,"QA_DESKTOP_WORK_CAPABILITY")
                record,_=request("POST","/api/conversations",201,{"mode":"Work"},headers)
                work_cid=record["conversation"]["id"]
                work_id=uuid.uuid4().hex
                request("POST","/api/chat",202,{"model":reasoning.id,"mode":"Work","conversation_id":work_cid,
                    "request_id":work_id,"messages":[{"role":"user","content":"Create a two-step plan for organizing a test document. Do not execute anything."}]},headers)
                deadline=time.monotonic()+185
                while time.monotonic()<deadline:
                    draft,_=request("GET","/api/chat/"+work_id,200,headers=headers)
                    if draft["status"]=="completed":break
                    if draft["status"]=="failed":
                        print("QA_DESKTOP_WORK_FAILURE",draft.get("error"),flush=True)
                        raise RuntimeError("QA_DESKTOP_WORK_ACTUAL_RESPONSE_FAILED")
                    time.sleep(.5)
                else:raise RuntimeError("QA_DESKTOP_WORK_ACTUAL_RESPONSE_TIMEOUT")
                from services.work_draft import canonical_draft
                require(draft.get("inference_mode")=="Work" and draft.get("provider")=="ollama-local"
                        and canonical_draft(draft["answer"])==draft["answer"],"QA_DESKTOP_WORK_DRAFT")
                saved,_=request("GET","/api/conversations/"+work_cid,200,headers=headers)
                require(saved["conversation"]["mode"]=="Work" and len(saved["messages"])==2
                        and saved["messages"][1]["content"]==draft["answer"],"QA_DESKTOP_WORK_PERSISTENCE")
                tasks,_=request("GET","/api/tasks",200,headers=headers)
                require(any(t["request_id"]==work_id and t["status"]=="completed" for t in tasks["rows"]),"QA_DESKTOP_TASK_HISTORY")
                detail,_=request("GET","/api/tasks/"+work_id,200,headers=headers)
                require(detail["task"]["draft"]==json.loads(draft["answer"]),"QA_DESKTOP_TASK_DETAIL")
                exported,_=request("GET","/api/tasks/"+work_id+"/export",200,headers=headers)
                raw_report=exported["artifact_json"].encode()
                report=json.loads(raw_report)
                require(exported["sha256"]==hashlib.sha256(raw_report).hexdigest() and
                    report=={"schema":"nova10.work-plan-report.v1","kind":"work-plan-draft",
                        "execution_allowed":False,"approval_available":False,"execution_verified":False,
                        "request_id":work_id,"conversation_id":work_cid,"completed_at":detail["task"]["completed_at"],
                        "draft":json.loads(draft["answer"])},"QA_DESKTOP_WORK_REPORT")
                request("GET","/api/tasks/"+work_id+"/export",403,headers={"Cookie":headers["Cookie"]})
                request("GET","/api/tasks/native/qa-native/export",403,headers=headers)
                model_result["task_report"]={"actual_work_draft":"PASS","sha256":"PASS","execution_disabled":"PASS","native_scope_denied":"PASS"}

                request("GET","/api/tasks/native",403,headers=headers)
                preview=tasks["controlled_execution"]
                require(preview=={"capability":"windows.list","resource":"aura:desktop:local","payload":{},
                    "effect":"READ_ONLY","risk_level":1,"provider_record_ready":False,"owner_scope_selected":False,
                    "status":"BLOCKED","execution_allowed":False,"approval_available":False,
                    "gates":["OBSERVATION_ONLY","NATIVE_WORKER_ADMISSION_UNQUALIFIED","AURA_BINARY_UNQUALIFIED",
                             "ACTION_APPROVAL_REQUIRED"]},"QA_DESKTOP_CONTROLLED_PREVIEW")
                request("POST","/api/tasks/execute",404,{"capability":"windows.list","resource":"aura:desktop:local",
                    "payload":{},"confirm":True},headers)
                request("POST","/api/tasks/approve",404,{"confirm":True},headers)
                model_result["controlled_preview"]={"exact_parameters":"PASS","runtime_denied":"PASS"}
                model_result["tasks"]={"history":"PASS","detail":"PASS","native_default_denied":"PASS"}
                model_result["work_model"]={"actual_draft":"PASS","id":reasoning.id,"manifest_digest":reasoning.digest,
                                             "structured":"PASS","persisted":"PASS","execution":"NOT_ENABLED"}
        if backup_export is not None:
            template_path="/api/prompt-templates"
            template_fields={"title":"QA template","shortcut":"qa-test","body":"Synthetic prompt body"}
            created,_=request("POST",template_path,201,template_fields,headers)
            template_id=created["template"]["id"]
            request("GET",template_path,403,headers={"Cookie":headers["Cookie"]})
            request("POST",template_path,409,template_fields,headers)
            modified,_=request("PATCH",template_path+"/"+template_id,200,{**template_fields,"title":"QA template edited"},headers)
            listed,_=request("GET",template_path,200,headers=headers)
            require(listed["templates"]==[modified["template"]],"QA_DESKTOP_PROMPT_LIBRARY")
            request("POST",template_path+"/"+template_id+"/delete",400,{"confirm":False},headers)
            from services.workspace_backup import parse_bundle
            raw_backup,_=request("GET","/api/workspace/backup/export",200,headers=headers,raw_response=True)
            rows,counts,source_sha=parse_bundle(raw_backup)
            require(counts["project_files"]>=1 and counts["chat_jobs"]>=1 and counts["messages"]>=2
                    and rows["prompt_templates"]==[modified["template"]],
                    "QA_DESKTOP_BACKUP_SOURCE_SCOPE")
            request("GET","/api/workspace/backup/export",403,headers={"Cookie":headers["Cookie"]})
            current,_=request("GET","/api/workspace/backup/export",200,headers=headers,raw_response=True)
            require(current==raw_backup,"QA_DESKTOP_BACKUP_SOURCE_CHANGED")
            with backup_export.open("xb") as f:
                f.write(raw_backup)
            backup_result={"export":"PASS","exact_sha256":source_sha,"source_preserved":"PASS","proof_denied":"PASS","prompt_library":"PASS"}
        if hf_import_qa or hf_gguf_qa is not None:
            require(prepare_engine and import_source is not None,"QA_DESKTOP_HF_TEST_SCOPE")
            from tools.verify_hf_ollama_import import verify_public_qwen_import,verify_public_gguf_import,verify_portable_converter_runtime
            def guard_hf_qa():
                state,_=request("GET","/api/models/local/portable",200,headers=headers)
                require(state["runtime"]["phase"]=="ready","QA_DESKTOP_HF_ENGINE_OWNERSHIP")
            if hf_gguf_qa is not None:
                if hf_portable_converter_qa:
                    cfg={"provider":"hf-hub","confirm":True}
                    request("POST","/api/model-providers/prepare-converter",403,cfg,{"Cookie":headers["Cookie"],"Origin":URL})
                    request("POST","/api/model-providers/prepare-converter",400,{**cfg,"confirm":False},headers)
                    request("POST","/api/model-providers/prepare-converter",200,cfg,headers)
                    converter_deadline=time.monotonic()+600
                    while time.monotonic()<converter_deadline:
                        progress,_=request("GET","/api/model-providers/status",200,headers=headers)
                        converter=progress["converter"]
                        if converter["phase"]=="ready":
                            print("QA_DESKTOP_CONVERTER_PAIRED_PREPARE_PASS",flush=True)
                            break
                        if converter["phase"]=="failed":
                            code=str(converter.get("error",""))
                            raise RuntimeError("QA_DESKTOP_"+code if re.fullmatch(r"CONVERTER_[A-Z0-9_]+",code) else "QA_DESKTOP_CONVERTER_PREPARE_FAILED")
                        time.sleep(1)
                    else:raise RuntimeError("QA_DESKTOP_CONVERTER_PREPARE_TIMEOUT")
                    model_result["hf_public_gguf_import"]=verify_portable_converter_runtime(Path(exe).parent,guard_hf_qa,hf_gguf_qa)
                    model_result["hf_public_gguf_import"]["paired_prepare_route"]="PASS"
                else:
                    model_result["hf_public_gguf_import"]=verify_public_gguf_import(Path(exe).parent,guard_hf_qa,hf_gguf_qa)
            else:
                model_result["hf_public_import"]=verify_public_qwen_import(Path(exe).parent,guard_hf_qa)
        request("POST", "/api/auth/logout", 200, headers=headers)
        require(expected_state.is_dir(), "QA_DESKTOP_STATE_MISSING")
        require(helper(proc.pid, "stop").get("sent") is True, "QA_DESKTOP_CONTROL_C")
        status = proc.wait(timeout=15)
        require(status in (0,0xC000013A), "QA_DESKTOP_EXIT_FAILED")
        deadline=time.monotonic()+10
        while time.monotonic()<deadline:
            with socket.socket() as sock:
                sock.settimeout(.2)
                if sock.connect_ex(("127.0.0.1",8766)) != 0:
                    break
            time.sleep(.1)
        else:
            raise RuntimeError("QA_DESKTOP_PORT_STILL_OPEN")
        if prepare_engine:
            deadline=time.monotonic()+10
            while time.monotonic()<deadline:
                with socket.socket() as sock:
                    sock.settimeout(.2)
                    if sock.connect_ex(("127.0.0.1",11434)) != 0:
                        break
                time.sleep(.1)
            else:
                raise RuntimeError("QA_DESKTOP_OLLAMA_PORT_STILL_OPEN")
            engine_result["owned_engine_stopped"]="PASS"
        # Reopen the actual package's persisted SQLite state after clean shutdown.
        from repositories.sqlite_workspace import SQLiteWorkspace
        reopened=SQLiteWorkspace(expected_state/"workspace"/"workspace.sqlite3")
        reopened.initialize()
        require(reopened.read_file(project,file_id)==(resource,workspace_file_bytes),"QA_DESKTOP_FILE_PERSISTENCE")
        require(reopened.list_files(project)==[resource] and reopened.list_files(other_id)==[],
                "QA_DESKTOP_FILE_PERSISTENCE_SCOPE")
        file_result["reopened_db"]="PASS"
        if restored_rows is not None:
            actual=reopened.backup_snapshot()
            for table,rows in restored_rows.items():
                # Subsequent QA only adds separate rows; the prior backup remains
                # present byte-for-byte including file BLOBs and task history.
                require(all(row in actual[table] for row in rows),"QA_DESKTOP_BACKUP_PERSISTENCE")
            backup_result["reopened_db"]="PASS"
        return {"console":"Windows CREATE_NEW_CONSOLE", "console_diagnostic_launch":"PASS",
                "pairing_http":"PASS", "noninteractive_denial":"PASS",
                "qa_state_isolated":"PASS", "local_model_disabled":"PASS", "personal_settings_http":"PASS",
                "memory":{"default_denied":"PASS","noninteractive_denied":"PASS" if not any((prepare_engine,download_model,import_source,backup_export,backup_restore)) else "NOT_RUN",
                          "physical_account":"NOT_RUN"},
                "port_closed":"PASS", "console_exit":status, "physical_browser":"NOT_RUN",
                "portable_engine":engine_result,"local_model_acceptance":model_result,"files":file_result,"backup":backup_result,"skills":skills_result,"research":research_result,"model_providers":model_provider_result,"time_context":time_context_result}
    finally:
        terminate_exact_tree(proc)


def verify_native_tray(exe, cwd, env):
    """Real default EXE, shell icon lifecycle and graceful tray exit."""
    from tools.verify_windows_portable_desktop import require, request
    from tools.windows_tray import CLASS_NAME, WINDOW_NAME, WM_COMMAND, QUIT, STARTUP_COMPLETE_PROP
    require(os.name == "nt", "QA_DESKTOP_WINDOWS_REQUIRED")
    expected_state = Path(env["LOCALAPPDATA"]) / "Nova10-QA/Nova10"
    require(not expected_state.exists(), "QA_DESKTOP_STATE_NOT_FRESH")
    u=C.WinDLL("user32",use_last_error=True)
    find=u.FindWindowW
    find.argtypes,find.restype=[W.LPCWSTR,W.LPCWSTR],W.HWND
    window_pid=u.GetWindowThreadProcessId
    window_pid.argtypes,window_pid.restype=[W.HWND,C.POINTER(W.DWORD)],W.DWORD
    post=u.PostMessageW
    post.argtypes,post.restype=[W.HWND,W.UINT,W.WPARAM,W.LPARAM],W.BOOL
    get_prop=u.GetPropW
    get_prop.argtypes,get_prop.restype=[W.HWND,W.LPCWSTR],W.HANDLE
    require(not find(CLASS_NAME,WINDOW_NAME),"QA_DESKTOP_TRAY_PREEXISTING")
    proc=subprocess.Popen([str(exe)],cwd=cwd,env=env,creationflags=subprocess.CREATE_NEW_CONSOLE)
    try:
        deadline=time.monotonic()+45
        hwnd=None
        last={}
        visible={}
        startup_complete=False
        # AttachConsole joins the child's console process list. Reading before
        # startup completes could itself cause hide_owned_console to refuse.
        # The window property is only a sequencing signal, never a PASS.
        while time.monotonic()<deadline and proc.poll() is None:
            hwnd=find(CLASS_NAME,WINDOW_NAME)
            startup_complete=bool(hwnd and get_prop(hwnd,STARTUP_COMPLETE_PROP)==1)
            if startup_complete:
                last=helper(proc.pid,"capture")
                visible=helper(proc.pid,"visibility")
                if "OBSERVATION_READY" in "".join(last.get("output","").split()) and visible.get("visible") is False:
                    break
            time.sleep(.2)
        else:
            codes=sorted(set(re.findall(r"NOVA10_[A-Z0-9_]+",last.get("output",""))))
            print("QA_TRAY_READINESS","codes",codes,"hwnd",bool(hwnd),"startup_complete",startup_complete,
                  "capture_error",last.get("error"),"visible",visible.get("visible"),
                  "visibility_error",visible.get("error"),"exit",proc.poll(),flush=True)
            raise RuntimeError("QA_DESKTOP_TRAY_NOT_READY")
        pid=W.DWORD()
        window_pid(hwnd,C.byref(pid))
        embedded=Path(exe).parent/"runtime/python/python.exe"
        check=subprocess.run([str(embedded),"-I","-B","-c",
            "import psutil,sys; p=psutil.Process(int(sys.argv[1])); assert p.ppid()==int(sys.argv[2])",
            str(pid.value),str(proc.pid)],cwd=cwd,env=env,
            stdout=subprocess.PIPE,stderr=subprocess.PIPE,timeout=10)
        require(check.returncode==0,"QA_DESKTOP_TRAY_OWNER")
        from tools.verify_windows_branding import verify_pe_branding
        branding=verify_pe_branding(exe,hwnd)
        require("Tek kullanimlik esleme kodu" not in last.get("output",""),"QA_DESKTOP_TRAY_CODE_EXPOSED")
        me,_=request("GET","/api/auth/me",200)
        require(me.get("desktop_handoff") is True and me.get("authenticated") is False,
                "QA_DESKTOP_TRAY_AUTOMATIC_HANDOFF_SCOPE")
        require(expected_state.is_dir(),"QA_DESKTOP_TRAY_STATE")
        with socket.socket() as sock:
            sock.settimeout(.2)
            require(sock.connect_ex(("127.0.0.1",11434))!=0,"QA_DESKTOP_TRAY_IMPLICIT_MODEL")
        require(post(hwnd,WM_COMMAND,QUIT,0),"QA_DESKTOP_TRAY_EXIT_COMMAND")
        require(proc.wait(timeout=20)==0,"QA_DESKTOP_TRAY_EXIT")
        require(not find(CLASS_NAME,WINDOW_NAME),"QA_DESKTOP_TRAY_WINDOW_RESIDUE")
        with socket.socket() as sock:
            sock.settimeout(.3)
            require(sock.connect_ex(("127.0.0.1",8766))!=0,"QA_DESKTOP_TRAY_PORT_RESIDUE")
        return {"actual_tray":"PASS","default_launch":"PASS","owned_console_hidden":"PASS",
                "no_manual_code":"PASS","desktop_handoff_scope":"PASS","exit_cleanup":"PASS",
                "branding":branding,"physical_browser":"NOT_RUN"}
    finally:
        terminate_exact_tree(proc)


if __name__ == "__main__":
    if os.name != "nt" or len(sys.argv) != 3 or sys.argv[1] not in ("capture","stop","visibility"):
        raise SystemExit(2)
    # Only the private pipe created by the harness receives this exact console.
    print(json.dumps(console_operation(int(sys.argv[2]), sys.argv[1]), ensure_ascii=True))
