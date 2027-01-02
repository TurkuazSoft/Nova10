// Dosya Yolu: REPO_ROOT/webui/src/OwnerMaintenancePanel.tsx
// Amac: Yalniz native kurulum sahibinin istege bagli yerel Gozcu raporu
// Modul - React View | Version: 0.1.0
import {useEffect,useRef,useState} from "react";
import {parseMaintenanceReport,type MaintenanceReport} from "./maintenanceReport";

export function OwnerMaintenancePanel({csrf}:{csrf:string}) {
  const [report,setReport]=useState<MaintenanceReport|null>(null);
  const [busy,setBusy]=useState(false);
  const [notice,setNotice]=useState("");
  const pending=useRef<AbortController|null>(null);
  useEffect(()=>()=>{const request=pending.current;pending.current=null;request?.abort();},[csrf]);
  const refresh=async()=>{
    if(pending.current&&!pending.current.signal.aborted)return;
    const controller=new AbortController();pending.current=controller;
    setBusy(true);setNotice("");setReport(null);
    const timer=window.setTimeout(()=>controller.abort(),15000);
    try {
      const response=await fetch("/api/maintenance/health",{credentials:"same-origin",cache:"no-store",
        signal:controller.signal,headers:{"X-Nova10-CSRF":csrf,Accept:"application/json"}});
      if(!response.ok)throw new Error();
      const result=parseMaintenanceReport(await response.json());
      if(!result)throw new Error();
      if(!controller.signal.aborted)setReport(result);
    } catch {
      if(pending.current===controller)setNotice("Sağlık raporu alınamadı veya sahiplik izni sona erdi.");
    } finally {
      window.clearTimeout(timer);
      if(pending.current===controller){pending.current=null;setBusy(false);}
    }
  };
  return <section className="nova-settings-panel" aria-label="Nova10 Gözcü">
    <h2>Nova10 Gözcü</h2>
    <p>Yalnızca yerel kurulum sahibinin isteğiyle ölçüm yapılır. Kullanıcı içerikleri okunmaz; otomatik müdahale, model önerisi ve dış veri gönderimi bu aşamada kapalıdır.</p>
    <button type="button" className="nova-settings-primary" disabled={busy} onClick={()=>void refresh()}>Sağlık raporu al</button>
    {busy&&<p role="status">Yerel ölçüm alınıyor…</p>}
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
      {!!report.suggestions.length&&<ul>{report.suggestions.map((item,i)=><li key={report.findings[i]}>{item}</li>)}</ul>}
      <small>Bu rapor tam güvenlik veya performans kabulü değildir.</small>
    </div>}
  </section>;
}
