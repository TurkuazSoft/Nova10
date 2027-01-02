# Dosya Yolu: REPO_ROOT/services/bilge_local_verification.py
# Amac: Ozel amacli Bilge modelinin yerel kaynak/receipt/motor butunlugu
# Modul - Python Service | Version: 0.1.0
# Aciklama: Salt okunur dogrulama; sohbet secimi, ag veya yeni yetki vermez
import json
import os
from pathlib import Path
import re
import time
from contextlib import contextmanager

from services.hf_model_manifest import BY_REPO, SnapshotFile
from services.hf_snapshot_download import SnapshotError, _candidate, _file_info, _guard, _verify_file
from services.hf_snapshot_inspection import PROFILES, _unique
from services.hf_gguf_conversion import _identity, _output_digest, conversion_directory, RECEIPT
from services.hf_ollama_import import PREFIXES, VERSION
from services.local_model_identity import model_identity
from services.web_workspace_ollama import LocalOllamaProvider, LocalModelError
from tools.local_model_import import (_local_models_root, _named_entry_exists, _manifest,
                                      _manifest_json, LEGACY, V2, ModelImportError)
from tools.portable_ollama import _plain, PortableOllamaError
from tools.runtime_instance_lock import hold_runtime_instance, RuntimeInstanceBusyError

MAX_RECEIPT=128*1024


def _record(path):
    info=_file_info(path)
    if info is None or not 0<info.st_size<=MAX_RECEIPT:
        raise SnapshotError("BILGE_RECEIPT_INVALID")
    with path.open("rb") as file:
        if (os.fstat(file.fileno()).st_ino,os.fstat(file.fileno()).st_dev)!=(info.st_ino,info.st_dev):
            raise SnapshotError("BILGE_RECEIPT_INVALID")
        raw=file.read(MAX_RECEIPT+1)
    after=_file_info(path)
    if after is None or (info.st_ino,info.st_dev,info.st_size,info.st_mtime_ns,info.st_ctime_ns)!=(
            after.st_ino,after.st_dev,after.st_size,after.st_mtime_ns,after.st_ctime_ns) or len(raw)!=info.st_size:
        raise SnapshotError("BILGE_RECEIPT_INVALID")
    try: result=json.loads(raw.decode("utf-8"),object_pairs_hook=_unique)
    except (ValueError,RecursionError):raise SnapshotError("BILGE_RECEIPT_INVALID") from None
    if type(result) is not dict:raise SnapshotError("BILGE_RECEIPT_INVALID")
    return result


def _engine_manifest(models,identity):
    # v0.40.26 uses a V2 named manifest on the owned store. If present,
    # it is authoritative; malformed V2 must never fall back to legacy.
    parts=("ollama.com",*identity[1:])
    if _named_entry_exists(models,V2,parts):
        return _manifest(models,parts,V2)
    return _manifest(models,identity,LEGACY)


def _inventory_digest(engine,identity):
    values=[value for name,value in engine.inventory(include_specialized=True).items()
            if model_identity(name)==identity]
    if len(values)!=1:raise SnapshotError("BILGE_MODEL_NOT_INSTALLED")
    return values[0]


@contextmanager
def verified_specialized_model(root,snapshot,runtime,installer,cancel,progress,*,port=11434):
    """Full local verification, never activation. Call only in a bounded worker.

    The receipt is not authority: rehash pinned weights, the actual GGUF,
    the current model manifest and every referenced content-addressed blob.
    No filesystem path or caller alias is accepted from the WebUI.
    """
    if BY_REPO.get(snapshot.repo) is not snapshot or snapshot.repo not in PREFIXES or snapshot.repo not in PROFILES:
        raise SnapshotError("BILGE_MODEL_DENIED")
    root=Path(root)
    try:
        for folder in (root.parent.parent,root.parent,root):
            _plain(folder)
            if not folder.is_dir():raise SnapshotError("BILGE_SOURCE_MISSING")
        _plain(root/"runtime.lock")
        with hold_runtime_instance(root):
            yield _verify_locked(root,snapshot,runtime,installer,cancel,progress,port)
    except RuntimeInstanceBusyError:raise SnapshotError("BILGE_BUSY") from None
    except (OSError,ModelImportError,PortableOllamaError,LocalModelError,ValueError,RecursionError):
        raise SnapshotError("BILGE_VERIFICATION_FAILED") from None


