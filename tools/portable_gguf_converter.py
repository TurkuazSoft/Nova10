# Dosya Yolu: REPO_ROOT/tools/portable_gguf_converter.py
# Amac: Pinli Windows Qwen3 GGUF donusturucu runtime kurulumu
# Modul - Python Tool | Version: 0.1.0
# Aciklama: Wheel extraction, no pip execution, exact payload verification; conversion separate
# Bagimli Oldugu Katman: Model Provider
import hashlib
import json
import os
import platform
import re
import shutil
import stat
import sys
import tarfile
import tempfile
import time
from pathlib import Path,PurePosixPath
from urllib.parse import urlsplit
from urllib.request import build_opener,HTTPRedirectHandler,ProxyHandler,Request
import zipfile

from tools.portable_ollama import _plain,_mkdir
from tools.runtime_instance_lock import hold_runtime_instance,RuntimeInstanceBusyError

MANIFEST_NAME="gguf-converter-win-amd64.json"
MANIFEST_SHA="6197748d9493252aba89b35d6c1ddf23d0cfd6f8c6369f2dbe3b951b9b8f857b"
SOURCE_COMMIT="6606b17dd38199a6320ea788536ab14007ebe60c"
VERSION="b13043-py312"
CHUNK=1024*1024
MAX_EXPANDED=3*1024**3
MAX_FILES=50000
DISK_RESERVE=2*1024**3
HOSTS=frozenset(("github.com","release-assets.githubusercontent.com","objects.githubusercontent.com",
                 "codeload.github.com","files.pythonhosted.org","download-r2.pytorch.org"))
RESERVED=re.compile(r"(?i)^(CON|PRN|AUX|NUL|COM[1-9]|LPT[1-9])(?:\.|$)")


def conversion_environment(python,home,temp):
    """Fixed offline child environment; never inherit user identity or tokens."""
    python,home,temp=Path(python),Path(home),Path(temp)
    env={"PATH":str(python.parent),"HOME":str(home),
         "USERPROFILE":str(home),"LOCALAPPDATA":str(home),"APPDATA":str(home),
         "TEMP":str(temp),"TMP":str(temp),"TMPDIR":str(temp),
         # PyTorch's cache_dir() otherwise calls getpass.getuser(); Windows
         # CPython falls back to unavailable Unix pwd without a username.
         # Both the cache and non-personal process identity are local.
         "USERNAME":"nova10-converter",
         "TORCHINDUCTOR_CACHE_DIR":str(temp/"torchinductor"),
         "HF_HOME":str(home/"hf"),"HF_HUB_OFFLINE":"1","TRANSFORMERS_OFFLINE":"1",
         "HF_DATASETS_OFFLINE":"1","PYTHONNOUSERSITE":"1","PYTHONDONTWRITEBYTECODE":"1",
         "CUDA_VISIBLE_DEVICES":""}
    if os.name=="nt":
        for name in ("SystemRoot","WINDIR","SystemDrive"):
            if name in os.environ:env[name]=os.environ[name]
        if env.get("SystemRoot"):env["PATH"]+=os.pathsep+str(Path(env["SystemRoot"])/"System32")
    else:
        env["PATH"]+=os.pathsep+os.defpath
    return env


class ConverterError(Exception):
    pass


def _check(cancel):
    if cancel.is_set():raise ConverterError("CONVERTER_CANCELLED")


def _sha(path,cancel):
    h=hashlib.sha256()
    with path.open("rb") as f:
        while b:=f.read(CHUNK):
            _check(cancel);h.update(b)
    return h.hexdigest()


def _asset_url(value):
    try:
        u=urlsplit(value)
        return (u.scheme=="https" and u.hostname in HOSTS and u.port in (None,443)
                and not u.username and not u.password and not u.fragment)
    except (TypeError,ValueError):
        return False


def load_manifest(path=None):
    path=Path(path) if path else Path(__file__).resolve().parents[1]/"config"/MANIFEST_NAME
    raw=path.read_bytes()
    if hashlib.sha256(raw).hexdigest()!=MANIFEST_SHA:
        raise ConverterError("CONVERTER_MANIFEST_CHANGED")
    data=json.loads(raw)
    assets=[data["python"],data["source"],*data["wheels"]]
    if (data.get("schema")!="nova10.gguf-converter-assets.v1" or data.get("platform")!="win-amd64"
            or data.get("python_version")!="3.12.16" or data.get("converter_commit")!=SOURCE_COMMIT
            or len(data["wheels"])!=27 or len({a["filename"].lower() for a in assets})!=len(assets)):
        raise ConverterError("CONVERTER_MANIFEST_INVALID")
    for a in assets:
        if (_parts(a["filename"])!=(a["filename"],) or not _asset_url(a["url"]) or
            type(a["size"]) is not int or not 0<a["size"]<512*1024**2 or
            not re.fullmatch(r"[a-f0-9]{64}",a["sha256"])):
            raise ConverterError("CONVERTER_MANIFEST_INVALID")
    return data


