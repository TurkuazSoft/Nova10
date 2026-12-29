// Dosya Yolu: REPO_ROOT/webui/src/TasksPanel.tsx
// Amac: Kalici Work taslaklari ve yetkili motor durumlari
// Modul - View TypeScript | Version: 0.1.0
// Bagimli Oldugu Katman: Workspace API
import { useEffect, useState } from "react";
type Draft = { objective: string; steps: {action:string; proposed_capability:string}[]; prerequisites:string[] };
type Job = { request_id:string; conversation_id:string; title:string; status:string; error:string|null; completed_at:string|null; conversation_updated_at:string; objective?:string|null; draft?:Draft|null };
type Goal = {id:string;title:string;state:string;updated_at:string;error:string|null;registered_actions?:number;succeeded_actions?:number;history?:{sequence:number;state:string;error:string|null;attempts:number;updated_at:string}[];history_truncated?:boolean;scheduler?:{state:string;error:string|null}};
const validId = /^[A-Za-z0-9_-]{32}$/;
const label = (s:string) => ({running:"Plan hazırlanıyor",completed:"Taslak hazır",failed:"Başarısız / iptal"}[s] ?? s);
export function TasksPanel({csrf,canCreate,canOpen,onCreate,onOpen}:{csrf:string;canCreate:boolean;canOpen:boolean;onCreate:()=>void;onOpen:(id:string)=>void}) {
  const [jobs,setJobs]=useState<Job[]>([]), [goals,setGoals]=useState<Goal[]>([]);
  const [native,setNative]=useState("loading"), [selected,setSelected]=useState<Job|null>(null);
  const [goal,setGoal]=useState<Goal|null>(null), [error,setError]=useState(""), [loading,setLoading]=useState(true);
  const [truncated,setTruncated]=useState(false), [refresh,setRefresh]=useState(0);
  const [choice,setChoice]=useState<{id:string;native:boolean}|null>(null);
  useEffect(()=>{
    const signal=new AbortController();
    setLoading(true);setError("");setNative("loading");setGoals([]);setSelected(null);setGoal(null);
    async function load(){
      const options={credentials:"same-origin" as const,cache:"no-store" as const,headers:{"X-Nova10-CSRF":csrf},signal:signal.signal};
      try{
        const r=await fetch("/api/tasks",options), j=await r.json();
        if(!r.ok || j.ok!==true || !Array.isArray(j.rows) || j.rows.length>100 || !j.rows.every((x:Job)=>validId.test(x.request_id)&&validId.test(x.conversation_id)))throw Error();
        if(!signal.signal.aborted){setJobs(j.rows);setTruncated(j.truncated===true);}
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
      }catch{if(!signal.signal.aborted){setJobs([]);setGoals([]);setNative("error");setError("Görev kaydı okunamadı veya yetki sona erdi.");}}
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
      <button type="button" disabled={!canOpen} onClick={()=>onOpen(selected.conversation_id)}>Sohbeti aç</button></article>}
    <h3>Motor görevleri (salt okunur)</h3>{native==="denied"&&<p>Motor görevleri için yetkili yerel bağlantı yok.</p>}
    {native==="ready"&&<><p>Yalnızca bu oturuma açıkça izin verilmiş görevler.</p><ul className="task-list">{goals.map(g=><li key={g.id}><button type="button" onClick={()=>setChoice({id:g.id,native:true})}>{g.title} · {g.state}</button></li>)}</ul></>}
    {goal&&<article className="task-detail"><h3>{goal.title} · {goal.state}</h3><p>Kayıtlı başarılı işlem: {goal.succeeded_actions}/{goal.registered_actions} (plan ilerlemesi değildir)</p>
       {goal.error&&<p role="alert">{goal.error}</p>}<p>Zamanlayıcı: {goal.scheduler?goal.scheduler.state:"Etkin atama yok"}</p>
       {goal.scheduler?.error&&<p>{goal.scheduler.error}</p>}<h4>İşlem geçmişi</h4>{goal.history_truncated&&<p>Son 100 işlem.</p>}
       <ul>{goal.history?.map(a=><li key={a.sequence}>#{a.sequence} · {a.state} · Deneme: {a.attempts}{a.error?" · "+a.error:""}</li>)}</ul></article>}
  </section>
}
