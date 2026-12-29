# Dosya Yolu: REPO_ROOT/tools/local_model_import.py
# Amac: Secilen mevcut Ollama modelini dogrulayip portable depoya kopyalama
# Modul - Python Tool
# Version: 0.1.0
# Aciklama: Salt okunur kaynak, SHA-256 blob, atomik manifest, secim onayi
# Bagimli Oldugu Katman: Tool | Service

"""Copy one explicitly selected local Ollama manifest and its verified blobs."""
from dataclasses import dataclass
import hashlib
import json
import os
from pathlib import Path
import re
import shutil
import stat
import sys
from uuid import uuid4

from services.web_workspace_ollama import model_identity, _unique, LocalModelError
from tools.portable_ollama import _plain, _mkdir, PortableOllamaError

MAX_MANIFEST = 131072
MAX_MODEL_BYTES = 128 * 1024**3
MAX_ENTRIES = 4096
MAX_MODELS = 256
LEGACY = "manifests"
V2 = "manifests-v2"
DIGEST = re.compile(r"sha256:[0-9a-f]{64}")
MANIFEST_MEDIA = "application/vnd.docker.distribution.manifest.v2+json"
INDEX_MEDIA = "application/vnd.ollama.manifest.list.v2+json"
V2_LINK = re.compile(r"\.\./\.\./\.\./\.\./blobs/sha256-([0-9a-f]{64})")
MEDIA = {"application/vnd.ollama.image."+suffix for suffix in
         ("model","projector","adapter","template","system","license","params","messages")}


class ModelImportError(ValueError):
    pass


def _need(condition, code):
    if not condition:
        raise ModelImportError(code)


def _local_models_root(raw):
    _need(type(raw) is str and 0<len(raw)<=1024 and not raw.startswith(("\\\\","//"))
          and "\0" not in raw, "MODEL_IMPORT_PATH_INVALID")
    root=Path(raw)
    _need(root.is_absolute() and root.name.casefold()=="models"
          and ".." not in root.parts, "MODEL_IMPORT_PATH_INVALID")
    if sys.platform=="win32":
        import ctypes
        from ctypes import wintypes
        get_drive_type=ctypes.windll.kernel32.GetDriveTypeW
        get_drive_type.argtypes=[wintypes.LPCWSTR]
        get_drive_type.restype=wintypes.UINT
        # Reject network mapped drives, device paths and UNC.
        _need(bool(re.fullmatch(r"[A-Za-z]:",root.drive)) and
              get_drive_type(root.anchor) in (2,3),"MODEL_IMPORT_PATH_INVALID")
    try:
        for path in reversed(root.parents):
            _plain(path)
        _plain(root)
        _need(root.is_dir() and root.resolve()==root,"MODEL_IMPORT_PATH_INVALID")
        _plain(root/"blobs")
        _need((root/"blobs").is_dir(),"MODEL_IMPORT_STORE_INVALID")
        present=False
        for name in (LEGACY,V2):
            folder=root/name
            _plain(folder)
            if folder.exists():
                _need(folder.is_dir(),"MODEL_IMPORT_STORE_INVALID")
                present=True
        _need(present,"MODEL_IMPORT_STORE_INVALID")
    except (OSError,PortableOllamaError):
        raise ModelImportError("MODEL_IMPORT_PATH_INVALID") from None
    return root


def _parse_descriptor(value, config=False):
    media = "application/vnd.docker.container.image.v1+json"
    _need(type(value) is dict and type(value.get("mediaType")) is str and (value.get("mediaType")==media if config else value.get("mediaType") in MEDIA)
          and "urls" not in value
          and type(value.get("digest")) is str and DIGEST.fullmatch(value["digest"])
          and type(value.get("size")) is int and 0<=value["size"]<=MAX_MODEL_BYTES,
          "MODEL_IMPORT_MANIFEST_INVALID")
    return value["digest"],value["size"]


@dataclass(frozen=True)
class ImportCandidate:
    id: str
    relative_manifest: tuple[str,...]
    digest: str
    blobs: tuple[tuple[str,int],...]
    size_bytes: int
    store: str = LEGACY
    source_manifest_digest: str | None = None

    def public(self):
        return {"id":self.id,"size_bytes":self.size_bytes,"digest":self.digest}


def _model_name(parts,store):
    _need(len(parts)==4 and store in (LEGACY,V2),"MODEL_IMPORT_MANIFEST_INVALID")
    registry,namespace,name,tag=parts
    _need(registry in (("ollama.com","hf.co") if store==V2 else ("registry.ollama.ai","hf.co")),
          "MODEL_IMPORT_MANIFEST_INVALID")
    if registry=="ollama.com":
        registry="registry.ollama.ai"
    model=(name if namespace=="library" and registry=="registry.ollama.ai"
           else namespace+"/"+name if registry=="registry.ollama.ai"
           else registry+"/"+namespace+"/"+name)+":"+tag
    identity=model_identity(model)
    _need(identity is not None and identity==tuple(x.lower() for x in (registry,namespace,name,tag)),
          "MODEL_IMPORT_MANIFEST_INVALID")
    return model


