// Dosya Yolu: REPO_ROOT/webui/src/CodingArtifact.tsx
// Amac: Model kodunu kullanici onayi ile yerel calisma klasorune kaydet.
// Modul - React View | Version: 0.1.0
// Bagimli Oldugu Katman: Workspace API
import {useState} from "react";

export function CodingArtifact({csrf,conversation,source,label}:{csrf:string;conversation:string;source:string;label:string}) {
  const extension:Record<string,string>={python:"py",py:"py",json:"json",javascript:"js",js:"js",typescript:"ts",ts:"ts",html:"html",css:"css",rust:"rs",rs:"rs",powershell:"ps1",ps1:"ps1",bash:"sh",sh:"sh",java:"java",sql:"sql",php:"php",markdown:"md",md:"md"};
  const [open,setOpen]=useState(false);
  const [name,setName]=useState("kod."+(extension[label.toLowerCase()]||"txt"));
  const [busy,setBusy]=useState(false);
  const [error,setError]=useState("");
  const [saved,setSaved]=useState<{relative_path:string;sha256:string;check:{status:string}}|null>(null);
  const allowed=new TextEncoder().encode(source).length<=16384 && !!source;
  return <div className="nova-file-actions">
    <button type="button" disabled={!allowed} onClick={()=>setOpen(v=>!v)}>Çalışma klasörüne kaydet</button>
    {open&&<div>
      <label>Dosya adı <input value={name} maxLength={73} onChange={e=>setName(e.target.value)} disabled={busy}/></label>
      <p>Kod yeni bir dosya olarak saklanır. Python/JSON sözdizimi kontrol edilir; kod çalıştırılmaz.</p>
      <button type="button" disabled={busy||!name.trim()} onClick={async()=>{
        setBusy(true);setError("");setSaved(null);
        try {
          const response=await fetch("/api/conversations/"+conversation+"/coding/save",{method:"POST",credentials:"same-origin",headers:{"Content-Type":"application/json","X-Nova10-CSRF":csrf},body:JSON.stringify({name,source,confirm:true})});
          const result=await response.json();
          if(!response.ok||result.ok!==true||!result.artifact||result.artifact.execution!=="NOT_RUN"||
            !/^runtime\/workspace\/coding\/[A-Za-z0-9_-]{32}\/[a-f0-9]{32}\/[A-Za-z0-9_.-]+$/.test(result.artifact.relative_path)||
            !result.artifact.relative_path.startsWith("runtime/workspace/coding/"+conversation+"/")||
            !/^[a-f0-9]{64}$/.test(result.artifact.sha256)||!["PASS","FAIL","NOT_RUN"].includes(result.artifact.check?.status)) throw Error();
          const digest=Array.from(new Uint8Array(await crypto.subtle.digest("SHA-256",new TextEncoder().encode(source))),b=>b.toString(16).padStart(2,"0")).join("");
          if(result.artifact.sha256!==digest)throw Error();
          setSaved(result.artifact);
        } catch {setError("Dosya kaydı doğrulanamadı. Mevcut dosyalar değiştirilmez.");}
        finally {setBusy(false);}
      }}>{busy?"Kaydediliyor…":"Yeni dosya oluştur ve kontrol et"}</button>
    </div>}
    {error&&<p role="alert">{error}</p>}
    {saved&&<div role="status"><strong>Dosya kaydedildi</strong><p>Nova10 klasörüne göre: <code>{saved.relative_path}</code></p><p>SHA-256: <code>{saved.sha256}</code></p><p>Sözdizimi: {saved.check.status} · Çalıştırma: yapılmadı</p></div>}
  </div>;
}