class _Redirect(HTTPRedirectHandler):
    def redirect_request(self,req,fp,code,msg,headers,newurl):
        if not _asset_url(newurl):raise ConverterError("CONVERTER_REDIRECT_DENIED")
        return super().redirect_request(req,fp,code,msg,headers,newurl)


def fetch_asset(asset,destination,cancel,progress):
    opener=build_opener(ProxyHandler({}),_Redirect())
    h=hashlib.sha256();size=0;deadline=time.monotonic()+1800
    try:
        with opener.open(Request(asset["url"],headers={"Accept-Encoding":"identity"}),timeout=30) as r,destination.open("xb") as f:
            while block:=r.read(CHUNK):
                _check(cancel)
                size+=len(block)
                if size>asset["size"] or time.monotonic()>deadline:
                    raise ConverterError("CONVERTER_ASSET_SIZE_OR_TIMEOUT")
                h.update(block);f.write(block);progress(size)
            f.flush();os.fsync(f.fileno())
    except ConverterError:raise
    except (OSError,ValueError):
        raise ConverterError("CONVERTER_ASSET_DOWNLOAD_FAILED") from None
    if size!=asset["size"] or h.hexdigest()!=asset["sha256"]:
        raise ConverterError("CONVERTER_ASSET_DIGEST")


def _parts(name):
    if not isinstance(name,str) or name.startswith("/") or "\\" in name:
        raise ConverterError("CONVERTER_ARCHIVE_PATH")
    parts=tuple(name.rstrip("/").split("/"))
    if not parts or any(not p or p in (".","..") or p.endswith((" ",".")) or RESERVED.match(p)
        or any(ord(c)<32 or c in '<>:"|?*' for c in p) for p in parts):
        raise ConverterError("CONVERTER_ARCHIVE_PATH")
    return parts


class _Extractor:
    def __init__(self,root,cancel):
        self.root=root;self.cancel=cancel;self.files={};self.names={};self.total=0
    def add(self,parts,source,size):
        _check(self.cancel)
        name="/".join(parts);key=name.casefold()
        if key in self.names or len(self.files)>=MAX_FILES or size<0 or self.total+size>MAX_EXPANDED:
            raise ConverterError("CONVERTER_ARCHIVE_COLLISION_OR_LIMIT")
        # Windows case-insensitive directory spelling must be unique.
        for i in range(1,len(parts)):
            folder="/".join(parts[:i]);folded=folder.casefold()
            old=self.names.get(folded)
            if old is not None and (old!=folder or folder in self.files):
                raise ConverterError("CONVERTER_ARCHIVE_COLLISION_OR_LIMIT")
            self.names[folded]=folder
        self.names[key]=name
        path=self.root.joinpath(*parts)
        path.parent.mkdir(parents=True,exist_ok=True)
        h=hashlib.sha256();count=0
        with path.open("xb") as out:
            while block:=source.read(CHUNK):
                _check(self.cancel)
                count+=len(block)
                if count>size:raise ConverterError("CONVERTER_ARCHIVE_SIZE")
                h.update(block);out.write(block)
        if count!=size:raise ConverterError("CONVERTER_ARCHIVE_SIZE")
        self.files[name]={"bytes":size,"sha256":h.hexdigest()};self.total+=size


def _tar(extractor,path,kind):
    with tarfile.open(path) as archive:
        members=archive.getmembers()
        if len(members)>MAX_FILES or sum(x.size for x in members)>MAX_EXPANDED:
            raise ConverterError("CONVERTER_ARCHIVE_LIMIT")
        for item in members:
            _check(extractor.cancel)
            parts=_parts(item.name)
            if item.isdir():continue
            if not item.isfile():raise ConverterError("CONVERTER_ARCHIVE_LINK")
            if kind=="python":
                if parts[0]!="python":raise ConverterError("CONVERTER_ARCHIVE_PATH")
                target=parts
            else:
                if parts[0]!="llama.cpp-"+SOURCE_COMMIT:raise ConverterError("CONVERTER_ARCHIVE_PATH")
                rest=parts[1:]
                # Keep converter source, its vendored GGUF implementation and license only.
                if rest not in (("convert_hf_to_gguf.py",),("LICENSE",)) and rest[:2]!=("gguf-py","gguf") and rest[:1]!=("conversion",):
                    continue
                target=("source",*rest)
            stream=archive.extractfile(item)
            if stream is None:raise ConverterError("CONVERTER_ARCHIVE_INVALID")
            with stream:extractor.add(target,stream,item.size)


def _wheel(extractor,path):
    with zipfile.ZipFile(path) as archive:
        entries=archive.infolist()
        if len(entries)>MAX_FILES or sum(x.file_size for x in entries)>MAX_EXPANDED:
            raise ConverterError("CONVERTER_ARCHIVE_LIMIT")
        for item in entries:
            _check(extractor.cancel)
            parts=_parts(item.filename)
            if item.is_dir():continue
            mode=item.external_attr>>16
            if stat.S_ISLNK(mode):raise ConverterError("CONVERTER_ARCHIVE_LINK")
            if parts[0].endswith(".data"):
                if len(parts)<3:raise ConverterError("CONVERTER_WHEEL_LAYOUT")
                if parts[1] in ("purelib","platlib"):target=("deps",*parts[2:])
                elif parts[1] in ("data","scripts","headers"):
                    # Preserve non-importable wheel data, never execute scripts.
                    target=("wheel-data",*parts)
                else:raise ConverterError("CONVERTER_WHEEL_LAYOUT")
            else:target=("deps",*parts)
            with archive.open(item) as stream:extractor.add(target,stream,item.file_size)