def _peer_parts(parts):
    registry,*rest=parts
    return (("ollama.com" if registry=="registry.ollama.ai" else "registry.ollama.ai"
             if registry=="ollama.com" else registry),*rest)


def _model_path(root,store,parts):
    path=root/store
    _plain(path)
    for part in parts:
        path=path/part
        _plain(path)
    return path


def _named_entry_exists(root,store,parts):
    # Inspect the parent chain, then lstat only the leaf. A malicious or
    # dangling authoritative entry is still present; never downgrade.
    parent=_model_path(root,store,parts[:-1])
    try:
        (parent/parts[-1]).lstat()
        return True
    except FileNotFoundError:
        return False


def _manifest_blob(source,digest,*,expected=None):
    """Read only a regular, bounded content-addressed local manifest blob."""
    _need(type(digest) is str and DIGEST.fullmatch(digest),"MODEL_IMPORT_MANIFEST_BLOB")
    root=source/"blobs"
    _plain(root)
    blob=root/digest.replace(":","-")
    _plain(blob)
    _need(blob.is_file() and 0<blob.stat().st_size<=MAX_MANIFEST,"MODEL_IMPORT_MANIFEST_BLOB")
    raw=blob.read_bytes()
    _need(0<len(raw)<=MAX_MANIFEST and hashlib.sha256(raw).hexdigest()==digest[7:]
          and (expected is None or raw==expected),"MODEL_IMPORT_MANIFEST_BLOB")
    return raw


def _manifest_json(raw):
    try:
        doc=json.loads(raw.decode("utf-8"),object_pairs_hook=_unique)
    except (ValueError,LocalModelError,UnicodeError,RecursionError):
        raise ModelImportError("MODEL_IMPORT_MANIFEST_INVALID") from None
    _need(type(doc) is dict and doc.get("schemaVersion")==2,"MODEL_IMPORT_MANIFEST_INVALID")
    return doc


def _read_named_manifest(source,path,store):
    # Ollama 0.40.26 on POSIX uses a relative leaf symlink into its own
    # content-addressed manifest store. Never dereference that link; accept
    # only the exact vendor layout, then read a separately verified blob.
    if store==V2 and sys.platform!="win32" and stat.S_ISLNK(path.lstat().st_mode):
        target=os.readlink(path)
        match=V2_LINK.fullmatch(target)
        _need(match is not None,"MODEL_IMPORT_MANIFEST_LINK")
        return _manifest_blob(source,"sha256:"+match.group(1))
    _plain(path)
    _need(path.is_file() and 0<path.stat().st_size<=MAX_MANIFEST,"MODEL_IMPORT_MANIFEST_INVALID")
    raw=path.read_bytes()
    _need(0<len(raw)<=MAX_MANIFEST,"MODEL_IMPORT_MANIFEST_INVALID")
    if store==V2:
        _manifest_blob(source,"sha256:"+hashlib.sha256(raw).hexdigest(),expected=raw)
    return raw


def _select_v2_manifest(source,doc):
    # Import one explicit local GGUF variant, never the index or a missing
    # sibling variant. A canonical V2 name then advertises the exact
    # selected digest on the destination. The source index remains intact.
    _need(set(doc)=={"schemaVersion","mediaType","manifests"} and
          type(doc["manifests"]) is list and 1<=len(doc["manifests"])<=8,
          "MODEL_IMPORT_MANIFEST_INVALID")
    selected=[]
    identities=set()
    for ref in doc["manifests"]:
        _need(type(ref) is dict and set(ref)=={"mediaType","digest","runner","format"}
              and ref["mediaType"]==MANIFEST_MEDIA and type(ref["digest"]) is str
              and DIGEST.fullmatch(ref["digest"]) and type(ref["runner"]) is str
              and type(ref["format"]) is str and
              (ref["runner"],ref["format"]) in (("llamacpp","gguf"),("mlx","safetensors")),
              "MODEL_IMPORT_MANIFEST_INVALID")
        key=(ref["runner"],ref["format"])
        _need(key not in identities,"MODEL_IMPORT_MANIFEST_INVALID")
        identities.add(key)
        if key==("llamacpp","gguf"): selected.append(ref["digest"])
    _need(len(selected)==1,"MODEL_IMPORT_MANIFEST_INVALID")
    child=_manifest_blob(source,selected[0])
    parsed=_manifest_json(child)
    _need(set(parsed)=={"schemaVersion","mediaType","config","layers","runner","format"}
          and parsed.get("mediaType")==MANIFEST_MEDIA and parsed.get("runner")=="llamacpp"
          and parsed.get("format")=="gguf",
          "MODEL_IMPORT_MANIFEST_INVALID")
    return child,parsed


