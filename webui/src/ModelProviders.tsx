// Dosya Yolu: REPO_ROOT/webui/src/ModelProviders.tsx
// Amac: Tek sekmede bagimsiz HF hesap baglantilari ve resmi model erisim kontrolu
// Modul - View TypeScript React
// Version: 0.1.0-preview
// Aciklama: Anahtar yalniz yerel oturum; guvenli API kontrolu, henuz indirme/inference yok
// Bagimli Oldugu Katman: SettingsCenter | Model Provider

import { useEffect, useState } from "react";

const providers = [
  {id:"hf-hub", title:"Hugging Face Hub API", description:"Model deposu ve yetkili dosya erişimi. Yalnızca okuma yetkisi kullan."},
  {id:"hf-inference", title:"Hugging Face Inference API", description:"İsteğe bağlı bulut modelleri. Inference yetkili ayrı anahtar kullan; hesabı doğrulamak ücretli işlem başlatmaz."},
] as const;
type ProviderId = typeof providers[number]["id"];
const models = [
  {id:"BILGEM-AI/Bilge-9B-base", title:"Bilge 9B Base", type:"Metin tamamlama"},
  {id:"BILGEM-AI/Bilge-gemma3-27b-translate", title:"Bilge 27B Translate", type:"Türkçe–İngilizce çeviri"},
] as const;
type Auth = "not_checked" | "verified" | "denied" | "scope_denied" | "unavailable" | "rate_limited";
type Access = "not_checked" | "authorized" | "denied" | "auth_denied" | "unavailable" | "rate_limited" | "identity_mismatch";
type Snapshot = {
  connections:{id:ProviderId; configured:boolean; authentication:Auth}[];
  hub_models:{id:string; revision:string; size_bytes:number; file_count:number; access:Access; local:{state:"absent"|"partial_unverified"|"present_unverified"|"attention";present_bytes:number;import_record_present?:boolean}}[];
  download_available:boolean; import_available:boolean; inference_available:false;
  converter:{phase:"absent"|"present_unverified"|"attention"|"verifying"|"downloading"|"ready"|"failed"|"cancelled";done:number;total:number;download_bytes:number;disk_required:number;purpose:"qwen3-gemma3";error:string|null}|null;
  download_job:{model:string;phase:"downloading"|"verified"|"failed"|"cancelled"|"importing"|"imported";done:number;total:number;error:string|null;import_result?:{alias:string;digest:string;purpose:string;state:string};import_preview?:{state:"format_checked_engine_pending"|"format_rejected"|"unsupported";purpose:string;architecture:string|null}|null}|null;
};
const authText:Record<Auth,string> = {
  not_checked:"Hesap doğrulanmadı", verified:"Hesap doğrulandı", denied:"Anahtar reddedildi veya erişim yok",
  scope_denied:"Yazma yetkili veya uyumsuz anahtar; daha dar izinli anahtar kullan",
  unavailable:"Bağlantı doğrulanamadı", rate_limited:"İstek sınırına ulaşıldı",
};
const accessText:Record<Access,string> = {
  not_checked:"Erişim kontrol edilmedi", authorized:"Sabit model sürümünün ağırlık dosyasına erişim doğrulandı",
  denied:"Erişim reddedildi; model sayfasında koşulları ve anahtar izinlerini kontrol et",
  auth_denied:"Anahtar veya oturum geçersiz", unavailable:"Erişim doğrulanamadı", rate_limited:"İstek sınırına ulaşıldı",
  identity_mismatch:"Beklenen dosya kimliği doğrulanamadı",
};
function decode(value:unknown):Snapshot {
  const v=value as Snapshot & {ok?:boolean};
  if (!v || v.ok!==true || typeof v.download_available!=="boolean" || typeof v.import_available!=="boolean" || v.inference_available!==false ||
      !Array.isArray(v.connections) || v.connections.length!==providers.length ||
      !providers.every(p=>v.connections.filter(x=>x?.id===p.id && typeof x.configured==="boolean" &&
        Object.hasOwn(authText,x.authentication)).length===1) ||
      !Array.isArray(v.hub_models) || v.hub_models.length!==models.length ||
      !models.every(m=>v.hub_models.filter(x=>x?.id===m.id && /^[a-f0-9]{40}$/.test(x.revision) &&
        Number.isSafeInteger(x.size_bytes) && x.size_bytes>0 && Number.isSafeInteger(x.file_count) &&
        x.file_count>0 && Object.hasOwn(accessText,x.access) && x.local &&
        ["absent","partial_unverified","present_unverified","attention"].includes(x.local.state) &&
        Number.isSafeInteger(x.local.present_bytes) && x.local.present_bytes>=0 && x.local.present_bytes<=x.size_bytes).length===1)) throw new Error("PROVIDER_STATUS_INVALID");
  if (v.download_job!==null) {
    const j=v.download_job;
    if (!v.download_available || !j || !models.some(m=>m.id===j.model) ||
      !["downloading","verified","failed","cancelled","importing","imported"].includes(j.phase) ||
      !Number.isSafeInteger(j.done)|| !Number.isSafeInteger(j.total)||j.done<0||j.done>j.total||
      j.total!==v.hub_models.find(m=>m.id===j.model)?.size_bytes ||
      (j.error!==null && (typeof j.error!=="string"||!/^[A-Z_]+$/.test(j.error))))
      throw new Error("PROVIDER_STATUS_INVALID");
  }
  if(v.converter!==null){
    const c=v.converter;
    if(!c || c.purpose!=="qwen3-gemma3"||!["absent","present_unverified","attention","verifying","downloading","ready","failed","cancelled"].includes(c.phase)||
      ![c.done,c.total,c.download_bytes,c.disk_required].every(x=>Number.isSafeInteger(x)&&x>=0)||c.done>c.total)
      throw new Error("PROVIDER_STATUS_INVALID");
  }
  return v;
}

