# Dosya Yolu: REPO_ROOT/services/coding_bundle.py
# Amac: Modelin cok dosyali kod onerileri, onizleme ve degismez revizyonlar.
# Modul - Python Service | Version: 0.1.0
# Bagimli Oldugu Katman: Workspace | Passive file storage
"""Bounded, explicit, conversation-scoped source bundles; no code execution."""
import difflib
import hashlib
from itertools import islice
import json
import os
from pathlib import Path,PurePosixPath
import re
import shutil
import stat
import tempfile
import uuid

from services.coding_workspace import (_directory,syntax_check,MAX_BYTES,MAX_ARTIFACTS,
                                       MAX_CONVERSATIONS,SUFFIXES)
from services.web_workspace_data import identifier
from repositories.workspace_repository import WorkspaceConflict,WorkspaceLimit

MAX_FILES=8
MAX_TOTAL=65536
MAX_PROPOSAL=100000
MAX_BODY=420000
MAX_MANIFEST=16384
MAX_DIFF=3000
FILE=re.compile(r"[A-Za-z0-9_][A-Za-z0-9_-]{0,63}\.[A-Za-z0-9]{1,8}\Z")
DIR=re.compile(r"[A-Za-z0-9_][A-Za-z0-9_-]{0,63}\Z")
DEVICE=re.compile(r"(?:CON|PRN|AUX|NUL|COM[0-9]|LPT[0-9])(?:\.|$)",re.I)
REVISION=re.compile(r"[a-f0-9]{32}\Z")
SCHEMA="nova10.coding-bundle.v1"


def sha(raw):return hashlib.sha256(raw).hexdigest()
def canonical(value):return json.dumps(value,ensure_ascii=False,sort_keys=True,separators=(",",":"),allow_nan=False).encode("utf-8")

def strict_json(raw):
    def unique(pairs):
        value={}
        for k,v in pairs:
            if k in value:raise ValueError("CODING_BUNDLE_DUPLICATE_KEY")
            value[k]=v
        return value
    try:return json.loads(raw,object_pairs_hook=unique,parse_constant=lambda _: (_ for _ in ()).throw(ValueError()))
    except (RecursionError,OverflowError):raise ValueError("CODING_BUNDLE_INVALID") from None

def path_parts(path):
    if type(path) is not str or not 1<=len(path)<=200:raise ValueError("CODING_PATH_INVALID")
    parts=path.split("/")
    if (len(parts)>4 or any(DEVICE.match(p) for p in parts)
            or not all(DIR.fullmatch(p) for p in parts[:-1])
            or not FILE.fullmatch(parts[-1]) or PurePosixPath(path).suffix.lower() not in SUFFIXES):
        raise ValueError("CODING_PATH_INVALID")
    return parts

def validate_files(rows):
    if type(rows) is not list or not 1<=len(rows)<=MAX_FILES:raise ValueError("CODING_BUNDLE_FILE_COUNT")
    sources={}; case={}; total=0
    for row in rows:
        if type(row) is not dict or set(row)!={"path","source"} or type(row["source"]) is not str:
            raise ValueError("CODING_BUNDLE_INVALID")
        path,source=row["path"],row["source"]
        parts=path_parts(path)
        # Directory spelling must be consistent on case-insensitive filesystems.
        for i in range(1,len(parts)+1):
            part="/".join(parts[:i]);key=part.casefold()
            if key in case and case[key]!=part:raise ValueError("CODING_PATH_CASE_COLLISION")
            case[key]=part
        if path in sources:raise ValueError("CODING_PATH_DUPLICATE")
        raw=source.encode("utf-8",errors="strict")
        if len(raw)>MAX_BYTES or any(ord(c)<32 and c not in "\r\n\t" for c in source):
            raise ValueError("CODING_CONTENT_INVALID")
        total+=len(raw)
        if total>MAX_TOTAL:raise ValueError("CODING_BUNDLE_TOO_LARGE")
        sources[path]=source
    return dict(sorted(sources.items()))

def parse_proposal(text):
    if type(text) is not str or not 0<len(text.encode("utf-8",errors="strict"))<=MAX_PROPOSAL:
        raise ValueError("CODING_BUNDLE_INVALID")
    value=strict_json(text)
    if type(value) is not dict or set(value) not in ({"files"},{"files","remove"}):raise ValueError("CODING_BUNDLE_INVALID")
    sources=validate_files(value["files"])
    removed=value.get("remove",[])
    if type(removed) is not list or len(removed)>MAX_FILES:raise ValueError("CODING_REMOVE_INVALID")
    for p in removed:path_parts(p)
    if len(set(removed))!=len(removed) or any(p in sources for p in removed):raise ValueError("CODING_REMOVE_INVALID")
    return sources,removed

