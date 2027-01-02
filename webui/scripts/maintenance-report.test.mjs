// Dosya Yolu: REPO_ROOT/webui/scripts/maintenance-report.test.mjs
// Amac: Gozcu rapor siniri ve eksik/oynanmis yanit reddi
import {test} from "node:test";
import assert from "node:assert/strict";
import {parseMaintenanceReport} from "../src/maintenanceReport.ts";
const raw={ok:true,report:{schema:"nova10.owner-maintenance.v1",local_only:true,action_authority:false,external_reporting:false,
  model_advice:"not_run",runtime_graph:null,metrics:{logical_cpus:8,cpu_percent:17,ram_total_mib:1024,ram_available_mib:800,disk_total_mib:5000,disk_free_mib:4000},
  database:{status:"ready",latency_ms:12},engine:"not_run",findings:[],suggestions:[],report_status:"measured_ok",fingerprint:"a".repeat(64)}};
test("bounded measurement, unavailable metrics and no authority",()=>{
  assert.equal(parseMaintenanceReport(raw).metrics.logical_cpus,8);
  const r={...raw.report,metrics:null,findings:["RESOURCE_UNAVAILABLE"],suggestions:["Ölçüm alınamadı."],report_status:"attention"};
  assert.equal(parseMaintenanceReport({ok:true,report:r}).metrics,null);
});
test("reject actions, external reporting, bogus metrics and unrecognized status",()=>{
  for(const changes of [{action_authority:true},{external_reporting:true},{model_advice:"ready"},{runtime_graph:{}},{engine:"unknown"},
    {metrics:{...raw.report.metrics,ram_available_mib:1025}},{database:{status:"ready",latency_ms:30001}},{findings:["INJECT"],suggestions:["x"]},
    {fingerprint:"broken"},{report_status:"attention"}]){
    assert.equal(parseMaintenanceReport({ok:true,report:{...raw.report,...changes}}),null);
  }
});
