# Dosya Yolu: REPO_ROOT/tools/verify_hf_ollama_import.py
# Amac: CI disposable engine ile gercek public tiny Qwen3 Safetensors aktarimi
# Modul - Python QA | Version: 0.1.0
# Aciklama: Gated Bilge veya kullanici modeli degil, test fixture; user runtime'da calistirma
# Bagimli Oldugu Katman: Windows QA
import re
import json
from threading import Event
from types import SimpleNamespace
from unittest.mock import patch

from services.hf_model_manifest import Snapshot,SnapshotFile
from services.hf_snapshot_download import stage_snapshot,SnapshotError
from services.hf_snapshot_inspection import PROFILES
from services.hf_ollama_import import import_snapshot,PREFIXES
from services.web_workspace_ollama import LocalOllamaProvider

PUBLIC_QWEN=Snapshot("hf-tiny-v2/tiny-random-Qwen3ForCausalLM","83217dfd70960a582c6cbbe3ec35b2d270799a2a",(
    SnapshotFile("chat_template.jinja",4256,"git-blob-sha1","b11e13ef0c59aa4b052a74de766e263c5b9332ec"),
    SnapshotFile("config.json",898,"git-blob-sha1","48953016271e1ac99f284f443750e76e93c83e6a"),
    SnapshotFile("generation_config.json",241,"git-blob-sha1","08f4e34e8d276a944043e644f9f12fb8dce95c11"),
    SnapshotFile("model.safetensors",38888152,"sha256","b6607d66313893e9ea61c7c5d085c29c850f4c5a9ec7cc6bdecdd279af007383"),
    SnapshotFile("tokenizer.json",11422650,"sha256","be75606093db2094d7cd20f3c2f385c212750648bd6ea4fb2bf507a6a4c55506"),
    SnapshotFile("tokenizer_config.json",720,"git-blob-sha1","903c91025d93618d9749db466e5eac40d311ea47"),
))


def verify_public_qwen_import(app_root,guard):
    # Invoked only against package harness's disposable test engine.
    runtime=SimpleNamespace(models_dir=app_root/"runtime/ollama/models",require_ready=guard)
    root=app_root/"runtime/model-providers/huggingface"
    cancel=Event()
    provider=LocalOllamaProvider(guard=guard)
    original=provider.inventory(include_specialized=True)
    try:
        stage_snapshot(root,None,PUBLIC_QWEN,cancel,lambda n:None)
        # A QA-only source profile. Product registry is never modified on disk.
        with patch.dict(PROFILES,{PUBLIC_QWEN.repo:("Qwen3ForCausalLM","qwen3","completion")}), \
                patch.dict(PREFIXES,{PUBLIC_QWEN.repo:"nova10-bilge-9b-base"}):
            result=import_snapshot(root,PUBLIC_QWEN,runtime,cancel,lambda n:None)
        imported=provider.inventory(include_specialized=True)
        if any(imported.get(k)!=v for k,v in original.items()) or result["alias"] in provider.inventory():
            raise RuntimeError("QA_DESKTOP_HF_IMPORT_SCOPE")
        # Output content from random weights isn't useful; confirm inference actually executed.
        generation=provider._request("POST","/api/generate",{"model":result["alias"],"prompt":"Hello",
            "raw":True,"stream":False,"options":{"num_predict":1,"num_ctx":128},"keep_alive":0},timeout=100)
        if generation.get("done") is not True or int(generation.get("eval_count",0))<1:
            raise RuntimeError("QA_DESKTOP_HF_IMPORT_INFERENCE")
        return {"public_qwen3":"PASS","source_bytes":PUBLIC_QWEN.size_bytes,
                "exact_revision":PUBLIC_QWEN.revision,"engine_import":"PASS","actual_inference":"PASS",
                "general_selection_excluded":"PASS","existing_models_preserved":"PASS",
                "official_bilge":"NOT_RUN"}
    except SnapshotError as exc:
        code=str(exc)
        if code.isupper() and code.replace("_","").isalpha():
            raise RuntimeError("QA_DESKTOP_HF_"+code) from None
        raise RuntimeError("QA_DESKTOP_HF_IMPORT_RUNTIME") from None