def file_records(sources):
    return [{"path":p,"size":len(s.encode("utf-8")),"sha256":sha(s.encode("utf-8")),
             "check":syntax_check(p,s)} for p,s in sources.items()]

def read_plain(path,limit):
    info=path.lstat()
    if (not stat.S_ISREG(info.st_mode) or info.st_nlink!=1 or path.resolve()!=path
            or getattr(info,"st_file_attributes",0)&getattr(stat,"FILE_ATTRIBUTE_REPARSE_POINT",1024)
            or info.st_size>limit):raise ValueError("CODING_BUNDLE_STORAGE_INVALID")
    fd=os.open(path,os.O_RDONLY|getattr(os,"O_NOFOLLOW",0)|getattr(os,"O_BINARY",0))
    with os.fdopen(fd,"rb") as stream:
        actual=os.fstat(stream.fileno())
        if not stat.S_ISREG(actual.st_mode) or actual.st_nlink!=1 or (actual.st_dev,actual.st_ino)!=(info.st_dev,info.st_ino):
            raise ValueError("CODING_BUNDLE_STORAGE_INVALID")
        raw=stream.read(limit+1)
    if len(raw)>limit or len(raw)!=info.st_size:raise ValueError("CODING_BUNDLE_STORAGE_INVALID")
    return raw

def write_new(path,raw):
    fd=os.open(path,os.O_WRONLY|os.O_CREAT|os.O_EXCL|getattr(os,"O_NOFOLLOW",0)|getattr(os,"O_BINARY",0),0o600)
    with os.fdopen(fd,"wb") as stream:
        stream.write(raw);stream.flush();os.fsync(stream.fileno())
    if read_plain(path,len(raw))!=raw:raise OSError("CODING_BUNDLE_INTEGRITY_FAILED")

def diff_rows(before,after):
    rows=[]
    for p in sorted(before.keys()|after.keys()):
        old,new=before.get(p),after.get(p)
        if old==new:kind="unchanged"
        elif p not in before:kind="added"
        elif p not in after:kind="removed"
        else:kind="modified"
        diff="".join(difflib.unified_diff((old or "").splitlines(keepends=True),(new or "").splitlines(keepends=True),
                     fromfile="previous/"+p,tofile="new/"+p,n=2))
        rows.append({"path":p,"change":kind,"diff":diff[:MAX_DIFF],"diff_truncated":len(diff)>MAX_DIFF})
    return rows

