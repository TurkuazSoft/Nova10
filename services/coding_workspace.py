# Dosya Yolu: REPO_ROOT/services/coding_workspace.py
# Amac: Kullanici onayli model kodunu uygulamaya ait calisma klasorunde saklar.
# Modul - Python Service | Version: 0.1.0
# Bagimli Oldugu Katman: Workspace | Portable runtime
"""Passive artifact storage and syntax checks; never executes generated code."""
import hashlib
import json
import os
from pathlib import Path
import re
import stat
from threading import Lock
import uuid
import warnings

from services.web_workspace_data import identifier
from repositories.workspace_repository import WorkspaceConflict, WorkspaceLimit

MAX_BYTES = 16384
MAX_BODY = 100000
MAX_ARTIFACTS = 64
MAX_CONVERSATIONS = 128
SUFFIXES = {".py", ".json", ".txt", ".md", ".html", ".css", ".js", ".ts",
            ".ps1", ".sh", ".rs", ".c", ".cpp", ".java", ".sql", ".php", ".toml", ".yaml", ".yml"}
NAME = re.compile(r"[A-Za-z0-9][A-Za-z0-9_-]{0,63}\.[A-Za-z0-9]{1,8}\Z")
RESERVED = re.compile(r"(CON|PRN|AUX|NUL|COM[0-9]|LPT[0-9])\.", re.I)

def _directory(path, *, create=False):
    if create:
        try:
            path.mkdir(mode=0o700)
        except FileExistsError:
            pass
    info = path.lstat()
    if (not stat.S_ISDIR(info.st_mode) or
        getattr(info, "st_file_attributes", 0) & getattr(stat, "FILE_ATTRIBUTE_REPARSE_POINT", 1024)
        or path.resolve() != path):
        raise PermissionError("CODING_WORKSPACE_REDIRECTED")
    if os.name == "posix" and (info.st_uid != os.getuid() or info.st_mode & 0o022):
        raise PermissionError("CODING_WORKSPACE_NOT_PRIVATE")
    return path

def syntax_check(name, source):
    """Compile-only: no eval, import, child process, or interpreter execution."""
    suffix = Path(name).suffix.lower()
    try:
        if suffix == ".py":
            with warnings.catch_warnings():
                warnings.simplefilter("ignore", SyntaxWarning)
                warnings.simplefilter("ignore", DeprecationWarning)
                compile(source, name, "exec", dont_inherit=True)
        elif suffix == ".json":
            json.loads(source, parse_constant=lambda _: (_ for _ in ()).throw(ValueError()))
        else:
            return {"kind":"none","status":"NOT_RUN"}
    except (SyntaxError, ValueError, RecursionError, OverflowError):
        return {"kind":"syntax","status":"FAIL"}
    return {"kind":"syntax","status":"PASS"}

class CodingWorkspace:
    def __init__(self, package_root, repo):
        self._package = Path(package_root).resolve(strict=True)
        self._repo = repo
        self._lock = Lock()

    def list_bundles(self, conversation):
        from services.coding_bundle import CodingBundles
        return CodingBundles(self).revisions(conversation)

    def preview_bundle(self, conversation, fields):
        from services.coding_bundle import CodingBundles
        return CodingBundles(self).preview(conversation,fields)

    def save_bundle(self, conversation, fields):
        from services.coding_bundle import CodingBundles
        return CodingBundles(self).save(conversation,fields)

    def save(self, conversation, fields):
        if (set(fields) != {"name", "source", "confirm"} or fields["confirm"] is not True
                or type(fields["name"]) is not str or type(fields["source"]) is not str):
            raise ValueError("CODING_FIELDS_INVALID")
        name, source = fields["name"], fields["source"]
        if not NAME.fullmatch(name) or RESERVED.match(name) or Path(name).suffix.lower() not in SUFFIXES:
            raise ValueError("CODING_NAME_INVALID")
        raw = source.encode("utf-8", errors="strict")
        if not raw or len(raw) > MAX_BYTES or any(ord(c)<32 and c not in "\r\n\t" for c in source):
            raise ValueError("CODING_CONTENT_INVALID")
        conversation = identifier(conversation)
        # Existing local conversation required; no arbitrary path or project access.
        self._repo.read_conversation(conversation)
        check = syntax_check(name, source)
        with self._lock:
            try:
                root = _directory(self._package / "workspace", create=True)
                jobs = _directory(root / "coding", create=True)
                folder = jobs / conversation
                if not folder.exists() and sum(1 for _ in jobs.iterdir()) >= MAX_CONVERSATIONS:
                    raise WorkspaceLimit("CODING_WORKSPACE_LIMIT")
                folder = _directory(folder, create=True)
                if sum(1 for _ in folder.iterdir()) >= MAX_ARTIFACTS:
                    raise WorkspaceLimit("CODING_WORKSPACE_LIMIT")
                # New immutable artifact directory; no overwrite, even for name reuse.
                artifact = folder / uuid.uuid4().hex
                artifact.mkdir(mode=0o700, exist_ok=False)
                _directory(artifact)
                target = artifact / name
                descriptor = os.open(target, os.O_WRONLY|os.O_CREAT|os.O_EXCL|getattr(os,"O_NOFOLLOW",0)|getattr(os,"O_BINARY",0),0o600)
                with os.fdopen(descriptor,"wb") as handle:
                    handle.write(raw)
                    handle.flush()
                    os.fsync(handle.fileno())
                if target.read_bytes() != raw:
                    raise OSError("CODING_INTEGRITY_FAILED")
            except OSError:
                raise WorkspaceConflict("CODING_STORAGE_UNAVAILABLE") from None
        return {"name":name,"relative_path":target.relative_to(self._package).as_posix(),
                "size":len(raw),"sha256":hashlib.sha256(raw).hexdigest(),
                "check":check,"execution":"NOT_RUN"}
