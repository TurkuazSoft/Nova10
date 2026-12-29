// Dosya Yolu: REPO_ROOT/webui/src/TimeContext.tsx
// Amac: Acik oturum konumu ve bilgisayar saatinden bagimsiz ag saati.
// Modul - React View | Version: 0.1.0
// Bagimli Oldugu Katman: Workspace API
import {useEffect,useState} from "react";
type Context={configured:boolean;source:string;location?:string;offset_minutes?:number;local_time?:string;utc?:string;age_seconds?:number};
export function TimeContext({csrf}:{csrf:string}) {
  const [state,setState]=useState<Context>({configured:false,source:"unavailable"});
  const [location,setLocation]=useState("");
  const [offset,setOffset]=useState("180");
  const [busy,setBusy]=useState(false);
  const [error,setError]=useState("");
  async function request(action:string,body?:object) {
    const res=await fetch("/api/time-context/"+action,{method:body?"POST":"GET",credentials:"same-origin",cache:"no-store",headers:{"X-Nova10-CSRF":csrf,...(body?{"Content-Type":"application/json"}:{})},...(body?{body:JSON.stringify(body)}:{})});
    const r=await res.json();
    if(!res.ok||r.ok!==true||typeof r.configured!=="boolean"||!["unavailable","crosschecked_unauthenticated_ntp"].includes(r.source))throw Error();
    return r as Context;
  }
  useEffect(()=>{let active=true;request("status").then(r=>{if(active){setState(r);if(r.configured){setLocation(r.location||"");setOffset(String(r.offset_minutes));}}}).catch(()=>{if(active)setError("Bağlam okunamadı.");});return()=>{active=false;};},[csrf]);
  async function perform(action:string,body:object) {
    setBusy(true);setError("");
    try{setState(await request(action,body));}
    catch{setError("Bağlam işlemi doğrulanamadı.");}
    finally{setBusy(false);}
  }
  const format=(n:number)=>"UTC"+(n>=0?"+":"-")+String(Math.floor(Math.abs(n)/60)).padStart(2,"0")+":"+String(Math.abs(n)%60).padStart(2,"0");
  return <section className="settings-card" aria-label="Konum ve zaman bağlamı">
    <h3>Konum ve zaman bağlamı</h3>
    <p>Konumu sen seçersin. GPS, IP konumu veya cihaz saatinden otomatik çıkarılmaz. Bu oturumdaki sohbetlere yalnız seçili bağlam aktarılır.</p>
    <label>Şehir/ülke (isteğe bağlı) <input value={location} maxLength={64} disabled={busy} onChange={e=>setLocation(e.target.value)}/></label>
    <label>Saat dilimi (sabit UTC farkı) <select value={offset} disabled={busy} onChange={e=>setOffset(e.target.value)}>
      {Array.from({length:105},(_,i)=>-720+i*15).map(n=><option value={n} key={n}>{format(n)}</option>)}
    </select></label>
    <p>Sabit fark seçimi yaz/kış saati değişiminde elle güncellenmelidir.</p>
    <button type="button" disabled={busy} onClick={()=>void perform("configure",{location:location.trim(),offset_minutes:Number(offset),confirm:true})}>Bu oturum için kaydet</button>
    <button type="button" disabled={busy||!state.configured} onClick={()=>void perform("sync",{confirm:true})}>Ağ saatini bu oturumda aç</button>
    <button type="button" disabled={busy||!state.configured} onClick={()=>void perform("revoke",{confirm:true})}>Bağlamı kapat</button>
    <p>Buton Cloudflare ve NIST saat sunucularına yalnız zaman sorgusu gönderir, konum veya sohbet göndermez. NTP karşılaştırması yaklaşık bir tahmindir, kriptografik olarak doğrulanmış değildir. Açınca yeni sohbet sorularında en sık beş dakikada bir yenilenir. On dakikadan eski ölçüm kullanılmaz.</p>
    {state.configured?<p role="status">{state.location||"Konum belirtilmedi"} · {format(state.offset_minutes??0)} · {state.source==="crosschecked_unauthenticated_ntp"?"Ağ saati (son durum): "+state.local_time:"Saat doğrulanamadı; PC saati kullanılmıyor."}</p>:<p>Bağlam kapalı.</p>}
    {error&&<p role="alert">{error}</p>}
  </section>;
}