export function ModelProviders({csrf,onCatalog}:{csrf:string;onCatalog?:()=>void}) {
  const [snapshot,setSnapshot]=useState<Snapshot|null>(null);
  const [keys,setKeys]=useState<Record<ProviderId,string>>({"hf-hub":"","hf-inference":""});
  const [busy,setBusy]=useState(false);
  const [error,setError]=useState("");
  const [confirmModel,setConfirmModel]=useState("");
  const [confirmImport,setConfirmImport]=useState("");
  const [confirmConverter,setConfirmConverter]=useState(false);
  useEffect(()=>{
    const controller=new AbortController();
    const timer=window.setTimeout(()=>controller.abort(),10000);
    let active=true;
    fetch("/api/model-providers/status",{credentials:"same-origin",cache:"no-store",signal:controller.signal,
      headers:{"X-Nova10-CSRF":csrf}}).then(async response=>{
      if (!response.ok) throw new Error("PROVIDER_STATUS_UNAVAILABLE");
      const result=decode(await response.json());
      if (active) setSnapshot(result);
    }).catch(()=>{if (active) setError("Sağlayıcı bağlantıları okunamadı. Ayarlar sekmesini yeniden aç.");})
      .finally(()=>window.clearTimeout(timer));
    return ()=>{active=false;controller.abort();window.clearTimeout(timer);};
  },[csrf]);
  useEffect(()=>{
    if(busy||(!["downloading","importing"].includes(snapshot?.download_job?.phase??"")&&!["downloading","verifying"].includes(snapshot?.converter?.phase??""))) return;
    const c=new AbortController();
    const timer=window.setTimeout(()=>{
      fetch("/api/model-providers/status",{credentials:"same-origin",cache:"no-store",signal:c.signal,
        headers:{"X-Nova10-CSRF":csrf}}).then(async r=>{
          if(!r.ok)throw new Error("PROVIDER_STATUS_UNAVAILABLE");
          setSnapshot(decode(await r.json()));
        }).catch(()=>{if(!c.signal.aborted)setError("İndirme durumu okunamadı. Ayarları yeniden aç.");});
    },1000);
    return ()=>{window.clearTimeout(timer);c.abort();};
  },[csrf,snapshot,busy]);
  const action=async(op:"configure"|"check"|"remove"|"access"|"download"|"import"|"cancel"|"prepare-converter"|"cancel-converter",provider:ProviderId,model?:string)=>{
    if (busy || !snapshot) return;
    setBusy(true);setError("");
    const payload:Record<string,string|boolean>={provider,confirm:true};
    if(op==="configure"){
      payload.api_key=keys[provider];
      setKeys(old=>({...old,[provider]:""}));
    }
    if (model) payload.model=model;
    const controller=new AbortController();
    const timer=window.setTimeout(()=>controller.abort(),18000);
    try{
      const response=await fetch("/api/model-providers/"+op,{method:"POST",credentials:"same-origin",
        cache:"no-store",signal:controller.signal,headers:{"Content-Type":"application/json","X-Nova10-CSRF":csrf},
        body:JSON.stringify(payload)});
      if (!response.ok) throw new Error("PROVIDER_ACTION_DENIED");
      setSnapshot(decode(await response.json()));
    }catch{setError("İşlem doğrulanamadı. Oturumu veya internet bağlantını kontrol et.");}
    finally{window.clearTimeout(timer);setBusy(false);}
  };
  return <div className="nova-settings-panel">
    <div className="settings-panel-heading"><h2>Model Sağlayıcıları</h2>
      <p>Yerel model depoları ve bağımsız bulut bağlantıları. Yerel Ollama varsayılan kalır.</p></div>
    <section className="settings-card settings-quick-card">
      <div><h3>Ollama · Yerel</h3><p>Mevcut kurulu motor ve model indirme akışı değişmedi.</p></div>
      {onCatalog&&<button type="button" className="model-refresh" onClick={onCatalog}>Model kataloğunu aç</button>}
    </section>
    <p className="nova-settings-muted">Anahtarlar yalnız bu uygulama oturumunda tutulur. Veritabanına, yedeklere ve sohbete aktarılmaz. <a href="https://huggingface.co/settings/tokens" target="_blank" rel="noopener noreferrer">Hugging Face anahtarı oluştur</a></p>
    {error&&<p role="alert" className="nova-settings-warning">{error}</p>}
    {!snapshot&&!error&&<p role="status">Bağlantılar yükleniyor…</p>}
    {snapshot&&providers.map(p=>{
      const state=snapshot.connections.find(x=>x.id===p.id)!;
      return <section className="settings-card" key={p.id}>
        <h3>{p.title}</h3><p>{p.description}</p>
        <p role="status">{state.configured?authText[state.authentication]:"Bağlı değil"}</p>
        <form className="nova-settings-field" onSubmit={e=>{e.preventDefault();void action("configure",p.id);}}>
          <label htmlFor={p.id+"-key"}>API anahtarı</label>
          <input id={p.id+"-key"} type="password" autoComplete="off" spellCheck={false}
            value={keys[p.id]} maxLength={512} disabled={busy}
            placeholder={state.configured?"•••••••• (değiştirmek için yeni anahtar)":"hf_…"}
            onChange={e=>setKeys(old=>({...old,[p.id]:e.target.value}))}/>
          <div className="nova-prompt-actions">
            <button type="submit" className="nova-settings-primary" disabled={busy||!/^hf_[A-Za-z0-9_-]{16,509}$/.test(keys[p.id])}>
              {state.configured?"Anahtarı değiştir":"Bağlantıyı ekle"}
            </button>
            <button type="button" disabled={busy||!state.configured} onClick={()=>{void action("check",p.id);}}>Hesabı doğrula</button>
            <button type="button" disabled={busy||!state.configured} onClick={()=>{setKeys(old=>({...old,[p.id]:""}));void action("remove",p.id);}}>Bağlantıyı kaldır</button>
          </div>
        </form>
        {p.id==="hf-hub"?<div>
          <small><a href="https://bilge.gov.tr/license/" target="_blank" rel="noopener noreferrer">Built with Bilge · Kullanım koşulları</a>. Koşulları resmi model sayfasında kabul et.</small>
          {snapshot.converter&&<div className="nova-settings-field">
            <strong>GGUF dönüştürücü · Qwen3 / Gemma3</strong>
            <span>Taşınabilir bağımlılıklar: {(snapshot.converter.download_bytes/1e6).toFixed(0)} MB indirme · {(snapshot.converter.disk_required/1e9).toFixed(1)} GB boş alan</span>
            <span role="status">{snapshot.converter.phase==="ready"?"Dosyalar doğrulandı; yerel GGUF dönüştürme için hazır.":
              snapshot.converter.phase==="present_unverified"?"Kurulum bulundu; yeniden doğrulanacak.":snapshot.converter.phase==="attention"?"Yerel kurulum kontrol edilmeli.":
              snapshot.converter.phase==="failed"?"Kurulum başarısız: "+(snapshot.converter.error??""):snapshot.converter.phase==="cancelled"?"İptal edildi.":snapshot.converter.phase==="absent"?"Kurulu değil":snapshot.converter.phase==="verifying"?"Dosyalar doğrulanıyor…":"İndiriliyor…"}</span>
            {["downloading","verifying"].includes(snapshot.converter.phase)?<>
              {snapshot.converter.total>0&&<progress value={snapshot.converter.done} max={snapshot.converter.total}/>}
              <button type="button" disabled={busy} onClick={()=>{void action("cancel-converter","hf-hub");}}>Kurulumu iptal et</button>
            </>:<button type="button" disabled={busy||snapshot.converter.phase==="attention"||["downloading","importing"].includes(snapshot.download_job?.phase??"")}
               onClick={()=>setConfirmConverter(true)}>{snapshot.converter.phase==="ready"||snapshot.converter.phase==="present_unverified"?"Dönüştürücüyü doğrula":"Dönüştürücüyü hazırla"}</button>}
            {confirmConverter&&<div><p>Python ve gerekli dosyalar Nova10 içinde ayrı klasöre kurulacak. Sistem kurulumu yapılmayacak.</p>
              <button type="button" disabled={busy} onClick={()=>{setConfirmConverter(false);void action("prepare-converter","hf-hub");}}>Hazırlamayı onayla</button>
              <button type="button" onClick={()=>setConfirmConverter(false)}>Vazgeç</button></div>}
          </div>}
          {models.map(m=>{
            const row=snapshot.hub_models.find(x=>x.id===m.id)!;
            return <div className="nova-settings-field" key={m.id}>
              <strong>{m.title}</strong><span>{m.type} · {row.file_count} dosya · {(row.size_bytes/1e9).toLocaleString("tr-TR",{maximumFractionDigits:2})} GB ham model</span>
              <a href={"https://huggingface.co/"+m.id} target="_blank" rel="noopener noreferrer">Resmî model sayfası</a>
              <span role="status">{accessText[row.access]}</span>
              {row.local.state==="attention"?<span role="alert">Yerel dosya kontrolü gerekli; mevcut dosyalar değiştirilmedi.</span>:
                row.local.state!=="absent"&&<span>Diskte {(row.local.present_bytes/1e9).toFixed(2)} GB bulundu; içeriği tekrar doğrulanacak.</span>}
              {snapshot.download_available&&<button type="button" disabled={busy||row.access!=="authorized"||["downloading","importing"].includes(snapshot.download_job?.phase??"")||row.local.state==="attention"}
                onClick={()=>setConfirmModel(m.id)}>{row.local.state==="present_unverified"?"Dosyaları doğrula":row.local.state==="partial_unverified"?"İndirmeye devam et":"Dosyaları indir"}</button>}
              {confirmModel===m.id&&<div><p>Mevcut dosyalar doğrulanacak; eksikler indirilecek (en fazla {(row.size_bytes/1e9).toFixed(2)} GB). Ollama aktarımı yapılmayacak.</p>
                <button type="button" disabled={busy||row.access!=="authorized"} onClick={()=>{setConfirmModel("");void action("download","hf-hub",m.id);}}>İndirmeyi onayla</button>
                <button type="button" onClick={()=>setConfirmModel("")}>Vazgeç</button></div>}
              {row.local.import_record_present&&<span>Yerel aktarım kaydı var; motor yeniden doğrulanmadan hazır sayılmaz.</span>}
              {snapshot.import_available&&row.local.state==="present_unverified"&&!row.local.import_record_present&&<button type="button" disabled={busy||["downloading","importing"].includes(snapshot.download_job?.phase??"")||["downloading","verifying"].includes(snapshot.converter?.phase??"")}
                onClick={()=>setConfirmImport(m.id)}>GGUF dönüştür ve Ollama’ya aktar</button>}
              {confirmImport===m.id&&<div><p>Kaynak ve dönüştürücü yeniden doğrulanacak. F16 GGUF yerel olarak üretilecek, ham dosyalar korunacak. Ollama hazır olmalı. Ek boş alan için yaklaşık {(6*row.size_bytes/1e9+1).toFixed(2)} GB ayır; işlem uzun sürebilir. Model sohbet için otomatik etkinleşmeyecek.</p>
                <button type="button" disabled={busy} onClick={()=>{setConfirmImport("");void action("import","hf-hub",m.id);}}>Dönüştürme ve aktarımı onayla</button>
                <button type="button" onClick={()=>setConfirmImport("")}>Vazgeç</button></div>}
              {snapshot.download_job?.model===m.id&&<div role="status">
                {["downloading","importing"].includes(snapshot.download_job.phase)?<>
                  {snapshot.download_job.phase==="importing"&&snapshot.download_job.done===snapshot.download_job.total?<progress/>:<progress value={snapshot.download_job.done} max={snapshot.download_job.total}/>}
                  <span>{snapshot.download_job.phase==="importing"?"Kaynak doğrulama / GGUF dönüşümü / motor aktarımı: ":""}{snapshot.download_job.phase==="importing"&&snapshot.download_job.done===snapshot.download_job.total?"İşlem sürüyor":(100*snapshot.download_job.done/snapshot.download_job.total).toFixed(1)+"%"}</span>
                  <button type="button" disabled={busy} onClick={()=>{void action("cancel","hf-hub");}}>İşlemi iptal et</button>
                </>:snapshot.download_job.phase==="verified"?"Dosyalar doğrulandı; henüz yerel motora aktarılmadı.":
                  snapshot.download_job.phase==="imported"?"Yerel motora aktarıldı; model yanıtı henüz denenmedi.":snapshot.download_job.phase==="cancelled"?"İptal edildi; tamamlanan dosyalar korundu.":"İşlem başarısız: "+(snapshot.download_job.error??"")}
                {snapshot.download_job.import_preview?.state==="format_checked_engine_pending"&&<span>Kaynak biçimi doğrulandı; motor aktarımı henüz test edilmedi.</span>}
                {snapshot.download_job.import_preview?.state==="format_rejected"&&<span role="alert">Kaynak biçimi aktarım ön kontrolünden geçmedi.</span>}
              </div>}
              <button className="model-refresh" type="button" disabled={busy||state.authentication!=="verified"} onClick={()=>{void action("access","hf-hub",m.id);}}>Model erişimini kontrol et</button>
            </div>;
          })}
          <small>Doğrulanmış dosyalar portable runtime içine alınır. Dönüştürücü kuruluysa ve kaynak dosyalar tamamsa açık onayla GGUF üretilebilir. Otomatik model etkinleştirme yapılmaz.</small>
        </div>:<small>Hesap doğrulaması inference iznini veya modelin bulutta sunulduğunu kanıtlamaz. Resmî Bilge modelleri şu anda Inference Providers üzerinde sunulmuyor. Ücretsiz hesapta dahil bulut işlem kredisi yoktur; ücretli kullanım için ayrıca kredi gerekir. Bulut çağrısı henüz etkin değil.</small>}
      </section>;
    })}
  </div>;
}
