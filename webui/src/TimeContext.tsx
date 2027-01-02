// Dosya Yolu: REPO_ROOT/webui/src/TimeContext.tsx
// Amac: Ayrik kullanici ve makine konum-saat profilleri.
// Modul - React View | Version: 0.2.0
// Bagimli Oldugu Katman: Workspace API
import {useEffect,useRef,useState} from "react";
type Profile={location:string;timezone_kind:"unknown"|"iana"|"fixed"|"os";zone:string|null;offset_minutes:number|null;local_time?:string;timezone_source?:string;location_source?:string};
type Context={configured:boolean;source:string;user?:Profile;machine?:Profile;remembered?:boolean;utc?:string;age_seconds?:number;network_enabled?:boolean;profile_error?:string;network_mode?:string;measurement_status?:string;uncertainty_seconds?:number};
const blank=(machine=false):Profile=>({location:"",timezone_kind:machine?"os":"iana",zone:machine?null:"",offset_minutes:null});
const format=(n:number)=>"UTC"+(n>=0?"+":"-")+String(Math.floor(Math.abs(n)/60)).padStart(2,"0")+":"+String(Math.abs(n)%60).padStart(2,"0");
function inputProfile(profile:Profile,change:(p:Profile)=>void,machine:boolean,busy:boolean){
  const label=machine?"Makine":"Kullanıcı";
  return <fieldset><legend>{label}</legend>
    <label>{label} şehir/ülke (isteğe bağlı) <input value={profile.location} maxLength={64} disabled={busy} onChange={e=>change({...profile,location:e.target.value})}/></label>
    <label>{label} saat dilimi türü <select value={profile.timezone_kind} disabled={busy} onChange={e=>{
      const kind=e.target.value as Profile["timezone_kind"];
      change({...profile,timezone_kind:kind,zone:kind==="iana"?"":null,offset_minutes:kind==="fixed"?0:null});
    }}>
      <option value="unknown">Bilinmiyor</option><option value="iana">IANA bölgesi (yaz/kış otomatik)</option>
      <option value="fixed">Sabit UTC farkı</option>{machine&&<option value="os">Makinenin işletim sistemi saat dilimi</option>}
    </select></label>
    {profile.timezone_kind==="iana"&&<label>{label} IANA bölgesi <input value={profile.zone||""} placeholder="Europe/Istanbul" maxLength={96} disabled={busy} onChange={e=>change({...profile,zone:e.target.value})}/></label>}
    {profile.timezone_kind==="fixed"&&<label>{label} UTC farkı <select value={profile.offset_minutes??0} disabled={busy} onChange={e=>change({...profile,offset_minutes:Number(e.target.value)})}>
      {Array.from({length:105},(_,i)=>-720+i*15).map(n=><option value={n} key={n}>{format(n)}</option>)}
    </select></label>}
  </fieldset>;
}
function payload(p:Profile){return {location:p.location.trim(),timezone_kind:p.timezone_kind,zone:p.timezone_kind==="iana"?p.zone:null,offset_minutes:p.timezone_kind==="fixed"?p.offset_minutes:null};}
export function TimeContext({csrf,sessionOnly=false,onNoticeRefresh}:{csrf:string;sessionOnly?:boolean;onNoticeRefresh?:()=>void}) {
  const [state,setState]=useState<Context>({configured:false,source:"unavailable"});
  const [user,setUser]=useState<Profile>(blank());
  const [machine,setMachine]=useState<Profile>(blank(true));
  const [remember,setRemember]=useState(false);
  const [busy,setBusy]=useState(false);
  const [error,setError]=useState("");
  const requestVersion=useRef(0);
  async function request(action:string,body?:object) {
    const res=await fetch("/api/time-context/"+action,{method:body?"POST":"GET",credentials:"same-origin",cache:"no-store",headers:{"X-Nova10-CSRF":csrf,...(body?{"Content-Type":"application/json"}:{})},...(body?{body:JSON.stringify(body)}:{})});
    const r=await res.json();
    if(!res.ok||r.ok!==true||typeof r.configured!=="boolean"||!["unavailable","crosschecked_unauthenticated_ntp","signed_roughtime_three_sources"].includes(r.source))throw Error();
    return r as Context;
  }
  useEffect(()=>{let active=true;request("status").then(r=>{if(active){setState(r);if(r.configured&&r.user&&r.machine){setUser(r.user);setMachine(r.machine);setRemember(!!r.remembered);}}}).catch(()=>{if(active)setError("Bağlam okunamadı.");});return()=>{active=false;};},[csrf]);
  useEffect(()=>{
    if(state.measurement_status!=="measuring")return;
    let active=true;
    const version=requestVersion.current;
    const timer=globalThis.setInterval(()=>{request("status").then(r=>{
      if(active&&requestVersion.current===version){setState(r);if(r.measurement_status!=="measuring")onNoticeRefresh?.();}
    }).catch(()=>{if(active&&requestVersion.current===version)setError("Zaman ölçüm durumu okunamadı.");});},900);
    return()=>{active=false;globalThis.clearInterval(timer);};
  },[state.measurement_status,csrf]);
  async function perform(action:string,body:object) {
    const version=++requestVersion.current;
    setBusy(true);setError("");
    try{const r=await request(action,body);if(requestVersion.current!==version)return;setState(r);if(action==="revoke"){setUser(blank());setMachine(blank(true));setRemember(false);}}
    catch{setError("Bağlam işlemi doğrulanamadı. IANA bölgesini ve yerel profil depolamasını kontrol et.");}
    finally{setBusy(false);onNoticeRefresh?.();}
  }
  return <section className="settings-card" aria-label="Konum ve zaman bağlamı">
    <h3>Konum ve zaman bağlamı</h3>
    <p>Kullanıcının konumu ve Nova10'un çalıştığı makinenin konumu ayrıdır. GPS veya IP takibi yapılmaz. Makinenin işletim sistemi saat dilimi yalnız bölge kuralıdır; makinenin fiziksel konumunu veya saatini doğrulamaz.</p>
    {inputProfile(user,setUser,false,busy)}
    <button type="button" disabled={busy} onClick={()=>{try{const zone=Intl.DateTimeFormat().resolvedOptions().timeZone;if(!zone)throw Error();setUser({...user,timezone_kind:"iana",zone,offset_minutes:null});setError("");}catch{setError("Tarayıcı saat dilimi okunamadı.");}}}>Tarayıcının saat dilimini seç</button>
    <p>Tarayıcı bölgesi yalnız ayar bilgisidir, fiziksel konumu veya saati kanıtlamaz.</p>
    {inputProfile(machine,setMachine,true,busy)}
    {sessionOnly?<p>Konum ve saat dilimleri yalnız bu oturumda tutulur. Takvim için sadece güncel imzalı ölçüm kullanılır.</p>:<label><input type="checkbox" checked={remember} disabled={busy} onChange={e=>setRemember(e.target.checked)}/> Konum ve saat dilimlerini bu cihazda hatırla (ağ saati izni kaydedilmez)</label>}
    <p>IANA bölgesi yaz/kış saatini otomatik uygular. Sabit UTC farkı elle güncellenir.</p>
    <button type="button" disabled={busy} onClick={()=>void perform("configure",{user:payload(user),machine:payload(machine),remember:sessionOnly?false:remember,confirm:true})}>{remember&&!sessionOnly?"Yerel profilleri kaydet":"Bu oturum için kaydet"}</button>
    <button type="button" disabled={busy||!state.configured||state.measurement_status==="measuring"} onClick={()=>void perform("sync",{confirm:true,mode:"signed"})}>İmzalı ağ saatini bu oturumda aç</button>
    <p>Üç bağımsız saat sağlayıcısı, iki tur ve imzalı yanıt kontrolü. Ölçüm yaklaşık 50 saniyeye kadar sürebilir; belirsizlik gösterilir. Sağlayıcılar bağlantının IP adresini görebilir; konum ve profil bilgileri gönderilmez.</p>
    <button type="button" disabled={busy||!state.configured} onClick={()=>void perform("sync",{confirm:true,mode:"ntp"})}>Ağ saatini bu oturumda aç</button>
    <button type="button" disabled={busy||(!state.configured&&!state.profile_error)} onClick={()=>void perform("revoke",{confirm:true})}>Bağlamı kapat ve unut</button>
    <p>İkinci seçenek Cloudflare ve NIST üzerinden imzasız NTP tahminidir. İmzalı saat başarısız olursa kendiliğinden bu seçeneğe geçilmez. {sessionOnly?" Bu oturumda yalnız elle yenilenir; modele konum ve saat bağlamı gönderilmez. Takvim beş dakikadan eski imzalı ölçümü kullanmaz.":" Açık izinle yeni sohbet sorularında en sık beş dakikada bir yenilenir; on dakikadan eski ölçüm kullanılmaz."}</p>
    {state.configured?<div role="status">
      <p>{state.source==="signed_roughtime_three_sources"?"İmzalı ağ saati: "+state.utc+" (±"+state.uncertainty_seconds+" saniye)":state.source==="crosschecked_unauthenticated_ntp"?"Ağ saati (son durum): "+state.utc:state.measurement_status==="measuring"?"İmzalı zaman kaynakları doğrulanıyor…":state.measurement_status==="dependency_unavailable"?"İmzalı saat bağımlılığı doğrulanamadı; PC saati kullanılmıyor.":state.measurement_status==="cooldown"?"Yeni ölçüm için kaynak sorgu aralığı bekleniyor.":"Saat doğrulanamadı; PC saati kullanılmıyor."}</p>
      {(["user","machine"] as const).map(r=>{const p=state[r];return <p key={r}>{r==="user"?"Kullanıcı":"Makine"}: {p?.location||"Konum belirtilmedi"} · {p?.local_time||"Yerel saat bilinmiyor"} · {p?.zone||p?.timezone_source||"Bilinmiyor"}</p>;})}
    </div>:<p>Bağlam kapalı.</p>}
    {state.profile_error&&<p role="alert">Yerel kayıt okunamadı; konum ve saat bilinmiyor.</p>}
    {error&&<p role="alert">{error}</p>}
  </section>;
}
