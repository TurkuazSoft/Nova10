// Dosya Yolu: REPO_ROOT/webui/src/PartRequestIntake.tsx
// Amac: Yerel müşteri belge metninden kontrollü parça listesi ve cevap taslağı
import {useRef,useState,useEffect} from "react";
import {INTAKE_MAX_BYTES,INTAKE_MAX_ROWS,inspectPartRequest,composePartsReply} from "./partRequestDraft";
import type {IntakePreview,ReviewedPart} from "./partRequestDraft";
import type {IntakeOcrSource,IntakeOcrTransfer} from "./intakeOcr";
import {editableOcrText} from "./intakeOcr";

export function PartRequestIntake({transfer,onTransferHandled,intakePng=false,intakePdf=false}:{transfer?:IntakeOcrTransfer|null;onTransferHandled?:()=>void;intakePng?:boolean;intakePdf?:boolean}){
  const [open,setOpen]=useState(!!transfer);
  const [licenseSource,setLicenseSource]=useState<IntakeOcrSource|null>(null),[partsSource,setPartsSource]=useState<IntakeOcrSource|null>(null);
  const [replace,setReplace]=useState(false);
  useEffect(()=>{if(transfer){setOpen(true);setReplace(false);}},[transfer]);
  const [license,setLicense]=useState(""),[parts,setParts]=useState("");
  const [preview,setPreview]=useState<IntakePreview|null>(null);
  const [rows,setRows]=useState<ReviewedPart[]>([]);
  const [vin,setVin]=useState("");
  const [draft,setDraft]=useState("");
  const [reviewed,setReviewed]=useState(false),[busy,setBusy]=useState(false),[notice,setNotice]=useState("");
  const generation=useRef(0);
  useEffect(()=>()=>{generation.current++;},[]);
  function invalidate(){generation.current++;setPreview(null);setRows([]);setVin("");setDraft("");setReviewed(false);setBusy(false);setNotice("");}
  function changeText(kind:"license"|"parts",value:string){
    invalidate();setReplace(false);(kind==="license"?setLicense:setParts)(value);(kind==="license"?setLicenseSource:setPartsSource)(null);
  }
  async function file(kind:"license"|"parts",value:File|undefined){
    if(!value)return;
    invalidate();const token=generation.current;setBusy(true);
    try{
      if(!value.name.toLowerCase().endsWith(".txt")||value.size>INTAKE_MAX_BYTES)throw Error("En fazla 64 KiB düz UTF-8 .txt seç.");
      const text=new TextDecoder("utf-8",{fatal:true}).decode(await value.arrayBuffer());
      if(token===generation.current)changeText(kind,text);
    }catch(e){if(token===generation.current)setNotice(e instanceof Error?e.message:"Dosya okunamadı.");}
    finally{if(token===generation.current)setBusy(false);}
  }
  async function inspect(){
    const token=++generation.current;setBusy(true);setNotice("");setDraft("");setReviewed(false);setPreview(null);setRows([]);setVin("");
    try{
      const p=await inspectPartRequest(license,parts);
      if(token===generation.current){
        setPreview(p);setVin("");setRows(p.rows.map(r=>({description:r.description,quantity:r.quantity,oem:"",oemVerified:false,selected:false})));
      }
    }catch(e){if(token===generation.current){setPreview(null);setRows([]);setNotice(e instanceof Error?e.message:"Metin doğrulanamadı.");}}
    finally{if(token===generation.current)setBusy(false);}
  }
  function edit(i:number,value:Partial<ReviewedPart>){
    setRows(old=>old.map((r,n)=>n===i?{...r,...value}:r));setDraft("");setReviewed(false);setNotice("");
  }
  function makeDraft(){
    try{setDraft(composePartsReply(rows));setReviewed(false);setNotice("");}
    catch(e){setNotice(e instanceof Error?e.message:"Taslak hazırlanamadı.");}
  }
  function clear(){invalidate();setLicense("");setParts("");setLicenseSource(null);setPartsSource(null);setReplace(false);onTransferHandled?.();}
  function importOcr(kind:"license"|"parts"){
    if(!transfer||!onTransferHandled||!(transfer.source.kind==="png"?intakePng:intakePdf)||
        ((kind==="license"?license:parts).length>0&&!replace))return;
    changeText(kind,editableOcrText(transfer.text));(kind==="license"?setLicenseSource:setPartsSource)(transfer.source);
    setReplace(false);onTransferHandled();
  }
  // A removed permission must not retain an imported OCR draft locally.
  useEffect(()=>{
    const denied=(source:IntakeOcrSource|null)=>source&&!(source.kind==="png"?intakePng:intakePdf);
    if(denied(licenseSource)){changeText("license","");}
    if(denied(partsSource)){changeText("parts","");}
  },[intakePng,intakePdf,licenseSource,partsSource]);
  function provenance(source:IntakeOcrSource|null){return source&&<small style={{overflowWrap:"anywhere"}}>Seçili {source.kind==="png"?"PNG":"PDF"} kaynak · Sayfa {source.page}{source.revision!==null?" / Revizyon "+source.revision:""} · SHA-256 {source.sourceSha} · OCR asıl metin SHA-256 {source.textSha} · Motor SHA-256 {source.engineSha}{source.rasterSha?" · Raster SHA-256 "+source.rasterSha:""} · Doğrulanmamış OCR. Düzenleme alanında satır ve sayfa sonları LF olarak aktarılır.</small>;}

  async function copy(){
    if(!reviewed||!draft)return;
    try{await navigator.clipboard.writeText(draft);setNotice("Kontrol edilen taslak panoya kopyalandı. Mesaj gönderilmedi.");}
    catch{setNotice("Panoya kopyalanamadı; taslağı elle seçebilirsin.");}
  }
  return <details className="settings-card" open={open} onToggle={e=>setOpen(e.currentTarget.open)}><summary>Belge gelen kutusu / Parça talebi</summary>
    <section aria-label="Yerel parça talebi" className="nova-settings-panel">
      <p>WhatsApp Business bağlantısı yok. Yalnız izinli mesaj veya kendi OCR çıktını seç/yapıştır. İçerik bu tarayıcıda kalır; sunucuya, modele veya eğitim verisine gönderilmez, otomatik cevap yoktur.</p>
      {transfer&&<section className="nova-settings-field" aria-label="Seçilen OCR aktarımı">
        <p>Yönetim Merkezi'nde seçtiğin geçici OCR sonucu. Hangi alana alınacağını sen seç; henüz hiçbir metin alanı değiştirilmedi.</p>
        {provenance(transfer.source)}
        <pre style={{whiteSpace:"pre-wrap",overflowWrap:"anywhere"}}>{transfer.text}</pre>
        {(license||parts)&&<label><input type="checkbox" checked={replace} onChange={e=>setReplace(e.target.checked)}/> Dolu hedef alanın metnini değiştirmeyi onaylıyorum.</label>}
        <button type="button" disabled={!!license&&!replace} onClick={()=>importOcr("license")}>Ruhsat alanına al</button>
        <button type="button" disabled={!!parts&&!replace} onClick={()=>importOcr("parts")}>Parça alanına al</button>
        <button type="button" onClick={()=>{setReplace(false);onTransferHandled?.();}}>OCR aktarımını iptal et</button>
      </section>}
      <label htmlFor="intake-license">Ruhsat OCR metni (isteğe bağlı)</label>
      <textarea id="intake-license" maxLength={INTAKE_MAX_BYTES} value={license} onChange={e=>changeText("license",e.target.value)}/>
      {provenance(licenseSource)}
      <label htmlFor="intake-license-file">Ruhsat metin dosyası (.txt)</label><input id="intake-license-file" type="file" accept=".txt,text/plain" onChange={e=>{const f=e.target.files?.[0];e.target.value="";void file("license",f);}}/>
      <label htmlFor="intake-parts">Parça listesi (her parça ayrı satır)</label>
      <textarea id="intake-parts" maxLength={INTAKE_MAX_BYTES} value={parts} onChange={e=>changeText("parts",e.target.value)}/>
      {provenance(partsSource)}
      <label htmlFor="intake-parts-file">Parça metin dosyası (.txt)</label><input id="intake-parts-file" type="file" accept=".txt,text/plain" onChange={e=>{const f=e.target.files?.[0];e.target.value="";void file("parts",f);}}/>
      <button type="button" disabled={busy||!parts.trim()&&!license.trim()} onClick={()=>void inspect()}>Yerel talebi incele</button>
      <button type="button" onClick={clear}>Talebi temizle</button>
      {preview&&<div className="settings-card">
        <p>Yalnız biçim kontrolü yapıldı; ruhsatın veya OEM uyumunun doğruluğu kanıtlanmadı.</p>
        {preview.vins.length>0?<><label htmlFor="intake-vin">Şasi adayı (kendin doğrula)</label>
          <select id="intake-vin" value={vin} onChange={e=>setVin(e.target.value)}><option value="">Seçme</option>{preview.vins.map(v=><option key={v.value} value={v.value}>{v.value} · Ruhsat satırı {v.line}</option>)}</select>
          {vin&&<p>Şasi yalnız yerel kontrol için. Yanıt taslağına eklenmez.</p>}</>:<p>17 karakterli şasi adayı bulunmadı.</p>}
        {!!preview.excluded.length&&<p>Şüpheli veya geçersiz parça satırları atlandı: {preview.excluded.join(", ")}. Maskeleme eksiksiz değildir; aşağıdaki kayıtları tek tek kontrol et.</p>}
        <p>Yerel kaynak SHA-256: <code style={{overflowWrap:"anywhere"}}>{preview.sourceHash}</code></p>
        {rows.map((r,i)=><div className="nova-settings-field" key={i}>
          <label><input type="checkbox" checked={r.selected} onChange={e=>edit(i,{selected:e.target.checked})}/> Parçayı kontrol ettim, taslağa ekle</label>
          <small>{preview.rows[i]?"Parça listesi satırı "+preview.rows[i].line:"Elle eklenen kayıt"}</small>
          <label htmlFor={"intake-desc-"+i}>Parça</label><input id={"intake-desc-"+i} maxLength={300} value={r.description} onChange={e=>edit(i,{description:e.target.value,selected:false})}/>
          <label htmlFor={"intake-qty-"+i}>Miktar (bilinmiyorsa boş)</label><input id={"intake-qty-"+i} type="number" min={1} max={999} value={r.quantity??""} onChange={e=>edit(i,{quantity:e.target.value===""?null:Number(e.target.value),selected:false})}/>
          <label htmlFor={"intake-oem-"+i}>Elle doğrulanmış OEM kodu</label><input id={"intake-oem-"+i} maxLength={40} value={r.oem} onChange={e=>edit(i,{oem:e.target.value,oemVerified:false,selected:false})}/>
          {!!r.oem&&<label><input type="checkbox" checked={r.oemVerified} onChange={e=>edit(i,{oemVerified:e.target.checked,selected:false})}/> OEM kodunu kendi kaynağımda doğruladım</label>}
        </div>)}
        <button type="button" disabled={rows.length>=INTAKE_MAX_ROWS} onClick={()=>{setRows(r=>[...r,{description:"",quantity:null,oem:"",oemVerified:false,selected:false}]);setDraft("");setReviewed(false);}}>Parçayı elle ekle</button>
        <button type="button" disabled={!rows.some(r=>r.selected)} onClick={makeDraft}>Seçili parçalardan cevap taslağı</button>
        {draft&&<><label htmlFor="intake-draft">Cevap taslağı (gönderilmez)</label><textarea id="intake-draft" value={draft} readOnly/>
          <label><input type="checkbox" checked={reviewed} onChange={e=>setReviewed(e.target.checked)}/> Taslağı ve paylaşılacak bilgileri kontrol ettim.</label>
          <button type="button" disabled={!reviewed} onClick={()=>void copy()}>Taslağı kopyala</button></>}
      </div>}
      {notice&&<p role="status">{notice}</p>}
    </section>
  </details>;
}
