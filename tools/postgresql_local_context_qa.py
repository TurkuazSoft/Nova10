# Dosya Yolu: REPO_ROOT/tools/postgresql_local_context_qa.py
# Amac: Gercek PostgreSQL, secili belge ve yerel model baglami kabulü.
# Modul - Python QA | BURAK DEV STANDARD
import json
import re
import time
from uuid import uuid4

from tools.postgresql_local_model_qa import request,need
from services.knowledge_chat_context import REF_FIELDS


# The tiny catalogue connectivity model is not instruction-robust under
# default sampling. This is an explicit QA user request, not a product
# default or a server-injected answer. The source alone contains LANTERN.
QUESTION = ("Read the selected OEM excerpt. Complete the blank using the exact word from "
            "the excerpt: CODEWORD IS ____. Reply with the missing word only.")
GENERATION = {"temperature": 0, "num_predict": 128}


def context_turn(cid, model, selection=None):
    fields = {"model": model, "mode": "Ask", "conversation_id": cid,
              "request_id": uuid4().hex,
              "messages": [{"role": "user", "content": QUESTION}],
              "generation_options": dict(GENERATION)}
    if selection is not None:
        fields["knowledge_selection"] = selection
    return fields


def exact_codeword(answer):
    return type(answer) is str and re.search(r"\blantern\b", answer, re.I) is not None


def verify_context(url,h,collection,model,*,fake=None):
    def call(path,fields=None,status=200):
        return request(url,"GET" if fields is None else "POST",path,status,fields,h)[0]
    def grant(value):
        return call("/api/knowledge/lookup/grant",{"collection":value,"confirm":True})
    def selection():
        g=grant(collection)["grant"]
        fields={"collection":collection,"epoch":g["epoch"],"query":"9807289881"}
        hits=call("/api/knowledge/lookup",fields)["matches"]
        need(len(hits)==1 and hits[0]["revision"]==1,"QA_PG_CONTEXT_MATCH")
        return {**fields,"ref":{k:hits[0][k] for k in REF_FIELDS},"confirm":True}
    def conversation():
        return call("/api/conversations",{"mode":"Ask"},201)["conversation"]["id"]
    def job(cid,selected=None):
        return context_turn(cid,model,selected)
    def poll(fields,expected):
        deadline=time.monotonic()+100
        while time.monotonic()<deadline:
            result=call("/api/chat/"+fields["request_id"])
            if result["status"] in ("completed","failed","cancelled"):
                need(result["status"]==expected,"QA_PG_CONTEXT_RESULT")
                return result
            time.sleep(.05 if fake else .3)
        raise RuntimeError("QA_PG_CONTEXT_TIMEOUT")
    def history(cid):
        return call("/api/conversations/"+cid)["messages"]
    need(call("/api/knowledge/lookup/status")["grant"] is None,"QA_PG_CONTEXT_DEFAULT_DENY")
    selected=selection()
    cid=conversation();fields=job(cid,selected)
    bad={**selected,"ref":{**selected["ref"],"text_sha":"0"*64}}
    call("/api/chat",{**fields,"knowledge_selection":bad},400)
    call("/api/chat",fields,202)
    result=poll(fields,"completed")
    citation=result.get("knowledge_citation",{})
    need(result["provider"]=="ollama-local" and citation.get("ref")==selected["ref"]
         and citation.get("collection")==collection and citation.get("query")==selected["query"]
         and citation.get("schema")=="nova10.knowledge-citation.v1" and "excerpt" not in citation
         and "epoch" not in citation and selected["ref"]["sha256"] in citation["text"],
         "QA_PG_CONTEXT_CITATION")
    if fake is None:
        matched = exact_codeword(result["answer"])
        print("QA_PG_CONTEXT_MODEL_OBSERVATION",json.dumps({
            "codeword_match":matched,"answer_bytes":len(result["answer"].encode("utf-8")),
            "temperature":GENERATION["temperature"],"num_predict":GENERATION["num_predict"]}),
            flush=True)
        need(matched,"QA_PG_CONTEXT_ACTUAL_MODEL")
    else:
        sent = fake.requests[-1]
        need("CODEWORD IS LANTERN" in json.dumps(sent),"QA_PG_CONTEXT_PAYLOAD")
        need(sent.get("options")==GENERATION,"QA_PG_CONTEXT_EXPLICIT_GENERATION")
    call("/api/chat",fields,202)
    rows=history(cid)
    need(len(rows)==2 and rows[0]["content"]==fields["messages"][0]["content"]
         and rows[1]["content"]==result["answer"] and rows[1]["knowledge_citation"]==citation,
         "QA_PG_CONTEXT_PERSIST")
    grant(None)
    call("/api/chat",job(cid,selected),403)
    if fake is not None:
        # No auto-reference on the next turn. Actual provider request inspected.
        next_fields=job(cid)
        call("/api/chat",next_fields,202);plain=poll(next_fields,"completed")
        need("knowledge_citation" not in plain and "CODEWORD IS LANTERN" not in
             json.dumps(fake.requests[-1]),"QA_PG_CONTEXT_NO_AUTO")
        for revision in (False,True):
            selected=selection();other=conversation();pending=job(other,selected)
            fake.entered.clear();fake.release.clear()
            try:
                call("/api/chat",pending,202)
                need(fake.entered.wait(4),"QA_PG_CONTEXT_INFERENCE_STARTED")
                if revision:
                    ref=selected["ref"]
                    page_fields={"collection":collection,"sha256":ref["sha256"],"page":ref["page"]}
                    page=call("/api/knowledge/page",page_fields)["page"]
                    call("/api/knowledge/correct",{**page_fields,"text":page["text"]+" changed",
                         "expected_sha256":page["text_sha"],"confirm":True})
                else:grant(None)
            finally:fake.release.set()
            refused=poll(pending,"failed")
            need(refused["error"]==("KNOWLEDGE_CONTEXT_CHANGED" if revision else "KNOWLEDGE_CONTEXT_REVOKED")
                 and not history(other),"QA_PG_CONTEXT_LATE_COMMIT")
    return cid,rows
