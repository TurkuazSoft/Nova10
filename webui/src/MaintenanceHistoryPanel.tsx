// Dosya Yolu: REPO_ROOT/webui/src/MaintenanceHistoryPanel.tsx
// Amac: Yerel Gözcü ölçümlerinin açık istekle kaydı ve geçmişi
import {useEffect,useRef,useState} from "react";
import {parseMaintenanceHistory,maintenanceHistoryFile} from "./maintenanceReport";
import type {MaintenanceHistoryRow} from "./maintenanceReport";

export function MaintenanceHistoryPanel({csrf,disabled,scheduleAllowed=false}:{csrf:string;disabled:boolean;scheduleAllowed?:boolean}) {
  const [rows,setRows]=useState<MaintenanceHistoryRow[]|null>(null);
  const [notice,setNotice]=useState("");
  const [busy,setBusy]=useState(false);
  const [ticket,setTicket]=useState<string|null>(null);
  const pending=useRef<AbortController|null>(null);
  useEffect(()=>{setRows(null);setNotice("");setTicket(null);setBusy(false);
    return ()=>{pending.current?.abort();pending.current=null;};
  },[csrf]);
  async function run(action:"save"|"view"|"json"|"csv"){
    if(pending.current||disabled)return;
    const abort=new AbortController();pending.current=abort;setBusy(true);setNotice("");
    const timeout=window.setTimeout(()=>abort.abort(),30000);
    const call=async(path:string,body?:object)=>{
      const response=await fetch("/api/maintenance/history"+path,{
        method:body?"POST":"GET",credentials:"same-origin",cache:"no-store",signal:abort.signal,
        headers:{"X-Nova10-CSRF":csrf,Accept:"application/json",...(body?{"Content-Type":"application/json"}:{})},
        ...(body?{body:JSON.stringify(body)}:{})});
      const data=await response.json();
      if(!response.ok){
        if(response.status===409&&data?.error==="MAINTENANCE_TELEMETRY_FULL")throw new Error("FULL");
        throw new Error("FAILED");
      }
      if(abort.signal.aborted||pending.current!==abort)throw new Error("STALE");
      return data;
    };
    let committed=false;
    try{
      if(action==="save"){
        let key=ticket;
        if(!key){
          const data=await call("/reserve",{confirm:true});
          if(data.ok!==true||typeof data.ticket!=="string"||!/^[a-f0-9]{32}$/.test(data.ticket))throw new Error();
          key=data.ticket as string;setTicket(key);
        }
        const result=await call("/record",{ticket:key,confirm:true});
        if(result.ok!==true||!Number.isInteger(result.sequence)||result.sequence<1||result.sequence>256||typeof result.inserted!=="boolean")throw new Error();
        committed=true;setTicket(null);setNotice("Ölçüm kaydedildi.");
      }
      // Always obtain a fresh owner-scoped GET. Cached visible rows are
      // never used for export, and a cancelled/unmounted request cannot download.
      const fresh=await call("");
      const history=parseMaintenanceHistory(fresh);
      if(!history)throw new Error();
      if(action==="json"||action==="csv"){
        const bytes=await maintenanceHistoryFile(fresh,action);
        if(abort.signal.aborted||pending.current!==abort)throw new Error("STALE");
        const href=URL.createObjectURL(new Blob([bytes],{type:action==="json"?"application/json;charset=utf-8":"text/csv;charset=utf-8"}));
        const link=document.createElement("a");
        try{link.href=href;link.download="nova10-olcum-gecmisi."+action;link.click();}
        finally{window.setTimeout(()=>URL.revokeObjectURL(href),1000);}
        setNotice("Yerel ölçüm dosyası hazırlandı; dışarı gönderilmedi.");
      }
      setRows(history);
    }catch(e){
      if(pending.current===abort&&(action==="json"||action==="csv")){
        setRows(null);setNotice("Ölçüm dosyası doğrulanamadı; indirme yapılmadı.");
      }else if(pending.current===abort)setNotice(committed?"Ölçüm kaydedildi; geçmiş gösterilemedi.":e instanceof Error&&e.message==="FULL"?
        "Geçmiş dolu (256 kayıt). Eski kayıtlar korunuyor.":"Ölçüm veya geçmiş işlemi doğrulanamadı. Aynı kaydı güvenle tekrar deneyebilirsin.");
    }finally{
      window.clearTimeout(timeout);
      if(pending.current===abort){pending.current=null;setBusy(false);}
    }
  }
  return <div role="region" className="settings-card" aria-label="Yerel ölçüm geçmişi">
    <h3>Yerel ölçüm geçmişi</h3>
    <p>En çok 256 sistem ölçümü. Sohbet veya kullanıcı verisi kaydedilmez; dış gönderim kapalı. {scheduleAllowed?"Yalnız açık yerel plan ayrıca ölçüm kaydedebilir.":"Otomatik kayıt kapalı."}</p>
    <button type="button" disabled={disabled||busy} onClick={()=>void run("save")}>{ticket?"Aynı kaydı tekrar doğrula":"Yeni ölçüm kaydet"}</button>
    <button type="button" disabled={disabled||busy} onClick={()=>void run("view")}>Geçmişi göster</button>
    <button type="button" disabled={disabled||busy} onClick={()=>void run("json")}>JSON indir</button>
    <button type="button" disabled={disabled||busy} onClick={()=>void run("csv")}>CSV indir</button>
    <small>Yalnız güncel doğrulanmış sistem ölçümleri; dosya bilgisayarına iner.</small>
    {busy&&<p role="status">Yerel geçmiş işlemi sürüyor…</p>}
    {notice&&<p role="status">{notice}</p>}
    {rows!==null&&<><p>{rows.length} / 256 kayıt</p>
      <ul>{rows.slice().reverse().map(r=><li key={r.sequence}>
        #{r.sequence} · {r.clock_status==="verified"?"İmzalı UTC: "+new Date(r.utc_lower!*1000).toISOString()+" – "+new Date(r.utc_upper!*1000).toISOString():"Zaman doğrulanmadı"}
        {" · CPU: "+(r.cpu_percent===null?"ölçülmedi":"%"+r.cpu_percent)}
        {" · RAM: "+(r.ram_available_mib===null?"ölçülmedi":r.ram_available_mib+" MiB boş")}
        {" · Disk: "+(r.disk_free_mib===null?"ölçülmedi":r.disk_free_mib+" MiB boş")}
        {" · DB: "+(r.latency_ms===null?"doğrulanmadı":r.latency_ms+" ms")}
      </li>)}</ul></>}
  </div>;
}
