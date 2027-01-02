import {PartRequestIntake} from "./PartRequestIntake";
import type {IntakeOcrTransfer} from "./intakeOcr";
// Dosya Yolu: REPO_ROOT/webui/src/ProjectFiles.tsx
// Amac: Kullanici secili proje dosya kopyalari
// Modul - React View | Version: 0.1.0
// Bagimli Oldugu Katman: Workspace API
// No host path resolution or model ingestion.
import {useEffect, useState} from "react";
import {PROJECT_ID} from "./projectApi";
import type {Project} from "./projectApi";

export type Resource = {id:string;project_id:string;name:string;size:number;sha256:string;created_at:string};
const limit = 256 * 1024;
const formatSize = (n:number) => n >= 1024 ? (n/1024).toFixed(1)+" KB" : n+" bayt";
export function meta(raw:unknown, project:string):Resource {
  if (!raw || typeof raw!=="object") throw Error("FILE_INVALID");
  const r=raw as Resource;
  if (!PROJECT_ID.test(r.id) || r.project_id!==project || typeof r.name!=="string" ||
      !r.name || /[\\/:*?"<>|]/.test(r.name) || !/\.(txt|md|csv|json|log)$/i.test(r.name) ||
      !Number.isInteger(r.size) || r.size<=0 || r.size>limit ||
      typeof r.sha256!=="string" || !/^[a-f0-9]{64}$/.test(r.sha256) ||
      typeof r.created_at!=="string") throw Error("FILE_INVALID");
  return r;
}
export async function request(csrf:string, path:string, body?:object, signal?:AbortSignal) {
  const response=await fetch(path,{credentials:"same-origin",cache:"no-store",signal,
    method:body?"POST":"GET",headers:{"X-Nova10-CSRF":csrf,...(body?{"Content-Type":"application/json"}:{})},
    ...(body?{body:JSON.stringify(body)}:{})});
  const result=await response.json();
  if (!response.ok || result.ok!==true) throw Error(result.error==="FILE_EXISTS"?
    "Bu isimde bir dosya zaten var. Üzerine yazılmadı.":response.status===409?
    "Dosya sınırı veya çakışma.": "Dosya işlemi başarısız oldu.");
  return result;
}
async function encode(file:File) {
  if (!file.size || file.size>limit || !/\.(txt|md|csv|json|log)$/i.test(file.name))
    throw Error("Yalnızca 256 KB veya daha küçük, boş olmayan UTF-8 metin dosyaları desteklenir.");
  const bytes=new Uint8Array(await file.arrayBuffer());
  let binary="";
  for(let i=0;i<bytes.length;i+=8192) binary+=String.fromCharCode(...bytes.subarray(i,i+8192));
  return btoa(binary);
}

export function ProjectFileList({csrf,project}:{csrf:string;project:Project}) {
  const path="/api/projects/"+project.id+"/files";
  const [rows,setRows]=useState<Resource[]>([]);
  const [busy,setBusy]=useState(false);
  const [error,setError]=useState("");
  const [chosen,setChosen]=useState<File|null>(null);
  const [preview,setPreview]=useState<{name:string;text:string}|null>(null);
  const [removal,setRemoval]=useState<Resource|null>(null);
  const [generation,setGeneration]=useState(0);
  useEffect(()=>{
    const controller=new AbortController();
    setError(""); setRows([]);
    request(csrf,path,undefined,controller.signal).then(result=>{
      if(!Array.isArray(result.files)||result.files.length>32) throw Error("FILE_INVALID");
      setRows(result.files.map((r:unknown)=>meta(r,project.id)));
    }).catch(()=>{if(!controller.signal.aborted) setError("Dosyalar okunamadı.");});
    return ()=>controller.abort();
  },[csrf,path,project.id,generation]);
  const operate=async (fn:()=>Promise<void>)=>{
    setBusy(true);setError("");
    try {await fn();}catch(e){setError(e instanceof Error?e.message:"Dosya işlemi başarısız oldu.");}
    finally{setBusy(false);}
  };
  const content=async (r:Resource)=>{
    const result=await request(csrf,path+"/"+r.id);
    const f=meta(result.file,project.id);
    if(f.id!==r.id || f.sha256!==r.sha256 || f.size!==r.size || f.name!==r.name ||
        typeof result.file.content_base64!=="string" || result.file.content_base64.length>4*Math.ceil(limit/3))
      throw Error("Dosya bütünlüğü doğrulanamadı.");
    const bytes=Uint8Array.from(atob(result.file.content_base64),ch=>ch.charCodeAt(0));
    const digest=Array.from(new Uint8Array(await crypto.subtle.digest("SHA-256",bytes)),b=>b.toString(16).padStart(2,"0")).join("");
    if(bytes.length!==r.size || digest!==r.sha256) throw Error("Dosya bütünlüğü doğrulanamadı.");
    return bytes;
  };
  return <section className="nova-project-files" aria-label="Proje kaynakları">
    <h3>Proje kaynakları</h3>
    <p>{project.name} · {rows.length}/32 dosya · {formatSize(rows.reduce((n,r)=>n+r.size,0))} / 4 MB</p>
    <p>TXT, MD, CSV, JSON ve LOG; dosya başına 256 KB. Yalnızca seçtiğin dosyanın kopyası saklanır; modele otomatik gönderilmez.</p>
    <label>Dosya seç <input aria-label="Dosya seç" type="file" accept=".txt,.md,.csv,.json,.log" disabled={busy}
      onChange={e=>setChosen(e.currentTarget.files?.[0]??null)} key={generation}/></label>
    <button type="button" disabled={!chosen||busy} onClick={()=>void operate(async()=>{
      if(!chosen)return;
      await request(csrf,path,{name:chosen.name,content_base64:await encode(chosen)});
      setChosen(null);setGeneration(n=>n+1);
    })}>Projeye kopyala</button>
    {error&&<p role="alert">{error}</p>}
    {!rows.length?<p>Henüz dosya yok.</p>:<ul aria-label="Proje dosyaları">{rows.map(r=><li key={r.id}>
      <strong>{r.name}</strong> <small>{formatSize(r.size)} · SHA-256 {r.sha256.slice(0,12)}…</small>
      <div className="nova-file-actions">
        <button disabled={busy} onClick={()=>void operate(async()=>{
          const bytes=await content(r);
          const text=new TextDecoder("utf-8",{fatal:true}).decode(bytes);
          setPreview({name:r.name,text:text.length>16384?text.slice(0,16384)+"\n… (önizleme sınırı)":text});
        })} type="button">Önizle</button>
        <button disabled={busy} onClick={()=>void operate(async()=>{
          const bytes=await content(r);
          const url=URL.createObjectURL(new Blob([bytes],{type:"application/octet-stream"}));
          const a=document.createElement("a");a.href=url;a.download=r.name;document.body.append(a);a.click();a.remove();
          window.setTimeout(()=>URL.revokeObjectURL(url),1000);
        })} type="button">İndir</button>
        <button disabled={busy} type="button" onClick={()=>setRemoval(r)}>Kaldır</button>
      </div>
    </li>)}</ul>}
    {preview&&<div className="nova-file-preview"><h4>{preview.name}</h4><button type="button" onClick={()=>setPreview(null)}>Önizlemeyi kapat</button><pre>{preview.text}</pre></div>}
    {removal&&<div role="alertdialog" aria-label="Kopyayı kaldır">
      <p>{removal.name} proje içindeki kopyadan kaldırılacak. Orijinal dosyan değişmez.</p>
      <button type="button" disabled={busy} onClick={()=>void operate(async()=>{
        await request(csrf,path+"/"+removal.id+"/delete",{confirm:true});
        setRemoval(null);setPreview(null);setChosen(null);setGeneration(n=>n+1);
      })}>Kopyayı kaldır</button>
      <button type="button" disabled={busy} onClick={()=>setRemoval(null)}>Vazgeç</button>
    </div>}
  </section>;
}
export function FilesPanel({csrf,projects,intakeTransfer,onIntakeHandled,intakePng,intakePdf}:{csrf:string;projects:Project[];intakeTransfer?:IntakeOcrTransfer|null;onIntakeHandled?:()=>void;intakePng?:boolean;intakePdf?:boolean}) {
  const [id,setId]=useState("");
  const project=projects.find(p=>p.id===id);
  return <section className="nova-project-home nova-files-page" aria-label="Dosyalar">
    <h2>Dosyalar</h2>
    <PartRequestIntake key={csrf} transfer={intakeTransfer} onTransferHandled={onIntakeHandled} intakePng={intakePng} intakePdf={intakePdf}/>
    <label>Proje <select aria-label="Dosya projesi" value={id} onChange={e=>setId(e.target.value)}>
      <option value="">Proje seç</option>
      {projects.map(p=><option key={p.id} value={p.id}>{p.name}</option>)}
    </select></label>
    {project?<ProjectFileList key={csrf+project.id} csrf={csrf} project={project}/>:<p>Kaynaklarını görmek veya dosya eklemek için bir proje seç.</p>}
  </section>;
}
