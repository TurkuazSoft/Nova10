// Dosya Yolu: REPO_ROOT/webui/src/CodingBundle.tsx
// Amac: Cok dosyali kod onerisi onizleme ve onayli revizyon kaydi.
// Modul - React View | Version: 0.1.0
// Bagimli Oldugu Katman: Workspace API
import {useState} from "react";
import {CodingRun} from "./CodingRun";

type FileMeta={path:string;size:number;sha256:string;check:{kind:string;status:string}};
type Change={path:string;change:"added"|"modified"|"unchanged"|"removed";diff:string;diff_truncated:boolean};
type Preview={schema:string;conversation:string;base_revision:string|null;files:FileMeta[];changes:Change[];preview_sha256:string;execution:string};
type Revision={revision:string;file_count:number;manifest_sha256:string};
type Saved={revision:string;relative_path:string;manifest_sha256:string;execution:string};
const HEX64=/^[a-f0-9]{64}$/;
const HEX32=/^[a-f0-9]{32}$/;
const labels={added:"Yeni",modified:"Değişti",unchanged:"Aynı",removed:"Bu revizyonda yok"};
export function CodingBundle({csrf,conversation,source,runQa=false}:{csrf:string;conversation:string;source:string;runQa?:boolean}){
  const [open,setOpen]=useState(false),[busy,setBusy]=useState(false),[error,setError]=useState("");
  const [base,setBase]=useState(""),[revisions,setRevisions]=useState<Revision[]>([]),[unavailable,setUnavailable]=useState(0);
  const [preview,setPreview]=useState<Preview|null>(null),[saved,setSaved]=useState<Saved|null>(null);
  const allowed=new TextEncoder().encode(source).length<=100000&&!!source;
  async function request(action:string,body?:object){
    const response=await fetch("/api/conversations/"+conversation+"/coding/bundle/"+action,
      {method:body?"POST":"GET",credentials:"same-origin",cache:"no-store",
      headers:{"X-Nova10-CSRF":csrf,...(body?{"Content-Type":"application/json"}:{})},...(body?{body:JSON.stringify(body)}:{})});
    const result=await response.json();
    if(!response.ok||result.ok!==true)throw Error();
    return result;
  }
  async function toggle(){
    if(open){setOpen(false);return;}
    setOpen(true);setBusy(true);setError("");
    try{
      const r=await request("list");
      if(!Array.isArray(r.revisions)||r.revisions.length>64||r.revisions.some((x:Revision)=>!HEX32.test(x.revision)||!HEX64.test(x.manifest_sha256)||!Number.isInteger(x.file_count)||x.file_count<1||x.file_count>8))throw Error();
      setRevisions(r.revisions);setUnavailable(Number(r.unavailable_count)||0);
    }catch{setError("Önceki revizyonlar okunamadı.");}
    finally{setBusy(false);}
  }
  async function inspect(){
    setBusy(true);setError("");setPreview(null);setSaved(null);
    try{
      const p=(await request("preview",{proposal:source,base_revision:base||null})).preview as Preview;
      if(!p||p.schema!=="nova10.coding-bundle.v1"||p.conversation!==conversation||p.base_revision!==(base||null)||p.execution!=="NOT_RUN"||!HEX64.test(p.preview_sha256)||
        !Array.isArray(p.files)||p.files.length<1||p.files.length>8||p.files.some(x=>!HEX64.test(x.sha256)||!["PASS","FAIL","NOT_RUN"].includes(x.check?.status))||!Array.isArray(p.changes))throw Error();
      setPreview(p);
    }catch{setError("Dosya önerisi doğrulanamadı. Geçerli JSON, güvenli göreli yollar ve en fazla 8 dosya kullan.");}
    finally{setBusy(false);}
  }
  async function save(){
    if(!preview)return;
    setBusy(true);setError("");
    try{
      const b=(await request("save",{proposal:source,base_revision:base||null,preview_sha256:preview.preview_sha256,confirm:true})).bundle;
      if(!b||!HEX32.test(b.revision)||!HEX64.test(b.manifest_sha256)||b.relative_path!=="workspace/coding/"+conversation+"/"+b.revision||b.execution!=="NOT_RUN"||
        b.manifest?.preview_sha256!==preview.preview_sha256||JSON.stringify(b.manifest?.files)!==JSON.stringify(preview.files))throw Error();
      setSaved(b);setPreview(null);
      setRevisions(old=>[...old,{revision:b.revision,manifest_sha256:b.manifest_sha256,file_count:b.manifest.files.length}]);
    }catch{setError("Revizyon kaydedilemedi veya önizleme değişti. Yeniden önizle; eski dosyalar korunur.");setPreview(null);}
    finally{setBusy(false);}
  }
  return <div className="nova-file-actions">
    <button type="button" disabled={!allowed||busy} onClick={()=>void toggle()}>Dosya paketini hazırla</button>
    {open&&<div>
      <p>Öneri henüz dosya oluşturmaz. Yeni revizyon tamamen ayrı bir klasöre kaydedilir; önceki klasör korunur. Önceki revizyon seçildiğinde gönderilmeyen dosyalar korunur; yalnız açık remove listesi yeni revizyondan dosya çıkarır.</p>
      <label>Önceki revizyon <select value={base} disabled={busy} onChange={e=>{setBase(e.target.value);setPreview(null);setSaved(null);}}>
        <option value="">Yeni bağımsız paket</option>
        {revisions.map(r=><option key={r.revision} value={r.revision}>{r.revision.slice(0,12)} · {r.file_count} dosya</option>)}
      </select></label>
      {!!unavailable&&<p> {unavailable} revizyonun bütünlüğü doğrulanamadı; kullanılamıyor.</p>}
      <button type="button" disabled={busy} onClick={()=>void inspect()}>Dosya değişikliklerini önizle</button>
      {preview&&<div>
        <p role="status">{preview.files.length} dosya · Çalıştırma: yapılmadı</p>
        <ul>{preview.files.map(f=><li key={f.path}><code>{f.path}</code> · {f.size} bayt · Sözdizimi: {f.check.status}</li>)}</ul>
        {preview.changes.map(c=><details key={c.path}><summary>{labels[c.change]}: {c.path}</summary><pre>{c.diff||"Metin farkı yok."}</pre>{c.diff_truncated&&<p>Fark kısaltıldı. Tam yeni içerik üstteki öneride.</p>}</details>)}
        <button type="button" disabled={busy} onClick={()=>void save()}>Yeni revizyonu kaydet</button>
      </div>}
      {saved&&<div role="status"><strong>Dosya paketi kaydedildi</strong><p>Nova10 klasörüne göre: <code>{saved.relative_path}/files</code></p><p>Manifest SHA-256: <code>{saved.manifest_sha256}</code></p><p>Çalıştırma: yapılmadı</p></div>}
      {runQa&&revisions.length>0&&<CodingRun csrf={csrf} conversation={conversation} revisions={revisions}/>}
    </div>}
    {error&&<p role="alert">{error}</p>}
  </div>;
}
