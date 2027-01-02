// Dosya Yolu: REPO_ROOT/webui/src/maintenanceReport.ts
// Amac: Sabit yerel Gozcu raporunun sinirli sunum sozlesmesi
type Metrics={logical_cpus:number;cpu_percent:number;ram_total_mib:number;ram_available_mib:number;disk_total_mib:number;disk_free_mib:number};
type Engine="ready"|"starting"|"not_started"|"unavailable"|"not_run";
export type MaintenanceReport={metrics:Metrics|null;database:{status:"ready"|"unavailable";latency_ms:number|null};engine:Engine;findings:string[];suggestions:string[]};
const codes=["RAM_LOW","DISK_LOW","CPU_HIGH_SAMPLE","RESOURCE_UNAVAILABLE","DB_LATENCY_HIGH","DB_UNAVAILABLE","ENGINE_UNAVAILABLE","RUNTIME_HEALTH_ATTENTION","RUNTIME_GRAPH_UNAVAILABLE"];
function record(x:unknown):x is Record<string,unknown>{return typeof x==="object"&&x!==null&&!Array.isArray(x);}
function integer(x:unknown,low:number,high:number):x is number{return typeof x==="number"&&Number.isSafeInteger(x)&&x>=low&&x<=high;}
export function parseMaintenanceReport(raw:unknown):MaintenanceReport|null{
  if(!record(raw)||raw.ok!==true||!record(raw.report))return null;
  const r=raw.report;
  if(r.schema!=="nova10.owner-maintenance.v1"||r.local_only!==true||r.action_authority!==false||r.external_reporting!==false||r.model_advice!=="not_run"||r.runtime_graph!==null||
     typeof r.fingerprint!=="string"||!/^[a-f0-9]{64}$/.test(r.fingerprint))return null;
  const m=r.metrics;
  let metrics:Metrics|null=null;
  if(m!==null){
    if(!record(m)||!integer(m.logical_cpus,1,65535)||!integer(m.cpu_percent,0,100)||
       !integer(m.ram_total_mib,1,2**42)||!integer(m.ram_available_mib,0,m.ram_total_mib)||
       !integer(m.disk_total_mib,1,2**42)||!integer(m.disk_free_mib,0,m.disk_total_mib))return null;
    metrics={logical_cpus:m.logical_cpus,cpu_percent:m.cpu_percent,ram_total_mib:m.ram_total_mib,ram_available_mib:m.ram_available_mib,disk_total_mib:m.disk_total_mib,disk_free_mib:m.disk_free_mib};
  }
  const d=r.database;
  if(!record(d)||!(d.status==="ready"&&integer(d.latency_ms,0,30000)||d.status==="unavailable"&&d.latency_ms===null))return null;
  if(typeof r.engine!=="string"||!["ready","starting","not_started","unavailable","not_run"].includes(r.engine))return null;
  if(!Array.isArray(r.findings)||r.findings.length>codes.length||!r.findings.every(x=>typeof x==="string"&&codes.includes(x))||new Set(r.findings).size!==r.findings.length||
     !Array.isArray(r.suggestions)||r.suggestions.length!==r.findings.length||!r.suggestions.every(x=>typeof x==="string"&&x.length>0&&x.length<=300)||
     r.report_status!==(r.findings.length?"attention":"measured_ok"))return null;
  return {metrics,database:{status:d.status as "ready"|"unavailable",latency_ms:d.latency_ms as number|null},engine:r.engine as Engine,findings:r.findings,suggestions:r.suggestions};
}
