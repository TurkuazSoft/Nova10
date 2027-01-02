# Dosya Yolu: REPO_ROOT/services/owner_maintenance.py
# Amac: Nova10 Gozcu icin yerel, sinirli, deterministik saglik raporu
# Modul - Python Service | Version: 0.1.0
# Bagimli Oldugu Katman: WorkspaceOwnerAdmission | RuntimeHealthGraph
"""Read-only owner-bound maintenance candidate, not a scheduler or action grant.

A trusted native host must provide the explicit instance-owner custody
check; ordinary workspace admission or web-admin role is insufficient.
Only fixed aggregate metrics/codes are reported; no user content, paths,
identities, credentials, raw errors, external calls or automatic actions.
"""
from dataclasses import dataclass
from hashlib import sha256
import json
import math
import time

from services.project_memory_session import WindowsAccountObservation
from services.workspace_owner_admission import WorkspaceOwnerAdmission
from services.runtime_contracts import RuntimeHealthGraph,HealthNode,HealthStatus,HealthNodeType
from services.runtime_health_service import RuntimeHealthService

DENIED="MAINTENANCE_OWNER_DENIED"
MIB=1024*1024
LIMIT=2**42
MAX_NODES=1000
MODEL_PHASES=frozenset(("not_started","starting","ready","unavailable"))
ADVICE={
    "RAM_LOW":"Kullanılabilir bellek düşük. Yeni model veya ağır görev başlatmadan önce bellek durumunu kontrol et.",
    "DISK_LOW":"Uygulama veri diskinin boş alanı düşük. Yeni indirme veya yedekten önce alanı kontrol et.",
    "CPU_HIGH_SAMPLE":"Bu kısa ölçümde CPU yükü yüksek. Uzun vadeli sonuç çıkarmadan yeniden ölç.",
    "RESOURCE_UNAVAILABLE":"Yerel kaynak ölçümü alınamadı; bu konuda sağlık sonucu doğrulanmadı.",
    "DB_LATENCY_HIGH":"Yerel veritabanı bağlantı yanıtı yavaş. Tekrar ölçüp uzun sorgu veya disk yükünü kontrol et.",
    "DB_UNAVAILABLE":"Yerel veritabanı sağlık sorgusu tamamlanamadı. Bağlantı ve sahipli süreç durumunu kontrol et.",
    "ENGINE_UNAVAILABLE":"İzinli model motoru doğrulanamadı. Motor bölümünde durumu kontrol et.",
    "RUNTIME_HEALTH_ATTENTION":"Mevcut çalışma zamanı sağlık grafiği dikkat gerektiren durum bildirdi.",
    "RUNTIME_GRAPH_UNAVAILABLE":"Çalışma zamanı grafiği doğrulanamadı; bu kapsamda sağlık sonucu yok."
}


def _integer(value,low,high):
    return type(value) is int and low<=value<=high


@dataclass(frozen=True)
class MaintenanceMetrics:
    logical_cpus:int
    cpu_percent:int
    ram_total_mib:int
    ram_available_mib:int
    disk_total_mib:int
    disk_free_mib:int

    def __post_init__(self):
        if not (_integer(self.logical_cpus,1,65535) and _integer(self.cpu_percent,0,100)
                and _integer(self.ram_total_mib,1,LIMIT) and _integer(self.ram_available_mib,0,self.ram_total_mib)
                and _integer(self.disk_total_mib,1,LIMIT) and _integer(self.disk_free_mib,0,self.disk_total_mib)):
            raise ValueError("MAINTENANCE_METRICS_INVALID")


# Fixed internal details only. Never pass through arbitrary worker or
# device IDs, names, paths, raw messages or process tokens.
_DETAIL_BY_KIND={
    HealthNodeType.RUNTIME:frozenset((RuntimeHealthService.DETAIL_RUNTIME_OK,
        RuntimeHealthService.DETAIL_RUNTIME_DEGRADED,RuntimeHealthService.DETAIL_RUNTIME_UNHEALTHY)),
    HealthNodeType.RESOURCE:frozenset((RuntimeHealthService.DETAIL_HOST_OK,
        RuntimeHealthService.DETAIL_HOST_INVALID,RuntimeHealthService.DETAIL_GPU_OK,RuntimeHealthService.DETAIL_GPU_UNHEALTHY)),
    HealthNodeType.WORKER:frozenset((RuntimeHealthService.DETAIL_WORKER_OK,
        RuntimeHealthService.DETAIL_WORKER_TRANSITION,RuntimeHealthService.DETAIL_WORKER_START_UNCONFIRMED,
        RuntimeHealthService.DETAIL_WORKER_IDENTITY_INVALID,RuntimeHealthService.DETAIL_WORKER_BACKOFF,
        RuntimeHealthService.DETAIL_WORKER_CRASHED,RuntimeHealthService.DETAIL_WORKER_QUARANTINED,
        RuntimeHealthService.DETAIL_WORKER_DESIRED_RUNNING))
}