def inventory_digest(files):
    return hashlib.sha256(json.dumps(files,sort_keys=True,separators=(",",":"),ensure_ascii=True).encode("ascii")).hexdigest()


def assemble_verified_assets(manifest,assets,payload,cancel):
    """Deterministic extraction, no pip, no wheel scripts, no package imports."""
    all_assets=[manifest["python"],manifest["source"],*manifest["wheels"]]
    for a in all_assets:
        path=assets/a["filename"]
        _plain(path)
        if not path.is_file() or path.stat().st_size!=a["size"] or _sha(path,cancel)!=a["sha256"]:
            raise ConverterError("CONVERTER_ASSET_DIGEST")
    payload.mkdir()
    e=_Extractor(payload,cancel)
    _tar(e,assets/manifest["python"]["filename"],"python")
    _tar(e,assets/manifest["source"]["filename"],"source")
    for wheel in manifest["wheels"]:_wheel(e,assets/wheel["filename"])
    for required in ("python/python.exe","source/convert_hf_to_gguf.py",
                     "source/gguf-py/gguf/__init__.py","deps/torch/__init__.py","deps/transformers/__init__.py"):
        if required not in e.files:raise ConverterError("CONVERTER_PAYLOAD_LAYOUT")
    return {"files":len(e.files),"bytes":e.total,"sha256":inventory_digest(e.files)}


def verify_payload(directory,manifest,cancel):
    _plain(directory)
    expected=manifest["payload"]
    files={};total=0
    for p in directory.rglob("*"):
        _check(cancel);_plain(p)
        if p.is_dir():continue
        if not p.is_file() or p.stat().st_nlink!=1 or len(files)>=MAX_FILES:
            raise ConverterError("CONVERTER_PAYLOAD_CHANGED")
        rel=p.relative_to(directory).as_posix()
        size=p.stat().st_size
        total+=size
        if total>MAX_EXPANDED:raise ConverterError("CONVERTER_PAYLOAD_CHANGED")
        files[rel]={"bytes":size,"sha256":_sha(p,cancel)}
    observed={"files":len(files),"bytes":total,"sha256":inventory_digest(files)}
    if observed!=expected:raise ConverterError("CONVERTER_PAYLOAD_CHANGED")
    return directory


class PortableGgufConverter:
    def __init__(self,app_root,*,fetch=fetch_asset):
        self.root=Path(app_root).absolute()/"runtime"/"model-providers"/"gguf-converter"
        self.install_dir=self.root/VERSION
        self.fetch=fetch
        self.manifest=load_manifest()
    def status(self):
        try:
            for p in (self.root.parent.parent,self.root.parent,self.root,self.install_dir):_plain(p)
            return "present_unverified" if self.install_dir.is_dir() else "absent"
        except Exception:return "attention"
    def prepare(self,cancel,progress):
        if sys.platform!="win32" or platform.machine().lower() not in ("amd64","x86_64"):
            raise ConverterError("CONVERTER_WINDOWS_AMD64_REQUIRED")
        for p in (self.root.parent.parent,self.root.parent,self.root):_mkdir(p)
        _plain(self.root/"runtime.lock")
        try:
            with hold_runtime_instance(self.root):
                _plain(self.install_dir)
                if self.install_dir.exists():
                    progress("verifying",0,0)
                    return verify_payload(self.install_dir,self.manifest,cancel)
                if shutil.disk_usage(self.root).free<DISK_RESERVE:
                    raise ConverterError("CONVERTER_DISK_SPACE")
                with tempfile.TemporaryDirectory(prefix=".prepare-",dir=self.root) as tmp:
                    temp=Path(tmp);assets=temp/"assets";assets.mkdir()
                    entries=[self.manifest["python"],self.manifest["source"],*self.manifest["wheels"]]
                    total=sum(a["size"] for a in entries);done=0
                    for a in entries:
                        _check(cancel)
                        self.fetch(a,assets/a["filename"],cancel,lambda n:progress("downloading",done+n,total))
                        done+=a["size"]
                    progress("verifying",done,total)
                    payload=temp/"payload"
                    evidence=assemble_verified_assets(self.manifest,assets,payload,cancel)
                    if evidence!=self.manifest["payload"]:raise ConverterError("CONVERTER_PAYLOAD_CHANGED")
                    _check(cancel)
                    if self.install_dir.exists():raise ConverterError("CONVERTER_INSTALL_COLLISION")
                    os.rename(payload,self.install_dir)
                    return self.install_dir
        except RuntimeInstanceBusyError:raise ConverterError("CONVERTER_BUSY") from None
