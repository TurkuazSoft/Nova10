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

export type MaintenanceModel={name:string;digest:string};
function exact(x:Record<string,unknown>,keys:string[]):boolean {
  return Object.keys(x).sort().join(",")===[...keys].sort().join(",");
}
export function parseMaintenanceModels(raw:unknown):MaintenanceModel[]|null {
  if(!record(raw)||!exact(raw,["ok","models"])||raw.ok!==true||!Array.isArray(raw.models)||raw.models.length>512)return null;
  const models:MaintenanceModel[]=[];const names=new Set<string>();
  const modelPattern=/^(?:(hf\.co|registry\.ollama\.ai)\/)?(?:([A-Za-z0-9][A-Za-z0-9_-]{0,63})\/)?([A-Za-z0-9][A-Za-z0-9_.-]{0,127})(?::([A-Za-z0-9][A-Za-z0-9_.-]{0,63}))?$/i;
  for(const x of raw.models){
    if(!record(x)||!exact(x,["name","digest"])||
       typeof x.name!=="string"||x.name.length>256||/cloud/i.test(x.name)||
       typeof x.digest!=="string"||!/^[a-f0-9]{64}$/.test(x.digest))return null;
    const match=modelPattern.exec(x.name);
    if(!match||(match[1]&&!match[2])||["nova10-bilge-9b-base","nova10-bilge-27b-translate"].includes(match[3].toLowerCase()))return null;
    const identity=[match[1]||"registry.ollama.ai",match[2]||"library",match[3],match[4]||"latest"].join("/").toLowerCase();
    if(names.has(identity))return null;names.add(identity);models.push({name:x.name,digest:x.digest});
  }
  return models;
}
export type MaintenanceAdviceResult={report:MaintenanceReport;primary:string|null;model:string|null};
export function parseMaintenanceAdvice(raw:unknown,selected:MaintenanceModel):MaintenanceAdviceResult|null {
  const report=parseMaintenanceReport(raw);
  if(!report||!record(raw)||!exact(raw,["ok","report","advice"])||!record(raw.report)||!record(raw.advice))return null;
  const a=raw.advice;
  if(a.report_fingerprint!==raw.report.fingerprint)return null;
  if(a.status==="not_run"){
    if(!exact(a,["status","reason","priorities","report_fingerprint"])||a.reason!=="no_findings"||
       !Array.isArray(a.priorities)||a.priorities.length!==0||report.findings.length!==0)return null;
    return {report,primary:null,model:null};
  }
  if(!exact(a,["status","primary","model","priorities","report_fingerprint"])||a.status!=="prioritized"||
     a.model!==selected.name||typeof a.primary!=="string"||!report.findings.includes(a.primary)||
     !Array.isArray(a.priorities)||a.priorities.length!==report.findings.length)return null;
  const order=[a.primary,...report.findings.filter(x=>x!==a.primary)];
  for(let i=0;i<order.length;i++){
    const item=a.priorities[i];
    if(!record(item)||!exact(item,["code","suggestion"])||item.code!==order[i]||
       item.suggestion!==report.suggestions[report.findings.indexOf(order[i])])return null;
  }
  return {report:{...report,findings:order,suggestions:order.map(x=>report.suggestions[report.findings.indexOf(x)])},primary:a.primary,model:selected.name};
}

export type MaintenanceHistoryRow={sequence:number;clock_status:"verified"|"unverified";utc_lower:number|null;utc_upper:number|null;logical_cpus:number|null;cpu_percent:number|null;ram_total_mib:number|null;ram_available_mib:number|null;disk_total_mib:number|null;disk_free_mib:number|null;database_status:"ready"|"unavailable";latency_ms:number|null;engine:Engine};
export function parseMaintenanceHistory(raw:unknown):MaintenanceHistoryRow[]|null{
  if(!record(raw)||!exact(raw,["ok","records","limit"])||raw.ok!==true||raw.limit!==256||
      !Array.isArray(raw.records)||raw.records.length>256)return null;
  const rows:MaintenanceHistoryRow[]=[];
  for(const x of raw.records){
    if(!record(x)||!exact(x,["sequence","clock_status","utc_lower","utc_upper","logical_cpus","cpu_percent",
       "ram_total_mib","ram_available_mib","disk_total_mib","disk_free_mib","database_status","latency_ms","engine"])||
       x.sequence!==rows.length+1)return null;
    if(!(x.clock_status==="unverified"&&x.utc_lower===null&&x.utc_upper===null||
        x.clock_status==="verified"&&integer(x.utc_lower,-(10**12),10**12)&&integer(x.utc_upper,x.utc_lower+1,10**12)&&x.utc_upper-x.utc_lower<=122))return null;
    const allNull=[x.logical_cpus,x.cpu_percent,x.ram_total_mib,x.ram_available_mib,x.disk_total_mib,x.disk_free_mib].every(y=>y===null);
    if(!allNull&&!(integer(x.logical_cpus,1,65535)&&integer(x.cpu_percent,0,100)&&integer(x.ram_total_mib,1,2**42)&&
       integer(x.ram_available_mib,0,x.ram_total_mib)&&integer(x.disk_total_mib,1,2**42)&&integer(x.disk_free_mib,0,x.disk_total_mib)))return null;
    if(!(x.database_status==="ready"&&integer(x.latency_ms,0,30000)||x.database_status==="unavailable"&&x.latency_ms===null)||
      typeof x.engine!=="string"||!["ready","starting","not_started","unavailable","not_run"].includes(x.engine))return null;
    rows.push({sequence:x.sequence as number,clock_status:x.clock_status as "verified"|"unverified",utc_lower:x.utc_lower as number|null,
      utc_upper:x.utc_upper as number|null,logical_cpus:x.logical_cpus as number|null,cpu_percent:x.cpu_percent as number|null,
      ram_total_mib:x.ram_total_mib as number|null,ram_available_mib:x.ram_available_mib as number|null,
      disk_total_mib:x.disk_total_mib as number|null,disk_free_mib:x.disk_free_mib as number|null,
      database_status:x.database_status as "ready"|"unavailable",latency_ms:x.latency_ms as number|null,engine:x.engine as Engine});
  }
  return rows;
}

// No caller-supplied columns or text. Revalidate all rows at the export
// boundary, then serialize only the fixed sanitized system measurement fields.
const historyColumns = ["sequence","clock_status","utc_lower","utc_upper","logical_cpus","cpu_percent",
  "ram_total_mib","ram_available_mib","disk_total_mib","disk_free_mib","database_status","latency_ms","engine"] as const;

export async function maintenanceHistoryFile(raw:unknown,format:"json"|"csv"):Promise<string>{
  const rows=parseMaintenanceHistory(raw);
  if(!rows)throw Error("MAINTENANCE_HISTORY_INVALID");
  if(format==="csv"){
    return [historyColumns.join(","),...rows.map(row=>historyColumns.map(key=>row[key]===null?"":String(row[key])).join(","))].join("\r\n")+"\r\n";
  }
  if(format!=="json")throw Error("MAINTENANCE_HISTORY_FORMAT");
  const payload={schema:"nova10.maintenance-history.export.v1",local_only:true,external_reporting:false,
    count:rows.length,limit:256,records:rows};
  // Digest is over compact UTF-8 JSON payload, not the envelope or a signature.
  const digest=await crypto.subtle.digest("SHA-256",new TextEncoder().encode(JSON.stringify(payload)));
  const sha256=Array.from(new Uint8Array(digest),b=>b.toString(16).padStart(2,"0")).join("");
  return JSON.stringify({payload,sha256},null,2)+"\n";
}
