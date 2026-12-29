// Dosya Yolu: REPO_ROOT/webui/src/ChatFilePicker.tsx
// Amac: Yalniz bu sohbet mesaji icin kullanici secimli dosya kopyasi
// Modul - View React TypeScript | Version: 0.1.0
// Bagimli Oldugu Katman: Workspace
import {useEffect,useState} from "react";
import {meta,request} from "./ProjectFiles";
import type {Resource} from "./ProjectFiles";

export type FileRef={id:string;project_id:string;name:string;sha256:string;size:number;excerpt_bytes:number;truncated:boolean};
export function parseFileRefs(raw:unknown):FileRef[]{
  if(!Array.isArray(raw)||raw.length>2)throw Error("INVALID_FILE_REFS");
  return raw.map(v=>{
    if(!v||typeof v.project_id!=="string"||!/^[A-Za-z0-9_-]{32}$/.test(v.project_id))throw Error("INVALID_FILE_REFS");
    meta({...v,created_at:""},v.project_id);
    if(!Number.isInteger(v.excerpt_bytes)||v.excerpt_bytes<=0||v.excerpt_bytes>Math.min(4096,v.size)||
      typeof v.truncated!=="boolean"||v.truncated!==(v.excerpt_bytes<v.size))throw Error("INVALID_FILE_REFS");
    return v as FileRef;
  });
}

export function ChatFilePicker({csrf,projectId,selected,onChange,busy,maxCount=2}:{csrf:string;projectId:string;selected:Resource[];onChange:(r:Resource[])=>void;busy:boolean;maxCount?:number}){
  const [open,setOpen]=useState(false),[rows,setRows]=useState<Resource[]>([]),[error,setError]=useState(""),[loading,setLoading]=useState(false);
  useEffect(()=>{
    if(!open)return;
    const c=new AbortController();
    setLoading(true);setError("");setRows([]);
    request(csrf,"/api/projects/"+projectId+"/files",undefined,c.signal).then(r=>{
      if(!Array.isArray(r.files)||r.files.length>32)throw Error("FILE_INVALID");
      if(!c.signal.aborted)setRows(r.files.map((v:unknown)=>meta(v,projectId)));
    }).catch(()=>{if(!c.signal.aborted)setError("Proje dosyaları okunamadı.");}).finally(()=>{if(!c.signal.aborted)setLoading(false);});
    return ()=>c.abort();
  },[open,projectId,csrf]);
  return <div className="nova-chat-file-picker">
    <button type="button" disabled={busy} aria-expanded={open} onClick={()=>setOpen(!open)}>Bu mesaja dosya ekle</button>
    {selected.length>0&&<div aria-label="Seçili dosyalar">{selected.map(r=><span key={r.id}>{r.name}{r.size>4096?" (ilk 4 KB)":" "}<button type="button" disabled={busy} aria-label={r.name+" seçimini kaldır"} onClick={()=>onChange(selected.filter(x=>x.id!==r.id))}>×</button></span>)}</div>}
    {open&&<section aria-label="Mesaj dosyası seçimi" className="nova-chat-file-panel">
      <p>Yalnız bağlı projedeki metin kopyaları. En fazla iki dosyanın ilk 4096 UTF-8 baytı sadece bu mesajda yerel modele referans olarak gider. Gönderilmeden dosya içeriği okunmaz.</p>
      {loading&&<p role="status">Dosyalar yükleniyor…</p>}{error&&<p role="alert">{error}</p>}
      {!loading&&!error&&!rows.length&&<p>Önce proje kaynaklarına dosya kopyala.</p>}
      {rows.map(r=>{const checked=selected.some(x=>x.id===r.id&&x.sha256===r.sha256);
        return <label key={r.id}><input type="checkbox" checked={checked} disabled={busy||(!checked&&selected.length>=maxCount)} onChange={e=>onChange(e.target.checked?[...selected,r]:selected.filter(x=>x.id!==r.id))}/>{r.name} · {r.size} bayt</label>})}
      <button type="button" onClick={()=>setOpen(false)}>Dosya seçimini kapat</button>
    </section>}
  </div>;
}