def verify_public_gguf_import(app_root,guard,qa_root,*,gemma=False,converter_commit=None):
    """Only QA-generated public GGUF, never an arbitrary product import path."""
    from pathlib import Path
    from types import SimpleNamespace
    import json
    import hashlib
    import secrets
    import time
    from services.hf_ollama_import import _upload,_create
    from services.hf_model_manifest import SnapshotFile
    from tools.verify_hf_gguf_conversion import PUBLIC_QWEN_GGUF,PUBLIC_GEMMA_GGUF,LLAMA_COMMIT
    fixture=PUBLIC_GEMMA_GGUF if gemma else PUBLIC_QWEN_GGUF
    architecture="gemma3" if gemma else "qwen3"
    converter_commit=converter_commit or LLAMA_COMMIT
    root=Path(qa_root)
    receipt=json.loads((root/"gguf-qa-receipt.json").read_text(encoding="utf-8"))
    if (receipt.get("schema")!="nova10.public-gguf-qa.v1" or receipt.get("converter")!=converter_commit
            or receipt.get("repo")!=fixture.repo or receipt.get("revision")!=fixture.revision
            or receipt.get("architecture")!=architecture or receipt.get("format")!="f16"):
        raise RuntimeError("QA_DESKTOP_GGUF_PROVENANCE")
    source=root/(architecture+"-tiny-f16.gguf")
    h=hashlib.sha256()
    with source.open("rb") as file:
        if file.read(4)!=b"GGUF":raise RuntimeError("QA_DESKTOP_GGUF_MAGIC")
        file.seek(0)
        while data:=file.read(1024*1024):h.update(data)
    size=source.stat().st_size
    if h.hexdigest()!=receipt.get("GGUF_sha256") or size!=receipt.get("GGUF_bytes") or not 0<size<128*1024*1024:
        raise RuntimeError("QA_DESKTOP_GGUF_DIGEST")
    provider=LocalOllamaProvider(guard=guard)
    original=provider.inventory(include_specialized=True)
    if provider._request("GET","/api/version",timeout=3).get("version")!="0.40.26":
        raise RuntimeError("QA_DESKTOP_GGUF_VERSION")
    alias=("nova10-bilge-27b-translate:qa-" if gemma else "nova10-bilge-9b-base:qa-")+secrets.token_hex(8)
    if alias in original:raise RuntimeError("QA_DESKTOP_GGUF_COLLISION")
    item=SnapshotFile(source.name,size,"sha256",h.hexdigest())
    cancel=Event()
    deadline=time.monotonic()+300
    try:
        _upload(source,item,"sha256:"+item.digest,guard,cancel,deadline,11434)
        _create(alias,{item.name:"sha256:"+item.digest},guard,cancel,deadline,11434)
    except SnapshotError as exc:
        code=str(exc)
        raise RuntimeError("QA_DESKTOP_GGUF_"+code if code.isupper() and code.replace("_","").isalpha() else "QA_DESKTOP_GGUF_IMPORT_FAILED") from None
    current=provider.inventory(include_specialized=True)
    if alias not in current or any(current.get(k)!=v for k,v in original.items()) or alias in provider.inventory():
        raise RuntimeError("QA_DESKTOP_GGUF_INVENTORY")
    generated=provider._request("POST","/api/generate",{"model":alias,"prompt":"Hello","raw":True,
        "stream":False,"options":{"num_predict":1,"num_ctx":128},"keep_alive":0},timeout=100)
    if generated.get("done") is not True or int(generated.get("eval_count",0))<1:
        raise RuntimeError("QA_DESKTOP_GGUF_INFERENCE")
    return {"public_conversion":"PASS","architecture":architecture,"converter":converter_commit,
            "GGUF_sha256":h.hexdigest(),"GGUF_bytes":size,
            "local_engine_import":"PASS","actual_inference":"PASS",
            "existing_models_preserved":"PASS","normal_selection_excluded":"PASS","official_bilge":"NOT_RUN"}