_STATUS_BY_DETAIL={
    RuntimeHealthService.DETAIL_RUNTIME_OK:HealthStatus.HEALTHY,
    RuntimeHealthService.DETAIL_RUNTIME_DEGRADED:HealthStatus.DEGRADED,
    RuntimeHealthService.DETAIL_RUNTIME_UNHEALTHY:HealthStatus.UNHEALTHY,
    RuntimeHealthService.DETAIL_HOST_OK:HealthStatus.HEALTHY,
    RuntimeHealthService.DETAIL_HOST_INVALID:HealthStatus.UNHEALTHY,
    RuntimeHealthService.DETAIL_GPU_OK:HealthStatus.HEALTHY,
    RuntimeHealthService.DETAIL_GPU_UNHEALTHY:HealthStatus.DEGRADED,
    RuntimeHealthService.DETAIL_WORKER_OK:HealthStatus.HEALTHY,
    RuntimeHealthService.DETAIL_WORKER_TRANSITION:HealthStatus.DEGRADED,
    RuntimeHealthService.DETAIL_WORKER_START_UNCONFIRMED:HealthStatus.DEGRADED,
    RuntimeHealthService.DETAIL_WORKER_IDENTITY_INVALID:HealthStatus.UNHEALTHY,
    RuntimeHealthService.DETAIL_WORKER_BACKOFF:HealthStatus.DEGRADED,
    RuntimeHealthService.DETAIL_WORKER_CRASHED:HealthStatus.UNHEALTHY,
    RuntimeHealthService.DETAIL_WORKER_QUARANTINED:HealthStatus.UNHEALTHY,
    RuntimeHealthService.DETAIL_WORKER_DESIRED_RUNNING:HealthStatus.UNHEALTHY,
}


def summarize_graph(graph):
    if (type(graph) is not RuntimeHealthGraph or type(graph.nodes) is not tuple
            or not 1<=len(graph.nodes)<=MAX_NODES or type(graph.overall_status) is not HealthStatus):
        raise ValueError("MAINTENANCE_GRAPH_INVALID")
    counts={}
    statuses=[]
    runtime_nodes=[]
    for node in graph.nodes:
        if (type(node) is not HealthNode or type(node.node_type) is not HealthNodeType
                or type(node.status) is not HealthStatus or type(node.detail_code) is not str
                or node.detail_code not in _DETAIL_BY_KIND[node.node_type]
                or _STATUS_BY_DETAIL[node.detail_code] is not node.status):
            raise ValueError("MAINTENANCE_GRAPH_INVALID")
        if node.node_type is HealthNodeType.RUNTIME:
            runtime_nodes.append(node)
            continue
        statuses.append(node.status)
        key=(node.node_type.value,node.status.value,node.detail_code)
        counts[key]=counts.get(key,0)+1
    expected=HealthStatus.UNHEALTHY if HealthStatus.UNHEALTHY in statuses else (
             HealthStatus.DEGRADED if HealthStatus.DEGRADED in statuses else HealthStatus.HEALTHY)
    if len(runtime_nodes)!=1 or not statuses or runtime_nodes[0].status is not expected or graph.overall_status is not expected:
        raise ValueError("MAINTENANCE_GRAPH_INVALID")
    expected_code={HealthStatus.HEALTHY:RuntimeHealthService.DETAIL_RUNTIME_OK,
        HealthStatus.DEGRADED:RuntimeHealthService.DETAIL_RUNTIME_DEGRADED,
        HealthStatus.UNHEALTHY:RuntimeHealthService.DETAIL_RUNTIME_UNHEALTHY}[expected]
    if runtime_nodes[0].detail_code!=expected_code:raise ValueError("MAINTENANCE_GRAPH_INVALID")
    return {"status":expected.value,"counts":[{"kind":k,"status":s,"code":c,"count":n}
                                             for (k,s,c),n in sorted(counts.items())]}


