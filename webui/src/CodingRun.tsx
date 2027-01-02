// Dosya Yolu: REPO_ROOT/webui/src/CodingRun.tsx
// Amac: Yerel operatorun kayitli Python dosyasina tek kullanımlık test onayi
// Modul - React View | BURAK DEV STANDARD
import {useState} from "react";

type Revision={revision:string;file_count:number;manifest_sha256:string};
type Preview={revision:string;entrypoint:string;run_plan_sha256:string;confirmation_token:string;source:string;source_sha256:string;workspace_readonly:boolean;selected_file_only:boolean;qa_only:boolean;execution:string};
type Result={kind:string;exit_code:number|null;stdout:string;stderr:string;stdout_bytes:number;stderr_bytes:number;fuel:number;entrypoint:string;revision:string;run_plan_sha256:string;execution:string;qa_only:boolean;workspace_readonly:boolean};
const HEX64=/^[a-f0-9]{64}$/;
const TOKEN=/^[A-Za-z0-9_-]{43}$/;
export function CodingRun({csrf,conversation,revisions}:{csrf:string;conversation:string;revisions:Revision[]}){
  const [revision,setRevision]=useState(""),[entry,setEntry]=useState(""),[entries,setEntries]=useState<string[]>([]);
  const [preview,setPreview]=useState<Preview|null>(null),[result,setResult]=useState<Result|null>(null);
  const [busy,setBusy]=useState(false),[error,setError]=useState("");
  async function request(action:string,body:object){
    const response=await fetch("/api/conversations/"+conversation+"/coding/run/"+action,{method:"POST",
      credentials:"same-origin",cache:"no-store",headers:{"X-Nova10-CSRF":csrf,"Content-Type":"application/json"},body:JSON.stringify(body)});
    const data=await response.json();
    if(!response.ok||data.ok!==true)throw Error();
    return data;
  }
  async function select(value:string){
    setRevision(value);setEntry("");setEntries([]);setPreview(null);setResult(null);setError("");
    if(!value)return;
    const rev=revisions.find(r=>r.revision===value);if(!rev)return;
    setBusy(true);
    try {
      const r=await request("inspect",{revision:rev.revision,manifest_sha256:rev.manifest_sha256});
      if(r.selected_file_only!==true||r.execution!=="NOT_RUN"||!Array.isArray(r.entrypoints)||r.entrypoints.length>8||
        r.entrypoints.some((p:unknown)=>typeof p!=="string"||p.length>200||!p.toLowerCase().endsWith(".py")))throw Error();
      setEntries(r.entrypoints);setEntry(r.entrypoints[0]||"");
    }catch{setError("Kaydedilen dosyalar doğrulanamadı.");}
    finally{setBusy(false);}
  }
  async function prepare(){
    const rev=revisions.find(r=>r.revision===revision);if(!rev||!entries.includes(entry))return;
    setBusy(true);setPreview(null);setResult(null);setError("");
    try{
      const p=(await request("preview",{revision,manifest_sha256:rev.manifest_sha256,entrypoint:entry})).preview as Preview;
      if(!p||p.revision!==revision||p.entrypoint!==entry||p.workspace_readonly!==true||p.selected_file_only!==true||
        p.qa_only!==true||p.execution!=="NOT_RUN"||!HEX64.test(p.run_plan_sha256)||!HEX64.test(p.source_sha256)||
        !TOKEN.test(p.confirmation_token)||typeof p.source!=="string"||new TextEncoder().encode(p.source).length>16384)throw Error();
      setPreview(p);
    }catch{setError("Test önizlemesi hazırlanamadı; kod çalıştırılmadı.");}
    finally{setBusy(false);}
  }
  async function run(){
    if(!preview)return;
    const approved=preview;setPreview(null);setResult(null);setError("");setBusy(true);
    try{
      const r=(await request("confirm",{confirmation_token:approved.confirmation_token,run_plan_sha256:approved.run_plan_sha256,confirm:true})).result as Result;
      if(!r||r.qa_only!==true||r.execution!=="COMPLETED"||r.workspace_readonly!==true||r.revision!==approved.revision||
        r.entrypoint!==approved.entrypoint||r.run_plan_sha256!==approved.run_plan_sha256||
        !["EXIT","FUEL_LIMIT","OUTPUT_LIMIT","TRAP","ENGINE_ERROR"].includes(r.kind)||
        typeof r.stdout!=="string"||typeof r.stderr!=="string"||!Number.isInteger(r.stdout_bytes)||!Number.isInteger(r.stderr_bytes)||
        r.stdout_bytes<0||r.stderr_bytes<0||r.stdout_bytes+r.stderr_bytes>4096||
        !Number.isInteger(r.fuel)||r.fuel<1||r.fuel>1500000000||
        (r.kind==="EXIT"? !Number.isInteger(r.exit_code)||r.exit_code! < 0||r.exit_code! > 255 : r.exit_code!==null))throw Error();
      setResult(r);
    }catch{setError("İzole test sonucu alınamadı. Onay kullanıldı; yeniden önizlemeden tekrar çalışmaz.");}
    finally{setBusy(false);}
  }
  return <section aria-label="İzole Python testi" className="nova-file-actions">
    <h4>İzole Python testi (QA)</h4>
    <p>Yalnız seçilen kaydedilmiş Python dosyası çalışır. Diğer dosyalar, ağ, kabuk ve çalışma klasörüne yazma erişimi yoktur.</p>
    <label>Test revizyonu <select aria-label="Test revizyonu" value={revision} disabled={busy} onChange={e=>void select(e.target.value)}>
      <option value="">Revizyon seç</option>
      {revisions.map(r=><option value={r.revision} key={r.revision}>{r.revision.slice(0,12)} · {r.file_count} dosya</option>)}
    </select></label>
    {entries.length>0&&<><label>Python dosyası <select value={entry} disabled={busy} onChange={e=>{setEntry(e.target.value);setPreview(null);setResult(null);}}>
      {entries.map(p=><option key={p} value={p}>{p}</option>)}</select></label>
      <button type="button" disabled={busy||!entry} onClick={()=>void prepare()}>Testi önizle</button></>}
    {revision&&!entries.length&&!busy&&!error&&<p>Bu revizyonda çalıştırılabilir Python dosyası yok.</p>}
    {preview&&<div><p>Kaynak: <code>{preview.entrypoint}</code> · 45 saniye · 128 MiB · 4096 bayt çıktı sınırı</p>
      <p>Kaynak SHA-256: <code>{preview.source_sha256}</code></p>
      <details open><summary>Çalışacak kaynak</summary><pre>{preview.source}</pre></details>
      <button type="button" disabled={busy} onClick={()=>void run()}>Onayla ve izole testi çalıştır</button></div>}
    {busy&&<p role="status">İşlem sürüyor…</p>}
    {result&&<div role="status"><strong>{result.kind==="EXIT"?(result.exit_code===0?"Test tamamlandı":"Kod hata ile sonlandı"):({FUEL_LIMIT:"İşlem sınırı",OUTPUT_LIMIT:"Çıktı sınırı",TRAP:"Konuk durduruldu",ENGINE_ERROR:"Motor hatası"} as Record<string,string>)[result.kind]}</strong>
      {result.exit_code!==null&&<p>Çıkış kodu: {result.exit_code}</p>}
      <p>Standart çıktı</p><pre>{result.stdout||"(boş)"}</pre><p>Hata çıktısı</p><pre>{result.stderr||"(boş)"}</pre>
      <p>Kaydedilmiş kaynak değişmedi.</p></div>}
    {error&&<p role="alert">{error}</p>}
  </section>;
}
