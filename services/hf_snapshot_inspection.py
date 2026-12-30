# Dosya Yolu: REPO_ROOT/services/hf_snapshot_inspection.py
# Amac: Pinned source format ve mimariyi model calistirmadan on kontrol
# Modul - Python Service
# Version: 0.1.0
# Aciklama: Bounded JSON ve Safetensors basliklari; import izni veya model hazirligi degil
# Bagimli Oldugu Katman: Model Provider
import json
from pathlib import Path

from services.hf_snapshot_download import SnapshotError, _file_info, _new_digest

MAX_JSON=1024*1024
MAX_HEADER=16*1024*1024
PROFILES={
    "BILGEM-AI/Bilge-9B-base":("Qwen3ForCausalLM","qwen3","completion"),
    "BILGEM-AI/Bilge-gemma3-27b-translate":("Gemma3ForConditionalGeneration","gemma3","translation"),
}


def _unique(pairs):
    result=dict(pairs)
    if len(result)!=len(pairs):
        raise ValueError("DUPLICATE_KEY")
    return result


def _json(raw):
    return json.loads(raw.decode("utf-8"),object_pairs_hook=_unique)


def _verified_json(directory,item):
    path=directory/item.name
    if item.bytes>MAX_JSON or _file_info(path) is None:
        raise SnapshotError("IMPORT_METADATA_INVALID")
    with path.open("rb") as source:
        raw=source.read(MAX_JSON+1)
    digest=_new_digest(item)
    digest.update(raw)
    if len(raw)!=item.bytes or digest.hexdigest()!=item.digest:
        raise SnapshotError("LOCAL_FILE_CHANGED")
    value=_json(raw)
    if not isinstance(value,dict):
        raise SnapshotError("IMPORT_METADATA_INVALID")
    return value


def _header(directory,item):
    path=directory/item.name
    info=_file_info(path)
    if info is None or info.st_size!=item.bytes:
        raise SnapshotError("LOCAL_FILE_CHANGED")
    with path.open("rb") as source:
        raw=source.read(8)
        size=int.from_bytes(raw,"little")
        if len(raw)!=8 or not 2<=size<=min(MAX_HEADER,item.bytes-8):
            raise SnapshotError("IMPORT_HEADER_INVALID")
        tensors=_json(source.read(size))
    if not isinstance(tensors,dict) or not tensors:
        raise SnapshotError("IMPORT_HEADER_INVALID")
    spans=[]
    for name,tensor in tensors.items():
        if name=="__metadata__":
            if not isinstance(tensor,dict):
                raise SnapshotError("IMPORT_HEADER_INVALID")
            continue
        if not isinstance(tensor,dict):
            raise SnapshotError("IMPORT_HEADER_INVALID")
        offsets=tensor.get("data_offsets")
        shape=tensor.get("shape")
        dtype=tensor.get("dtype")
        if (not isinstance(offsets,list) or len(offsets)!=2 or
                any(type(n) is not int for n in offsets) or
                not 0<=offsets[0]<=offsets[1]<=item.bytes-8-size or
                not isinstance(shape,list) or len(shape)>32 or
                any(type(n) is not int or n<0 for n in shape) or
                not isinstance(dtype,str) or not 1<=len(dtype)<=16):
            raise SnapshotError("IMPORT_HEADER_INVALID")
        spans.append(tuple(offsets))
    spans.sort()
    position=0
    for start,end in spans:
        if start!=position:
            raise SnapshotError("IMPORT_HEADER_INVALID")
        position=end
    if not spans or position!=item.bytes-8-size:
        raise SnapshotError("IMPORT_HEADER_INVALID")
    return frozenset(tensors)-{"__metadata__"}


def preview_snapshot_import(root, snapshot, directory_id):
    """Inspect only pinned model data; no external tool, remote code or import."""
    profile=PROFILES.get(snapshot.repo)
    if profile is None:
        return {"state":"unsupported","purpose":"unknown","architecture":None}
    arch,model_type,purpose=profile
    try:
        directory=Path(root)/directory_id
        if Path(directory_id).name!=directory_id or not directory_id.startswith(snapshot.revision[:12]+"-"):
            raise SnapshotError("IMPORT_METADATA_INVALID")
        from tools.portable_ollama import _plain
        _plain(directory)
        files={item.name:item for item in snapshot.files}
        config=_verified_json(directory,files["config.json"])
        if config.get("architectures")!=[arch] or config.get("model_type")!=model_type or config.get("auto_map"):
            raise SnapshotError("IMPORT_ARCHITECTURE_CHANGED")
        weights={name:_header(directory,item) for name,item in files.items() if name.endswith(".safetensors")}
        if not weights:
            raise SnapshotError("IMPORT_HEADER_INVALID")
        if len(weights)>1:
            index=_verified_json(directory,files["model.safetensors.index.json"])
            mapping=index.get("weight_map")
            if not isinstance(mapping,dict) or any(type(name) is not str or type(shard) is not str
                    or shard not in weights or name not in weights[shard] for name,shard in mapping.items()):
                raise SnapshotError("IMPORT_INDEX_INVALID")
            if sum(len(names) for names in weights.values())!=len(mapping):
                raise SnapshotError("IMPORT_INDEX_INVALID")
        # Full weights already verified by stage, but require fresh digest
        # validation at actual import. No speculative architecture support claim.
        return {"state":"format_checked_engine_pending","purpose":purpose,"architecture":arch}
    except (OSError,ValueError,KeyError,TypeError,SnapshotError,RecursionError):
        return {"state":"format_rejected","purpose":purpose,"architecture":arch}
