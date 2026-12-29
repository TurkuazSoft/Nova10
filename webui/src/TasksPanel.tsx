// Dosya Yolu: REPO_ROOT/webui/src/TasksPanel.tsx
// Amac: Kalici Work taslaklari ve yetkili motor durumlari
// Modul - View TypeScript | Version: 0.1.0
// Bagimli Oldugu Katman: Workspace API
import { useEffect, useState } from "react";
type Draft = { objective: string; steps: {action:string; proposed_capability:string}[]; prerequisites:string[] };
type Job = { request_id:string; conversation_id:string; title:string; status:string; error:string|null; completed_at:string|null; conversation_updated_at:string; objective?:string|null; draft?:Draft|null };
type Goal = {id:string;title:string;state:string;updated_at:string;error:string|null;registered_actions?:number;succeeded_actions?:number;history?:{sequence:number;state:string;error:string|null;attempts:number;updated_at:string}[];history_truncated?:boolean;scheduler?:{state:string;error:string|null}};
type ExecutionPreview = {capability:"windows.list";resource:"aura:desktop:local";payload:Record<string,never>;
  effect:"READ_ONLY";risk_level:1;provider_record_ready:boolean;owner_scope_selected:boolean;
  status:"BLOCKED";execution_allowed:false;approval_available:false;gates:string[]};
