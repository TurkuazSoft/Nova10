// Dosya Yolu: REPO_ROOT/webui/src/MaintenanceSchedulePanel.tsx
// Amac: Gözcü için imzalı UTC'ye bağlı, yalnız açık yerel oturumda ölçüm planı.
import {useEffect,useRef,useState} from "react";

type Plan={schedule_id:string;first_utc:number;interval_seconds:number;count:number;state:"scheduled"|"paused"|"completed"|"cancelled";next_index:number;skipped:number;revision:number};
type View={plans:Plan[];execution:"foreground-only"|"system-lifetime"|"system-stopped";clock_status:"verified"|"unverified";tick_status:"idle"|"processed"|"blocked"|"capacity"|"waiting"|"clock-unverified"|"busy"|"stopped"};
function parse(value:unknown):View|null{
  if(typeof value!=="object"||value===null)return null;
  const v=value as Record<string,unknown>;
  if(v.ok!==true||v.limit!==16||!["foreground-only","system-lifetime","system-stopped"].includes(String(v.execution))||!(v.clock_status==="verified"||v.clock_status==="unverified")||
     !["idle","processed","blocked","capacity","waiting","clock-unverified","busy","stopped"].includes(String(v.tick_status))||!Array.isArray(v.plans)||v.plans.length>16)return null;
  const int=(n:unknown,min:number,max:number)=>typeof n==="number"&&Number.isInteger(n)&&n>=min&&n<=max;
  if(!v.plans.every(p=>p&&typeof p==="object"&&typeof p.schedule_id==="string"&&/^[a-f0-9]{32}$/.test(p.schedule_id)&&
      int(p.first_utc,946684800,4102444799)&&int(p.interval_seconds,300,604800)&&int(p.count,1,30)&&
      ["scheduled","paused","completed","cancelled"].includes(p.state)&&int(p.next_index,0,p.count)&&
      int(p.skipped,0,p.next_index)&&int(p.revision,1,2147483647)))return null;
  return v as unknown as View;
}

