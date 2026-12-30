# Dosya Yolu: REPO_ROOT/services/hf_gguf_conversion.py
# Amac: Tam dogrulanmis HF snapshot -> pinli yerel F16 GGUF
# Modul - Python Service | Version: 0.1.0
# Aciklama: Kaynak/kimlik/disk/iptal; yeni dosya, import veya inference yok
import hashlib
from itertools import islice
import json
import os
from pathlib import Path
import shutil
import tempfile
import time

from services.hf_model_manifest import BY_REPO
from services.hf_snapshot_download import (
    SnapshotError,_candidate,_file_info,_guard,_new_digest,_verify_file,CHUNK,MARGIN,
)
from services.hf_snapshot_inspection import PROFILES,preview_snapshot_import
from tools.portable_gguf_converter import ConverterError,MANIFEST_SHA,verify_payload
from tools.portable_gguf_conversion_process import run_verified_conversion
from tools.portable_ollama import _plain,_mkdir
from tools.runtime_instance_lock import hold_runtime_instance,RuntimeInstanceBusyError

SCHEMA="nova10.hf-gguf-conversion.v1"
RECEIPT="conversion-receipt.json"


def disk_required(snapshot):
    # Copy of exact input, F16 output plus temp staging and margin. Disk
    # reserve for engine import is checked separately before that operation.
    return 4*snapshot.size_bytes+MARGIN


def _copy_pinned(source,dest,item,cancel,deadline):
    before=_file_info(source)
    if before is None or before.st_size!=item.bytes:
        raise SnapshotError("LOCAL_FILE_CHANGED")
    digest=_new_digest(item);size=0
    with source.open("rb") as inp,dest.open("xb") as out:
        if (os.fstat(inp.fileno()).st_dev,os.fstat(inp.fileno()).st_ino)!=(before.st_dev,before.st_ino):
            raise SnapshotError("LOCAL_FILE_CHANGED")
        while block:=inp.read(CHUNK):
            _guard(cancel,deadline);size+=len(block)
            if size>item.bytes:raise SnapshotError("LOCAL_FILE_CHANGED")
            digest.update(block);out.write(block)
        out.flush();os.fsync(out.fileno())
    after=_file_info(source)
    def identity(s):return (s.st_dev,s.st_ino,s.st_size,s.st_mtime_ns,s.st_ctime_ns) if s else None
    if size!=item.bytes or digest.hexdigest()!=item.digest or identity(before)!=identity(after):
        raise SnapshotError("LOCAL_FILE_CHANGED")
    _verify_file(dest,item,cancel,deadline)


def _output_digest(path,snapshot,cancel,deadline):
    before=_file_info(path)
    if before is None or not 8<before.st_size<=2*snapshot.size_bytes+MARGIN:
        raise SnapshotError("CONVERTER_OUTPUT_SIZE")
    h=hashlib.sha256();size=0
    with path.open("rb") as inp:
        header=inp.read(8)
        if header!=b"GGUF\x03\x00\x00\x00":
            raise SnapshotError("CONVERTER_OUTPUT_FORMAT")
        h.update(header);size+=8
        while block:=inp.read(CHUNK):
            _guard(cancel,deadline);size+=len(block)
            if size>before.st_size:raise SnapshotError("CONVERTER_OUTPUT_CHANGED")
            h.update(block)
    after=_file_info(path)
    if size!=before.st_size or after is None or (before.st_dev,before.st_ino,before.st_size,
            before.st_mtime_ns,before.st_ctime_ns)!=(after.st_dev,after.st_ino,after.st_size,
            after.st_mtime_ns,after.st_ctime_ns):
        raise SnapshotError("CONVERTER_OUTPUT_CHANGED")
    return {"GGUF_bytes":size,"GGUF_sha256":h.hexdigest()}


def _identity(snapshot,installer):
    return {"schema":SCHEMA,"repo":snapshot.repo,"revision":snapshot.revision,
            "converter":installer.manifest["converter_commit"],"converter_manifest_sha256":MANIFEST_SHA,
            "architecture":PROFILES[snapshot.repo][1],"purpose":PROFILES[snapshot.repo][2],"format":"f16",
            "source_bytes":snapshot.size_bytes,
            "source_files":[{"name":item.name,"bytes":item.bytes,"digest_type":item.digest_type,
                             "digest":item.digest} for item in snapshot.files]}


def conversion_directory(root,snapshot,installer):
    """Canonical output directory derived only from fixed manifest identity."""
    identity=_identity(snapshot,installer)
    key=hashlib.sha256(json.dumps(identity,sort_keys=True,separators=(",",":")).encode()).hexdigest()
    return root.parent/"gguf-models"/key