class CodingBundles:
    def __init__(self,workspace):
        self.workspace=workspace

    def _folder(self,conversation,create=False):
        root=_directory(self.workspace._package/"workspace",create=create)
        jobs=_directory(root/"coding",create=create)
        folder=jobs/conversation
        if create and not folder.exists() and sum(1 for _ in jobs.iterdir())>=MAX_CONVERSATIONS:
            raise WorkspaceLimit("CODING_WORKSPACE_LIMIT")
        return _directory(folder,create=create)

    def _base(self,conversation,revision):
        if revision is None:return {},None
        if type(revision) is not str or not REVISION.fullmatch(revision):raise ValueError("CODING_REVISION_INVALID")
        try:
            folder=_directory(self._folder(conversation)/revision)
            content=read_plain(folder/"manifest.json",MAX_MANIFEST)
            record=strict_json(content)
            if (type(record) is not dict or set(record)!={"schema","conversation","revision","base_revision","base_manifest_sha256","preview_sha256","files","execution"}
                or record["schema"]!=SCHEMA or record["conversation"]!=conversation or record["revision"]!=revision
                or record["execution"]!="NOT_RUN" or type(record["files"]) is not list or not 1<=len(record["files"])<=MAX_FILES):
                raise ValueError("CODING_REVISION_INVALID")
            files=_directory(folder/"files")
            rows=[]
            for meta in record["files"]:
                if type(meta) is not dict or set(meta)!={"path","size","sha256","check"}:raise ValueError("CODING_REVISION_INVALID")
                parts=path_parts(meta["path"]);directory=files
                for part in parts[:-1]:directory=_directory(directory/part)
                raw=read_plain(directory/parts[-1],MAX_BYTES)
                rows.append({"path":meta["path"],"source":raw.decode("utf-8",errors="strict")})
            sources=validate_files(rows)
            expected=[{"path":p,"size":len(s.encode("utf-8")),"sha256":sha(s.encode("utf-8"))} for p,s in sources.items()]
            actual=[{k:m[k] for k in ("path","size","sha256")} for m in record["files"]]
            if (actual!=expected or content!=canonical(record) or
                any(type(m["check"]) is not dict or set(m["check"])!={"kind","status"}
                    or (m["check"]["kind"],m["check"]["status"]) not in
                    (("syntax","PASS"),("syntax","FAIL"),("none","NOT_RUN")) for m in record["files"])):
                raise ValueError("CODING_REVISION_CHANGED")
            return sources,sha(content)
        except (OSError,ValueError,UnicodeError):
            raise WorkspaceConflict("CODING_REVISION_UNAVAILABLE") from None

    def _preview(self,conversation,proposal,base):
        changes,removed=parse_proposal(proposal)
        before,base_sha=self._base(conversation,base)
        if any(p not in before for p in removed):raise ValueError("CODING_REMOVE_INVALID")
        # Missing paths in a revision are retained, not implicitly deleted.
        after={**before,**changes}
        for p in removed:del after[p]
        after=validate_files([{"path":p,"source":s} for p,s in after.items()])
        record={"schema":SCHEMA,"conversation":conversation,"base_revision":base,"base_manifest_sha256":base_sha,
                "proposal_sha256":sha(proposal.encode("utf-8")),"files":file_records(after),"changes":diff_rows(before,after),
                "execution":"NOT_RUN"}
        record["preview_sha256"]=sha(canonical(record))
        return record,after

    def revisions(self,conversation):
        conversation=identifier(conversation)
        self.workspace._repo.read_conversation(conversation)
        with self.workspace._lock:
            try:folder=self._folder(conversation)
            except FileNotFoundError:return {"revisions":[],"unavailable_count":0}
            revisions=[];unavailable=0
            candidates=list(islice(folder.iterdir(),MAX_ARTIFACTS+1))
            if len(candidates)>MAX_ARTIFACTS:raise WorkspaceLimit("CODING_WORKSPACE_LIMIT")
            for path in sorted(candidates):
                if not REVISION.fullmatch(path.name):continue
                # Never traverse a redirected revision directory, including during discovery.
                try:_directory(path)
                except (OSError,PermissionError):
                    unavailable+=1;continue
                if not (path/"files").exists():continue  # legacy single-file artifact
                try:sources,digest=self._base(conversation,path.name)
                except WorkspaceConflict:
                    unavailable+=1;continue
                revisions.append({"revision":path.name,"manifest_sha256":digest,"file_count":len(sources)})
            return {"revisions":revisions,"unavailable_count":unavailable}

    def preview(self,conversation,fields):
        if set(fields)!={"proposal","base_revision"}:raise ValueError("CODING_FIELDS_INVALID")
        conversation=identifier(conversation)
        self.workspace._repo.read_conversation(conversation)
        with self.workspace._lock:
            return self._preview(conversation,fields["proposal"],fields["base_revision"])[0]

    def save(self,conversation,fields):
        if (set(fields)!={"proposal","base_revision","preview_sha256","confirm"} or fields["confirm"] is not True
                or type(fields["preview_sha256"]) is not str or not re.fullmatch(r"[a-f0-9]{64}",fields["preview_sha256"])):
            raise ValueError("CODING_FIELDS_INVALID")
        conversation=identifier(conversation)
        self.workspace._repo.read_conversation(conversation)
        with self.workspace._lock:
            preview,sources=self._preview(conversation,fields["proposal"],fields["base_revision"])
            if preview["preview_sha256"]!=fields["preview_sha256"]:raise WorkspaceConflict("CODING_PREVIEW_CHANGED")
            stage=None
            try:
                folder=self._folder(conversation,True)
                if sum(1 for _ in folder.iterdir())>=MAX_ARTIFACTS:raise WorkspaceLimit("CODING_WORKSPACE_LIMIT")
                revision=uuid.uuid4().hex
                destination=folder/revision
                if destination.exists():raise OSError("CODING_REVISION_EXISTS")
                stage=_directory(Path(tempfile.mkdtemp(prefix=".pending-",dir=folder)))
                files=_directory(stage/"files",create=True)
                for p,s in sources.items():
                    parts=path_parts(p);directory=files
                    for part in parts[:-1]:directory=_directory(directory/part,create=True)
                    write_new(directory/parts[-1],s.encode("utf-8"))
                manifest={"schema":SCHEMA,"conversation":conversation,"revision":revision,"base_revision":fields["base_revision"],
                       "base_manifest_sha256":preview["base_manifest_sha256"],"preview_sha256":preview["preview_sha256"],
                       "files":preview["files"],"execution":"NOT_RUN"}
                raw=canonical(manifest);write_new(stage/"manifest.json",raw)
                if destination.exists():raise OSError("CODING_REVISION_EXISTS")
                os.rename(stage,destination);stage=None
                return {"revision":revision,"relative_path":destination.relative_to(self.workspace._package).as_posix(),
                        "manifest_sha256":sha(raw),"manifest":manifest,"execution":"NOT_RUN"}
            except OSError:
                raise WorkspaceConflict("CODING_STORAGE_UNAVAILABLE") from None
            finally:
                if stage is not None:
                    # Only discard the newly created incomplete staging folder.
                    _directory(stage)
                    shutil.rmtree(stage)