def _manifest(source, parts, store=LEGACY):
    model=_model_name(parts,store)
    path=source/store
    _plain(path)
    for part in parts[:-1]:
        path=path/part
        _plain(path)
    path=path/parts[-1]
    raw=_read_named_manifest(source,path,store)
    source_digest=hashlib.sha256(raw).hexdigest()
    doc=_manifest_json(raw)
    if store==V2 and doc.get("mediaType")==INDEX_MEDIA:
        raw,doc=_select_v2_manifest(source,doc)
    _need(doc.get("mediaType")==MANIFEST_MEDIA
          and "manifests" not in doc and
          type(doc.get("layers")) is list and 1<=len(doc["layers"])<=128
          and any(type(x) is dict and x.get("mediaType")=="application/vnd.ollama.image.model" for x in doc["layers"]),
          "MODEL_IMPORT_MANIFEST_INVALID")
    blobs={}
    for layer,is_config in [(doc.get("config"),True),*((layer,False) for layer in doc["layers"])]:
        digest,size=_parse_descriptor(layer,is_config)
        _need(digest not in blobs or blobs[digest]==size,"MODEL_IMPORT_MANIFEST_INVALID")
        blobs[digest]=size
        blob=source/"blobs"/digest.replace(":","-")
        _plain(blob)
        _need(blob.is_file() and blob.stat().st_size==size,"MODEL_IMPORT_BLOB_MISSING")
    digest=hashlib.sha256(raw).hexdigest()
    if store==V2:
        # Ollama 0.40.26 stores the exact content-addressed manifest as a
        # blob and copies it to the canonical name on Windows. The legacy
        # downgrade anchor is not the runnable manifest.
        _manifest_blob(source,"sha256:"+digest,expected=raw)
        blobs["sha256:"+digest]=len(raw)
    total=sum(blobs.values())
    _need(0<total<=MAX_MODEL_BYTES,"MODEL_IMPORT_LIMIT")
    return ImportCandidate(model,parts,digest,tuple(sorted(blobs.items())),total,store,source_digest),raw


def inspect_store(raw,destination,*,diagnostics=None):
    source=_local_models_root(raw)
    dst=Path(destination).resolve()
    _need(source!=dst and source not in dst.parents and dst not in source.parents,"MODEL_IMPORT_SAME_STORE")
    count=0
    rejects={}
    manifest_count=0
    candidates=[]
    seen=set()
    try:
        def walk(path,store,parts=()):
            nonlocal count,manifest_count
            _plain(path)
            for child in path.iterdir():
                count+=1
                _need(count<=MAX_ENTRIES,"MODEL_IMPORT_LIMIT")
                next_parts=(*parts,child.name)
                # Only the V2 named leaf may be a POSIX manifest symlink.
                # All other redirects stay rejected; _manifest verifies the
                # exact relative target and its content-addressed bytes.
                v2_link=(store==V2 and len(next_parts)==4 and sys.platform!="win32"
                         and stat.S_ISLNK(child.lstat().st_mode))
                try:
                    if not v2_link: _plain(child)
                except PortableOllamaError:
                    rejects["MODEL_IMPORT_REDIRECTED_ENTRY"]=rejects.get("MODEL_IMPORT_REDIRECTED_ENTRY",0)+1
                    continue
                if len(next_parts)<4:
                    hosts=("ollama.com","hf.co") if store==V2 else ("registry.ollama.ai","hf.co")
                    if child.is_dir() and (len(parts)>0 or child.name in hosts):
                        walk(child,store,next_parts)
                elif v2_link or child.is_file():
                    manifest_count+=1
                    try:
                        if store==LEGACY:
                            # V2 takes precedence, including when it is invalid
                            # or redirected; never import a stale downgrade anchor.
                            if _named_entry_exists(source,V2,_peer_parts(next_parts)):
                                continue
                        candidate,_=_manifest(source,next_parts,store)
                    except (ModelImportError,PortableOllamaError,OSError) as exc:
                        reason=str(exc) if isinstance(exc,(ModelImportError,PortableOllamaError)) else "MODEL_IMPORT_IO"
                        if not re.fullmatch(r"(?:MODEL_IMPORT|OLLAMA)_[A-Z0-9_]+",reason):
                            reason="MODEL_IMPORT_MANIFEST_INVALID"
                        rejects[reason]=rejects.get(reason,0)+1
                        continue
                    identity=model_identity(candidate.id)
                    if identity in seen:
                        rejects["MODEL_IMPORT_ALIAS_COLLISION"]=rejects.get("MODEL_IMPORT_ALIAS_COLLISION",0)+1
                        candidates[:]=[x for x in candidates if model_identity(x.id)!=identity]
                        continue
                    seen.add(identity)
                    candidates.append(candidate)
                    _need(len(candidates)<=MAX_MODELS,"MODEL_IMPORT_LIMIT")
        for store in (V2,LEGACY):
            if (source/store).is_dir():
                walk(source/store,store)
    except (OSError,PortableOllamaError):
        raise ModelImportError("MODEL_IMPORT_STORE_INVALID") from None
    if diagnostics is not None:
        diagnostics.update(entries=count, manifest_count=manifest_count, accepted=len(candidates), rejected=rejects)
    return source,tuple(sorted(candidates,key=lambda x:x.id))