export function MaintenanceSchedulePanel({csrf,disabled}:{csrf:string;disabled:boolean}){
  const [view,setView]=useState<View|null>(null);
  const [delay,setDelay]=useState(60);
  const [interval,setIntervalValue]=useState(300);
  const [count,setCount]=useState(3);
  const [notice,setNotice]=useState("");
  const [busy,setBusy]=useState(false);
  const pending=useRef<AbortController|null>(null);
  useEffect(()=>{setView(null);setNotice("");setBusy(false);return()=>{pending.current?.abort();pending.current=null;};},[csrf]);
  async function run(action?:{path:string;body:object}){
    if(pending.current||disabled)return;
    const abort=new AbortController();pending.current=abort;setBusy(true);setNotice("");
    const timeout=window.setTimeout(()=>abort.abort(),30000);
    let committed=false;
    const call=async(path:string,body?:object)=>{
      const response=await fetch("/api/maintenance/schedule"+path,{method:body?"POST":"GET",cache:"no-store",credentials:"same-origin",
        signal:abort.signal,headers:{"X-Nova10-CSRF":csrf,Accept:"application/json",...(body?{"Content-Type":"application/json"}:{})},
        ...(body?{body:JSON.stringify(body)}:{})});
      if(!response.ok)throw new Error(response.status===409?"CONFLICT":"FAILED");
      const data=await response.json();
      if(abort.signal.aborted||pending.current!==abort)throw new Error("STALE");
      return data;
    };
    try{
      if(action){const result=await call(action.path,action.body);if(result.ok!==true)throw new Error();committed=true;}
      const data=parse(await call(""));if(!data)throw new Error();
      setView(data);if(committed)setNotice(action?.path==="/system-stop"?"Bağımsız ölçüm durduruldu.":"Ölçüm planı kaydedildi.");
    }catch(e){if(pending.current===abort)setNotice(committed?"Plan kaydedildi; güncel durum alınamadı.":e instanceof Error&&e.message==="CONFLICT"?"Etkin plan var veya plan değişti. Listeyi yenile.":"Plan doğrulanamadı. İmzalı saati ve sahiplik iznini kontrol et.");}
    finally{window.clearTimeout(timeout);if(pending.current===abort){pending.current=null;setBusy(false);}}
  }
  const active=view?.plans.some(p=>p.state==="scheduled"||p.state==="paused");
  const labels={scheduled:"Planlandı",paused:"Duraklatıldı",completed:"Tamamlandı",cancelled:"İptal edildi"};
  return <div role="region" className="settings-card" aria-label="Gözcü zamanlanmış ölçümler">
    <h3>Zamanlanmış sistem ölçümleri</h3>
    <p>Ölçüm yalnız kurulum sahibinin açık yerel izniyle ve doğrulanmış imzalı saatle çalışır. Uygulama kapanınca durur; planlar korunur. Otomatik güncelleme, model ve dış gönderim yok.</p>
    <button type="button" disabled={disabled||busy} onClick={()=>void run()}>Planları yenile</button>
    {view&&<><p role="status">{view.execution==="system-lifetime"?"Bağımsız ölçüm: uygulama açıkken tarayıcı oturumu kapansa da çalışabilir.":view.execution==="system-stopped"?"Bağımsız ölçüm durduruldu. Yeniden açmak için yeni yerel uygulama onayı gerekir.":"Ölçüm yalnız açık ve izinli tarayıcı oturumunda çalışır."}</p>
      {view.execution==="system-lifetime"&&<button type="button" disabled={disabled||busy} onClick={()=>void run({path:"/system-stop",body:{confirm:true}})}>Bağımsız ölçümü durdur</button>}
      <p role="status">{view.clock_status==="verified"?"İmzalı saat doğrulandı.":"İmzalı saat yok. Saat ayarlarından imzalı zamanı doğrula."} {view.tick_status==="capacity"?"Ölçüm geçmişi dolu; kayıt yapılmadı.":view.tick_status==="blocked"?"Son kontrol engellendi.":view.tick_status==="clock-unverified"?"Bağımsız imzalı saat bekleniyor.":""}</p>
      <div><label htmlFor="schedule-delay">İlk ölçüm</label>
        <select id="schedule-delay" value={delay} onChange={e=>setDelay(Number(e.target.value))} disabled={busy||disabled}>
          <option value={60}>1 dakika sonra</option><option value={300}>5 dakika sonra</option><option value={900}>15 dakika sonra</option>
        </select>
        <label htmlFor="schedule-interval">Ölçüm aralığı</label>
        <select id="schedule-interval" value={interval} onChange={e=>setIntervalValue(Number(e.target.value))} disabled={busy||disabled}>
          <option value={300}>5 dakika</option><option value={900}>15 dakika</option><option value={1800}>30 dakika</option><option value={3600}>1 saat</option>
        </select>
        <label htmlFor="schedule-count">Ölçüm sayısı</label>
        <input id="schedule-count" type="number" min={1} max={30} step={1} value={count} onChange={e=>setCount(Number(e.target.value))} disabled={busy||disabled}/>
        <button type="button" disabled={busy||disabled||view.execution==="system-stopped"||view.clock_status!=="verified"||active||view.plans.length>=16||!Number.isInteger(count)||count<1||count>30}
          onClick={()=>void run({path:"",body:{confirm:true,delay_seconds:delay,interval_seconds:interval,count}})}>Yerel ölçüm planı oluştur</button>
      </div>
      <p>{view.plans.length}/16 plan · En çok 1 etkin plan.</p>
      <ul>{view.plans.map(p=><li key={p.schedule_id}>{labels[p.state]} · {new Date(p.first_utc*1000).toISOString()} · {p.next_index-p.skipped}/{p.count} ölçüm · {p.skipped} atlandı
        {(p.state==="scheduled"||p.state==="paused")&&<>{[p.state==="scheduled"?"pause":"resume","cancel"].map(action=><button type="button" key={action} disabled={busy||disabled||(action==="resume"&&view.execution==="system-stopped")} onClick={()=>void run({path:"/"+p.schedule_id+"/transition",body:{confirm:true,action,revision:p.revision}})}>{action==="pause"?"Duraklat":action==="resume"?"Sürdür":"İptal et"}</button>)}</>}
      </li>)}</ul></>}
    {notice&&<p role="status">{notice}</p>}
  </div>;
}
