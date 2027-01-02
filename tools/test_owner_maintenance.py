# Dosya Yolu: REPO_ROOT/tools/test_owner_maintenance.py
# Amac: Native-instance owner-bound lokal Gozcu raporu kontrati
# Modul - Python Test | Version: 0.1.0
import json
import tempfile
import unittest
from contextlib import contextmanager
from datetime import datetime,timezone
from pathlib import Path
from unittest.mock import Mock

from services.owner_maintenance import OwnerMaintenanceCandidate,MaintenanceMetrics,summarize_graph,DENIED
from services.workspace_owner_admission import WorkspaceOwnerAdmission,WorkspaceOwnerEnrollment
from services.project_memory_session import WindowsAccountObservation
from services.runtime_contracts import HealthNode,HealthNodeType,HealthStatus,RuntimeHealthGraph
from services.runtime_health_service import RuntimeHealthService
from tools.maintenance_resource_probe import capture_maintenance_metrics


class Reader:
    def __init__(self,enrollment):self.enrollment=enrollment
    def lookup(self,sid):return self.enrollment if sid==self.enrollment.sid_sha256 else None
    @contextmanager
    def hold(self,expected):yield expected==self.enrollment


class MaintenanceTests(unittest.TestCase):
    def setUp(self):
        self.obs=WindowsAccountObservation("a"*64,(1,2),1)
        self.other=WindowsAccountObservation("b"*64,(3,4),2)
        self.current=[self.obs]
        self.reader=Reader(WorkspaceOwnerEnrollment("10000000-0000-0000-0000-000000000001",self.obs.sid_sha256,1,True))
        self.admission=WorkspaceOwnerAdmission(self.reader,observe=lambda:self.current[0])
        self.binding=object();self.admission.bind(self.binding)
        self.guard=Mock(return_value=True)
        self.metrics=Mock(return_value=MaintenanceMetrics(4,20,16000,8000,100000,60000))
        self.db=Mock(return_value=True)

    def service(self,**kw):
        args=dict(expected=self.obs,observe=lambda:self.current[0],instance_guard=self.guard,approved=True,
                  metrics_probe=self.metrics,db_probe=self.db,monotonic=lambda:1.)
        args.update(kw)
        return OwnerMaintenanceCandidate(self.admission,**args)

    def test_owner_read_and_custody_recheck_no_probe_on_denial(self):
        with self.assertRaises(PermissionError):self.service(approved=False)
        service=self.service()
        self.assertTrue(service.available(self.binding))
        self.metrics.assert_not_called();self.db.assert_not_called()
        self.current[0]=self.other
        self.assertFalse(service.available(self.binding))
        with self.assertRaisesRegex(PermissionError,DENIED):service.read(self.binding)
        self.metrics.assert_not_called()
        self.current[0]=self.obs
        self.metrics.side_effect=lambda:(self.current.__setitem__(0,self.other),MaintenanceMetrics(4,20,16000,8000,100000,60000))[1]
        with self.assertRaisesRegex(PermissionError,DENIED):service.read(self.binding)
        self.current[0]=self.obs
        self.guard.side_effect=PermissionError("secret path")
        with self.assertRaisesRegex(PermissionError,"^"+DENIED+"$"):service.read(self.binding)
        self.assertFalse(service.available(self.binding))

    def test_enrollment_revoked_during_snapshot_no_result(self):
        service=self.service()
        def revoked():
            self.reader.enrollment=WorkspaceOwnerEnrollment(self.reader.enrollment.owner_id,self.obs.sid_sha256,2,False)
            return MaintenanceMetrics(4,20,16000,8000,100000,60000)
        self.metrics.side_effect=revoked
        with self.assertRaises(PermissionError):service.read(self.binding)

    def test_engine_phase_read_only_and_aggregate_delta(self):
        from threading import Lock
        from services.portable_ollama_runtime import PortableOllamaRuntime
        from tools.maintenance_resource_probe import _utilization
        runtime=PortableOllamaRuntime.__new__(PortableOllamaRuntime)
        runtime._lock=Lock();runtime._stopped=False;runtime._state={"phase":"ready","error":None}
        runtime._process=Mock();runtime._process.owns_listener.return_value=False
        self.assertEqual(runtime.maintenance_phase(),"unavailable")
        self.assertEqual(runtime._state,{"phase":"ready","error":None})
        runtime._process.owns_listener.return_value=True
        self.assertEqual(runtime.maintenance_phase(),"ready")
        self.assertEqual(_utilization((100,40),(120,50)),50)
        for before,after in (((100,40),(100,40)),((100,40),(101,42)),((100,40),(102,39))):
            with self.assertRaises(ValueError):_utilization(before,after)

    def test_real_metrics_and_fixed_sanitized_results(self):
        with tempfile.TemporaryDirectory(prefix="nova10-maintenance-") as root:
            path=Path(root).resolve()
            actual=capture_maintenance_metrics(path)
            self.assertGreater(actual.logical_cpus,0)
            self.assertGreater(actual.ram_total_mib,0)
            self.assertGreater(actual.disk_total_mib,0)
            service=self.service(metrics_probe=lambda:actual)
            report=service.read(self.binding)
            self.assertEqual(report["metrics"]["logical_cpus"],actual.logical_cpus)
            self.assertEqual(report["database"]["status"],"ready")
            self.assertEqual(report["model_advice"],"not_run")
            self.assertIsNone(report["runtime_graph"])
            raw=json.dumps(report)
            for sensitive in (root,self.obs.sid_sha256,self.reader.enrollment.owner_id):
                self.assertNotIn(sensitive,raw)
            self.assertFalse(report["action_authority"]);self.assertFalse(report["external_reporting"])
        service=self.service(metrics_probe=lambda:MaintenanceMetrics(4,99,16000,100,100000,100),
                             db_probe=Mock(side_effect=RuntimeError("secret SQL and path")),
                             model_probe=Mock(return_value="some untrusted model identifier"))
        report=service.read(self.binding)
        self.assertEqual(report["findings"],["CPU_HIGH_SAMPLE","DB_UNAVAILABLE","DISK_LOW","ENGINE_UNAVAILABLE","RAM_LOW"])
        self.assertNotIn("secret",json.dumps(report));self.assertNotIn("untrusted",json.dumps(report))
        self.assertEqual(report["fingerprint"],service.read(self.binding)["fingerprint"])
        self.assertEqual(report["report_status"],"attention")

    def test_graph_rollup_never_exposes_ids_or_raw_codes(self):
        now=datetime.now(timezone.utc)
        r=HealthNode("runtime",HealthNodeType.RUNTIME,HealthStatus.UNHEALTHY,RuntimeHealthService.DETAIL_RUNTIME_UNHEALTHY)
        w=HealthNode("secret-worker-id",HealthNodeType.WORKER,HealthStatus.UNHEALTHY,RuntimeHealthService.DETAIL_WORKER_CRASHED)
        h=HealthNode("secret-gpu-id",HealthNodeType.RESOURCE,HealthStatus.HEALTHY,RuntimeHealthService.DETAIL_GPU_OK)
        graph=RuntimeHealthGraph(HealthStatus.UNHEALTHY,(r,w,h),now)
        summary=summarize_graph(graph)
        self.assertEqual(summary["status"],"UNHEALTHY")
        self.assertNotIn("secret",json.dumps(summary))
        report=self.service(graph_probe=lambda:graph).read(self.binding)
        self.assertIn("RUNTIME_HEALTH_ATTENTION",report["findings"])
        invalid=RuntimeHealthGraph(HealthStatus.UNHEALTHY,(r,HealthNode("id",HealthNodeType.WORKER,HealthStatus.UNHEALTHY,"secret path")),now)
        with self.assertRaises(ValueError):summarize_graph(invalid)
        denied=self.service(graph_probe=lambda:invalid).read(self.binding)
        self.assertIsNone(denied["runtime_graph"]);self.assertNotIn("secret",json.dumps(denied))


if __name__=="__main__":unittest.main()
