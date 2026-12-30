# Dosya Yolu: REPO_ROOT/tools/verify_hf_ollama_import.py
# Amac: CI disposable engine ile gercek public tiny Qwen3 Safetensors aktarimi
# Modul - Python QA | Version: 0.1.0
# Aciklama: Gated Bilge veya kullanici modeli degil, test fixture; user runtime'da calistirma
# Bagimli Oldugu Katman: Windows QA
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
