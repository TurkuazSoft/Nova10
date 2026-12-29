# Dosya Yolu: REPO_ROOT/services/web_workspace_skills.py
# Amac: Sabit referans becerileri, gercek registry durumu ve tek oturum kapsamı.
# Modul - Python Service | Version: 0.1.0
# Bagimli Oldugu Katman: Plugin query | registry | Workspace host
# No lifecycle, adapter invocation, native grant, network or filesystem dispatch.
from dataclasses import dataclass
from datetime import datetime, timezone
import hashlib
from pathlib import Path
from threading import RLock
from services.contracts import PrincipalStatus
from services.plugin_contracts import PluginState, PluginRuntimeMode
from services.runtime_contracts import WorkerState, DesiredWorkerState
from services.project_memory import validate_id
from services.project_memory_session import WindowsMemorySession

# Reviewed immutable source manifests, canonical LF UTF-8 digests.
REFERENCES = {
    "aura_windows.yml": ("nova9.reference.aura-windows","7f3e6b159fd8f895cbee0f972d5edec2c3d2502217e7b95424d0a636805fcfd1"),
    "git.yml": ("nova9.reference.git","6c836e4afb1c5b872f57707efdf4210ed3b1984b787fe5ed1b111541c087ad55"),
    "gitea.yml": ("nova9.reference.gitea","a2ecd14be29b6bf66fd435f6f2904cfabab242b07ca150b9d98a07c7ce0d6dc3"),
    "qdrant.yml": ("nova9.reference.qdrant","72c0b9fa8b41e08e44f1557109be0293536befb8aca46e143f527aaf0e2aadb6"),
    "searxng.yml": ("nova9.reference.searxng","0da3f7655d070e3adf0ce2ef24070da8fe7409a13177beb28c21f6f5688b58b1"),
}
AURA_PLUGIN = "nova9.reference.aura-windows"
AURA_CAP = "windows.list"
OWNER_PROFILE = "owner-aura-readonly"
MAX_MANIFEST = 65536

def canonical_manifest(text):
    if type(text) is not str or len(text)>MAX_MANIFEST:
        raise ValueError("SKILL_MANIFEST_UNVERIFIED")
    return text.replace("\r\n","\n").encode("utf-8")

def _hash(data):
    return hashlib.sha256(data).hexdigest()

@dataclass(frozen=True)
class SkillScopeGrant:
    principal_id: str
    capability_id: str

    def __post_init__(self):
        validate_id(self.principal_id)
        if self.capability_id!=AURA_CAP:
            raise ValueError("SKILL_SCOPE_INVALID")