def convert_snapshot(root,snapshot,installer,cancel,progress,*,runner=run_verified_conversion):
    """Create or revalidate an immutable F16 candidate, no automatic download."""
    if BY_REPO.get(snapshot.repo) is not snapshot or snapshot.repo not in PROFILES:
        raise SnapshotError("CONVERTER_MODEL_DENIED")
    root=Path(root)
    for folder in (root.parent.parent,root.parent,root):
        _plain(folder)
        if not folder.is_dir():raise SnapshotError("IMPORT_SNAPSHOT_MISSING")
    for folder in (installer.root.parent.parent,installer.root.parent,installer.root,installer.install_dir):
        _plain(folder)
        if not folder.is_dir():raise SnapshotError("CONVERTER_NOT_PREPARED")
    _plain(root/"runtime.lock");_plain(installer.root/"runtime.lock")
    try:
        with hold_runtime_instance(root),hold_runtime_instance(installer.root):
            installed=verify_payload(installer.install_dir,installer.manifest,cancel)
            present,_,directory=_candidate(root,snapshot)
            if present!=snapshot.size_bytes or directory is None:
                raise SnapshotError("IMPORT_SNAPSHOT_MISSING")
            if preview_snapshot_import(root,snapshot,directory.name)["state"]!="format_checked_engine_pending":
                raise SnapshotError("IMPORT_FORMAT_REJECTED")
            # Whole operation has a hard deadline; native subprocess owns its tree.
            deadline=time.monotonic()+48*3600
            final=conversion_directory(root,snapshot,installer)
            _mkdir(final.parent);_plain(final)
            if final.exists():
                # Preserve prior results, never accept marker as proof. Fresh
                # verified source, content hash AND metadata probe on reuse.
                total=0
                for item in snapshot.files:
                    _verify_file(directory/item.name,item,cancel,deadline)
                    total+=item.bytes;progress(total)
                return _reuse(final,installed,snapshot,installer,cancel,deadline,runner)
            if shutil.disk_usage(final.parent).free<disk_required(snapshot):
                raise SnapshotError("CONVERTER_DISK_SPACE")
            with tempfile.TemporaryDirectory(prefix=".convert-",dir=final.parent) as temp:
                work=Path(temp);model=work/(snapshot.revision[:12]+"-input");model.mkdir()
                total=0
                for item in snapshot.files:
                    _copy_pinned(directory/item.name,model/item.name,item,cancel,deadline)
                    total+=item.bytes;progress(total)
                if preview_snapshot_import(work,snapshot,model.name)["state"]!="format_checked_engine_pending":
                    raise SnapshotError("IMPORT_FORMAT_REJECTED")
                runner(installed,work,model,PROFILES[snapshot.repo][1],cancel,deadline)
                output=work/"model.gguf"
                receipt={**_identity(snapshot,installer),**_output_digest(output,snapshot,cancel,deadline)}
                _guard(cancel,deadline)
                published=work/"publication";published.mkdir()
                os.rename(output,published/"model.gguf")
                with (published/RECEIPT).open("x",encoding="utf-8") as file:
                    json.dump(receipt,file,sort_keys=True)
                    file.flush();os.fsync(file.fileno())
                if final.exists():raise SnapshotError("CONVERTER_OUTPUT_COLLISION")
                # Windows rename never replaces an existing directory. Root
                # locks also prevent another Nova10 managed conversion.
                os.rename(published,final)
                return receipt
    except RuntimeInstanceBusyError:
        raise SnapshotError("CONVERTER_BUSY") from None
    except ConverterError as exc:
        raise SnapshotError(str(exc)) from None


def _reuse(final,installed,snapshot,installer,cancel,deadline,runner):
    _plain(final)
    if not final.is_dir() or {p.name for p in islice(final.iterdir(),3)}!={"model.gguf",RECEIPT}:
        raise SnapshotError("CONVERTER_OUTPUT_CHANGED")
    marker=final/RECEIPT
    info=_file_info(marker)
    if info is None or info.st_size>128*1024:
        raise SnapshotError("CONVERTER_RECEIPT_INVALID")
    expected={**_identity(snapshot,installer),**_output_digest(final/"model.gguf",snapshot,cancel,deadline)}
    try:record=json.loads(marker.read_text(encoding="utf-8"))
    except (ValueError,OSError):raise SnapshotError("CONVERTER_RECEIPT_INVALID") from None
    if record!=expected:raise SnapshotError("CONVERTER_RECEIPT_INVALID")
    # Probe a unique temporary staged copy, so validation cannot write to the
    # published candidate folder. No hardlinks or unsafe source modification.
    if shutil.disk_usage(final.parent).free<expected["GGUF_bytes"]+MARGIN:
        raise SnapshotError("CONVERTER_DISK_SPACE")
    with tempfile.TemporaryDirectory(prefix=".probe-",dir=final.parent) as tmp:
        work=Path(tmp)
        from services.hf_model_manifest import SnapshotFile
        item=SnapshotFile("model.gguf",expected["GGUF_bytes"],"sha256",expected["GGUF_sha256"])
        _copy_pinned(final/item.name,work/item.name,item,cancel,deadline)
        runner(installed,work,work,PROFILES[snapshot.repo][1],cancel,deadline,probe_only=True)
        if _output_digest(work/item.name,snapshot,cancel,deadline)!=_output_digest(final/item.name,snapshot,cancel,deadline):
            raise SnapshotError("CONVERTER_OUTPUT_CHANGED")
    return expected
