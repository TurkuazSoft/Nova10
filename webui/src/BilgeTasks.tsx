// Dosya Yolu: REPO_ROOT/webui/src/BilgeTasks.tsx
// Amac: Oturuma bagli, yerel Bilge tamamlama/ceviri ekrani
// Modul - View TypeScript | Version: 0.1.0
// Bagimli Oldugu Katman: Workspace API | Bilge task worker
import { useEffect, useState } from "react";

type Mode = "completion" | "translation";
type Language = "Turkish" | "English";
type Local = {state:"absent"|"partial_unverified"|"present_unverified"|"attention";present_bytes:number;import_record_present?:boolean};
type Job = {mode:Mode;phase:"running"|"cancelling"|"completed"|"failed"|"cancelled";error:string|null;result?:{text:string;input_tokens:number;output_tokens:number}};
type Status = {busy:boolean;job:Job|null;models:Record<Mode,Local>};
const names:Record<Mode,string> = {completion:"Bilge 9B Base",translation:"Bilge 27B Translate"};
const phases:Record<Job["phase"],string> = {running:"Yerel model doğrulanıyor veya çalışıyor…",cancelling:"İptal ediliyor…",completed:"İşlem tamamlandı",failed:"Yerel işlem başarısız",cancelled:"İptal edildi"};
const labels:Record<Local["state"],string> = {absent:"Model indirilmemiş",partial_unverified:"İndirme tamamlanmamış",present_unverified:"Yerel dosyalar mevcut; henüz doğrulanmadı",attention:"Yerel model kaydı kontrol edilmeli"};
function decode(raw:unknown):Status {
  const v=raw as Status & {ok?:boolean};
  if(!v||v.ok!==true||typeof v.busy!=="boolean"||!v.models||!(["completion","translation"] as const).every(m=>{
    const x=v.models[m];return !!x&&Object.hasOwn(labels,x.state)&&Number.isSafeInteger(x.present_bytes)&&x.present_bytes>=0;
  }))throw Error("BILGE_STATUS_INVALID");
  if(v.job!==null){const j=v.job;
    if(!j||!Object.hasOwn(names,j.mode)||!Object.hasOwn(phases,j.phase)||(j.error!==null&&(typeof j.error!=="string"||!/^[A-Z_]+$/.test(j.error))))throw Error("BILGE_STATUS_INVALID");
    if(j.phase==="completed"){
      const r=j.result;if(!r||typeof r.text!=="string"||new TextEncoder().encode(r.text).length>65536||!Number.isSafeInteger(r.input_tokens)||r.input_tokens<1||r.input_tokens>4096||!Number.isSafeInteger(r.output_tokens)||r.output_tokens<0||r.output_tokens>256)throw Error("BILGE_STATUS_INVALID");
    }else if(j.result!==undefined)throw Error("BILGE_STATUS_INVALID");
  }
  return v;
}
export function BilgeTasks({csrf,onModels}:{csrf:string;onModels?:()=>void}){
  const [mode,setMode]=useState<Mode>("translation"),[language,setLanguage]=useState<Language>("Turkish"),[text,setText]=useState("");
  const [status,setStatus]=useState<Status|null>(null),[error,setError]=useState(""),[pending,setPending]=useState(false),[refresh,setRefresh]=useState(0);
  const bytes=new TextEncoder().encode(text).length;
  const local=status?.models[mode];
  const present=local?.state==="present_unverified"&&local.import_record_present===true;
  useEffect(()=>{
    const c=new AbortController();let timer:number|undefined;
    async function load(){
      try{
        const r=await fetch("/api/bilge/status",{credentials:"same-origin",cache:"no-store",headers:{"X-Nova10-CSRF":csrf},signal:c.signal});
        if(!r.ok)throw Error();const result=decode(await r.json());
        if(c.signal.aborted)return;setStatus(result);
        if(result.busy)timer=window.setTimeout(()=>void load(),1200);
      }catch{if(!c.signal.aborted){setStatus(null);setError("Görev durumu okunamadı. Oturumunu veya yerel motoru kontrol edip yenile.");}}
    }
    if(!pending)void load();
    return()=>{c.abort();window.clearTimeout(timer);};
  },[csrf,refresh,pending]);
  async function action(kind:"start"|"cancel"){
    if(pending||(kind==="start"&&(!present||status?.busy||!text.trim()||bytes>2048)))return;
    setPending(true);setError("");setStatus(null);
    const c=new AbortController();const timer=window.setTimeout(()=>c.abort(),10000);
    try{
      const body=kind==="start"?{mode,text,language:mode==="translation"?language:null,tokens:256,confirm:true}:{confirm:true};
      const r=await fetch("/api/bilge/"+kind,{method:"POST",credentials:"same-origin",cache:"no-store",signal:c.signal,
        headers:{"X-Nova10-CSRF":csrf,"Content-Type":"application/json"},body:JSON.stringify(body)});
      const result=await r.json();
      if(!r.ok||result.ok!==true){setError(r.status===409?"Başka bir model işlemi sürüyor. Bitince tekrar dene.":r.status===503?"Yerel motor hazır değil. Yönetim Merkezi'nde Motor bölümünü kontrol et.":"İşlem kabul edilmedi. Model ve oturum durumunu kontrol et.");}
    }catch{setError("İşlem doğrulanamadı; görevin durumunu yenile. Otomatik tekrar yapılmadı.");}
    finally{window.clearTimeout(timer);setPending(false);setRefresh(n=>n+1);}
  }
  const job=status?.job;
  return <section className="nova-memory-page nova-bilge-page" aria-label="Bilge görevleri">
    <h2>Bilge görevleri</h2><p>Resmî yerel Bilge modellerini kendi görevleri için kullan. Metinler buluta gönderilmez, sohbet geçmişine kaydedilmez. Her çalıştırmada yerel modelin bütünlüğü yeniden doğrulanır. Oturum kapanırsa işlem iptal edilir.</p>
    <p><a href="https://bilge.gov.tr/license/" target="_blank" rel="noopener noreferrer">Built with Bilge · Kullanım koşulları</a></p>
    <div className="nova-bilge-form">
      <label htmlFor="bilge-mode">Görev türü</label><select id="bilge-mode" value={mode} disabled={pending||status?.busy} onChange={e=>setMode(e.target.value as Mode)}><option value="translation">Türkçe–İngilizce çeviri</option><option value="completion">Metin tamamlama</option></select>
      <div className="nova-bilge-model"><strong>{names[mode]}</strong><span>{local?labels[local.state]:"Durum okunuyor…"}</span>
        {present?<small>İçe aktarma kaydı bulundu. Çalıştırma öncesi gerçek doğrulama yapılacak.</small>:<small>Önce modeli indir ve yerel motora içe aktar.</small>}
        {!present&&onModels&&<button type="button" onClick={onModels}>Model sağlayıcılarını aç</button>}
      </div>
      {mode==="translation"&&<><label htmlFor="bilge-language">Hedef dil</label><select id="bilge-language" value={language} disabled={pending||status?.busy} onChange={e=>setLanguage(e.target.value as Language)}><option value="Turkish">Türkçe</option><option value="English">İngilizce</option></select></>}
      <label htmlFor="bilge-text">{mode==="translation"?"Çevrilecek metin":"Tamamlanacak metin"}</label><textarea id="bilge-text" rows={6} value={text} disabled={pending||status?.busy} onChange={e=>setText(e.target.value)} maxLength={2048}/>
      <small>{bytes}/2048 bayt · En fazla 256 çıktı tokeni</small>
      <div className="task-actions"><button type="button" disabled={pending||!present||!status||status.busy||!text.trim()||bytes>2048} onClick={()=>void action("start")}>Yerel olarak çalıştır</button>
        <button type="button" disabled={pending||!status?.busy||job?.phase!=="running"} onClick={()=>void action("cancel")}>İptal et</button>
        <button type="button" disabled={pending} onClick={()=>{setError("");setRefresh(n=>n+1);}}>Yenile</button></div>
      {error&&<p role="alert">{error}</p>}{pending&&<p role="status">İstek işleniyor…</p>}
      {status?.busy&&!job&&<p role="status">Önceki yerel işlem kapatılıyor; tamamlanınca yeni görev başlatabilirsin.</p>}
      {job&&<div className="nova-bilge-result"><strong>{names[job.mode]}</strong><p role="status">{phases[job.phase]}</p>
        {job.phase==="failed"&&<p role="alert">Model bütünlüğü, motor ve donanım yeterliliğini kontrol et. Sonuç üretilmedi.</p>}
        {job.phase==="completed"&&job.result&&<><label htmlFor="bilge-result">Sonuç</label><textarea readOnly id="bilge-result" rows={6} value={job.result.text}/><small>{job.result.input_tokens} giriş / {job.result.output_tokens} çıktı tokeni</small></>}
      </div>}
    </div>
  </section>;
}
