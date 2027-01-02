// Dosya Yolu: REPO_ROOT/webui/src/OfficePreview.tsx
// Amac: Açık seçilen yerel DOCX/XLSX için kayıt yapmayan metin önizlemesi
// Modul - React TypeScript | BURAK DEV STANDARD
import {useEffect,useRef,useState} from "react";

import {MAX_OFFICE_BYTES,readOfficePreview} from "./officePreviewContract";
import type {Kind,Preview} from "./officePreviewContract";
type Selected={file:File;kind:Kind};

export function OfficePreview({csrf}:{csrf:string}){
  const [selected,setSelected]=useState<Selected|null>(null),[preview,setPreview]=useState<Preview|null>(null);
  const [busy,setBusy]=useState(false),[notice,setNotice]=useState("");
  const pending=useRef<AbortController|null>(null),input=useRef<HTMLInputElement>(null);
  function abort(){pending.current?.abort();pending.current=null;}
  useEffect(()=>{setSelected(null);setPreview(null);setBusy(false);setNotice("");if(input.current)input.current.value="";
    return abort;},[csrf]);
  function select(file:File|null){
    abort();setSelected(null);setPreview(null);setNotice("");setBusy(false);
    if(!file)return;
    const extension=file.name.toLowerCase().split(".").pop();
    if((extension!=="docx"&&extension!=="xlsx")||file.size<1||file.size>MAX_OFFICE_BYTES){
      setNotice("En fazla 4 MiB makrosuz DOCX veya XLSX seç.");return;
    }
    setSelected({file,kind:extension});
  }
  async function run(){
    if(!selected||pending.current)return;
    const controller=new AbortController();pending.current=controller;setBusy(true);setPreview(null);setNotice("");
    const timer=window.setTimeout(()=>controller.abort(),30000);
    try{
      const bytes=await selected.file.arrayBuffer();
      if(bytes.byteLength!==selected.file.size||bytes.byteLength>MAX_OFFICE_BYTES)throw Error();
      const hash=new Uint8Array(await crypto.subtle.digest("SHA-256",bytes));
      const sha=Array.from(hash,b=>b.toString(16).padStart(2,"0")).join("");
      if(controller.signal.aborted||pending.current!==controller)return;
      const response=await fetch("/api/knowledge/office/preview",{method:"POST",credentials:"same-origin",cache:"no-store",
        signal:controller.signal,headers:{"Content-Type":"application/octet-stream","X-Nova10-CSRF":csrf,
          "X-Nova10-Office-Kind":selected.kind,"X-Nova10-Office-SHA256":sha,"X-Nova10-Office-Confirm":"yes"},body:bytes});
      if(!response.ok)throw Error();
      const result=readOfficePreview(await response.json(),sha,selected.kind);
      if(!result)throw Error();
      if(!controller.signal.aborted&&pending.current===controller)setPreview(result);
    }catch{
      if(pending.current===controller)setNotice("Belge işlenemedi veya izin sona erdi. Dosya kaydedilmedi.");
    }finally{window.clearTimeout(timer);if(pending.current===controller){pending.current=null;setBusy(false);}}
  }
  return <section className="settings-card nova-settings-field" aria-label="Yerel Office önizleme">
    <h3>Yerel Word / Excel önizleme</h3>
    <p>Seçili DOCX/XLSX metnini oku. Dosya kaydedilmez, modele ya da dışarı gönderilmez; Excel formülleri çalıştırılmaz.</p>
    <input ref={input} aria-label="Office dosyası" type="file" accept=".docx,.xlsx"
      onChange={e=>select(e.currentTarget.files?.[0]??null)}/>
    <button type="button" disabled={!selected||busy} onClick={()=>void run()}>Office metnini oku</button>
    <button type="button" onClick={()=>{select(null);if(input.current)input.current.value="";}}>Office önizlemeyi temizle</button>
    {busy&&<p role="status">Yerel belge okunuyor…</p>}
    {notice&&<p role="status">{notice}</p>}
    {preview&&<><p>Kaynak SHA-256: {preview.source_sha256}</p>
      <p>{preview.kind.toUpperCase()} · {preview.lines} metin satırı/bölümü · {preview.formula_cells} hesaplanmamış formül</p>
      <pre aria-label="Office metni" style={{whiteSpace:"pre-wrap",overflowWrap:"anywhere"}}>{preview.text||"Metin bulunamadı."}</pre>
      <small>Yerleşim, biçimlendirme, gizli sayfalar ve gömülü nesneler gösterilmez. Excel sayı/tarih değerleri hamdır.</small></>}
  </section>;
}