def _cancel(cancel):
    if cancel.is_set():
        raise ModelImportError("MODEL_IMPORT_CANCELLED")


def _publish_missing(temp,target):
    # Windows non-replacing rename, POSIX hardlink with O_EXCL semantics.
    if sys.platform=="win32":
        os.rename(temp,target)
    else:
        os.link(temp,target)
        temp.unlink()


def copy_model(source,destination,candidate,progress,cancel):
    """Source is rechecked, old store stays read-only; publish manifest last."""
    source=_local_models_root(str(source))
    dst=Path(destination).absolute()
    _plain(dst)
    _need(dst.is_dir() and dst.resolve()==dst and source!=dst
          and source not in dst.parents and dst not in source.parents,"MODEL_IMPORT_SAME_STORE")
    if candidate.store==LEGACY:
        _need(not _named_entry_exists(source,V2,_peer_parts(candidate.relative_manifest)),
              "MODEL_IMPORT_SOURCE_CHANGED")
    found,raw=_manifest(source,candidate.relative_manifest,candidate.store)
    _need(found==candidate,"MODEL_IMPORT_SOURCE_CHANGED")
    blobs=dst/"blobs"
    _mkdir(blobs)
    other=LEGACY if candidate.store==V2 else V2
    _need(not _named_entry_exists(dst,other,_peer_parts(candidate.relative_manifest)),
          "MODEL_IMPORT_EXISTS")
    manifest_root=dst/candidate.store
    _mkdir(manifest_root)
    target=manifest_root
    for name in candidate.relative_manifest[:-1]:
        target=target/name
        _mkdir(target)
    target=target/candidate.relative_manifest[-1]
    _plain(target)
    if target.exists():
        _need(target.is_file() and target.stat().st_size<=MAX_MANIFEST and
              hashlib.sha256(target.read_bytes()).hexdigest()==candidate.digest,"MODEL_IMPORT_EXISTS")
    pending=sum(size for digest,size in candidate.blobs if not (blobs/digest.replace(":","-")).exists())
    _need(shutil.disk_usage(dst).free>=pending+16*1024**2,"MODEL_IMPORT_DISK_SPACE")
    completed=0
    for digest,size in candidate.blobs:
        _cancel(cancel)
        filename=digest.replace(":","-")
        src=source/"blobs"/filename
        dest=blobs/filename
        _plain(src);_plain(dest)
        existing=dest.exists()
        item=dest if existing else src
        _need(item.is_file() and item.stat().st_size==size,"MODEL_IMPORT_BLOB_MISSING")
        tmp=None
        h=hashlib.sha256()
        counted=0
        try:
            if not existing:
                tmp=blobs/(".nova10-import-"+uuid4().hex)
            with item.open("rb") as reader:
                writer=tmp.open("xb") if tmp is not None else None
                try:
                    while chunk:=reader.read(1024*1024):
                        _cancel(cancel);counted+=len(chunk)
                        _need(counted<=size,"MODEL_IMPORT_BLOB_CHANGED")
                        h.update(chunk)
                        if writer is not None: writer.write(chunk)
                        progress("Mevcut dosyalar doğrulanıyor",completed+counted,candidate.size_bytes)
                    if writer is not None: writer.flush();os.fsync(writer.fileno())
                finally:
                    if writer is not None:writer.close()
            _need(counted==size and h.hexdigest()==digest[7:],"MODEL_IMPORT_BLOB_HASH")
            _cancel(cancel)
            if tmp is not None:
                _publish_missing(tmp,dest)
        except FileExistsError:
            raise ModelImportError("MODEL_IMPORT_BLOB_COLLISION") from None
        finally:
            if tmp is not None and tmp.exists():
                tmp.unlink()
        completed+=size
    _cancel(cancel)
    # No incomplete model inventory entry can be observed before all blobs.
    if not target.exists():
        tmp=target.parent/(".nova10-import-"+uuid4().hex)
        try:
            with tmp.open("xb") as f:
                f.write(raw);f.flush();os.fsync(f.fileno())
            _cancel(cancel)
            _publish_missing(tmp,target)
        finally:
            if tmp.exists():tmp.unlink()
    progress("Model doğrulanıyor",completed,candidate.size_bytes)