def verify_converter_job_cancellation(installed,work):
    """Disposable native job proof; never terminate an external PID."""
    import os,time,threading,ctypes
    from ctypes import wintypes
    from pathlib import Path
    from tools.portable_ollama_process import _kernel
    from tools.portable_gguf_conversion_process import _run_fixed
    from tools.portable_gguf_converter import conversion_environment,ConverterError
    work=Path(work);work.mkdir()
    home=work/"home";home.mkdir()
    temp=work/"temp";temp.mkdir()
    exe=installed/"python/python.exe"
    marker=work/"started.json"
    cancel=Event()
    # Fixed internal QA-only process; creates a child in the owned job.
    code=("import os,sys,json,subprocess,time,pathlib;"
          "p=subprocess.Popen([sys.executable,'-I','-B','-c','import time;time.sleep(90)']);"
          "pathlib.Path(sys.argv[1]).write_text(json.dumps([os.getpid(),p.pid]));time.sleep(90)")
    errors=[]
    def run():
        try:_run_fixed(exe,["-I","-B","-c",code,str(marker)],conversion_environment(exe,home,temp),work,cancel,time.monotonic()+45)
        except ConverterError as exc:errors.append(str(exc))
    kernel=_kernel()
    kernel.OpenProcess.argtypes=[wintypes.DWORD,wintypes.BOOL,wintypes.DWORD]
    kernel.OpenProcess.restype=wintypes.HANDLE
    handles=[]
    thread=threading.Thread(target=run,daemon=True);thread.start()
    try:
        try:
            end=time.monotonic()+10
            pids=None
            while time.monotonic()<end:
                if marker.is_file():
                    try:pids=json.loads(marker.read_text())
                    except (ValueError,OSError):pass
                    if pids:break
                time.sleep(.1)
            if not isinstance(pids,list) or len(pids)!=2 or len(set(pids))!=2 or any(type(p) is not int or p<=0 for p in pids):
                raise RuntimeError("QA_DESKTOP_CONVERTER_JOB_NOT_STARTED")
            for pid in pids:
                # Wait-only process handles, never terminate by PID.
                handle=kernel.OpenProcess(0x00100000,False,pid)
                if not handle:raise RuntimeError("QA_DESKTOP_CONVERTER_JOB_HANDLE")
                handles.append(handle)
                if kernel.WaitForSingleObject(handle,0)!=258:
                    raise RuntimeError("QA_DESKTOP_CONVERTER_JOB_NOT_RUNNING")
        finally:
            cancel.set();thread.join(10)
        if thread.is_alive() or errors!=["CONVERTER_CANCELLED"]:
            raise RuntimeError("QA_DESKTOP_CONVERTER_JOB_CANCEL_FAILED")
        if any(kernel.WaitForSingleObject(handle,5000)!=0 for handle in handles):
            raise RuntimeError("QA_DESKTOP_CONVERTER_JOB_CHILD_ALIVE")
    finally:
        for handle in handles:kernel.CloseHandle(handle)
    print("QA_DESKTOP_PRODUCT_CONVERTER_JOB_CANCEL_PASS",flush=True)


def _template_reference_arguments(installed,model,language):
    # The portable payload intentionally stores wheels in deps/, not in
    # CPython's site-packages. Use the exact same isolated import discipline
    # as the native converter, and explicitly load the verified HF template.
    if language not in ("Turkish","English"):
        raise ValueError("QA_DESKTOP_BILGE_TEMPLATE_LANGUAGE")
    code=("import json,sys;from pathlib import Path;"
          "sys.path.insert(0,sys.argv[1]);"
          "from transformers import AutoTokenizer;"
          "model=Path(sys.argv[2]);"
          "template=(model/'chat_template.jinja').read_text(encoding='utf-8');"
          "t=AutoTokenizer.from_pretrained(str(model),local_files_only=True,trust_remote_code=False);"
          "m=[{'role':'system','content':'You are a helpful assistant.'},"
          "{'role':'user','content':'Translate the following segment into '+sys.argv[3]+', without additional explanation.\\n\\nHello.'}];"
          "p=t.apply_chat_template(m,chat_template=template,tokenize=False,add_generation_prompt=True);"
          "ids=t.apply_chat_template(m,chat_template=template,tokenize=True,add_generation_prompt=True);"
          "print(json.dumps({'prompt':p,'count':len(ids),'bos':t.bos_token}))")
    return [str(installed/"python/python.exe"),"-I","-B","-c",code,str(installed/"deps"),str(model),language]


