// Dosya Yolu: REPO_ROOT/webui/src/CalendarPanel.tsx
// Amac: Mevcut Gorevler bolumunde owner-bound takvim adayi
// Modul - React TypeScript | Version: 0.1.0
// Aciklama: Acik kaydet/iptal. Imzali saat varsa salt okunur due; arka plan tetik yok.
// Bagimli Oldugu Katman: Workspace API
import {useEffect,useRef,useState} from "react";
type Reminder={id:string;title:string;local_at:string;zone:string;due_utc:number;zone_rules:string;state:"scheduled"|"acknowledged"|"cancelled";revision:number;due?:boolean};
function valid(row:unknown):row is Reminder{
  if(!row||typeof row!=="object")return false;
  const x=row as Reminder;
  return typeof x.id==="string"&&/^[a-f0-9]{32}$/.test(x.id)&&typeof x.title==="string"&&x.title.length<=240&&
    typeof x.local_at==="string"&&/^[0-9]{4}-[0-9]{2}-[0-9]{2}T[0-9]{2}:[0-9]{2}$/.test(x.local_at)&&
    typeof x.zone==="string"&&x.zone.length<=96&&typeof x.zone_rules==="string"&&x.zone_rules.length<=16&&
    Number.isSafeInteger(x.due_utc)&&(["scheduled","acknowledged","cancelled"] as string[]).includes(x.state)&&
    x.revision===(x.state==="scheduled"?1:2);
}
const labels={scheduled:"Planlandı",acknowledged:"Onaylandı",cancelled:"İptal edildi"};
export function CalendarPanel({csrf,onNoticeRefresh}:{csrf:string;onNoticeRefresh?:()=>void}){
  const [rows,setRows]=useState<Reminder[]>([]),[title,setTitle]=useState(""),[local,setLocal]=useState(""),[zone,setZone]=useState("");
  const [verified,setVerified]=useState(false),[clockAvailable,setClockAvailable]=useState(false);
  const [ready,setReady]=useState(false),[busy,setBusy]=useState(false),[error,setError]=useState("");
  const live=useRef(true),lock=useRef(false),request=useRef<AbortController|null>(null);
  const headers={"X-Nova10-CSRF":csrf};
  async function load(signal:AbortSignal){
    const r=await fetch("/api/calendar/reminders",{credentials:"same-origin",cache:"no-store",headers,signal});
    const data=await r.json();
    if(!r.ok||data.ok!==true||!["verified","unverified"].includes(data.clock_status)||typeof data.clock_available!=="boolean"||(data.clock_status==="verified"&&!data.clock_available)||data.background_enabled!==false||data.ack_enabled!==(data.clock_status==="verified")||
      !Array.isArray(data.reminders)||data.reminders.length>100||!data.reminders.every((row:unknown)=>valid(row)&&typeof row.due==="boolean"&&(!row.due||(row.state==="scheduled"&&data.ack_enabled))))throw Error();
    if(!signal.aborted&&live.current){setRows(data.reminders);setVerified(data.clock_status==="verified");setClockAvailable(data.clock_available);setReady(true);}
  }
  useEffect(()=>{
    live.current=true; const abort=new AbortController();request.current=abort;
    setRows([]);setReady(false);setVerified(false);setClockAvailable(false);setError("");
    void load(abort.signal).catch(()=>{if(!abort.signal.aborted&&live.current)setError("Kişisel görevler okunamadı veya erişim sona erdi.");});
    return ()=>{live.current=false;request.current?.abort();};
  },[csrf]);
  async function change(path:string,body:object,created=false){
    if(lock.current||!ready)return;
    lock.current=true;setBusy(true);setError("");
    const abort=new AbortController();request.current=abort;
    try{
      const r=await fetch(path,{method:"POST",credentials:"same-origin",cache:"no-store",headers:{...headers,"Content-Type":"application/json"},body:JSON.stringify(body),signal:abort.signal});
      const data=await r.json();
      if(r.status===400){
        if(path.endsWith("/acknowledge")){
          await load(abort.signal);
          if(live.current&&!abort.signal.aborted)onNoticeRefresh?.();
          if(live.current&&!abort.signal.aborted)setError("İmzalı saat güncel değil veya hatırlatma henüz gelmedi. Yenile ve yeniden kontrol et.");
        }else if(live.current&&!abort.signal.aborted)setError("Bilgileri kontrol et. Saat dilimi veya yaz/kış saati geçişi belirsiz olabilir.");
        return; // Rejected form keeps its draft and previously admitted rows.
      }
      if(!r.ok||data.ok!==true||!valid(data.reminder))throw Error("Görev işlemi reddedildi; yeniden açıp durumu kontrol et.");
      if(created&&live.current&&!abort.signal.aborted){setTitle("");setLocal("");}
      await load(abort.signal);
      if(live.current&&!abort.signal.aborted)onNoticeRefresh?.();
    }catch(e){if(live.current&&!abort.signal.aborted){setError(e instanceof Error&&e.message?e.message:"Görev kaydedilemedi.");setRows([]);setReady(false);setVerified(false);setClockAvailable(false);}}
    finally{lock.current=false;if(live.current&&!abort.signal.aborted)setBusy(false);}
  }
  function refresh(){
    if(lock.current)return;
    request.current?.abort();const abort=new AbortController();request.current=abort;
    setError("");setReady(false);setRows([]);setVerified(false);setClockAvailable(false);
    void load(abort.signal).then(()=>{if(live.current&&!abort.signal.aborted)onNoticeRefresh?.();}).catch(()=>{if(!abort.signal.aborted&&live.current)setError("Kişisel görevler okunamadı.");});
  }
  return <section className="nova-memory-page nova-tasks-page" aria-label="Zamanlanmış görevler">
    <h2>Zamanlanmış görevler</h2>
    <p>Bir defalık kişisel hatırlatmalar. Oturum açıkken zamanı gelenler Görevler sayacında gösterilir. Arka plan veya işletim sistemi bildirimi yok; hiçbir görev otomatik çalıştırılmaz.</p>
    <p role="status">{verified?"Son yenilemede imzalı ağ saati doğrulandı. Onay sırasında yeniden kontrol edilir.":clockAvailable?"Saat doğrulanmadı. Ayarlar → Kişiselleştirme → Konum ve zaman bağlamından imzalı ağ saatini açıp yenile.":"Bu oturumda imzalı saat yapılandırılmadı."}</p>
    <button type="button" onClick={refresh} disabled={busy}>Yenile</button>
    {error&&<p role="alert">{error}</p>}
    <form className="nova-settings-field" onSubmit={e=>{e.preventDefault();void change("/api/calendar/reminders",{title,local_at:local,zone,confirm:true},true);}}>
      <label htmlFor="calendar-title">Hatırlatma</label><input id="calendar-title" value={title} maxLength={240} required disabled={busy||!ready} onChange={e=>setTitle(e.target.value)}/>
      <label htmlFor="calendar-local">Yerel tarih ve saat</label><input id="calendar-local" type="datetime-local" step={60} required value={local} disabled={busy||!ready} onChange={e=>setLocal(e.target.value)}/>
      <label htmlFor="calendar-zone">Saat dilimi (IANA)</label><input id="calendar-zone" value={zone} maxLength={96} required placeholder="Europe/Istanbul" disabled={busy||!ready} onChange={e=>setZone(e.target.value)}/>
      <button className="nova-settings-primary" type="submit" disabled={busy||!ready||!title.trim()||!local||!zone.trim()}>Hatırlatmayı kaydet</button>
    </form>
    {ready&&!rows.length&&<p>Henüz kişisel hatırlatma yok.</p>}
    <ul className="task-list">{rows.map(row=><li key={row.id}><strong>{row.title}</strong><small>{row.local_at.replace("T"," ")} · {row.zone} · {labels[row.state]}</small>
      {ready&&verified&&row.due&&row.state==="scheduled"&&<><small>Zamanı geldi (imzalı saat)</small><button type="button" disabled={busy} onClick={()=>void change("/api/calendar/reminders/"+row.id+"/acknowledge",{revision:row.revision,confirm:true})}>Okudum</button></>}
      {row.state==="scheduled"&&<button type="button" disabled={busy||!ready} onClick={()=>void change("/api/calendar/reminders/"+row.id+"/cancel",{revision:row.revision,confirm:true})}>Hatırlatmayı iptal et</button>}
    </li>)}</ul>
  </section>;
}