def verify_specialized_model(root,snapshot,runtime,installer,cancel,progress,*,port=11434):
    with verified_specialized_model(root,snapshot,runtime,installer,cancel,progress,port=port) as verified:
        return verified


def _verify_locked(root,snapshot,runtime,installer,cancel,progress,port):
    deadline=time.monotonic()+1800
    _guard(cancel,deadline)
    runtime.require_ready()
    engine=LocalOllamaProvider(port=port,guard=runtime.require_ready)
    if engine._request("GET","/api/version",timeout=3).get("version")!=VERSION:
        raise SnapshotError("BILGE_ENGINE_VERSION")
    present,_,directory=_candidate(root,snapshot)
    if directory is None or present!=snapshot.size_bytes:raise SnapshotError("BILGE_SOURCE_MISSING")
    receipt=_record(directory/"ollama-import-candidate.json")
    alias=receipt.get("alias");identity=model_identity(alias)
    if (type(alias) is not str or not re.fullmatch(re.escape(PREFIXES[snapshot.repo])+":"+
            re.escape(snapshot.revision[:12])+r"-[0-9a-f]{16}",alias) or identity is None):
        raise SnapshotError("BILGE_RECEIPT_INVALID")
    digest=_inventory_digest(engine,identity)
    final=conversion_directory(root,snapshot,installer)
    for folder in (final.parent,final):_plain(folder)
    total=0
    for item in snapshot.files:
        _verify_file(directory/item.name,item,cancel,deadline);total+=item.bytes;progress(total)
    gguf=_output_digest(final/"model.gguf",snapshot,cancel,deadline)
    conversion={**_identity(snapshot,installer),**gguf}
    expected={"repo":snapshot.repo,"revision":snapshot.revision,"alias":alias,"digest":digest,
              "purpose":PROFILES[snapshot.repo][2],"state":"imported_inference_not_tested",
              "format":"f16","conversion":conversion,**gguf}
    if receipt!=expected or _record(final/RECEIPT)!=conversion:
        raise SnapshotError("BILGE_RECEIPT_INVALID")
    models=_local_models_root(str(runtime.models_dir))
    candidate,raw=_engine_manifest(models,identity)
    if digest not in (candidate.digest,candidate.source_manifest_digest):
        raise SnapshotError("BILGE_MANIFEST_MISMATCH")
    doc=_manifest_json(raw)
    layers=doc["layers"]
    model_layers=[layer for layer in layers if layer["mediaType"]=="application/vnd.ollama.image.model"]
    if (len(model_layers)!=1 or model_layers[0]["digest"]!="sha256:"+gguf["GGUF_sha256"]
            or model_layers[0]["size"]!=gguf["GGUF_bytes"] or any(layer["mediaType"] in
                ("application/vnd.ollama.image.adapter","application/vnd.ollama.image.projector") for layer in layers)):
        raise SnapshotError("BILGE_MODEL_LAYER_MISMATCH")
    for sha,size in candidate.blobs:
        _verify_file(models/"blobs"/sha.replace(":","-"),SnapshotFile("blob",size,"sha256",sha[7:]),cancel,deadline)
        total+=size;progress(total)
    # Recheck the advertised model and named manifest after long disk hashing.
    _guard(cancel,deadline);runtime.require_ready()
    again,raw_again=_engine_manifest(models,identity)
    if (again!=candidate or raw_again!=raw or _inventory_digest(engine,identity)!=digest
            or _record(directory/"ollama-import-candidate.json")!=receipt):
        raise SnapshotError("BILGE_MANIFEST_MISMATCH")
    return {"repo":snapshot.repo,"revision":snapshot.revision,"purpose":expected["purpose"],
            "alias":alias,"digest":digest,"GGUF_sha256":gguf["GGUF_sha256"],"state":"verified_local_model"}
