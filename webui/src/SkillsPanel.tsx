// Dosya Yolu: REPO_ROOT/webui/src/SkillsPanel.tsx
// Amac: Gerçek kayıt durumu ve host onaylı dar oturum beceri kapsamı.
// Modul - React View | Version: 0.1.0
// Bagimli Oldugu Katman: Paired workspace API
import {useEffect,useRef,useState} from "react";

type Cap={id:string;effect:"READ_ONLY"|"MUTATING";risk_level:number;eligible:boolean;provider_ready:boolean};
type Skill={id:string;name:string;version:string|null;reference_sha256:string;reference_verified:boolean;
  registry_state:string;adapter_registered:boolean;worker_ready:boolean;status:string;capabilities:Cap[]};
type Scope={owner_approved:boolean;capability_id:string|null;eligible_ready:boolean;selected:boolean;execution_allowed:false;lifecycle_available:false};
type Catalog={skills:Skill[];scope:Scope};
const labels:Record<string,string>={NOT_REGISTERED:"Kurulu değil",INSTALLED:"Kayıtlı",CONFIGURED:"Yapılandırılmış",
  ENABLED:"Registry etkin",DISABLED:"Devre dışı",DEGRADED:"Kısıtlı",FAILED:"Hata",UPDATING:"Güncelleniyor",ROLLING_BACK:"Geri alınıyor",
  UNINSTALLED:"Kaldırılmış",UNVERIFIED:"Doğrulanmadı"};
const reasons:Record<string,string>={NOT_REGISTERED:"Referans manifest; kurulum yapılmadı.",NOT_ENABLED:"Motor eklentisi etkin değil.",
  READY:"Kayıtlı çalışan mevcut (yürütme izni değil).",WORKER_NOT_READY:"Kayıtlı çalışan veya güncel heartbeat yok.",
  REMOTE_UNQUALIFIED:"Uzak servis çalışabilirliği doğrulanmadı.",VERSION_MISMATCH:"Kayıt sürümü referansla eşleşmiyor.",
  VERSION_MISSING:"Kayıt manifesti bulunamadı.",MANIFEST_MISMATCH:"Manifest bütünlüğü eşleşmiyor.",
  REFERENCE_UNVERIFIED:"Paket referansı doğrulanamadı.",REGISTRY_UNAVAILABLE:"Motor kaydı okunamadı."};