const validId = /^[A-Za-z0-9_-]{32}$/;
const label = (s:string) => ({running:"Plan hazırlanıyor",completed:"Taslak hazır",failed:"Başarısız / iptal"}[s] ?? s);
export function TasksPanel({csrf,canCreate,canOpen,onCreate,onOpen}:{csrf:string;canCreate:boolean;canOpen:boolean;onCreate:()=>void;onOpen:(id:string)=>void}) {
  const [jobs,setJobs]=useState<Job[]>([]), [goals,setGoals]=useState<Goal[]>([]);
  const [preview,setPreview]=useState<ExecutionPreview|null>(null);
  const [native,setNative]=useState("loading"), [selected,setSelected]=useState<Job|null>(null);
  const [goal,setGoal]=useState<Goal|null>(null), [error,setError]=useState(""), [loading,setLoading]=useState(true);
  const [truncated,setTruncated]=useState(false), [refresh,setRefresh]=useState(0);
  const [choice,setChoice]=useState<{id:string;native:boolean}|null>(null);
  const [exporting,setExporting]=useState(false);
  const [reportHash,setReportHash]=useState("");
  async function exportReport(id:string,isNative:boolean){
    if(exporting||!(isNative?/^[A-Za-z0-9_.-]{1,128}$/.test(id):validId.test(id)))return;
    setExporting(true);setReportHash("");setError("");
    try{
      const response=await fetch((isNative?"/api/tasks/native/":"/api/tasks/")+id+"/export",{
        credentials:"same-origin",cache:"no-store",headers:{"X-Nova10-CSRF":csrf}});
      const body=await response.json();
      if(!response.ok||body.ok!==true||typeof body.artifact_json!=="string"||typeof body.sha256!=="string"||!/^[a-f0-9]{64}$/.test(body.sha256))throw Error();
      const bytes=new TextEncoder().encode(body.artifact_json);
      if(bytes.length>262144)throw Error();
      const sha=Array.from(new Uint8Array(await crypto.subtle.digest("SHA-256",bytes))).map(x=>x.toString(16).padStart(2,"0")).join("");
      const record=JSON.parse(body.artifact_json);
      if(sha!==body.sha256||record.execution_allowed!==false||record.approval_available!==false||record.execution_verified!==false||
         (isNative?record.schema!=="nova10.native-task-trace.v1"||record.kind!=="native-task-observation"||record.observed_registry_only!==true||record.goal?.id!==id:
         record.schema!=="nova10.work-plan-report.v1"||record.kind!=="work-plan-draft"||record.request_id!==id))throw Error();
      const url=URL.createObjectURL(new Blob([bytes],{type:"application/json;charset=utf-8"}));
      try {const anchor=document.createElement("a");anchor.href=url;
        anchor.download=(isNative?"nova10-motor-gozlemi-":"nova10-plan-taslagi-")+id+".json";
        document.body.appendChild(anchor);anchor.click();anchor.remove();setReportHash(sha);
      } finally {window.setTimeout(()=>URL.revokeObjectURL(url),1000);}
    } catch {setError("Rapor indirilemedi. Kapsam veya SHA-256 doğrulamasını kontrol et.");}
    finally{setExporting(false);}
  }

  useEffect(()=>{
    const signal=new AbortController();
    setLoading(true);setError("");setReportHash("");setPreview(null);setNative("loading");setGoals([]);setSelected(null);setGoal(null);
    async function load(){
      const options={credentials:"same-origin" as const,cache:"no-store" as const,headers:{"X-Nova10-CSRF":csrf},signal:signal.signal};
      try{
        const r=await fetch("/api/tasks",options), j=await r.json();
        if(!r.ok || j.ok!==true || !Array.isArray(j.rows) || j.rows.length>100 || !j.rows.every((x:Job)=>validId.test(x.request_id)&&validId.test(x.conversation_id)))throw Error();
        const p=j.controlled_execution as ExecutionPreview;
        if(!p||p.capability!=="windows.list"||p.resource!=="aura:desktop:local"||
           !p.payload||Object.keys(p.payload).length!==0||p.effect!=="READ_ONLY"||p.risk_level!==1||
           p.status!=="BLOCKED"||p.execution_allowed!==false||p.approval_available!==false||
           typeof p.provider_record_ready!=="boolean"||typeof p.owner_scope_selected!=="boolean"||
           !Array.isArray(p.gates)||p.gates.join(",")!=="OBSERVATION_ONLY,NATIVE_WORKER_ADMISSION_UNQUALIFIED,AURA_BINARY_UNQUALIFIED,ACTION_APPROVAL_REQUIRED")throw Error();
        if(!signal.signal.aborted){setJobs(j.rows);setTruncated(j.truncated===true);setPreview(p);}
        const n=await fetch("/api/tasks/native",options);
        if(n.status===403){if(!signal.signal.aborted)setNative("denied");}
        else {
          const v=await n.json();
          if(!n.ok||v.ok!==true||!Array.isArray(v.goals)||v.goals.length>32||!v.goals.every((g:Goal)=>/^[A-Za-z0-9_.-]{1,128}$/.test(g.id)))throw Error();
          if(!signal.signal.aborted){setNative("ready");setGoals(v.goals);}
        }
        if(choice && (!choice.native || n.ok)){
          const result=await fetch((choice.native?"/api/tasks/native/":"/api/tasks/")+choice.id,options);
          const detail=await result.json();
          if(choice.native&&result.status===403){
            if(!signal.signal.aborted){setNative("denied");setGoals([]);}
            return;
          }
          if(!result.ok||detail.ok!==true)throw Error();
          if(!signal.signal.aborted){if(choice.native)setGoal(detail.goal);else setSelected(detail.task);}
        }
      }catch{if(!signal.signal.aborted){setJobs([]);setGoals([]);setPreview(null);setNative("error");setError("Görev kaydı okunamadı veya yetki sona erdi.");}}
      finally{if(!signal.signal.aborted)setLoading(false);}
    }
    void load();return()=>signal.abort();
  },[csrf,refresh,choice]);
  return <section className="nova-memory-page nova-tasks-page" aria-label="Görevler">
    <h2>Görevler</h2><p>Kaydedilmiş çalışma taslakları ve gerçek durumlar. Taslaklar çalıştırılmış görev değildir.</p>
    <div className="task-actions"><button type="button" disabled={!canCreate} onClick={onCreate}>Yeni plan taslağı</button>
      <button type="button" onClick={()=>setRefresh(x=>x+1)}>Yenile</button></div>
    {!canCreate&&<p>Yeni taslak için desteklenen yerel modeli etkinleştir. Mevcut kayıtları okuyabilirsin.</p>}
    {error&&<p role="alert">{error}</p>}{loading&&<p role="status">Görevler okunuyor…</p>}
    <h3>Çalışma geçmişi</h3>{truncated&&<p>En son 100 kayıt gösteriliyor.</p>}
    {!loading&&!error&&!jobs.length&&<p>Henüz kaydedilmiş çalışma taslağı yok.</p>}
    <ul className="task-list">{jobs.map(j=><li key={j.request_id}><button type="button" onClick={()=>setChoice({id:j.request_id,native:false})}>{j.objective || j.title} · {label(j.status)}</button>
      <small>{j.completed_at ? "Tamamlanma: "+j.completed_at : "Sohbet güncellemesi: "+j.conversation_updated_at}</small></li>)}</ul>
    {selected&&<article className="task-detail"><h3>{selected.title}</h3><p>{label(selected.status)} · yürütme yok</p>
      {selected.error&&<p role="alert">{selected.error}</p>}{selected.draft&&<><h4>{selected.draft.objective}</h4><ol>{selected.draft.steps.map((s,i)=><li key={i}>{s.action} <small>({s.proposed_capability})</small></li>)}</ol>
        {selected.draft.prerequisites.length>0&&<><h4>Ön koşullar</h4><ul>{selected.draft.prerequisites.map((s,i)=><li key={i}>{s}</li>)}</ul></>}</>}
      {selected.status==="completed"&&selected.draft&&!selected.error&&
        <button type="button" disabled={exporting} onClick={()=>void exportReport(selected.request_id,false)}>Plan raporunu indir</button>}
      <button type="button" disabled={!canOpen} onClick={()=>onOpen(selected.conversation_id)}>Sohbeti aç</button></article>}
    {preview&&<details className="task-detail" aria-label="Kontrollü işlem önizlemesi">
      <summary>Kontrollü işlem önizlemesi · yürütme kapalı</summary>
      <h3>AURA pencere listesi (pilot)</h3>
      <p>Bu sabit aday, bir model planının onayı veya çalıştırılması değildir.</p>
      <dl><dt>İşlem</dt><dd>{preview.capability}</dd><dt>Kaynak</dt><dd>{preview.resource}</dd>
        <dt>Parametreler</dt><dd><code>{JSON.stringify(preview.payload)}</code></dd>
        <dt>Etki</dt><dd>Salt okunur · Risk {preview.risk_level}</dd></dl>
      <p>{preview.provider_record_ready?"Kayıtlı çalışan hazır (gerçek yürütme kanıtı değil).":"Doğrulanmış çalışan kaydı hazır değil."}</p>
      <p>{preview.owner_scope_selected?"Yerel sahip kapsamı seçili (işlem onayı değil).":"Yerel sahip kapsamı seçili değil."}</p>
      <ul><li>Motor gözlem modunda.</li><li>Native çalışan kabulü ve izolasyonu henüz doğrulanmadı.</li>
        <li>Gerçek AURA motoru ve bütünlüğü doğrulanmadı.</li><li>Kesin işlem onayı ayrıca gereklidir; bu sürümde verilemez.</li></ul>
      <p>Hiçbir pencere okunmadı, işlem başlatılmadı.</p>
    </details>}
    <h3>Motor görevleri (salt okunur)</h3>{native==="denied"&&<p>Motor görevleri için yetkili yerel bağlantı yok.</p>}
    {native==="ready"&&<><p>Yalnızca bu oturuma açıkça izin verilmiş görevler.</p><ul className="task-list">{goals.map(g=><li key={g.id}><button type="button" onClick={()=>setChoice({id:g.id,native:true})}>{g.title} · {g.state}</button></li>)}</ul></>}
    {goal&&<article className="task-detail"><h3>{goal.title} · {goal.state}</h3><p>Kayıtlı başarılı işlem: {goal.succeeded_actions}/{goal.registered_actions} (plan ilerlemesi değildir)</p>
       {goal.error&&<p role="alert">{goal.error}</p>}<p>Zamanlayıcı: {goal.scheduler?goal.scheduler.state:"Etkin atama yok"}</p>
       {goal.scheduler?.error&&<p>{goal.scheduler.error}</p>}<h4>İşlem geçmişi</h4>{goal.history_truncated&&<p>Son 100 işlem.</p>}
       <ul>{goal.history?.map(a=><li key={a.sequence}>#{a.sequence} · {a.state} · Deneme: {a.attempts}{a.error?" · "+a.error:""}</li>)}</ul>
       <button type="button" disabled={exporting} onClick={()=>void exportReport(goal.id,true)}>Motor gözlem raporunu indir</button></article>}
    {reportHash&&<p role="status" className="task-report-hash">Rapor SHA-256: <code>{reportHash}</code></p>}
  </section>
}
