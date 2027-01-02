// Dosya Yolu: REPO_ROOT/webui/src/CalendarPanel.tsx
// Amac: Mevcut Gorevler bolumunde owner-bound takvim adayi
// Modul - React TypeScript | Version: 0.1.0
// Aciklama: Acik kaydet/iptal. Imzali saat varsa salt okunur due; arka plan tetik yok.
// Bagimli Oldugu Katman: Workspace API
import {useEffect,useRef,useState} from "react";
type RepeatPreview={receipt:string;count:number;occurrences:{local_at:string;zone:string;due_utc:number}[]};
import {checkSeries,isId,validSeries,type Reminder,type Series,type SeriesAction} from "./calendarSeries";
const seriesLabels={active:"Etkin",paused:"Duraklatıldı",cancelled:"İptal edildi"};
const seriesActions={pause:"Duraklat",resume:"Sürdür",cancel:"Seriyi iptal et"};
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
  const [repeatEnabled,setRepeatEnabled]=useState(false),[seriesEnabled,setSeriesEnabled]=useState(false),[groups,setGroups]=useState<Series[]>([]),[seriesAction,setSeriesAction]=useState<SeriesAction|null>(null);
  const [frequency,setFrequency]=useState<"once"|"daily"|"weekly">("once"),[count,setCount]=useState(7),[repeatPreview,setRepeatPreview]=useState<RepeatPreview|null>(null);
  const [verified,setVerified]=useState(false),[clockAvailable,setClockAvailable]=useState(false);
  const [ready,setReady]=useState(false),[busy,setBusy]=useState(false),[error,setError]=useState("");
  const live=useRef(true),lock=useRef(false),request=useRef<AbortController|null>(null);
  const headers={"X-Nova10-CSRF":csrf};
  async function load(signal:AbortSignal){
    const r=await fetch("/api/calendar/reminders",{credentials:"same-origin",cache:"no-store",headers,signal});
    const data=await r.json();
    if(!r.ok||data.ok!==true||!["verified","unverified"].includes(data.clock_status)||typeof data.clock_available!=="boolean"||typeof data.repeat_available!=="boolean"||(data.clock_status==="verified"&&!data.clock_available)||data.background_enabled!==false||data.ack_enabled!==(data.clock_status==="verified")||
      !Array.isArray(data.reminders)||data.reminders.length>100||!data.reminders.every((row:unknown)=>valid(row)&&typeof row.due==="boolean"&&(!row.due||(row.state==="scheduled"&&data.ack_enabled))))throw Error();
    const checkedGroups=checkSeries(data.reminders,data.series,data.series_available);
    if(!signal.aborted&&live.current){setRows(data.reminders);setGroups(checkedGroups);setSeriesEnabled(data.series_available===true);setSeriesAction(null);setVerified(data.clock_status==="verified");setClockAvailable(data.clock_available);setRepeatEnabled(data.repeat_available);setReady(true);}
  }
  useEffect(()=>{
    live.current=true; const abort=new AbortController();request.current=abort;
    setRows([]);setReady(false);setVerified(false);setClockAvailable(false);setRepeatEnabled(false);setSeriesEnabled(false);setGroups([]);setSeriesAction(null);setRepeatPreview(null);setError("");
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
    }catch(e){if(live.current&&!abort.signal.aborted){setError(e instanceof Error&&e.message?e.message:"Görev kaydedilemedi.");setRows([]);setReady(false);setVerified(false);setClockAvailable(false);setRepeatEnabled(false);setSeriesEnabled(false);setGroups([]);setSeriesAction(null);}}
    finally{lock.current=false;if(live.current&&!abort.signal.aborted)setBusy(false);}
  }
  async function repeatCall(operation:"inspect"|"create"|"revoke"){
    if(lock.current||!ready||!repeatEnabled)return;
    const receipt=repeatPreview?.receipt;
    if(operation==="create"&&!receipt)return;
    lock.current=true;setBusy(true);setError("");setRepeatPreview(null);
    const abort=new AbortController();request.current=abort;
    try{
      const fields=operation==="inspect"?{title,local_at:local,zone,frequency,count}:operation==="create"?{receipt,confirm:true}:{confirm:true};
      const res=await fetch("/api/calendar/repeat/"+operation,{method:"POST",credentials:"same-origin",cache:"no-store",headers:{...headers,"Content-Type":"application/json"},body:JSON.stringify(fields),signal:abort.signal});
      const result=await res.json();
      if(!res.ok||result.ok!==true)throw Error(operation==="inspect"?"Tekrar tarihlerini kontrol et. Yaz/kış saati geçişi belirsiz veya tarih geçersiz olabilir.":"Tekrar önizlemesi sona erdi ya da takvim kapasitesi doldu. Yeniden doğrula.");
      if(operation==="inspect"){
        if(typeof result.receipt!=="string"||!/^[A-Za-z0-9_-]{43}$/.test(result.receipt)||result.count!==count
           ||!Array.isArray(result.occurrences)||result.occurrences.length!==count||count<2||count>30||
           !result.occurrences.every((r:Record<string,unknown>)=>r&&typeof r.local_at==="string"&&/^[0-9]{4}-[0-9]{2}-[0-9]{2}T[0-9]{2}:[0-9]{2}$/.test(r.local_at)
           &&typeof r.zone==="string"&&r.zone===zone&&typeof r.due_utc==="number"&&Number.isSafeInteger(r.due_utc)))throw Error("Tekrar önizlemesi doğrulanamadı.");
        if(live.current&&!abort.signal.aborted)setRepeatPreview(result as RepeatPreview);
      }else if(operation==="create"){
        if(result.created!==count||(seriesEnabled?!isId(result.series_id):result.series_id!==undefined))throw Error("Kaydedilen hatırlatma sayısı doğrulanamadı.");
        if(live.current&&!abort.signal.aborted){setTitle("");setLocal("");setFrequency("once");}
        await load(abort.signal);
        if(live.current&&!abort.signal.aborted)onNoticeRefresh?.();
      }
    }catch(e){if(live.current&&!abort.signal.aborted)setError(e instanceof Error?e.message:"Tekrar işlemi başarısız oldu.");}
    finally{lock.current=false;if(live.current&&!abort.signal.aborted)setBusy(false);}
  }
  async function applySeries(){
    if(lock.current||!ready||!seriesEnabled||!seriesAction)return;
    const pending=seriesAction;setSeriesAction(null);
    lock.current=true;setBusy(true);setError("");
    const abort=new AbortController();request.current=abort;
    try{
      const res=await fetch("/api/calendar/series/"+pending.id+"/"+pending.action,{method:"POST",credentials:"same-origin",cache:"no-store",headers:{...headers,"Content-Type":"application/json"},body:JSON.stringify({revision:pending.revision,confirm:true}),signal:abort.signal});
      const data=await res.json();
      if(res.status===409){await load(abort.signal);if(live.current&&!abort.signal.aborted)setError("Seri değişmiş. Güncel durumu kontrol edip yeniden onayla.");return;}
      if(!res.ok||data.ok!==true||!validSeries(data.series,false)||data.series.id!==pending.id)throw Error("Seri işlemi reddedildi.");
      await load(abort.signal);
      if(live.current&&!abort.signal.aborted)onNoticeRefresh?.();
    }catch(e){if(live.current&&!abort.signal.aborted){setError(e instanceof Error?e.message:"Seri işlemi başarısız oldu.");setRows([]);setGroups([]);setReady(false);setSeriesEnabled(false);setRepeatEnabled(false);setVerified(false);setClockAvailable(false);}}
    finally{lock.current=false;if(live.current&&!abort.signal.aborted)setBusy(false);}
  }
  function refresh(){
    if(lock.current)return;
    request.current?.abort();const abort=new AbortController();request.current=abort;
    setError("");setReady(false);setRows([]);setGroups([]);setSeriesEnabled(false);setSeriesAction(null);setVerified(false);setClockAvailable(false);setRepeatEnabled(false);
    void load(abort.signal).then(()=>{if(live.current&&!abort.signal.aborted)onNoticeRefresh?.();}).catch(()=>{if(!abort.signal.aborted&&live.current)setError("Kişisel görevler okunamadı.");});
  }
  return <section className="nova-memory-page nova-tasks-page" aria-label="Zamanlanmış görevler">
    <h2>Zamanlanmış görevler</h2>
    <p>{repeatEnabled?"Bir defalık veya sonlu tekrar halinde kişisel hatırlatmalar.":"Bir defalık kişisel hatırlatmalar."} Oturum açıkken zamanı gelenler Görevler sayacında gösterilir. Arka plan veya işletim sistemi bildirimi yok; hiçbir görev otomatik çalıştırılmaz.</p>
    <p role="status">{verified?"Son yenilemede imzalı ağ saati doğrulandı. Onay sırasında yeniden kontrol edilir.":clockAvailable?"Saat doğrulanmadı. Ayarlar → Kişiselleştirme → Konum ve zaman bağlamından imzalı ağ saatini açıp yenile.":"Bu oturumda imzalı saat yapılandırılmadı."}</p>
    <button type="button" onClick={refresh} disabled={busy}>Yenile</button>
    {error&&<p role="alert">{error}</p>}
    <form className="nova-settings-field" onSubmit={e=>{e.preventDefault();if(repeatEnabled&&frequency!=="once")void repeatCall("inspect");else void change("/api/calendar/reminders",{title,local_at:local,zone,confirm:true},true);}}>
      <label htmlFor="calendar-title">Hatırlatma</label><input id="calendar-title" value={title} maxLength={240} required disabled={busy||!ready} onChange={e=>{setTitle(e.target.value);setRepeatPreview(null);}}/>
      <label htmlFor="calendar-local">Yerel tarih ve saat</label><input id="calendar-local" type="datetime-local" step={60} required value={local} disabled={busy||!ready} onChange={e=>{setLocal(e.target.value);setRepeatPreview(null);}}/>
      <label htmlFor="calendar-zone">Saat dilimi (IANA)</label><input id="calendar-zone" value={zone} maxLength={96} required placeholder="Europe/Istanbul" disabled={busy||!ready} onChange={e=>{setZone(e.target.value);setRepeatPreview(null);}}/>
      {repeatEnabled&&<><label htmlFor="calendar-frequency">Tekrar</label><select id="calendar-frequency" value={frequency} disabled={busy||!ready}
        onChange={e=>{setFrequency(e.currentTarget.value as "once"|"daily"|"weekly");setRepeatPreview(null);}}>
        <option value="once">Bir kez</option><option value="daily">Her gün</option><option value="weekly">Her hafta</option></select>
        {frequency!=="once"&&<><label htmlFor="calendar-repeat-count">Toplam hatırlatma sayısı (2–30)</label><input id="calendar-repeat-count" type="number" min={2} max={30} step={1} value={Number.isFinite(count)?count:""} disabled={busy||!ready} required
          onChange={e=>{setCount(e.currentTarget.valueAsNumber);setRepeatPreview(null);}}/>
          <small>Her kayıt aynı yerel saatte oluşturulur. Grup sonludur; tarihleri onaylamadan hiçbir kayıt eklenmez.</small></>}</>}
      <button className="nova-settings-primary" type="submit" disabled={busy||!ready||!title.trim()||!local||!zone.trim()||(repeatEnabled&&frequency!=="once"&&(!Number.isSafeInteger(count)||count<2||count>30))}>
        {repeatEnabled&&frequency!=="once"?"Tekrar tarihlerini önizle":"Hatırlatmayı kaydet"}</button>
    </form>
    {repeatEnabled&&repeatPreview&&<section className="settings-card nova-backup-preview" aria-label="Tekrar önizlemesi">
      <h3>{repeatPreview.count} hatırlatma</h3>
      <ul>{repeatPreview.occurrences.map(row=><li key={row.local_at}><span>{row.local_at.replace("T"," ")} · {row.zone}</span><small>{new Date(row.due_utc*1000).toISOString().slice(0,16).replace("T"," ")} UTC</small></li>)}</ul>
      <p>Tüm tarihler tek işlemde kaydedilir; kapasite veya tarih hatasında hiçbiri eklenmez.</p>
      <button className="nova-settings-primary" type="button" disabled={busy} onClick={()=>void repeatCall("create")}>Tüm hatırlatmaları kaydet</button>
      <button type="button" disabled={busy} onClick={()=>void repeatCall("revoke")}>Vazgeç</button>
    </section>}
    {ready&&seriesEnabled&&groups.length>0&&<section aria-label="Hatırlatma serileri" className="settings-card">
      <h3>Hatırlatma serileri</h3>
      <p>Duraklatma okunmamış bildirimleri gizler. Sürdürme mevcut tarihleri değiştirmez. İptal, yalnız bekleyen kayıtları iptal eder ve geçmişi korur.</p>
      <ul className="task-list">{groups.map(g=><li key={g.id}><strong>{g.title}</strong><small>{g.frequency==="daily"?"Her gün":"Her hafta"} · {g.count} hatırlatma · {seriesLabels[g.state]}</small>
        {g.state!=="cancelled"&&<><button type="button" disabled={busy} onClick={()=>setSeriesAction({id:g.id,revision:g.revision,action:g.state==="active"?"pause":"resume"})}>{g.state==="active"?"Duraklat":"Sürdür"}</button>
        <button type="button" disabled={busy} onClick={()=>setSeriesAction({id:g.id,revision:g.revision,action:"cancel"})}>Seriyi iptal et</button></>}
      </li>)}</ul>
      {seriesAction&&<section className="nova-backup-preview" aria-label="Seri işlem onayı"><p>{groups.find(g=>g.id===seriesAction.id)?.title} · {seriesActions[seriesAction.action]}</p>
        <button type="button" className="nova-settings-primary" disabled={busy} onClick={()=>void applySeries()}>Seri işlemini onayla</button>
        <button type="button" disabled={busy} onClick={()=>setSeriesAction(null)}>Vazgeç</button></section>}
    </section>}
    {ready&&!rows.length&&<p>Henüz kişisel hatırlatma yok.</p>}
    <ul className="task-list">{rows.map(row=><li key={row.id}><strong>{row.title}</strong><small>{row.local_at.replace("T"," ")} · {row.zone} · {labels[row.state]}{row.series_id&&groups.find(g=>g.id===row.series_id)?.state==="paused"&&row.state==="scheduled"?" · Seri duraklatıldı":""}</small>
      {ready&&verified&&row.due&&row.state==="scheduled"&&<><small>Zamanı geldi (imzalı saat)</small><button type="button" disabled={busy} onClick={()=>void change("/api/calendar/reminders/"+row.id+"/acknowledge",{revision:row.revision,confirm:true})}>Okudum</button></>}
      {row.state==="scheduled"&&<button type="button" disabled={busy||!ready} onClick={()=>void change("/api/calendar/reminders/"+row.id+"/cancel",{revision:row.revision,confirm:true})}>Hatırlatmayı iptal et</button>}
    </li>)}</ul>
  </section>;
}
