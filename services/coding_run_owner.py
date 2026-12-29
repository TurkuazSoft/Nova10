# Dosya Yolu: REPO_ROOT/services/coding_run_owner.py
# Amac: Yerel operatorun acik onayina bagli salt okunur Python testi
# Modul - Python Service | BURAK DEV STANDARD
"""Owner-only workspace candidate adapter, not a native control-plane grant.

The actual native bridge is enabled only in a separately built, pin-verified
portable QA candidate with its notice archive. Default composition stays denied.
No model message can invoke this service or select a path/executable.
"""
import hashlib
import os
from pathlib import Path
import re
import secrets
import stat
import subprocess
import time
from threading import Lock

from repositories.workspace_repository import WorkspaceConflict
from services.coding_bundle import CodingBundles
from services.coding_run_plan import bind_snapshot, CAPS, HEX32, HEX64
from services.web_workspace_data import identifier

MAGIC = b"NOVA10_CODING_OWNER_V1\n"
STATUS = re.compile(rb"NOVA10_CODING_RUNTIME_VERIFIED manifest=([a-f0-9]{64}) inventory=([a-f0-9]{64}) adapter=([a-f0-9]{64}) files=([1-9][0-9]{0,3}) execution_admitted=false distribution_ready=false\r?\n\Z")
FRAME = re.compile(rb"NOVA10_WASI_REPORT_V1 kind=(EXIT|FUEL_LIMIT|OUTPUT_LIMIT|TRAP|ENGINE_ERROR) exit=(-1|0|[1-9][0-9]{0,2}) fuel=([1-9][0-9]{0,9}) stdout=(0|[1-9][0-9]{0,3}) stderr=(0|[1-9][0-9]{0,3})\n")
TOKEN = re.compile(r"[A-Za-z0-9_-]{43}\Z")
MAX_PACKET = 70_000


def _hex(value, pattern):
    if type(value) is not str or not pattern.fullmatch(value):
        raise ValueError("CODING_RUN_IDENTITY_INVALID")


def _packet(plan, sources):
    raw = bytearray(MAGIC)

    def field(value):
        value = value.encode("utf-8")
        raw.extend(len(value).to_bytes(4, "big"))
        raw.extend(value)

    for key in ("conversation", "revision", "manifest_sha256", "entrypoint",
                "runtime_sha256", "adapter_sha256", "run_plan_sha256"):
        field(plan[key])
    raw.extend(len(sources).to_bytes(4, "big"))
    for name, source in sorted(sources.items()):
        field(name)
        field(source)
    if len(raw) > MAX_PACKET:
        raise ValueError("CODING_RUN_PACKET_LIMIT")
    return bytes(raw)


def parse_result(raw):
    if type(raw) is not bytes or len(raw)>4288:
        raise WorkspaceConflict("CODING_RUN_RESULT_INVALID")
    match=FRAME.match(raw)
    if not match:
        raise WorkspaceConflict("CODING_RUN_RESULT_INVALID")
    kind=match[1].decode("ascii")
    exit_code,fuel,nout,nerr=map(int,match.groups()[1:])
    if ((kind=="EXIT" and not 0<=exit_code<=255) or (kind!="EXIT" and exit_code!=-1)
            or not 1<=fuel<=CAPS[0] or nout+nerr>CAPS[2] or len(raw)-match.end()!=nout+nerr):
        raise WorkspaceConflict("CODING_RUN_RESULT_INVALID")
    stdout=raw[match.end():match.end()+nout]
    stderr=raw[match.end()+nout:]
    # Guest stdout is data. Never treat it as a command, permission or new file.
    return {"kind":kind,"exit_code":exit_code if kind=="EXIT" else None,"fuel":fuel,
            "stdout":stdout.decode("utf-8",errors="replace"),
            "stderr":stderr.decode("utf-8",errors="replace"),
            "stdout_bytes":nout,"stderr_bytes":nerr}


class InstalledCodingCandidate:
    """Only the fixed canonical executable beside its own runtime candidate."""
    def __init__(self,package_root):
        self.root=Path(package_root).resolve(strict=True)
        self.exe=self.root/("nova10.exe" if os.name=="nt" else "nova10")

    def _run(self,argument,*,packet=None,timeout):
        try:
            info=self.exe.lstat()
            if (not stat.S_ISREG(info.st_mode) or self.exe.resolve()!=self.exe
                    or getattr(info,"st_file_attributes",0)&0x400):
                raise OSError("nonplain")
            result=subprocess.run([str(self.exe),argument],input=packet if packet is not None else b"",
                cwd=self.root,stdout=subprocess.PIPE,stderr=subprocess.PIPE,timeout=timeout,
                check=False,creationflags=subprocess.CREATE_NO_WINDOW if os.name=="nt" else 0)
            if result.returncode!=0 or result.stderr or len(result.stdout)>4608:
                raise OSError("native refused")
            return result.stdout
        except (OSError,subprocess.SubprocessError):
            raise WorkspaceConflict("CODING_RUN_NATIVE_UNAVAILABLE") from None

    def app_available(self):
        # The canonical binary recognizes this separate QA mode only when
        # compiled with the app bridge, and requires pinned notice bytes.
        try:
            match=STATUS.fullmatch(self._run("--coding-app-status-qa",timeout=30))
            return bool(match and 1<=int(match[4])<=1100)
        except WorkspaceConflict:
            return False

    def status(self):
        match=STATUS.fullmatch(self._run("--coding-runtime-status",timeout=30))
        if not match or not 1<=int(match[4])<=1100:
            raise WorkspaceConflict("CODING_RUN_NATIVE_UNAVAILABLE")
        return {"runtime_sha256":match[1].decode("ascii"),"adapter_sha256":match[3].decode("ascii")}

    def run(self,plan,sources):
        return parse_result(self._run("--coding-run-stdio-qa",packet=_packet(plan,sources),timeout=90))


