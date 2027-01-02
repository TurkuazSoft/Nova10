// Dosya Yolu: REPO_ROOT/webui/src/KnowledgeAdmin.tsx
// Amac: Ayrı yerel yönetim kapsamında PDF koleksiyon ve sayfa düzeltme.
// Modul - View React TypeScript | BURAK DEV STANDARD
import { useEffect, useRef, useState } from "react";
import {OfficePreview} from "./OfficePreview";
import { KnowledgeLookupGrant } from "./KnowledgeLookup";
import { checkOcrHeader, fingerprint, MAX_OCR_PNG, readKnowledgeJob, isOcrJob, canOpenOcrIntake } from "./knowledgeJobs";
import type { KnowledgeJob } from "./knowledgeJobs";
import {selectedOcrTransfer} from "./intakeOcr";
import type {IntakeOcrTransfer} from "./intakeOcr";

const MAX_PDF = 16 * 1024 * 1024;
const MAX_BACKUP = 64 * 1024 * 1024;
type Collection = { id:string; label:string; documents:number };
type Document = {sha256:string; name:string; parser:string; state:string; pages:number; text_pages:number; source_bytes:number; revisions:number; ocr_performed:false};
type Page = {sha256:string; name:string; page:number; page_count:number; original_text:string; original_sha:string; text:string; text_sha:string; revision:number; ocr_performed:false};
type Match = {sha256:string;name:string;page:number;matched_text:string;excerpt:string;revision:number};
type Selected = {file:File;sha:string};
const SHA=/^[a-f0-9]{64}$/;
const ID=/^[a-f0-9]{32}$/;

function toBase64(bytes:ArrayBuffer) {
  const data=new Uint8Array(bytes);
  let raw="";
  for (let offset=0;offset<data.length;offset+=16384) raw+=String.fromCharCode(...data.subarray(offset,offset+16384));
  return btoa(raw);
}
function boundedText(value:unknown,cap:number):value is string {
  return typeof value==="string"&&value.length<=cap;
}
function integer(value:unknown,min:number,max:number):value is number {
  return typeof value==="number"&&Number.isInteger(value)&&value>=min&&value<=max;
}
function object(value:unknown):value is Record<string,unknown> {
  return typeof value==="object"&&value!==null&&!Array.isArray(value);
}
function readCollections(value:unknown):Collection[] {
  if(!Array.isArray(value)||value.length>32)throw new Error("Koleksiyon listesi doğrulanamadı.");
  return value.map(row=>{
    if(!object(row)||!boundedText(row.id,32)||!ID.test(row.id)||!boundedText(row.label,256)||!integer(row.documents,0,128))throw new Error("Koleksiyon listesi doğrulanamadı.");
    return {id:row.id,label:row.label,documents:row.documents};
  });
}
function readDocuments(value:unknown):Document[] {
  if(!Array.isArray(value)||value.length>128)throw new Error("Belge listesi doğrulanamadı.");
  return value.map(row=>{
    if(!object(row)||!boundedText(row.sha256,64)||!SHA.test(row.sha256)||!boundedText(row.name,256)||
      !boundedText(row.parser,32)||!boundedText(row.state,32)||!integer(row.pages,1,100)||
      !integer(row.text_pages,0,row.pages)||!integer(row.source_bytes,0,MAX_PDF)||!integer(row.revisions,0,1600)||row.ocr_performed!==false)throw new Error("Belge listesi doğrulanamadı.");
    return {sha256:row.sha256,name:row.name,parser:row.parser,state:row.state,pages:row.pages,text_pages:row.text_pages,
      source_bytes:row.source_bytes,revisions:row.revisions,ocr_performed:false};
  });
}
function readPage(value:unknown):Page {
  if(!object(value)||!boundedText(value.sha256,64)||!SHA.test(value.sha256)||!boundedText(value.name,256)||
    !integer(value.page_count,1,100)||!integer(value.page,1,value.page_count)||!boundedText(value.original_text,32768)||
    !boundedText(value.text,32768)||!boundedText(value.original_sha,64)||!SHA.test(value.original_sha)||
    !boundedText(value.text_sha,64)||!SHA.test(value.text_sha)||!integer(value.revision,0,16)||value.ocr_performed!==false)throw new Error("Sayfa doğrulanamadı.");
  return value as Page;
}
function readMatches(value:unknown):Match[] {
  if(!Array.isArray(value)||value.length>50)throw new Error("Arama sonucu doğrulanamadı.");
  return value.map(row=>{
    if(!object(row)||!boundedText(row.sha256,64)||!SHA.test(row.sha256)||!boundedText(row.name,256)||
      !boundedText(row.matched_text,64)||!boundedText(row.excerpt,224)||!integer(row.page,1,100)||!integer(row.revision,0,16))throw new Error("Arama sonucu doğrulanamadı.");
    return row as Match;
  });
}

