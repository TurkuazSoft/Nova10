// Dosya Yolu: REPO_ROOT/webui/src/WorkspaceBackup.tsx
// Amac: Kullanici secimli yerel mantiksal yedek ve onayli geri yukleme
// Modul - React View | Version: 0.1.0
// Bagimli Oldugu Katman: Paired workspace API
import {useState} from "react";

const limit = 128 * 1024 * 1024;
const labels: Record<string,string> = {
  projects:"Proje",conversations:"Sohbet",messages:"Mesaj",chat_jobs:"Sohbet/çalışma görevi",
  prompt_templates:"Prompt taslağı",chat_results:"Eski sohbet sonucu",project_notes:"Proje notu",project_files:"Proje dosyası",workspace_settings:"Ayar kaydı",
};
type Preview={counts:Record<string,number>;sha256:string;restore_ready:boolean;receipt:string|null};
function parsePreview(raw:unknown):Preview {
  if(!raw||typeof raw!=="object") throw Error("Yedek doğrulanamadı.");
  const r=raw as Preview & {ok:boolean};
  if(r.ok!==true || typeof r.restore_ready!=="boolean" ||
      typeof r.sha256!=="string" || !/^[a-f0-9]{64}$/.test(r.sha256) ||
      !r.counts || typeof r.counts!=="object" || Object.keys(r.counts).length!==Object.keys(labels).length ||
      !Object.keys(labels).every(k=>Number.isSafeInteger(r.counts[k])&&r.counts[k]>=0) ||
      (r.restore_ready ? typeof r.receipt!=="string"||!/^[A-Za-z0-9_-]{43}$/.test(r.receipt) : r.receipt!==null))
    throw Error("Yedek doğrulanamadı.");
  return r;
}
async function errorMessage(res:Response):Promise<string>{
  let code="";
  try{code=(await res.json()).error;}catch{/* fail closed */}
  if(code==="BACKUP_TARGET_NOT_EMPTY") return "Mevcut kayıt veya farklı ayarlar bulundu. Hiçbir kayıt değiştirilmedi.";
  if(code==="BACKUP_CHAT_BUSY") return "Devam eden sohbet bitince yeniden dene.";
  if(code==="BACKUP_INSPECTION_REQUIRED") return "Doğrulama süresi doldu veya dosya değişti. Yedeği yeniden doğrula.";
  if(code==="BACKUP_SIZE_LIMIT") return "Yedek 128 MB sınırını aşıyor. Eksik yedek oluşturulmadı.";
  return "Yedek işlemi başarısız oldu. Dosya biçimini ve yerel oturumu kontrol et.";
}

export function WorkspaceBackup({csrf,onRestored,modelBusy,restoreEnabled=true}:{csrf:string;onRestored:()=>void;modelBusy:boolean;restoreEnabled?:boolean}){
  const [file,setFile]=useState<File|null>(null);
  const [preview,setPreview]=useState<Preview|null>(null);
  const [busy,setBusy]=useState(false);
  const [notice,setNotice]=useState("");
  const [error,setError]=useState("");
  const [selection,setSelection]=useState(0);
  const headers={"X-Nova10-CSRF":csrf};
  const run=async(fn:()=>Promise<void>)=>{
    setBusy(true);setNotice("");setError("");
    try{await fn();}catch(e){setError(e instanceof Error?e.message:"Yedek işlemi başarısız oldu.");}
    finally{setBusy(false);}
  };
  const inspect=async()=>{
    setPreview(null);
    if(!file||!file.size||file.size>limit) throw Error("En fazla 128 MB boyutunda bir Nova10 JSON yedeği seç.");
    const res=await fetch("/api/workspace/backup/inspect",{method:"POST",credentials:"same-origin",cache:"no-store",
      headers:{...headers,"Content-Type":"application/json"},body:file});
    if(!res.ok) throw Error(await errorMessage(res));
    setPreview(parsePreview(await res.json()));
  };
  return <section className="settings-card nova-backup" aria-label="Çalışma alanı yedeği">
    <h3>{restoreEnabled ? "Yedekleme ve geri yükleme" : "Yedeği indir"}</h3>
    <p>Projeler, sohbetler, çalışma taslakları, yerel tercihler ve proje dosyası kopyaları dahil. Model ağırlıkları, hesap kimlik bilgileri, erişim izinleri ve ayrı hafıza kayıtları dahil değil. Sohbetlere yazılan hassas bilgiler yedekte bulunabilir. Yedek şifrelenmez; güvenli bir yerde sakla.</p>
    <button className="nova-settings-primary" type="button" disabled={busy||modelBusy} onClick={()=>void run(async()=>{
      const res=await fetch("/api/workspace/backup/export",{credentials:"same-origin",cache:"no-store",headers});
      if(!res.ok) throw Error(await errorMessage(res));
      const blob=await res.blob();
      if(!blob.size||blob.size>limit) throw Error("Yedek boyutu geçersiz.");
      const url=URL.createObjectURL(blob);
      const a=document.createElement("a");a.href=url;a.download="nova10-workspace-"+new Date().toISOString().slice(0,10)+".json";
      document.body.append(a);a.click();a.remove();window.setTimeout(()=>URL.revokeObjectURL(url),1000);
      setNotice("Yedek indirildi.");
    })}>Yedeği indir</button>
    {restoreEnabled && <><p>Geri yükleme yalnız boş çalışma alanına yapılır. Mevcut projeler, sohbetler veya farklı kayıtlı ayarlar üzerine yazılmaz.</p>
    <label>Nova10 yedek dosyası <input key={selection} aria-label="Nova10 yedek dosyası" type="file" accept=".json,application/json"
      disabled={busy} onChange={e=>{setFile(e.currentTarget.files?.[0]??null);setPreview(null);setError("");setNotice("");}}/></label>
    <button type="button" className="nova-settings-primary" disabled={!file||busy||modelBusy} onClick={()=>void run(inspect)}>Yedeği doğrula</button>
    {preview&&<div className="nova-backup-preview">
      <h4>Yedek doğrulandı</h4>
      <ul>{Object.entries(labels).map(([k,v])=><li key={k}>{v}: {preview.counts[k]}</li>)}</ul>
      <small>SHA-256: {preview.sha256}</small>
      {preview.restore_ready?<p>Boş çalışma alanı hazır. Geri yükleme için aşağıdaki düğmeye bas.</p>:
        <p role="status">Mevcut kayıt veya farklı ayarlar bulundu; geri yükleme engellendi.</p>}
      {preview.restore_ready&&<button type="button" className="nova-settings-primary" disabled={busy||modelBusy}
        onClick={()=>void run(async()=>{
          if(!file||!preview.receipt)throw Error("Önce yedeği doğrula.");
          const receipt=preview.receipt;setPreview(null);
          const res=await fetch("/api/workspace/backup/restore",{method:"POST",credentials:"same-origin",cache:"no-store",
            headers:{...headers,"Content-Type":"application/json","X-Nova10-Backup-Receipt":receipt},body:file});
          if(!res.ok)throw Error(await errorMessage(res));
          const result=await res.json();
          if(result.ok!==true)throw Error("Geri yükleme doğrulanamadı.");
          setFile(null);setSelection(n=>n+1);onRestored();setNotice("Geri yükleme tamamlandı.");
        })}>Geri yüklemeyi onayla</button>}
      <button type="button" disabled={busy} onClick={()=>setPreview(null)}>Vazgeç</button>
    </div>}
    </>}
    {notice&&<p role="status">{notice}</p>}
    {error&&<p role="alert">{error}</p>}
  </section>;
}
