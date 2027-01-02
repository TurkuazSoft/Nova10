// Dosya Yolu: REPO_ROOT/webui/src/OwnerMaintenancePanel.tsx
// Amac: Yalniz native kurulum sahibinin istege bagli yerel Gozcu raporu
// Modul - React View | Version: 0.2.0
import {useEffect,useRef,useState} from "react";
import {parseMaintenanceReport,parseMaintenanceModels,parseMaintenanceAdvice,type MaintenanceReport,type MaintenanceModel} from "./maintenanceReport";

import {MaintenanceSchedulePanel} from "./MaintenanceSchedulePanel";
import {MaintenanceHistoryPanel} from "./MaintenanceHistoryPanel";

export function OwnerMaintenancePanel({csrf,adviceAllowed,historyAllowed=false,scheduleAllowed=false}:{csrf:string;adviceAllowed:boolean;historyAllowed?:boolean;scheduleAllowed?:boolean}) {
  const [report,setReport]=useState<MaintenanceReport|null>(null);
  const [busy,setBusy]=useState(false);
  const [notice,setNotice]=useState("");
  const [models,setModels]=useState<MaintenanceModel[]>([]);
  const [listed,setListed]=useState(false);
  const [selected,setSelected]=useState("");
  const [primary,setPrimary]=useState<string|null>(null);
  const [adviceModel,setAdviceModel]=useState<string|null>(null);
  const [notRun,setNotRun]=useState(false);
  const pending=useRef<AbortController|null>(null);
  useEffect(()=>{
    setBusy(false);setReport(null);setNotice("");setModels([]);setListed(false);setSelected("");setPrimary(null);setAdviceModel(null);setNotRun(false);
    return ()=>{const request=pending.current;pending.current=null;request?.abort();};
  },[csrf,adviceAllowed]);
  const run=async(kind:"health"|"models"|"advice")=>{
    if(pending.current)return;
    const choice=models.find(x=>x.name===selected);
    if(kind!=="health"&&(!adviceAllowed||(kind==="advice"&&!choice)))return;
    const controller=new AbortController();pending.current=controller;
    setBusy(true);setNotice("");
    if(kind==="models"){setModels([]);setListed(false);setSelected("");}
    else {setReport(null);setPrimary(null);setAdviceModel(null);setNotRun(false);}
    const timer=window.setTimeout(()=>controller.abort(),kind==="advice"?70000:15000);
    try {
      const response=await fetch("/api/maintenance/"+kind,{method:kind==="health"?"GET":"POST",
        credentials:"same-origin",cache:"no-store",signal:controller.signal,
        headers:{"X-Nova10-CSRF":csrf,Accept:"application/json",...(kind==="health"?{}:{"Content-Type":"application/json"})},
        ...(kind==="health"?{}:{body:JSON.stringify(kind==="models"?{confirm:true}:{model:choice!.name,digest:choice!.digest,confirm:true})})});
      if(!response.ok)throw new Error();
      const data:unknown=await response.json();
      if(controller.signal.aborted||pending.current!==controller)return;
      if(kind==="health"){
        const result=parseMaintenanceReport(data);
        if(!result)throw new Error();
        setReport(result);
      }else if(kind==="models"){
        const result=parseMaintenanceModels(data);
        if(!result)throw new Error();
        setModels(result);setListed(true);
      }else{
        const result=parseMaintenanceAdvice(data,choice!);
        if(!result)throw new Error();
        setReport(result.report);setPrimary(result.primary);setAdviceModel(result.model);setNotRun(result.primary===null);
      }
    } catch {
      if(pending.current===controller)setNotice(kind==="health"?"Sağlık raporu alınamadı veya sahiplik izni sona erdi.":
        "Yerel model işlemi tamamlanamadı. Motorun hazır olduğunu, modelin değişmediğini ve başka işlem çalışmadığını kontrol et.");
    } finally {
      window.clearTimeout(timer);
      if(pending.current===controller){pending.current=null;setBusy(false);}
    }
  };
  return <section className="nova-settings-panel" aria-label="Nova10 Gözcü">
    <h2>Nova10 Gözcü</h2>
    <p>Yalnızca yerel kurulum sahibinin isteğiyle ölçüm yapılır. Kullanıcı içerikleri okunmaz; otomatik müdahale ve dış veri gönderimi kapalıdır.</p>
    <button type="button" className="nova-settings-primary" disabled={busy} onClick={()=>void run("health")}>Sağlık raporu al</button>
    {adviceAllowed&&<div className="settings-card" aria-label="Yerel model önerisi">
      <h3>Yerel modelle önceliklendir</h3>
      <p>Önce Motor bölümünde hazır olan yerel modelleri listele, birini seç. Yalnız yeni sağlık ölçümündeki bulgu kodları modele iletilir. Model indirilmez ve sohbet geçmişi değişmez.</p>
      <button type="button" disabled={busy} onClick={()=>void run("models")}>Kurulu yerel modelleri listele</button>
      {listed&&models.length===0&&<p role="status">Uygun kurulu model bulunamadı.</p>}
      {models.length>0&&<><label htmlFor="maintenance-model">Gözcü modeli</label>
        <select id="maintenance-model" value={selected} disabled={busy} onChange={e=>setSelected(e.target.value)}>
          <option value="">Model seç</option>{models.map(m=><option key={m.name} value={m.name}>{m.name}</option>)}
        </select>
        <button type="button" className="nova-settings-primary" disabled={busy||!selected} onClick={()=>void run("advice")}>Yeniden ölç ve seçili modelle öneri al</button></>}
    </div>}
    {scheduleAllowed&&historyAllowed&&<MaintenanceSchedulePanel csrf={csrf} disabled={busy}/>}
    {historyAllowed&&<MaintenanceHistoryPanel csrf={csrf} disabled={busy} scheduleAllowed={scheduleAllowed}/>}
    {busy&&<p role="status">Yerel işlem sürüyor…</p>}
    {notice&&<p role="alert">{notice}</p>}
    {report&&<div role="region" className="settings-card" aria-label="Yerel sağlık sonucu">
      <h3>{report.findings.length?"Dikkat gerektiren ölçümler":"Ölçülen kapsamda sorun saptanmadı"}</h3>
      {report.metrics?<dl>
        <dt>CPU (kısa örnek)</dt><dd>%{report.metrics.cpu_percent} · {report.metrics.logical_cpus} mantıksal işlemci</dd>
        <dt>Kullanılabilir RAM</dt><dd>{report.metrics.ram_available_mib} / {report.metrics.ram_total_mib} MiB</dd>
        <dt>Boş disk alanı</dt><dd>{report.metrics.disk_free_mib} / {report.metrics.disk_total_mib} MiB</dd>
      </dl>:<p>Kaynak ölçümü doğrulanamadı.</p>}
      <p>Veritabanı: {report.database.status==="ready"?`Bağlantı yanıtı: ${report.database.latency_ms} ms`:"Doğrulanamadı"}</p>
      <p>Model motoru: {({ready:"Hazır",starting:"Başlatılıyor",not_started:"Başlatılmadı",unavailable:"Doğrulanamadı",not_run:"Ölçülmedi"})[report.engine]}</p>
      <p>Çalışma zamanı grafiği: ölçülmedi.</p>
      {adviceAllowed&&primary&&<p role="status"><strong>{adviceModel} modelinin seçtiği öncelik:</strong> {report.suggestions[0]}. Diğer öneriler sabit sıradadır.</p>}
      {adviceAllowed&&notRun&&<p role="status">Ölçülen bulgu olmadığı için model çalıştırılmadı.</p>}
      {!!report.suggestions.length&&<ul>{report.suggestions.map((item,i)=><li key={report.findings[i]}>{item}</li>)}</ul>}
      <small>Bu rapor tam güvenlik veya performans kabulü değildir. Öneriler otomatik çalıştırılmaz.</small>
    </div>}
  </section>;
}