function check(raw:unknown):Catalog{
  if(!raw||typeof raw!=="object")throw Error("SKILLS_INVALID");
  const p=raw as Catalog & {ok:boolean};
  if(p.ok!==true||!Array.isArray(p.skills)||p.skills.length!==5||!p.scope)throw Error("SKILLS_INVALID");
  const scope=p.scope;
  if(typeof scope.owner_approved!=="boolean"||typeof scope.selected!=="boolean"||typeof scope.eligible_ready!=="boolean"||
     scope.execution_allowed!==false||scope.lifecycle_available!==false||
     (scope.owner_approved ? scope.capability_id!=="windows.list" : scope.capability_id!==null||scope.selected||scope.eligible_ready))
    throw Error("SKILLS_INVALID");
  for(const s of p.skills){
    if(typeof s.id!=="string"||typeof s.name!=="string"||!(s.version===null||typeof s.version==="string")||
       typeof s.reference_verified!=="boolean"||!/^[a-f0-9]{64}$/.test(s.reference_sha256)||
       typeof s.adapter_registered!=="boolean"||typeof s.worker_ready!=="boolean"||!(s.registry_state in labels)||
       !(s.status in reasons)||!Array.isArray(s.capabilities)||s.capabilities.length>8)throw Error("SKILLS_INVALID");
    for(const c of s.capabilities)if(typeof c.id!=="string"||!["READ_ONLY","MUTATING"].includes(c.effect)||
       !Number.isInteger(c.risk_level)||typeof c.eligible!=="boolean"||typeof c.provider_ready!=="boolean")throw Error("SKILLS_INVALID");
  }
  return p;
}
export function SkillsPanel({csrf}:{csrf:string}){
  const [catalog,setCatalog]=useState<Catalog|null>(null),[error,setError]=useState(""),[busy,setBusy]=useState(false);
  const generation=useRef(0);
  const read=async(signal?:AbortSignal)=>{
    const seq=++generation.current;
    try{
      const res=await fetch("/api/skills",{credentials:"same-origin",cache:"no-store",headers:{"X-Nova10-CSRF":csrf},signal});
      if(!res.ok)throw Error("SKILLS_UNAVAILABLE");
      const value=check(await res.json());
      if(!signal?.aborted&&seq===generation.current){setCatalog(value);setError("");}
    }catch{if(!signal?.aborted&&seq===generation.current){setCatalog(null);setError("Beceri kataloğu okunamadı.");}}
  };
  useEffect(()=>{
    const control=new AbortController();
    void read(control.signal);
    const timer=window.setInterval(()=>void read(control.signal),5000);
    return()=>{control.abort();window.clearInterval(timer);generation.current++;};
  },[csrf]);
  const select=async(selected:boolean)=>{
    const seq=++generation.current;setBusy(true);setError("");
    try{
      const res=await fetch("/api/skills/scope",{method:"POST",credentials:"same-origin",cache:"no-store",
        headers:{"X-Nova10-CSRF":csrf,"Content-Type":"application/json"},
        body:JSON.stringify({capability_id:"windows.list",selected,confirm:true})});
      if(!res.ok)throw Error("SCOPE_DENIED");
      const value=check(await res.json());
      if(seq===generation.current)setCatalog(value);
    }catch{
      if(seq===generation.current){setCatalog(null);setError("Beceri kapsamı değiştirilemedi. Yetki ve durum yeniden kontrol ediliyor.");}
    }finally{setBusy(false);}
  };
  return <section className="nova-project-home nova-files-page" aria-label="Skills">
    <h2>Skills · Beceriler</h2>
    <p>Doğrulanmış paket referansları ve gerçek motor kayıt durumu. Katalog, eklentileri kurmaz veya çalıştırmaz.</p>
    <button className="nova-settings-primary" type="button" disabled={busy} onClick={()=>void read()}>Durumu yenile</button>
    {error&&<p role="alert">{error}</p>}
    {!catalog&&!error&&<p role="status">Beceriler okunuyor…</p>}
    {catalog&&<>
      <div className="nova-skills-scope settings-card">
        <h3>Bu oturumun kapsamı</h3>
        {!catalog.scope.owner_approved?<p>Yerel sahip onayı yok; hiçbir beceri seçili değil.</p>:
          <><p>Yerel sahip onayı: windows.list (salt okunur). Bu seçim, motor eklentisini etkinleştirme veya görev yürütme izni değildir.</p>
            {!catalog.scope.eligible_ready?<p>Doğrulanmış AURA çalışanı hazır değil.</p>:
              <><p>{catalog.scope.selected?"Oturum kapsamında seçili":"Oturum kapsamında seçili değil"}</p>
                <button type="button" className="nova-settings-primary" disabled={busy}
                  onClick={()=>void select(!catalog.scope.selected)}>{catalog.scope.selected?"Kapsamdan kaldır":"Oturum kapsamına ekle"}</button></>}
          </>}
        <p>Motor yaşam döngüsü ve görev yürütme bu ekrandan kapalı.</p>
      </div>
      <div className="nova-skill-grid">{catalog.skills.map(s=><article className="settings-card nova-skill-card" key={s.id}>
        <h3>{s.name}</h3>
        <p><strong>{labels[s.registry_state]}</strong> · {s.version??"?"}</p>
        <p>{reasons[s.status]}</p>
        <p>{s.reference_verified?"Referans doğrulandı":"Referans doğrulanmadı"} · {s.adapter_registered?"Adaptör kayıtlı":"Adaptör kayıtlı değil"}</p>
        {s.capabilities.length>0&&<ul>{s.capabilities.map(c=><li key={c.id}><strong>{c.id}</strong> · {c.effect==="READ_ONLY"?"Salt okunur":"Değiştirici"} · Risk {c.risk_level}
          <small> · {c.provider_ready?"Kayıtlı çalışan hazır":"Çalıştırma hazır değil"}{c.eligible?" · Dar kapsam adayı":""}</small></li>)}</ul>}
        <details><summary>Kaynak doğrulaması</summary><small>SHA-256 (LF): {s.reference_sha256}</small></details>
      </article>)}</div>
    </>}
  </section>;
}
