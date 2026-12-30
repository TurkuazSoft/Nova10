# Dosya Yolu: REPO_ROOT/services/bilge_local_tasks.py
# Amac: Dogrulanmis ozel yerel Bilge modelinde tamamlama ve ceviri
# Modul - Python Service | Version: 0.1.0
# Aciklama: Yalniz sabit yerel motor; normal sohbet/karar modeli degil
import json
import re
import time
from services.bilge_local_verification import verified_specialized_model, _inventory_digest, _engine_manifest
from services.hf_model_manifest import BY_REPO
from services.hf_snapshot_download import SnapshotError,_guard
from services.hf_snapshot_inspection import PROFILES,_unique
from services.hf_ollama_import import _connection
from services.local_model_identity import model_identity
from services.web_workspace_ollama import LocalOllamaProvider
from tools.local_model_import import _local_models_root

MAX_INPUT=2048
MAX_OUTPUT=65536
MAX_TOKENS=256
# Gemma tokenizer's reserved turn/BOS/EOS/image tokens, Qwen special tokens.
CONTROL=re.compile(r"<\|[^>]*\|>|</?(?:start_of_turn|end_of_turn|bos|eos|pad|unk|unused\d*|start_of_image|end_of_image|image(?:_soft_token)?|start_of_audio|end_of_audio|audio(?:_soft_token)?|mask)>|[\x00-\x08\x0b\x0c\x0e-\x1f\x7f]",re.I)


def prompt_for(purpose,text,language):
    if type(text) is not str or not text.strip() or CONTROL.search(text):
        raise ValueError("BILGE_TEXT_INVALID")
    try:size=len(text.encode("utf-8"))
    except UnicodeError:raise ValueError("BILGE_TEXT_INVALID") from None
    if size>MAX_INPUT:raise ValueError("BILGE_TEXT_TOO_LONG")
    if purpose=="completion" and language is None:
        return text
    if purpose!="translation" or language not in ("Turkish","English"):
        raise ValueError("BILGE_TASK_INVALID")
    # Exact official model-card user/system instructions and pinned Gemma
    # Jinja layout. The owned runner adds BOS; native QA verifies token count
    # against the pinned public tokenizer including one (not two) BOS.
    return ("<start_of_turn>user\nYou are a helpful assistant.\n\n"
            f"Translate the following segment into {language}, without additional explanation.\n\n"
            +text.strip()+"<end_of_turn>\n<start_of_turn>model\n")


def _payload(alias,purpose,text,language,tokens):
    if type(tokens) is not int or not 1<=tokens<=MAX_TOKENS:
        raise ValueError("BILGE_TOKEN_LIMIT")
    return {"model":alias,"prompt":prompt_for(purpose,text,language),"raw":True,"stream":False,
            "options":{"num_predict":tokens,"num_ctx":4096,"temperature":0},"keep_alive":0}


def run_specialized(root,snapshot,runtime,installer,cancel,progress,*,text,language=None,tokens=256,port=11434):
    """Run a single explicitly selected purpose. Caller serializes model use.

    Keep the same cross-process snapshot lock across full verification and
    inference, no user-supplied alias, remote provider or stored chat context.
    Cancellation closes the owned loopback connection. The result is data.
    """
    if BY_REPO.get(snapshot.repo) is not snapshot or snapshot.repo not in PROFILES:
        raise SnapshotError("BILGE_MODEL_DENIED")
    purpose=PROFILES[snapshot.repo][2]
    # Reject bad fields before expensive source verification.
    _payload("",purpose,text,language,tokens)
    with verified_specialized_model(root,snapshot,runtime,installer,cancel,progress,port=port) as verified:
        alias=verified["alias"];identity=model_identity(alias);digest=verified["digest"]
        models=_local_models_root(str(runtime.models_dir))
        candidate,raw=_engine_manifest(models,identity)
        engine=LocalOllamaProvider(port=port,guard=runtime.require_ready)
        if digest not in (candidate.digest,candidate.source_manifest_digest) or _inventory_digest(engine,identity)!=digest:
            raise SnapshotError("BILGE_MANIFEST_MISMATCH")
        deadline=time.monotonic()+600
        payload=_payload(alias,purpose,text,language,tokens)
        with _connection(runtime.require_ready,cancel,deadline,port,timeout=600) as conn:
            conn.request("POST","/api/generate",body=json.dumps(payload,ensure_ascii=False).encode("utf-8"),
                         headers={"Content-Type":"application/json","Connection":"close"})
            response=conn.getresponse()
            if response.status!=200:raise SnapshotError("BILGE_ENGINE_REJECTED")
            body=response.read(MAX_OUTPUT+1)
            if len(body)>MAX_OUTPUT:raise SnapshotError("BILGE_RESPONSE_LIMIT")
            try:result=json.loads(body.decode("utf-8"),object_pairs_hook=_unique)
            except (ValueError,RecursionError):raise SnapshotError("BILGE_RESPONSE_INVALID") from None
        _guard(cancel,deadline);runtime.require_ready()
        again,raw_again=_engine_manifest(models,identity)
        if again!=candidate or raw_again!=raw or _inventory_digest(engine,identity)!=digest:
            raise SnapshotError("BILGE_MANIFEST_MISMATCH")
        if (type(result) is not dict or "error" in result or result.get("done") is not True or
                model_identity(result.get("model"))!=identity or type(result.get("response")) is not str or
                type(result.get("eval_count")) is not int or not 0<=result["eval_count"]<=tokens or
                type(result.get("prompt_eval_count")) is not int or not 0<result["prompt_eval_count"]<=4096):
            raise SnapshotError("BILGE_RESPONSE_INVALID")
        return {"purpose":purpose,"text":result["response"],"input_tokens":result["prompt_eval_count"],
                "output_tokens":result["eval_count"],"digest":digest,"state":"completed"}