class CodingRunOwner:
    """One preview, one authenticated session identity and one confirm attempt."""
    def __init__(self,workspace,bridge,*,clock=time.monotonic):
        self.workspace=workspace
        self.bridge=bridge
        self._clock=clock
        self._lock=Lock()
        self._pending=None

    def revoke(self):
        with self._lock:self._pending=None

    def _snapshot(self,conversation,revision,manifest):
        conversation=identifier(conversation)
        _hex(revision,HEX32);_hex(manifest,HEX64)
        self.workspace._repo.read_conversation(conversation)
        with self.workspace._lock:
            sources,actual=CodingBundles(self.workspace)._base(conversation,revision)
        if actual!=manifest:
            raise WorkspaceConflict("CODING_RUN_REVISION_CHANGED")
        return sources

    def inspect(self,conversation,fields):
        if set(fields)!={"revision","manifest_sha256"}:
            raise ValueError("CODING_RUN_FIELDS_INVALID")
        sources=self._snapshot(conversation,fields["revision"],fields["manifest_sha256"])
        return {"entrypoints":[p for p,s in sources.items() if p.lower().endswith(".py") and s],
                "selected_file_only":True,"execution":"NOT_RUN"}

    def preview(self,binding,conversation,fields):
        if binding is None:raise PermissionError("CODING_RUN_OWNER_REQUIRED")
        if set(fields)!={"revision","manifest_sha256","entrypoint"}:
            raise ValueError("CODING_RUN_FIELDS_INVALID")
        with self._lock:
            self._pending=None
            sources=self._snapshot(conversation,fields["revision"],fields["manifest_sha256"])
            identity=self.bridge.status()
            digest=bind_snapshot(conversation,fields["revision"],fields["manifest_sha256"],
                fields["entrypoint"],identity["runtime_sha256"],identity["adapter_sha256"],sources)
            plan={"conversation":conversation,**fields,**identity,"run_plan_sha256":digest}
            token=secrets.token_urlsafe(32)
            self._pending=(binding,hashlib.sha256(token.encode("ascii")).digest(),self._clock(),plan)
            source=sources[fields["entrypoint"]]
            return {**plan,"confirmation_token":token,"source":source,
                    "source_sha256":hashlib.sha256(source.encode("utf-8")).hexdigest(),
                    "fuel":CAPS[0],"memory_bytes":CAPS[1],"output_bytes":CAPS[2],"deadline_ms":CAPS[3],
                    "selected_file_only":True,"workspace_readonly":True,"execution":"NOT_RUN","qa_only":True}

    def confirm(self,binding,conversation,fields):
        if binding is None:raise PermissionError("CODING_RUN_OWNER_REQUIRED")
        if (set(fields)!={"confirmation_token","run_plan_sha256","confirm"} or fields["confirm"] is not True
                or type(fields["confirmation_token"]) is not str or not TOKEN.fullmatch(fields["confirmation_token"])):
            raise ValueError("CODING_RUN_FIELDS_INVALID")
        _hex(fields["run_plan_sha256"],HEX64)
        with self._lock:
            pending,self._pending=self._pending,None
            if pending is None:raise WorkspaceConflict("CODING_RUN_CONFIRMATION_REQUIRED")
            owner,token,issued,plan=pending
            if (owner is not binding or conversation!=plan["conversation"] or not 0<=self._clock()-issued<120
                    or not secrets.compare_digest(token,hashlib.sha256(fields["confirmation_token"].encode("ascii")).digest())
                    or not secrets.compare_digest(fields["run_plan_sha256"],plan["run_plan_sha256"])):
                raise WorkspaceConflict("CODING_RUN_CONFIRMATION_CHANGED")
            sources=self._snapshot(conversation,plan["revision"],plan["manifest_sha256"])
            actual=bind_snapshot(conversation,plan["revision"],plan["manifest_sha256"],plan["entrypoint"],
                plan["runtime_sha256"],plan["adapter_sha256"],sources)
            if not secrets.compare_digest(actual,plan["run_plan_sha256"]):
                raise WorkspaceConflict("CODING_RUN_REVISION_CHANGED")
            # The one-shot approval is consumed before launching. No writable
            # guest preopen, no shell, no generic worker or automatic save.
            result=self.bridge.run(plan,sources)
            return {**result,"run_plan_sha256":actual,"revision":plan["revision"],
                    "entrypoint":plan["entrypoint"],"workspace_readonly":True,
                    "execution":"COMPLETED","qa_only":True}
