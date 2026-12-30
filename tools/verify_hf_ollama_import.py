# Dosya Yolu: REPO_ROOT/tools/verify_hf_ollama_import.py
# Amac: CI disposable engine ile gercek public tiny Qwen3 Safetensors aktarimi
# Modul - Python QA | Version: 0.1.0
# Aciklama: Gated Bilge veya kullanici modeli degil, test fixture; user runtime'da calistirma
# Bagimli Oldugu Katman: Windows QA
import re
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

def verify_portable_converter_runtime(app_root,guard,qa_root):
    """Install exact product-shaped payload, convert public fixture, then use same owned motor."""
    from pathlib import Path
    from tools.portable_gguf_converter import PortableGgufConverter,ConverterError
    from tools.verify_hf_gguf_conversion import PUBLIC_QWEN_GGUF,PUBLIC_GEMMA_GGUF,convert_fixture,public_fixture_transport
    preparer=PortableGgufConverter(app_root)
    cancel=Event()
    try:
        installed=preparer.prepare(cancel,lambda phase,done,total:None)
        print("QA_DESKTOP_PORTABLE_CONVERTER_PREPARED",flush=True)
        # Reauthenticate every installed file; never re-download an existing payload.
        same=preparer.prepare(cancel,lambda phase,done,total:None)
        if same!=installed:raise RuntimeError("QA_DESKTOP_CONVERTER_REUSE")
        print("QA_DESKTOP_PORTABLE_CONVERTER_REHASHED",flush=True)
        input_root=Path(qa_root)/"runtime/model-providers/huggingface"
        input_id=stage_snapshot(input_root,None,PUBLIC_QWEN_GGUF,cancel,lambda n:None,
            transport=lambda *args: (_ for _ in ()).throw(RuntimeError("QA_DESKTOP_CONVERTER_UNEXPECTED_DOWNLOAD")))
        print("QA_DESKTOP_PORTABLE_QWEN_SOURCE_VERIFIED",flush=True)
        work=Path(app_root)/"runtime/model-providers/gguf-converter-native-qa"
        work.mkdir()
        commit=preparer.manifest["converter_commit"]
        convert_fixture(work,installed/"python/python.exe",installed/"source",input_root/input_id,deps=installed/"deps",converter_commit=commit)
        result=verify_public_gguf_import(app_root,guard,work,converter_commit=commit)
        # Separate JSON-only Gemma3 analogue; no unofficial tokenizer reconstruction.
        gemma_id=stage_snapshot(input_root,None,PUBLIC_GEMMA_GGUF,cancel,lambda n:None,transport=public_fixture_transport)
        print("QA_DESKTOP_PORTABLE_GEMMA_SOURCE_VERIFIED",flush=True)
        gemma_work=work/"gemma";gemma_work.mkdir()
        convert_fixture(gemma_work,installed/"python/python.exe",installed/"source",input_root/gemma_id,
                        deps=installed/"deps",snapshot=PUBLIC_GEMMA_GGUF,converter_commit=commit)
        result["gemma3"]=verify_public_gguf_import(app_root,guard,gemma_work,gemma=True,converter_commit=commit)
        result["portable_converter_payload"]="PASS"
        result["portable_converter_reuse"]="PASS"
        result["portable_converter_files"]=preparer.manifest["payload"]["files"]
        return result
    except ConverterError as exc:
        raise RuntimeError("QA_DESKTOP_"+str(exc)) from None
    except RuntimeError as exc:
        code=str(exc)
        if re.fullmatch(r"QA_GGUF_[A-Z0-9_]+",code):
            raise RuntimeError("QA_DESKTOP_"+code) from None
        raise
