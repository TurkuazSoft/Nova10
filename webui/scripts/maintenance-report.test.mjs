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

import {parseMaintenanceModels,parseMaintenanceAdvice} from "../src/maintenanceReport.ts";
test("model listing exact digest and explicit priority with same measured report",()=>{
  const selected={name:"smollm2:135m",digest:"b".repeat(64)};
  assert.deepEqual(parseMaintenanceModels({ok:true,models:[selected]}),[selected]);
  for(const bad of [{...selected,digest:"invalid"},{...selected,name:"model:cloud"},{...selected,name:"foo/../bar"},{...selected,name:"nova10-bilge-9b-base"},{...selected,url:"external"}])
    assert.equal(parseMaintenanceModels({ok:true,models:[bad]}),null);
  assert.equal(parseMaintenanceModels({ok:true,models:[selected,selected]}),null);
  assert.equal(parseMaintenanceModels({ok:true,models:[selected,{...selected,name:"library/smollm2:135m"}]}),null);
  const r={...raw.report,findings:["DISK_LOW","RAM_LOW"],suggestions:["Disk","RAM"],report_status:"attention"};
  const advice={status:"prioritized",model:selected.name,primary:"RAM_LOW",priorities:[{code:"RAM_LOW",suggestion:"RAM"},{code:"DISK_LOW",suggestion:"Disk"}],report_fingerprint:r.fingerprint};
  assert.equal(parseMaintenanceAdvice({ok:true,report:r,advice},selected).primary,"RAM_LOW");
  for(const change of [{primary:"INJECT"},{model:"wrong"},{report_fingerprint:"b".repeat(64)},{priorities:[{code:"RAM_LOW",suggestion:"fake"},{code:"DISK_LOW",suggestion:"Disk"}]},{command:"RUN"}])
    assert.equal(parseMaintenanceAdvice({ok:true,report:r,advice:{...advice,...change}},selected),null);
  const no={status:"not_run",reason:"no_findings",priorities:[],report_fingerprint:raw.report.fingerprint};
  assert.equal(parseMaintenanceAdvice({...raw,advice:no},selected).primary,null);
  assert.equal(parseMaintenanceAdvice({ok:true,report:r,advice:no},selected),null);
});

import {parseMaintenanceHistory} from "../src/maintenanceReport.ts";
test("history contains only fixed metrics, sequence and verified or null time",()=>{
 const row={sequence:1,clock_status:"unverified",utc_lower:null,utc_upper:null,logical_cpus:8,cpu_percent:17,
  ram_total_mib:1024,ram_available_mib:800,disk_total_mib:5000,disk_free_mib:4000,database_status:"ready",latency_ms:12,engine:"not_run"};
 const response={ok:true,records:[row],limit:256};
 assert.equal(parseMaintenanceHistory(response)[0].clock_status,"unverified");
 for(const change of [{owner_id:"x"},{record_id:"x"},{sequence:2},{clock_status:"verified"},{cpu_percent:101},{ram_available_mib:1025},{utc_lower:1},{database_status:"bad"}])
  assert.equal(parseMaintenanceHistory({...response,records:[{...row,...change}]}),null);
 const timed={...row,clock_status:"verified",utc_lower:1000,utc_upper:1122};
 assert.equal(parseMaintenanceHistory({...response,records:[timed]})[0].utc_upper,1122);
 assert.equal(parseMaintenanceHistory({...response,records:[{...timed,utc_upper:1123}]}),null);
});

import {maintenanceHistoryFile} from "../src/maintenanceReport.ts";
import {createHash} from "node:crypto";
test("owner history export preserves all safe metrics, bounds, nulls and deterministic digest",async()=>{
 const row={sequence:1,clock_status:"verified",utc_lower:-90,utc_upper:20,logical_cpus:8,cpu_percent:17,
  ram_total_mib:1024,ram_available_mib:800,disk_total_mib:5000,disk_free_mib:4000,database_status:"ready",latency_ms:12,engine:"not_run"};
 const empty={sequence:2,clock_status:"unverified",utc_lower:null,utc_upper:null,logical_cpus:null,cpu_percent:null,
  ram_total_mib:null,ram_available_mib:null,disk_total_mib:null,disk_free_mib:null,database_status:"unavailable",latency_ms:null,engine:"unavailable"};
 const response={ok:true,records:[row,empty],limit:256};
 const json=JSON.parse(await maintenanceHistoryFile(response,"json"));
 assert.deepEqual(json.payload.records,[row,empty]);
 assert.equal(json.payload.count,2);assert.equal(json.payload.local_only,true);
 assert.equal(json.payload.external_reporting,false);
 assert.equal(json.sha256,createHash("sha256").update(JSON.stringify(json.payload)).digest("hex"));
 assert.equal(await maintenanceHistoryFile(response,"csv"),Object.keys(row).join(",")+"\r\n"+
  Object.values(row).join(",")+"\r\n"+Object.values(empty).join(",")+"\r\n");
 for(const changed of [{engine:"=evil"},{owner_id:"private"},{cpu_percent:101},{database_status:"http://somewhere"},{latency_ms:30001}]){
  for(const format of ["json","csv"])await assert.rejects(maintenanceHistoryFile({...response,records:[{...row,...changed}]},format),/MAINTENANCE_HISTORY_INVALID/);
 }
 await assert.rejects(maintenanceHistoryFile(response,"xlsx"),/MAINTENANCE_HISTORY_FORMAT/);
 assert.equal((await maintenanceHistoryFile({...response,records:[]},"csv")).split("\r\n").length,2);
});
