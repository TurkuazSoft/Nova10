// Dosya Yolu: REPO_ROOT/webui/src/ProjectNotes.tsx
// Amac: Proje notlari ve acik secimli mesaja not referansi
// Modul - React View | Version: 0.1.0
// Bagimli Oldugu Katman: Workspace
import {useEffect,useState} from "react";

export type NoteMeta={id:string;project_id:string;title:string;sha256:string;updated_at:string;size:number};
export type NoteRef=Omit<NoteMeta,"updated_at">&{excerpt_bytes:number;truncated:boolean};
const id=/^[A-Za-z0-9_-]{32}$/;
function meta(v:any,p:string):NoteMeta{
  if(!v||typeof v.id!=="string"||!id.test(v.id)||v.project_id!==p||typeof v.title!=="string"||
     !v.title||v.title.length>120||typeof v.sha256!=="string"||!/^[a-f0-9]{64}$/.test(v.sha256)||
     !Number.isInteger(v.size)||v.size<1||v.size>8192||typeof v.updated_at!=="string")throw Error("NOTE_INVALID");
  return v;
}
export function parseNoteRefs(raw:unknown):NoteRef[]{
  if(!Array.isArray(raw)||raw.length>2)throw Error("NOTE_REF_INVALID");
  return raw.map(v=>{if(!v||typeof v.project_id!=="string"||!id.test(v.project_id))throw Error("NOTE_REF_INVALID");
    meta({...v,updated_at:""},v.project_id);
    if(!Number.isInteger(v.excerpt_bytes)||v.excerpt_bytes<=0||v.excerpt_bytes>Math.min(4096,v.size)||
       typeof v.truncated!=="boolean"||v.truncated!==(v.excerpt_bytes<v.size))throw Error("NOTE_REF_INVALID");
    return v as NoteRef;});
}
async function call(csrf:string,project:string,suffix="",method="GET",body?:object,signal?:AbortSignal){
  if(!id.test(project))throw Error("NOTE_SCOPE_INVALID");
  const res=await fetch("/api/projects/"+project+"/notes"+suffix,{credentials:"same-origin",cache:"no-store",method,signal,
    headers:{"X-Nova10-CSRF":csrf,...(body?{"Content-Type":"application/json"}:{})},...(body?{body:JSON.stringify(body)}:{})});
  const r=await res.json();
  if(!res.ok||r.ok!==true)throw Error("Not işlemi doğrulanamadı. Not başka bir oturumda değiştirilmiş olabilir.");
  return r;
}
function useNotes(csrf:string,project:string,enabled:boolean,generation:number){
  const [rows,setRows]=useState<NoteMeta[]>([]),[error,setError]=useState(""),[loading,setLoading]=useState(false);
  useEffect(()=>{if(!enabled)return;const c=new AbortController();setRows([]);setError("");setLoading(true);
    call(csrf,project,"","GET",undefined,c.signal).then(r=>{if(!Array.isArray(r.notes)||r.notes.length>32)throw Error("NOTE_INVALID");
      if(!c.signal.aborted)setRows(r.notes.map((v:unknown)=>meta(v,project)));}).catch(()=>{if(!c.signal.aborted)setError("Notlar okunamadı.");})
      .finally(()=>{if(!c.signal.aborted)setLoading(false);});return()=>c.abort();
  },[csrf,project,enabled,generation]);
  return {rows,error,loading};
}
export function ProjectNotes({csrf,projectId}:{csrf:string;projectId:string}){
  const [generation,setGeneration]=useState(0),[current,setCurrent]=useState<NoteMeta|null>(null),
    [title,setTitle]=useState(""),[body,setBody]=useState(""),[editing,setEditing]=useState(false),
    [busy,setBusy]=useState(false),[error,setError]=useState("");
  const {rows,error:readError,loading}=useNotes(csrf,projectId,true,generation);
  const run=async(fn:()=>Promise<void>)=>{setBusy(true);setError("");try{await fn();}catch(e){setError(e instanceof Error?e.message:"Not işlemi başarısız.");}finally{setBusy(false);}};
  const fresh=()=>{setCurrent(null);setTitle("");setBody("");setEditing(true);setError("");};
  return <section className="nova-project-files" aria-label="Proje notları">
    <h3>Proje notları</h3><p>Notlar yereldir. Yalnızca mesajda açıkça seçersen modele referans olarak gider.</p>
    <button type="button" onClick={fresh} disabled={busy}>Yeni not</button>
    {(error||readError)&&<p role="alert">{error||readError}</p>}{loading&&<p role="status">Notlar yükleniyor…</p>}
    <ul>{rows.map(r=><li key={r.id}><strong>{r.title}</strong><small> · {r.size} bayt</small>
      <button type="button" disabled={busy} onClick={()=>void run(async()=>{const n=(await call(csrf,projectId,"/"+r.id)).note;const m=meta(n,projectId);
        if(m.id!==r.id||typeof n.body!=="string")throw Error("Not okunamadı.");
        setCurrent(m);setTitle(m.title);setBody(n.body);setEditing(true);})}>Notu düzenle</button>
      <button type="button" disabled={busy} onClick={()=>{if(window.confirm(r.title+" notu silinsin mi?"))void run(async()=>{
        await call(csrf,projectId,"/"+r.id+"/delete","POST",{confirm:true,expected_sha256:r.sha256});
        if(current?.id===r.id){setEditing(false);setCurrent(null);}setGeneration(v=>v+1);});}}>Notu sil</button></li>)}</ul>
    {editing&&<form onSubmit={e=>{e.preventDefault();void run(async()=>{
      await call(csrf,projectId,current?"/"+current.id:"",current?"PATCH":"POST",{title,body,...(current?{expected_sha256:current.sha256}:{})});
      setEditing(false);setCurrent(null);setGeneration(v=>v+1);});}}>
      <label>Not başlığı<input aria-label="Not başlığı" maxLength={120} value={title} onChange={e=>setTitle(e.target.value)} required/></label>
      <label>Not metni<textarea aria-label="Not metni" rows={7} maxLength={8192} value={body} onChange={e=>setBody(e.target.value)} required/></label>
      <button type="submit" disabled={busy||!title.trim()||!body.trim()||new TextEncoder().encode(body.trim()).length>8192}>Notu kaydet</button>
      <button type="button" disabled={busy} onClick={()=>setEditing(false)}>Vazgeç</button>
    </form>}
  </section>;
}
export function ChatNotePicker({csrf,projectId,selected,onChange,busy,maxCount}:{csrf:string;projectId:string;selected:NoteMeta[];onChange:(r:NoteMeta[])=>void;busy:boolean;maxCount:number}){
  const [open,setOpen]=useState(false);const {rows,error,loading}=useNotes(csrf,projectId,open,0);
  return <div className="nova-chat-file-picker"><button type="button" disabled={busy} aria-expanded={open} onClick={()=>setOpen(!open)}>Bu mesaja not ekle</button>
    {selected.length>0&&<div aria-label="Seçili notlar">{selected.map(r=><span key={r.id}>{r.title}<button type="button" disabled={busy} aria-label={r.title+" not seçimini kaldır"} onClick={()=>onChange(selected.filter(x=>x.id!==r.id))}>×</button></span>)}</div>}
    {open&&<section aria-label="Mesaj notu seçimi" className="nova-chat-file-panel"><p>Dosya ve not toplam en fazla iki referans. Notun ilk 4096 UTF-8 baytı yalnızca bu mesaja eklenir.</p>
    {loading&&<p>Notlar yükleniyor…</p>}{error&&<p role="alert">{error}</p>}
    {!loading&&!rows.length&&<p>Önce proje notu oluştur.</p>}
    {rows.map(r=>{const checked=selected.some(x=>x.id===r.id&&x.sha256===r.sha256);
      return <label key={r.id}><input type="checkbox" checked={checked} disabled={busy||(!checked&&selected.length>=maxCount)} onChange={e=>onChange(e.target.checked?[...selected,r]:selected.filter(x=>x.id!==r.id))}/>{r.title}</label>;})}
    <button type="button" onClick={()=>setOpen(false)}>Not seçimini kapat</button></section>}
  </div>;
}