class WorkspaceSkills:
    """Read-only catalog plus session-limited selection. Selection is not native
    authority, activation, installation, worker start, or permission to execute."""
    def __init__(self, config_root, query, repository, loader, adapters, workers, principals,
                 *, open_windows, now=lambda:datetime.now(timezone.utc)):
        self._config=Path(config_root).resolve()
        self._query,self._repo,self._loader=query,repository,loader
        self._adapters,self._workers,self._principals=adapters,workers,principals
        self._open_windows,self._now=open_windows,now
        self._lock=RLock();self._active=None;self._selected_key=None;self._ready_key=None;self._generation=0

    def _reference(self,filename,expected_id,digest):
        path=self._config/"plugins"/filename
        if path.resolve()!=path or not path.is_file() or path.stat().st_size>MAX_MANIFEST:
            raise ValueError("SKILL_MANIFEST_UNVERIFIED")
        raw=canonical_manifest(path.read_bytes().decode("utf-8"))
        if _hash(raw)!=digest:
            raise ValueError("SKILL_MANIFEST_UNVERIFIED")
        manifest=self._loader.load(raw.decode("utf-8"))
        if manifest.plugin_id!=expected_id:
            raise ValueError("SKILL_MANIFEST_UNVERIFIED")
        return manifest

    def _registry(self,manifest,digest):
        # Use existing registry/query, and hash the bounded active version before
        # accepting it. Never parse arbitrary registry YAML or expose config refs.
        try:
            record=self._query.get_plugin(manifest.plugin_id)
        except ValueError as exc:
            if str(exc)==self._query.ERROR_PLUGIN_NOT_FOUND:
                return "NOT_REGISTERED",False,False,"NOT_REGISTERED",None
            raise
        if record.active_version!=manifest.version:
            return "UNVERIFIED",False,False,"VERSION_MISMATCH",None
        version=self._repo.get_version(manifest.plugin_id,manifest.version)
        if version is None:
            return "UNVERIFIED",False,False,"VERSION_MISSING",None
        raw=canonical_manifest(version.manifest_yaml)
        if (_hash(raw)!=digest or record.manifest_hash not in (digest,_hash(version.manifest_yaml.encode("utf-8")))
                or record.runtime_mode is not manifest.runtime_mode or record.sandbox_profile_id!=manifest.sandbox_profile_id):
            return "UNVERIFIED",False,False,"MANIFEST_MISMATCH",None
        registered=self._adapters.contains(manifest.plugin_id)
        # Registry enablement alone does not imply an available worker/adapter.
        worker_ready=False;worker=None
        if manifest.runtime_mode is PluginRuntimeMode.WORKER and record.worker_id:
            worker=self._workers.get_worker(record.worker_id)
            if worker is not None and worker.launcher_profile_id==manifest.launcher_profile_id and worker.heartbeat_at is not None:
                age=(self._now()-worker.heartbeat_at).total_seconds()
                worker_ready=(worker.state is WorkerState.RUNNING and worker.desired_state is DesiredWorkerState.RUNNING
                              and 0<=age<=worker.stale_after_seconds and worker.pid is not None and bool(worker.process_token))
        ready=record.state is PluginState.ENABLED and registered and bool(record.sandbox_ref) and worker_ready
        # Remote adapter registration is reported but no external health probe.
        if manifest.runtime_mode is PluginRuntimeMode.REMOTE:
            ready=False
        # Internal identity only, never returned to UI. A worker/adapter change
        # revokes selected scope even when both snapshots look healthy.
        ready_key=(record.active_version,record.manifest_hash,record.revision,worker.worker_id,
                   worker.pid,worker.process_token,worker.execution_context_ref,
                   id(self._adapters.get(manifest.plugin_id))) if ready else None
        return record.state.value,registered,ready,("READY" if ready else
              "REMOTE_UNQUALIFIED" if manifest.runtime_mode is PluginRuntimeMode.REMOTE else
              "WORKER_NOT_READY" if record.state is PluginState.ENABLED else "NOT_ENABLED"),ready_key

    def _live(self,grant,windows):
        try:
            p=self._principals.get_principal(grant.principal_id)
            return (p is not None and p.status is PrincipalStatus.ACTIVE and p.authority_profile_id==OWNER_PROFILE
                    and windows.authenticate(grant.principal_id,windows.session_id))
        except Exception:
            return False

    def revoke(self):
        with self._lock:
            if self._active:
                self._active[2].close()
            self._active=None;self._selected_key=None;self._ready_key=None;self._generation+=1

    def issue_pairing(self,session,grant,*,approve):
        if not isinstance(grant,SkillScopeGrant) or not callable(approve):
            raise ValueError("SKILL_SCOPE_INVALID")
        with self._lock:
            self.revoke()
            generation=self._generation
        windows=self._open_windows(grant.principal_id)
        if not isinstance(windows,WindowsMemorySession):
            raise PermissionError("SKILL_SCOPE_DENIED")
        installed=False
        try:
            if not self._live(grant,windows) or approve(grant) is not True:
                raise PermissionError("SKILL_SCOPE_DENIED")
            def bind(binding):
                nonlocal installed
                with self._lock:
                    if generation!=self._generation or not self._live(grant,windows):
                        raise PermissionError("SKILL_SCOPE_DENIED")
                    self._active=(binding,grant,windows);self._selected_key=None;self._ready_key=None;installed=True
            return session.issue(bind=bind)
        finally:
            if not installed:
                windows.close()

    def _authorized(self,binding):
        active=self._active
        if active is None or active[0] is not binding:
            return False
        if not self._live(active[1],active[2]):
            self.revoke()
            return False
        return True

    def catalog(self,binding):
        with self._lock:
            authorized=self._authorized(binding)
            rows=[]
            aura_ready=False;aura_key=None
            for filename,(plugin_id,digest) in REFERENCES.items():
                try:
                    m=self._reference(filename,plugin_id,digest)
                except (OSError,UnicodeError,ValueError):
                    rows.append({"id":plugin_id,"name":plugin_id,"version":None,"reference_sha256":digest,
                                 "reference_verified":False,"registry_state":"UNVERIFIED","adapter_registered":False,
                                 "worker_ready":False,"status":"REFERENCE_UNVERIFIED","capabilities":[]})
                    continue
                try:
                    state,registered,ready,status,ready_key=self._registry(m,digest)
                except Exception:
                    state,registered,ready,status,ready_key="UNVERIFIED",False,False,"REGISTRY_UNAVAILABLE",None
                caps=[]
                for c in m.capabilities:
                    eligible=(plugin_id==AURA_PLUGIN and c.capability_id==AURA_CAP and c.effect.value=="READ_ONLY"
                              and c.risk_level==1 and c.resource_pattern=="aura:desktop:local")
                    if eligible and ready:aura_ready=True;aura_key=ready_key
                    caps.append({"id":c.capability_id,"effect":c.effect.value,"risk_level":c.risk_level,
                                 "eligible":eligible,"provider_ready":ready})
                rows.append({"id":plugin_id,"name":m.name,"version":m.version,"reference_sha256":digest,
                             "reference_verified":True,"registry_state":state,"adapter_registered":registered,
                             "worker_ready":ready,"status":status,"capabilities":caps})
            # Selection is tied to the actual verified provider, not merely
            # a boolean "ready". Scope never silently resumes after revocation.
            authorized=self._authorized(binding)
            if authorized:
                self._ready_key=aura_key
                if self._selected_key!=aura_key or aura_key is None:self._selected_key=None
            return {"skills":rows,"scope":{"owner_approved":authorized,"capability_id":AURA_CAP if authorized else None,
                     "eligible_ready":authorized and aura_ready,"selected":authorized and aura_ready and self._selected_key is not None,
                     "execution_allowed":False,"lifecycle_available":False}}

    def select(self,binding,fields):
        if (type(fields) is not dict or set(fields)!={"capability_id","selected","confirm"}
                or fields["capability_id"]!=AURA_CAP or type(fields["selected"]) is not bool
                or fields["confirm"] is not True):
            raise ValueError("SKILL_SCOPE_INVALID")
        with self._lock:
            if not self._authorized(binding):
                raise PermissionError("SKILL_SCOPE_DENIED")
            scope=self.catalog(binding)["scope"]
            if fields["selected"] and not scope["eligible_ready"]:
                raise PermissionError("SKILL_NOT_READY")
            self._selected_key=self._ready_key if fields["selected"] else None
            return self.catalog(binding)