def verify_portable_converter_runtime(app_root,guard,qa_root):
    """Real production-shaped conversion and GGUF import, public fixtures only."""
    from pathlib import Path
    from tools.portable_gguf_converter import PortableGgufConverter,ConverterError
    from tools.verify_hf_gguf_conversion import PUBLIC_QWEN_GGUF,PUBLIC_GEMMA_GGUF,public_fixture_transport
    from services.hf_model_manifest import BY_REPO
    from services.hf_gguf_conversion import convert_snapshot
    from services.hf_ollama_import import convert_and_import_snapshot
    from services.bilge_local_verification import verify_specialized_model
    from services.bilge_local_tasks import run_specialized,prompt_for
    preparer=PortableGgufConverter(app_root)
    cancel=Event()
    try:
        installed=preparer.prepare(cancel,lambda phase,done,total:None)
        print("QA_DESKTOP_PORTABLE_CONVERTER_PREPARED",flush=True)
        if preparer.prepare(cancel,lambda phase,done,total:None)!=installed:
            raise RuntimeError("QA_DESKTOP_CONVERTER_REUSE")
        print("QA_DESKTOP_PORTABLE_CONVERTER_REHASHED",flush=True)
        verify_converter_job_cancellation(installed,Path(app_root)/"runtime/model-providers/gguf-owned-job-qa")
        input_root=Path(app_root)/"runtime/model-providers/huggingface"
        runtime=SimpleNamespace(models_dir=Path(app_root)/"runtime/ollama/models",require_ready=guard)
        provider=LocalOllamaProvider(guard=guard)
        def qualify(fixture,profile,prefix):
            stage_snapshot(input_root,None,fixture,cancel,lambda n:None,transport=public_fixture_transport)
            print("QA_DESKTOP_PORTABLE_"+profile[1].upper()+"_SOURCE_VERIFIED",flush=True)
            before=provider.inventory(include_specialized=True)
            # This only extends the disposable QA interpreter registries; no
            # user-facing model manifest or on-disk product allowlist changes.
            with patch.dict(BY_REPO,{fixture.repo:fixture}),patch.dict(PROFILES,{fixture.repo:profile}), \
                 patch.dict(PREFIXES,{fixture.repo:prefix}):
                converted=convert_snapshot(input_root,fixture,preparer,cancel,lambda n:None)
                print("QA_DESKTOP_PRODUCT_GGUF_CONVERSION_PASS",json.dumps({
                    k:converted[k] for k in ("architecture","GGUF_bytes","GGUF_sha256","format","converter")
                },sort_keys=True),flush=True)
                # Combined product route must freshly rehash/probe/reuse the
                # converted candidate, then import through the same owned engine.
                imported=convert_and_import_snapshot(input_root,fixture,runtime,preparer,cancel,lambda n:None)
                if imported["GGUF_sha256"]!=converted["GGUF_sha256"]:
                    raise RuntimeError("QA_DESKTOP_PRODUCT_GGUF_RECEIPT")
                try:
                    convert_and_import_snapshot(input_root,fixture,runtime,preparer,cancel,lambda n:None)
                except SnapshotError as exc:
                    if str(exc)!="IMPORT_ALIAS_EXISTS":raise
                else:raise RuntimeError("QA_DESKTOP_PRODUCT_GGUF_DUPLICATE")
                verified=verify_specialized_model(input_root,fixture,runtime,preparer,cancel,lambda n:None)
                if verified["state"]!="verified_local_model" or verified["alias"]!=imported["alias"] or verified["digest"]!=imported["digest"]:
                    raise RuntimeError("QA_DESKTOP_BILGE_LOCAL_VERIFICATION")
                print("QA_DESKTOP_BILGE_LOCAL_VERIFICATION_PASS",profile[1],flush=True)
                # Compare the actual product raw translation prompt to the exact
                # pinned HF Gemma chat template in the disposable fixture.
                # The real engine prompt token count must include exactly one BOS.
                parity=None
                if profile[2]=="translation":
                    import subprocess,tempfile
                    from services.hf_snapshot_download import _candidate
                    from tools.portable_gguf_converter import conversion_environment
                    _,_,model=_candidate(input_root,fixture)
                    with tempfile.TemporaryDirectory(prefix="template-",dir=qa_root) as tmp:
                        scratch=Path(tmp);exe=installed/"python/python.exe"
                        from tools.verify_hf_gguf_conversion import _converter_failure
                        env=conversion_environment(exe,scratch,scratch)
                        for language in ("Turkish","English"):
                            proc=subprocess.run(_template_reference_arguments(installed,model,language),env=env,cwd=scratch,
                                stdin=subprocess.DEVNULL,stdout=subprocess.PIPE,stderr=subprocess.PIPE,timeout=90)
                            if proc.returncode!=0:
                                print("QA_DESKTOP_BILGE_TEMPLATE_REFERENCE_DIAGNOSTIC",_converter_failure(proc.stderr),flush=True)
                                raise RuntimeError("QA_DESKTOP_BILGE_TEMPLATE_REFERENCE")
                            reference=json.loads(proc.stdout.decode("utf-8"))
                            if reference["bos"]!="<bos>" or reference["prompt"]!=reference["bos"]+prompt_for("translation","Hello.",language):
                                raise RuntimeError("QA_DESKTOP_BILGE_TEMPLATE_TEXT")
                            task=run_specialized(input_root,fixture,runtime,preparer,cancel,lambda n:None,
                                                 text="Hello.",language=language,tokens=1)
                            print("QA_DESKTOP_BILGE_TEMPLATE_TOKEN_COUNTS",language,reference["count"],task["input_tokens"],flush=True)
                            if task["input_tokens"]!=reference["count"] or task["output_tokens"]!=1:
                                raise RuntimeError("QA_DESKTOP_BILGE_TEMPLATE_TOKEN_PARITY")
                        parity="PASS"
                else:
                    task=run_specialized(input_root,fixture,runtime,preparer,cancel,lambda n:None,text="Hello",tokens=1)
                    if task["output_tokens"]!=1:raise RuntimeError("QA_DESKTOP_BILGE_COMPLETION")
                print("QA_DESKTOP_BILGE_SPECIALIZED_TASK_PASS",profile[2],flush=True)
            inventory=provider.inventory(include_specialized=True)
            alias=imported["alias"]
            if alias not in inventory or alias in provider.inventory() or any(inventory.get(k)!=v for k,v in before.items()):
                raise RuntimeError("QA_DESKTOP_GGUF_INVENTORY")
            generation=provider._request("POST","/api/generate",{"model":alias,"prompt":"Hello","raw":True,
                "stream":False,"options":{"num_predict":1,"num_ctx":128},"keep_alive":0},timeout=100)
            if generation.get("done") is not True or int(generation.get("eval_count",0))<1:
                raise RuntimeError("QA_DESKTOP_GGUF_INFERENCE")
            return {"public_conversion":"PASS","architecture":profile[1],"converter":converted["converter"],
                    "GGUF_bytes":converted["GGUF_bytes"],"GGUF_sha256":converted["GGUF_sha256"],
                    "local_engine_import":"PASS","actual_inference":"PASS","existing_models_preserved":"PASS",
                    "normal_selection_excluded":"PASS","product_conversion_runner":"PASS",
                    "verified_candidate_reuse":"PASS","duplicate_import_denied":"PASS",
                    "specialized_local_verification":"PASS","specialized_local_task":"PASS",
                    "public_fixture_template_token_count_parity":parity or "NOT_APPLICABLE","official_bilge":"NOT_RUN"}
        result=qualify(PUBLIC_QWEN_GGUF,("Qwen3ForCausalLM","qwen3","completion"),"nova10-bilge-9b-base")
        result["gemma3"]=qualify(PUBLIC_GEMMA_GGUF,("Gemma3ForConditionalGeneration","gemma3","translation"),"nova10-bilge-27b-translate")
        result["owned_converter_job_cancellation"]="PASS"
        result["portable_converter_payload"]="PASS"
        result["portable_converter_reuse"]="PASS"
        result["portable_converter_files"]=preparer.manifest["payload"]["files"]
        return result
    except (ConverterError,SnapshotError) as exc:
        code=str(exc)
        raise RuntimeError("QA_DESKTOP_"+code if re.fullmatch(r"[A-Z0-9_]+",code) else "QA_DESKTOP_CONVERTER_FAILED") from None