export function KnowledgeAdmin({csrf,lookupEnabled=true,ocrEnabled=false,pdfOcrEnabled=false,officeEnabled=false,onIntake}:{csrf:string;lookupEnabled?:boolean;ocrEnabled?:boolean;pdfOcrEnabled?:boolean;officeEnabled?:boolean;onIntake?:(value:IntakeOcrTransfer)=>void}) {
  const [collections,setCollections]=useState<Collection[]>([]);
  const [collection,setCollection]=useState("");
  const [label,setLabel]=useState("");
  const [documents,setDocuments]=useState<Document[]>([]);
  const [selected,setSelected]=useState<Selected|null>(null);
  const [backup,setBackup]=useState<Selected|null>(null);
  const [job,setJob]=useState<KnowledgeJob|null>(null);
  const [ocrSelected,setOcrSelected]=useState<Selected|null>(null);
  const [serverBusy,setServerBusy]=useState(false);
  const [statusReady,setStatusReady]=useState(false);
  const [page,setPage]=useState<Page|null>(null);
  const [text,setText]=useState("");
  const [number,setNumber]=useState(1);
  const [sha,setSha]=useState("");
  const [query,setQuery]=useState("");
  const [matches,setMatches]=useState<Match[]>([]);
  const [busy,setBusy]=useState(false);
  const [notice,setNotice]=useState("");
  const [version,setVersion]=useState(0);
  const mounted=useRef(false);
  useEffect(()=>{mounted.current=true;return ()=>{mounted.current=false;};},[]);
  const working=serverBusy||job?.phase==="running"||job?.phase==="cancelling";
  const ocrJob=ocrEnabled&&statusReady&&job?.operation==="ocr_preview"?job:null;
  const pdfOcrJob=pdfOcrEnabled&&statusReady&&job?.operation==="ocr_pdf_preview"?job:null;
  const watchOcr=ocrJob?.phase==="completed"||pdfOcrJob?.phase==="completed";
  const pdfResult=pdfOcrJob?.phase==="completed"&&page&&pdfOcrJob.collection===collection&&
    pdfOcrJob.sha256===page.sha256&&pdfOcrJob.page===page.page&&pdfOcrJob.revision===page.revision&&
    pdfOcrJob.result?.original_page_sha===page.original_sha&&pdfOcrJob.result.prior_text_sha256===page.text_sha
    ?pdfOcrJob.result:null;

  const call=async(path:string,body?:unknown,signal?:AbortSignal)=>{
    const response=await fetch("/api/knowledge/"+path,{method:body===undefined?"GET":"POST",
      credentials:"same-origin",cache:"no-store",signal,headers:{"X-Nova10-CSRF":csrf,
      ...(body===undefined?{}:{"Content-Type":"application/json"})},
      ...(body===undefined?{}:{body:JSON.stringify(body)})});
    const payload:unknown=await response.json();
    if(!response.ok||!object(payload)||payload.ok!==true)throw new Error("İşlem reddedildi veya oturum sona erdi.");
    return payload;
  };
  useEffect(()=>{
    const abort=new AbortController();
    setStatusReady(false);
    void Promise.all([call("collections",undefined,abort.signal),call("status",undefined,abort.signal)]).then(async ([c,j])=>{
      if(abort.signal.aborted)return;
      const rows=readCollections(c.collections);
      setCollections(rows);setCollection(old=>rows.some(row=>row.id===old)?old:rows[0]?.id||"");
      const next=await readKnowledgeJob(j.job,ocrEnabled,pdfOcrEnabled);
      if(abort.signal.aborted)return;
      if(typeof j.busy!=="boolean")throw new Error("Belge görevi doğrulanamadı.");
      setServerBusy(j.busy);setJob(next);setStatusReady(true);
    }).catch(()=>{if(!abort.signal.aborted){setJob(null);setServerBusy(false);setStatusReady(false);setOcrSelected(null);setNotice("Bilgi tabanı okunamadı.");}});
    return ()=>abort.abort();
  },[csrf,version,ocrEnabled,pdfOcrEnabled]);
  useEffect(()=>{
    const abort=new AbortController();
    setDocuments([]);setSha("");setPage(null);setMatches([]);setSelected(null);setBackup(null);
    if(collection)void call("documents",{collection},abort.signal).then(response=>{
      if(!abort.signal.aborted)setDocuments(readDocuments(response.documents));
    }).catch(()=>{if(!abort.signal.aborted)setNotice("Belgeler okunamadı.");});
    return ()=>abort.abort();
  },[csrf,collection,version]);
  useEffect(()=>{
    if((!working&&!watchOcr)||busy)return;
    const abort=new AbortController();
    let timer:number|undefined;
    const poll=async()=>{
      try{
        const response=await call("status",undefined,abort.signal);
        if(abort.signal.aborted)return;
        const next=await readKnowledgeJob(response.job,ocrEnabled,pdfOcrEnabled);
        if(abort.signal.aborted)return;
        if(typeof response.busy!=="boolean")throw new Error("Belge görevi doğrulanamadı.");
        setJob(next);setServerBusy(response.busy);
        if(response.busy||next?.phase==="running"||next?.phase==="cancelling"||isOcrJob(next)&&next?.phase==="completed")timer=window.setTimeout(()=>void poll(),750);
        else if(!isOcrJob(next))setVersion(v=>v+1);
      }catch{if(!abort.signal.aborted){setJob(null);setServerBusy(false);setStatusReady(false);setOcrSelected(null);setNotice("Görev durumu okunamadı. Yenile ve oturumu kontrol et.");}}
    };
    timer=window.setTimeout(()=>void poll(),750);
    return ()=>{abort.abort();if(timer!==undefined)window.clearTimeout(timer);};
  },[csrf,working,watchOcr,busy,ocrEnabled,pdfOcrEnabled]);

  const perform=async(fn:()=>Promise<void>)=>{
    if(busy)return;
    setBusy(true);setNotice("");
    try{await fn();}catch(error){setNotice(error instanceof Error?error.message:"İşlem başarısız.");}
    finally{setBusy(false);}
  };
  const choose=async(file:File|null)=>{
    setSelected(null);
    if(!file)return;
    await perform(async()=>{
      if(file.size<5||file.size>MAX_PDF||!file.name.toLowerCase().endsWith(".pdf"))throw new Error("En fazla 16 MB PDF seç.");
      const bytes=await file.arrayBuffer();
      if(new TextDecoder().decode(bytes.slice(0,5))!=="%PDF-")throw new Error("Geçerli PDF seç.");
      setSelected({file,sha:await fingerprint(bytes)});
    });
  };
  const upload=()=>perform(async()=>{
    if(!selected||!collection||working)return;
    const bytes=await selected.file.arrayBuffer();
    const actual=await fingerprint(bytes);
    if(actual!==selected.sha)throw new Error("Belge değişmiş. Yeniden seç.");
    const result=await call("ingest",{collection,name:selected.file.name,source_sha256:actual,confirm:true,data_base64:toBase64(bytes)});
    setJob(await readKnowledgeJob(result,ocrEnabled,pdfOcrEnabled));setSelected(null);
  });
  const chooseOcr=async(file:File|null)=>{
    setOcrSelected(null);
    if(!file||!ocrEnabled||!statusReady||working||watchOcr)return;
    await perform(async()=>{
      if(file.size<33||file.size>MAX_OCR_PNG||!file.name.toLowerCase().endsWith(".png"))throw new Error("En fazla 8 MB PNG seç.");
      const bytes=await file.arrayBuffer();checkOcrHeader(bytes);
      setOcrSelected({file,sha:await fingerprint(bytes)});
    });
  };
  const previewOcr=()=>perform(async()=>{
    if(!ocrEnabled||!statusReady||!ocrSelected||working||watchOcr)return;
    const bytes=await ocrSelected.file.arrayBuffer();checkOcrHeader(bytes);
    const actual=await fingerprint(bytes);
    if(actual!==ocrSelected.sha)throw new Error("Görsel değişmiş. Yeniden seç.");
    const result=await call("ocr/preview",{source_sha256:actual,confirm:true,data_base64:toBase64(bytes)});
    const next=await readKnowledgeJob(result,true);
    if(next?.operation!=="ocr_preview"||next.sha256!==actual)throw new Error("OCR kaynağı uyuşmuyor.");
    setJob(next);setOcrSelected(null);
  });
  const previewPdfOcr=()=>perform(async()=>{
    if(!pdfOcrEnabled||!statusReady||!page||page.original_text.trim()||working||watchOcr)return;
    const selection={collection,sha256:page.sha256,page:page.page,expected_sha256:page.text_sha,
      expected_revision:page.revision,confirm:true};
    const next=await readKnowledgeJob(await call("ocr/pdf-preview",selection),ocrEnabled,true);
    if(next?.operation!=="ocr_pdf_preview"||next.collection!==selection.collection||
      next.sha256!==selection.sha256||next.page!==selection.page||next.revision!==selection.expected_revision)
      throw new Error("PDF OCR kaynağı uyuşmuyor.");
    setJob(next);
  });
  const openIntake=(current:KnowledgeJob)=>perform(async()=>{
    if(!onIntake||!canOpenOcrIntake(current,statusReady,busy,working))return;
    try{
      // Re-read current owner-bound status before leaving the existing management window.
      const response=await call("status");
      if(response.busy===true){
        setServerBusy(true);setNotice("OCR işlemi tamamlanıyor; çalışanın kapanmasını bekle ve tekrar aç.");
        return;
      }
      if(response.busy!==false)throw Error("OCR görevi doğrulanamadı.");
      const fresh=await readKnowledgeJob(response.job,ocrEnabled,pdfOcrEnabled);
      const transfer=selectedOcrTransfer(current,fresh);
      if(mounted.current)onIntake(transfer);
    }catch(error){if(mounted.current){setJob(null);setStatusReady(false);}throw error;}
  });
  const cancelJob=(current:KnowledgeJob)=>perform(async()=>{
    let r;
    try{r=await call("cancel",{job_id:current.job_id,confirm:true});}
    catch(error){if(isOcrJob(current)){setJob(null);setStatusReady(false);}throw error;}
    if(r.cancelled!==true){if(isOcrJob(current)){setJob(null);setStatusReady(false);}
      throw new Error("Görev durumu değişmiş. Yenile.");}
    if(isOcrJob(current)){
      // The server discards completed results; remove local text immediately.
      if(current.operation==="ocr_preview"||current.operation==="ocr_pdf_preview"){
        const {result:discarded,...rest}=current;
        void discarded;
        setJob({...rest,phase:current.phase==="completed"?"cancelled":"cancelling",error:null});
      }
    }else setJob({...current,phase:"cancelling"});
  });
  const chooseBackup=async(file:File|null)=>{
    setBackup(null);
    if(!file)return;
    await perform(async()=>{
      if(file.size<1||file.size>MAX_BACKUP||!file.name.toLowerCase().endsWith(".json"))throw new Error("En fazla 64 MB Nova10 belge yedeği seç.");
      setBackup({file,sha:await fingerprint(await file.arrayBuffer())});
    });
  };
  const downloadBackup=(source:string)=>perform(async()=>{
    if(!collection||!SHA.test(source)||working)return;
    const response=await fetch("/api/knowledge/backup/export",{method:"POST",credentials:"same-origin",cache:"no-store",
      headers:{"X-Nova10-CSRF":csrf,"Content-Type":"application/json"},
      body:JSON.stringify({collection,sha256:source,confirm:true})});
    const size=Number(response.headers.get("Content-Length")||"0");
    if(!response.ok||response.headers.get("Content-Type")!=="application/octet-stream"||
       !integer(size,1,MAX_BACKUP))throw new Error("Belge yedeği hazırlanamadı.");
    const bytes=await response.arrayBuffer();
    if(bytes.byteLength!==size)throw new Error("Yedek eksik.");
    const hash=await fingerprint(bytes);
    const href=URL.createObjectURL(new Blob([bytes],{type:"application/octet-stream"}));
    const link=document.createElement("a");link.href=href;link.download="nova10-belge-"+source+".json";
    document.body.appendChild(link);
    try{link.click();}finally{link.remove();window.setTimeout(()=>URL.revokeObjectURL(href),1000);}
    setNotice("Belge yedeği indirildi. SHA-256: "+hash);
  });
  const restoreBackup=()=>perform(async()=>{
    if(!backup||!collection||working)return;
    const bytes=await backup.file.arrayBuffer();
    const actual=await fingerprint(bytes);
    if(actual!==backup.sha)throw new Error("Yedek değişmiş. Yeniden seç.");
    const response=await fetch("/api/knowledge/backup/restore",{method:"POST",credentials:"same-origin",cache:"no-store",
      headers:{"Content-Type":"application/octet-stream","X-Nova10-CSRF":csrf,"X-Nova10-Knowledge-Collection":collection,
        "X-Nova10-Knowledge-SHA256":actual,"X-Nova10-Knowledge-Confirm":"yes"},body:bytes});
    const result:unknown=await response.json();
    if(!response.ok||!object(result)||result.ok!==true)throw new Error("Yedek reddedildi; aynı belge varsa üzerine yazılmaz.");
    setJob(await readKnowledgeJob(result,ocrEnabled,pdfOcrEnabled));setBackup(null);
  });
  const preview=(source:string,n:number)=>perform(async()=>{
    if(!collection||!SHA.test(source))return;
    const response=await call("page",{collection,sha256:source,page:n});
    const value=readPage(response.page);
    if(value.sha256!==source||value.page!==n)throw new Error("Sayfa kaynağı uyuşmuyor.");
    setPage(value);setText(value.text);setSha(source);setNumber(n);
  });

  return <div className="nova-settings-panel" aria-label="Yerel PDF bilgi tabanı">
    <h2>Bilgi Tabanı</h2>
    <p>PDF belgelerini yerel olarak sakla, OEM kodunu birebir ara ve gerektiğinde sayfa metnini düzelt. Orijinal belge korunur. PDF dosyalarında otomatik OCR yapılmaz.</p>
    {officeEnabled&&<OfficePreview csrf={csrf}/>}
    <form className="settings-card nova-settings-field" onSubmit={e=>{e.preventDefault();void perform(async()=>{
      await call("collections/create",{label,confirm:true});setLabel("");setVersion(v=>v+1);
    });}}>
      <label htmlFor="knowledge-collection-name">Yeni koleksiyon</label>
      <input id="knowledge-collection-name" value={label} maxLength={128} onChange={e=>setLabel(e.target.value)} required disabled={busy||working}/>
      <button type="submit" className="nova-settings-primary" disabled={!label.trim()||busy||working}>Koleksiyon oluştur</button>
    </form>
    <div className="nova-settings-field">
      <label htmlFor="knowledge-collection">Koleksiyon</label>
      <select id="knowledge-collection" value={collection} disabled={busy||working} onChange={e=>setCollection(e.target.value)}>
        {!collections.length&&<option value="">Önce koleksiyon oluştur</option>}
        {collections.map(c=><option key={c.id} value={c.id}>{c.label} ({c.documents})</option>)}
      </select>
      <button type="button" className="model-refresh" disabled={busy} onClick={()=>setVersion(v=>v+1)}>Yenile</button>
    </div>
    {lookupEnabled && <KnowledgeLookupGrant csrf={csrf} collection={collection} label={collections.find(c=>c.id===collection)?.label||""} disabled={busy||working}/>}
    <section className="settings-card nova-settings-field">
      <h3>PDF ekle</h3>
      <input aria-label="PDF dosyası" type="file" accept=".pdf,application/pdf" disabled={!collection||busy||working} onChange={e=>void choose(e.target.files?.[0]||null)}/>
      {selected&&<><p>{selected.file.name} · {selected.file.size.toLocaleString("tr-TR")} bayt</p><small>SHA-256: {selected.sha}</small>
        <button className="nova-settings-primary" type="button" disabled={busy||working||!collection} onClick={()=>void upload()}>Seçilen PDF'yi işle ve kaydet</button></>}
      {job&&!isOcrJob(job)&&(job.operation==="ingest"||job.operation==="restore")&&<p role="status">{job.name}: {({running:"İşleniyor",cancelling:"İptal ediliyor",completed:"Kaydedildi",cancelled:"İptal edildi",failed:"İşlenemedi"} as Record<string,string>)[job.phase]}</p>}
      {working&&job&&!isOcrJob(job)&&(job.operation==="ingest"||job.operation==="restore")&&<button type="button" className="model-refresh" disabled={busy||job.phase==="cancelling"} onClick={()=>void cancelJob(job)}>İptal et</button>}
    </section>
    {ocrEnabled&&<section className="settings-card nova-settings-field" aria-label="Yerel OCR önizleme">
      <h3>Görselden metin (OCR)</h3>
      <p>Yerel Tesseract · Türkçe + İngilizce. Yalnız seçtiğin PNG işlenir; sonuç geçici ve doğrulanmamıştır. Belgeye, OEM listesine veya sohbete otomatik kaydedilmez.</p>
      <small>8 bit RGB/gri, geçişsiz PNG · en çok 8 MB, 4096 piksel kenar ve 4 milyon piksel.</small>
      <input aria-label="OCR için PNG" type="file" accept=".png,image/png" disabled={!statusReady||busy||working||watchOcr}
        onChange={e=>{const file=e.target.files?.[0]||null;e.target.value="";void chooseOcr(file);}}/>
      {ocrSelected&&<><p>{ocrSelected.file.name} · {ocrSelected.file.size.toLocaleString("tr-TR")} bayt</p>
        <small style={{overflowWrap:"anywhere"}}>Kaynak SHA-256: {ocrSelected.sha}</small>
        <button className="nova-settings-primary" type="button" disabled={!statusReady||busy||working||watchOcr} onClick={()=>void previewOcr()}>Seçilen PNG'yi OCR ile oku</button></>}
      {ocrJob&&<p role="status">{({running:"OCR çalışıyor",cancelling:"OCR iptal ediliyor",completed:"Geçici OCR önizlemesi",cancelled:"OCR önizlemesi kaldırıldı",failed:"OCR işlenemedi"} as Record<string,string>)[ocrJob.phase]}</p>}
      {ocrJob&&ocrJob.phase==="running"&&<button type="button" className="model-refresh" disabled={busy} onClick={()=>void cancelJob(ocrJob)}>OCR'yi iptal et</button>}
      {ocrJob?.phase==="completed"&&ocrJob.result&&<>
        <p role="note">Doğrulanmamış metin · Güven puanı bilinmiyor · Kaydedilmedi</p>
        <pre style={{whiteSpace:"pre-wrap",overflowWrap:"anywhere"}}>{ocrJob.result.text||"Metin bulunamadı."}</pre>
        <details><summary>OCR kaynak ve motor bilgisi</summary>
          <dl style={{overflowWrap:"anywhere"}}><dt>Görsel</dt><dd>{ocrJob.result.width} × {ocrJob.result.height} px</dd>
            <dt>Kaynak SHA-256</dt><dd>{ocrJob.result.source_sha256}</dd><dt>Motor SHA-256</dt><dd>{ocrJob.result.engine_sha256}</dd>
            <dt>Metin SHA-256</dt><dd>{ocrJob.result.text_sha256}</dd></dl></details>
        {onIntake&&ocrJob.result.text.trim()&&<button type="button" className="model-refresh" disabled={!canOpenOcrIntake(ocrJob,statusReady,busy,working)} onClick={()=>void openIntake(ocrJob)}>PNG metnini yerel parça talebine aç</button>}
        <button type="button" className="model-refresh" disabled={busy} onClick={()=>void cancelJob(ocrJob)}>OCR önizlemesini kaldır</button>
      </>}
    </section>}
    {pdfOcrJob&&<section className="settings-card nova-settings-field" aria-label="Seçili PDF sayfası OCR görevi">
      <p role="status">Sayfa {pdfOcrJob.page}: {({running:"PDF OCR çalışıyor",cancelling:"PDF OCR iptal ediliyor",
        completed:"Geçici PDF OCR önizlemesi",cancelled:"PDF OCR önizlemesi kaldırıldı",failed:"PDF OCR işlenemedi"} as const)[pdfOcrJob.phase]}</p>
      {pdfOcrJob.phase==="running"&&<button type="button" className="model-refresh" disabled={busy} onClick={()=>void cancelJob(pdfOcrJob)}>PDF OCR'yi iptal et</button>}
      {pdfOcrJob.phase==="completed"&&<button type="button" className="model-refresh" disabled={busy} onClick={()=>void cancelJob(pdfOcrJob)}>PDF OCR önizlemesini kaldır</button>}
    </section>}
    <section className="settings-card nova-settings-field">
      <h3>Belge yedeğini geri yükle</h3>
      <p>Yedekteki PDF yeniden okunur ve orijinal sayfalar eşleşirse düzeltme geçmişi seçilen koleksiyona eklenir. Düzeltmeler kullanıcı beyanıdır; üretici doğrulaması değildir. Mevcut belge üzerine yazılmaz. Yedek orijinal PDF ve düzeltmeleri içerir, gizli tut.</p>
      <input aria-label="Belge yedek dosyası" type="file" accept=".json,application/json" disabled={!collection||busy||working} onChange={e=>void chooseBackup(e.target.files?.[0]||null)}/>
      {backup&&<><p>{backup.file.name} · {backup.file.size.toLocaleString("tr-TR")} bayt</p>
        <small>Yedek SHA-256: {backup.sha}</small>
        <p>Hedef: {collections.find(c=>c.id===collection)?.label||""}</p>
        <button className="nova-settings-primary" type="button" disabled={busy||working||!collection} onClick={()=>void restoreBackup()}>Yedeği doğrula ve seçilen koleksiyona geri yükle</button></>}
    </section>
    <section className="settings-card">
      <h3>Belgeler</h3>
      {!documents.length&&<p>Bu koleksiyonda belge yok.</p>}
      {documents.map(d=><section className="nova-settings-field" key={d.sha256}>
        <strong>{d.name}</strong><small>{d.text_pages}/{d.pages} metinli sayfa · {d.revisions} düzeltme</small>
        {d.state==="no_extractable_text"&&<p>Metin bulunamadı; PDF sayfası için otomatik OCR yok.</p>}
        <button type="button" className="model-refresh" disabled={busy} onClick={()=>void preview(d.sha256,1)}>Sayfaları aç</button>
        <button type="button" className="model-refresh" disabled={busy||working} onClick={()=>void downloadBackup(d.sha256)}>Belge yedeğini indir</button>
      </section>)}
      {page&&<div className="nova-settings-field">
        <h4>{page.name} · Sayfa {page.page}/{page.page_count}</h4>
        <label htmlFor="knowledge-page-num">Sayfa seç</label>
        <input type="number" id="knowledge-page-num" min={1} max={page.page_count} value={number} onChange={e=>setNumber(Number(e.target.value))}/>
        <button type="button" className="model-refresh" disabled={busy||number<1||number>page.page_count||!Number.isInteger(number)} onClick={()=>void preview(sha,number)}>Sayfayı getir</button>
        <details><summary>Orijinal metin (değişmez)</summary><pre style={{whiteSpace:"pre-wrap",overflowWrap:"anywhere"}}>{page.original_text||"Metin yok"}</pre></details>
        {pdfOcrEnabled&&!page.original_text.trim()&&<section className="nova-settings-field" aria-label="Seçili sayfa OCR">
          <p>Yalnız bu metinsiz PDF sayfası yerel olarak işlenir. Orijinal belge ve mevcut düzeltme korunur.</p>
          <button type="button" className="nova-settings-primary" disabled={!statusReady||busy||working||watchOcr||!collection}
            onClick={()=>void previewPdfOcr()}>Seçili PDF sayfasını OCR ile oku</button>
          {pdfResult&&<><p role="note">Doğrulanmamış metin · Güven puanı bilinmiyor · Kaydedilmedi</p>
            <pre aria-label="PDF OCR metni" style={{whiteSpace:"pre-wrap",overflowWrap:"anywhere"}}>{pdfResult.text||"Metin bulunamadı."}</pre>
            <details><summary>PDF OCR kaynak ve motor bilgisi</summary>
              <dl style={{overflowWrap:"anywhere"}}><dt>Kaynak SHA-256</dt><dd>{pdfResult.source_sha256}</dd>
                <dt>Sayfa ve revizyon</dt><dd>{pdfResult.page}/{pdfResult.page_count} · {pdfResult.text_revision}</dd>
                <dt>Raster SHA-256</dt><dd>{pdfResult.raster.sha256}</dd><dt>Raster motoru SHA-256</dt><dd>{pdfResult.raster.renderer_sha256}</dd>
                <dt>Çözünürlük</dt><dd>{pdfResult.width} × {pdfResult.height} px · {pdfResult.raster.dpi} DPI</dd>
                <dt>OCR motoru SHA-256</dt><dd>{pdfResult.engine_sha256}</dd><dt>Metin SHA-256</dt><dd>{pdfResult.text_sha256}</dd></dl>
            </details>
            {onIntake&&pdfResult.text.trim()&&pdfOcrJob&&<button type="button" className="model-refresh" disabled={!canOpenOcrIntake(pdfOcrJob,statusReady,busy,working)} onClick={()=>void openIntake(pdfOcrJob)}>PDF sayfası metnini yerel parça talebine aç</button>}</>}
        </section>}
        <label htmlFor="knowledge-page-edit">Güncel metin · Revizyon {page.revision}</label>
        <textarea id="knowledge-page-edit" rows={8} value={text} onChange={e=>setText(e.target.value)} maxLength={32768}/>
        <button className="nova-settings-primary" type="button" disabled={busy||working||text===page.text||new TextEncoder().encode(text).length>32768}
          onClick={()=>void perform(async()=>{
            await call("correct",{collection,sha256:page.sha256,page:page.page,text,expected_sha256:page.text_sha,confirm:true});
            const response=await call("page",{collection,sha256:page.sha256,page:page.page});
            const updated=readPage(response.page);setPage(updated);setText(updated.text);setNotice("Düzeltme kaydedildi; orijinal belge korunuyor.");
            const docs=await call("documents",{collection});setDocuments(readDocuments(docs.documents));
          })}>Düzeltmeyi kaydet</button>
      </div>}
    </section>
    <form className="settings-card nova-settings-field" onSubmit={e=>{e.preventDefault();void perform(async()=>{
      const r=await call("search",{collection,query:query.trim()});setMatches(readMatches(r.matches));
      if(Array.isArray(r.matches)&&!r.matches.length)setNotice("Birebir eşleşme bulunamadı.");
    });}}>
      <label htmlFor="knowledge-oem-query">OEM kodunu birebir ara</label>
      <input id="knowledge-oem-query" maxLength={64} value={query} onChange={e=>setQuery(e.target.value)} disabled={!collection||busy}/>
      <button className="model-refresh" type="submit" disabled={!collection||busy||query.trim().length<3}>Ara</button>
      {matches.map((m,i)=><section className="nova-settings-field" key={m.sha256+":"+m.page+":"+i}>
        <strong>{m.name} · Sayfa {m.page} · {m.matched_text}</strong><p>{m.excerpt}</p>
        <button type="button" className="model-refresh" disabled={busy} onClick={()=>void preview(m.sha256,m.page)}>Kaynağı göster</button>
      </section>)}
    </form>
    {notice&&<p role="status" className="nova-settings-notice">{notice}</p>}
  </div>;
}
