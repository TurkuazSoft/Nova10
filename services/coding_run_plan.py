# Dosya Yolu: REPO_ROOT/services/coding_run_plan.py
# Amac: Kayitli revision icin salt okunur Python calisma plan kimligi
# Modul - Python Service | BURAK DEV STANDARD
"""Prepare a bounded proposal only. No user permit, process launch or product execution."""
import hashlib
import re
from pathlib import PurePosixPath
from services.coding_bundle import CodingBundles, validate_files, path_parts
from services.web_workspace_data import identifier
from repositories.workspace_repository import WorkspaceConflict

DOMAIN=b"nova10.coding-run.readonly-python-wasi.v1"
POLICY=b"readonly;no-network;no-host-launch;explicit-save"
CAPS=(1_500_000_000,128*1024*1024,4096,45000)
HEX32=re.compile(r"[a-f0-9]{32}\Z")
HEX64=re.compile(r"[a-f0-9]{64}\Z")


def _hash_format(value,pattern):
    if type(value) is not str or not pattern.fullmatch(value):
        raise ValueError("CODING_RUN_IDENTITY_INVALID")


def bind_snapshot(conversation,revision,manifest_sha256,entrypoint,runtime_sha256,adapter_sha256,sources):
    """Cross-language Rust proposal digest, not a trusted approval token."""
    conversation=identifier(conversation)
    _hash_format(revision,HEX32)
    for digest in (manifest_sha256,runtime_sha256,adapter_sha256):
        _hash_format(digest,HEX64)
    path_parts(entrypoint)
    if PurePosixPath(entrypoint).suffix.lower()!=".py":
        raise ValueError("CODING_RUN_ENTRYPOINT_INVALID")
    if type(sources) is not dict:
        raise ValueError("CODING_RUN_SNAPSHOT_INVALID")
    files=validate_files([{"path":p,"source":s} for p,s in sources.items()])
    if not files.get(entrypoint):
        raise ValueError("CODING_RUN_ENTRYPOINT_INVALID")
    h=hashlib.sha256()

    def field(value):
        h.update(len(value).to_bytes(8,"big"))
        h.update(value)

    for value in (DOMAIN,conversation.encode(),revision.encode(),manifest_sha256.encode(),
                  entrypoint.encode(),runtime_sha256.encode(),adapter_sha256.encode()):
        field(value)
    for cap in CAPS:
        field(cap.to_bytes(8,"big"))
    field(POLICY)
    field(len(files).to_bytes(8,"big"))
    for path,source in files.items():
        field(path.encode())
        field(source.encode())
    return h.hexdigest()


class CodingRunPlans:
    """Internal workspace adapter. Runtime and adapter digests must come from
    an independently verified local package, not a model or an HTTP field.
    The current product does not expose execution or grant a run permit.
    """

    def __init__(self,workspace):
        self.workspace=workspace

    def prepare(self,conversation,revision,manifest_sha256,entrypoint,*,runtime_sha256,adapter_sha256):
        conversation=identifier(conversation)
        _hash_format(revision,HEX32)
        _hash_format(manifest_sha256,HEX64)
        self.workspace._repo.read_conversation(conversation)
        with self.workspace._lock:
            sources,actual=CodingBundles(self.workspace)._base(conversation,revision)
            if actual!=manifest_sha256:
                raise WorkspaceConflict("CODING_RUN_REVISION_CHANGED")
            digest=bind_snapshot(conversation,revision,actual,entrypoint,
                                 runtime_sha256,adapter_sha256,sources)
        return {"conversation":conversation,"revision":revision,
                "manifest_sha256":actual,"entrypoint":entrypoint,
                "runtime_sha256":runtime_sha256,"adapter_sha256":adapter_sha256,
                "run_plan_sha256":digest,"file_count":len(sources),
                "fuel":CAPS[0],"memory_bytes":CAPS[1],"output_bytes":CAPS[2],
                "deadline_ms":CAPS[3],"workspace_readonly":True,
                "execution":"NOT_RUN","product_authority":False}
