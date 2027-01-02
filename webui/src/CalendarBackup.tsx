// Dosya Yolu: REPO_ROOT/webui/src/CalendarBackup.tsx
// Amac: Kisisel hatirlatma yedegi, onizleme ve bos hedefe acik geri yukleme
// Modul - React View | Version: 0.1.0
// Aciklama: Mevcut Veri ayarlarinda ayri, onayli ve boyut sinirli yedek.
// Bagimli Oldugu Katman: Owner-bound calendar backup API
import {useState} from "react";

const limit=128*1024;
const route="/api/calendar/backup/";
type Preview={sha256:string;count:number;restore_ready:boolean;receipt:string|null;backup_version?:1|2;series_count?:number};
function checked(raw:unknown):Preview {
  const r=raw as Preview&{ok:boolean;reason:string|null};
  if(!r||r.ok!==true||typeof r.sha256!=="string"||!/^[a-f0-9]{64}$/.test(r.sha256)
    ||!Number.isSafeInteger(r.count)||r.count<0||r.count>100||typeof r.restore_ready!=="boolean"
    ||((r.backup_version!==undefined||r.series_count!==undefined)&&((r.backup_version!==1&&r.backup_version!==2)||
      typeof r.series_count!=="number"||!Number.isSafeInteger(r.series_count)||r.series_count<0||r.series_count>50||r.series_count*2>r.count||(r.backup_version===1&&r.series_count!==0)))
    ||(r.restore_ready?(r.reason!==null||typeof r.receipt!=="string"||!/^[A-Za-z0-9_-]{43}$/.test(r.receipt))
      :(r.receipt!==null||r.reason!=="CALENDAR_TARGET_NOT_EMPTY")))throw Error("Takvim yedeği doğrulanamadı.");
  return r;
}
async function failure(res:Response):Promise<Error>{
  let code="";
  try{code=(await res.json()).error;}catch{/* no untrusted server text */}
  if(code==="CALENDAR_TARGET_NOT_EMPTY")return Error("Takvim boş değil. Kayıtlar değiştirilmedi.");
  if(code==="CALENDAR_INSPECTION_REQUIRED")return Error("Onay süresi doldu veya dosya değişti. Yeniden doğrula.");
  return Error("Takvim yedeği işlemi başarısız oldu. Dosyayı ve oturumunu kontrol et.");
}
export function CalendarBackup({csrf,restoreEnabled=false,onNoticeRefresh}:{csrf:string;restoreEnabled?:boolean;onNoticeRefresh?:()=>void}){
  const [file,setFile]=useState<File|null>(null),[preview,setPreview]=useState<Preview|null>(null);
  const [busy,setBusy]=useState(false),[notice,setNotice]=useState(""),[error,setError]=useState("");
  const [selection,setSelection]=useState(0);
  const headers={"X-Nova10-CSRF":csrf};
  const run=async(fn:()=>Promise<void>)=>{
    setBusy(true);setNotice("");setError("");
    try{await fn();}catch(e){setError(e instanceof Error?e.message:"Takvim yedeği işlemi başarısız oldu.");}
    finally{setBusy(false);}
  };
  return <section className="settings-card nova-backup" aria-label="Takvim yedeği">
    <h3>Hatırlatma yedeği</h3>
    <p>Planlanmış, iptal edilmiş ve okundu olarak işaretlenmiş kişisel hatırlatmalar ayrı bir JSON dosyasında saklanır. Seri desteği açıldığında sonlu seri ve duraklatma durumu da korunur. Bu dosya sohbet yedeğinin yerine geçmez. Hesap kimliği, izinler ve saat doğrulaması aktarılmaz. Yedek şifrelenmez; güvenli bir yerde sakla.</p>
    <button type="button" className="nova-settings-primary" disabled={busy} onClick={()=>void run(async()=>{
      const res=await fetch(route+"export",{credentials:"same-origin",cache:"no-store",headers});
      if(!res.ok)throw await failure(res);
      const blob=await res.blob();
      if(!blob.size||blob.size>limit)throw Error("Takvim yedeği boyutu geçersiz.");
      const url=URL.createObjectURL(blob),a=document.createElement("a");
      a.href=url;a.download="nova10-calendar.json";document.body.append(a);a.click();a.remove();
      window.setTimeout(()=>URL.revokeObjectURL(url),1000);setNotice("Takvim yedeği indirildi.");
    })}>Takvim yedeğini indir</button>
    {restoreEnabled?<><p>Yalnız boş takvime geri yüklenir. Önce dosyayı doğrula. Geri yükleme arka plan çalıştırma yetkisi vermez.</p>
    <label>Takvim JSON yedeği <input key={selection} aria-label="Takvim JSON yedeği" type="file" accept=".json,application/json" disabled={busy}
      onChange={e=>{setFile(e.currentTarget.files?.[0]??null);setPreview(null);setError("");setNotice("");}}/></label>
    <button type="button" className="nova-settings-primary" disabled={!file||busy} onClick={()=>void run(async()=>{
      setPreview(null);
      if(!file||!file.size||file.size>limit)throw Error("En fazla 128 KiB takvim JSON yedeği seç.");
      const res=await fetch(route+"inspect",{method:"POST",credentials:"same-origin",cache:"no-store",
        headers:{...headers,"Content-Type":"application/json"},body:file});
      if(!res.ok)throw await failure(res);
      setPreview(checked(await res.json()));
    })}>Takvim yedeğini doğrula</button>
    {preview&&<div className="nova-backup-preview">
      <h4>Takvim yedeği doğrulandı</h4><p>Hatırlatma: {preview.count}</p>{preview.backup_version!==undefined&&<p>{preview.backup_version===1?"Eski v1 yedeği: tekil hatırlatmalar olarak geri yüklenir.":`Seri: ${preview.series_count} · v2`}</p>}<small>SHA-256: {preview.sha256}</small>
      {preview.restore_ready?<><p>Boş takvim hazır. Kayıtları geri yüklemek için onayla.</p>
        <button type="button" className="nova-settings-primary" disabled={busy} onClick={()=>void run(async()=>{
          if(!file||!preview.receipt)throw Error("Önce takvim yedeğini doğrula.");
          const receipt=preview.receipt,count=preview.count,groups=preview.series_count;setPreview(null);
          const res=await fetch(route+"restore",{method:"POST",credentials:"same-origin",cache:"no-store",
            headers:{...headers,"Content-Type":"application/json","X-Nova10-Calendar-Receipt":receipt,"X-Nova10-Calendar-Confirm":"true"},body:file});
          if(!res.ok)throw await failure(res);
          const result=await res.json();
          if(result.ok!==true||result.restored!==count||(groups!==undefined&&result.series_restored!==groups))throw Error("Takvim geri yükleme sonucu doğrulanamadı.");
          setFile(null);setSelection(n=>n+1);setNotice("Takvim geri yükleme tamamlandı.");onNoticeRefresh?.();
        })}>Takvim geri yüklemeyi onayla</button></>:<p role="status">Takvim boş değil; geri yükleme engellendi.</p>}
      <button type="button" disabled={busy} onClick={()=>setPreview(null)}>Vazgeç</button>
    </div>}</>:<p>Bu oturum yalnız yedek indirmeye izin veriyor. Geri yükleme için sonraki açılışta takvim geri yükleme iznini ayrı olarak aç.</p>}
    {notice&&<p role="status">{notice}</p>}{error&&<p role="alert">{error}</p>}
  </section>;
}