# @dev-id NOVA10-MAINTENANCE-001
# @purpose Bind read-only maintenance to an explicit native instance owner, not a web role.
# @reason The paired workspace may contain many enrolled accounts with ordinary data access.
# @contract Native host supplies expected observation and private-root custody verifier; recheck
# before and after bounded probes, keep enrollment hold, never accept owner identity from client.
class OwnerMaintenanceCandidate:
    def __init__(self,admission,*,expected,observe,instance_guard,approved,
                 metrics_probe,db_probe,model_probe=None,graph_probe=None,monotonic=time.monotonic):
        if (type(admission) is not WorkspaceOwnerAdmission or type(expected) is not WindowsAccountObservation
                or approved is not True or not all(callable(x) for x in (observe,instance_guard,metrics_probe,db_probe,monotonic))
                or (model_probe is not None and not callable(model_probe)) or (graph_probe is not None and not callable(graph_probe))):
            raise PermissionError(DENIED)
        self._admission=admission
        self._expected=expected
        self._observe=observe
        self._instance_guard=instance_guard
        self._metrics=metrics_probe
        self._db=db_probe
        self._model=model_probe
        self._graph=graph_probe
        self._clock=monotonic
        self._guard()

    def _guard(self):
        try:
            admitted=(self._observe()==self._expected and self._instance_guard() is True and self._observe()==self._expected)
        except Exception:
            admitted=False
        if not admitted:raise PermissionError(DENIED) from None

    def scoped_for(self,admission):
        return self._admission is admission

    def available(self,binding):
        """Only admission/instance proof; no sampling or network on auth/me."""
        try:
            self._guard()
            self._admission.current_owner(binding)
            self._guard()
            return True
        except (PermissionError,OSError,ValueError,RuntimeError):
            return False

    def read(self,binding):
        self._guard()
        with self._admission.hold(binding) as owner:
            self._guard()
            report=self._collect()
            self._guard()
            if self._admission.current_owner(binding)!=owner:raise PermissionError(DENIED)
            return report

    def _collect(self):
        findings=[]
        metrics=None
        try:
            m=self._metrics()
            if type(m) is not MaintenanceMetrics:raise ValueError()
            metrics={f:getattr(m,f) for f in MaintenanceMetrics.__dataclass_fields__}
            if m.ram_available_mib*100<m.ram_total_mib*15:findings.append("RAM_LOW")
            if m.disk_free_mib*100<m.disk_total_mib*10:findings.append("DISK_LOW")
            if m.cpu_percent>=90:findings.append("CPU_HIGH_SAMPLE")
        except Exception:
            findings.append("RESOURCE_UNAVAILABLE")
        db="unavailable";latency=None
        try:
            start=self._clock();ok=self._db();end=self._clock()
            seconds=end-start
            if (ok is not True or type(seconds) not in (int,float) or not math.isfinite(seconds)
                    or not 0<=seconds<=30):raise ValueError()
            db="ready";latency=round(seconds*1000)
            if latency>250:findings.append("DB_LATENCY_HIGH")
        except Exception:findings.append("DB_UNAVAILABLE")
        model="not_run"
        if self._model is not None:
            try:
                value=self._model()
                if type(value) is not str or value not in MODEL_PHASES:raise ValueError()
                model=value
            except Exception:model="unavailable"
            if model=="unavailable":findings.append("ENGINE_UNAVAILABLE")
        graph=None
        if self._graph is not None:
            try:
                graph=summarize_graph(self._graph())
                if graph["status"]!="HEALTHY":findings.append("RUNTIME_HEALTH_ATTENTION")
            except Exception:findings.append("RUNTIME_GRAPH_UNAVAILABLE")
        # Rules are deliberately fixed and non-executable; a later model may
        # explain these codes, not choose permissions or start work.
        findings=sorted(set(findings))
        fingerprint=sha256(json.dumps({"findings":findings,"database":db,"model":model,
                    "graph":graph},sort_keys=True,separators=(",",":")).encode("ascii")).hexdigest()
        return {"schema":"nova10.owner-maintenance.v1","local_only":True,"action_authority":False,
                "external_reporting":False,"model_advice":"not_run","metrics":metrics,
                "database":{"status":db,"latency_ms":latency},"engine":model,
                "runtime_graph":graph,"findings":findings,"suggestions":[ADVICE[code] for code in findings],
                "report_status":"attention" if findings else "measured_ok","fingerprint":fingerprint}
