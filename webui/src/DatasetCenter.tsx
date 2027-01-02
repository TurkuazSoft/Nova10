// Dosya Yolu: REPO_ROOT/webui/src/DatasetCenter.tsx
// Amac: Yerel veri seti onizleme ve elle indirme
// Modul - React TypeScript
// Version: 0.1.0
// Aciklama: Yonetim gorunumu, gecici tarayici bellegi
// Bagimli Oldugu Katman: datasetPreview | AdminPanel
import {useRef,useState,useEffect} from "react";
import {DATASET_MAX_BYTES,previewDataset} from "./datasetPreview";
import type {DatasetPreview,Split} from "./datasetPreview";
const splitNames:Record<Split,string>={train:"Eğitim",validation:"Doğrulama",test:"Test"};
function download(name:string,data:string){
  const url=URL.createObjectURL(new Blob([data],{type:"application/octet-stream"}));
  const link=document.createElement("a");link.href=url;link.download=name;link.click();
  setTimeout(()=>URL.revokeObjectURL(url),1000);
}
export function DatasetCenter(){
  const [result,setResult]=useState<DatasetPreview|null>(null),[error,setError]=useState("");
  const [allowed,setAllowed]=useState(false),[busy,setBusy]=useState(false);
  const generation=useRef(0),fileRef=useRef<HTMLInputElement>(null);
  useEffect(()=>()=>{generation.current++;},[]);
  async function select(file:File|undefined){
    const token=++generation.current;setResult(null);setError("");setAllowed(false);setBusy(false);
    if(!file)return;
    if(!file.name.toLowerCase().endsWith(".jsonl")||file.size>DATASET_MAX_BYTES){setError("En fazla 2 MiB JSONL dosyası seç.");return;}
    setBusy(true);
    try{const data=await previewDataset(new Uint8Array(await file.arrayBuffer()));
      if(token===generation.current)setResult(data);
    }catch(e){if(token===generation.current)setError(e instanceof Error?e.message:"Dosya okunamadı.");}
    finally{if(token===generation.current)setBusy(false);}
  }
  function clear(){generation.current++;setResult(null);setAllowed(false);setError("");setBusy(false);if(fileRef.current)fileRef.current.value="";}
  return <section className="nova-settings-panel" aria-label="Veri Seti Merkezi">
    <h2>Veri Seti Merkezi</h2>
    <p>Yerel JSONL dosyanı incele. Dosya sunucuya, modele veya Hugging Face'e gönderilmez; kaydedilmez. Yalnızca seçtiğin dosya okunur.</p>
    <p>Her satırda input, output, source, license, group ve split alanları olmalı. Bölümler: train, validation, test. Aynı grup farklı bölümlere giremez.</p>
    <div className="nova-settings-field"><label htmlFor="dataset-file">JSONL seç (en fazla 2 MiB)</label>
      <input id="dataset-file" ref={fileRef} type="file" accept=".jsonl" onChange={e=>void select(e.target.files?.[0])}/>
      <button type="button" onClick={clear}>Temizle</button></div>
    {busy&&<p role="status">Yerelde doğrulanıyor…</p>}
    {error&&<p role="alert">{error}</p>}
    {result&&<div className="settings-card"><h3>{result.count} kayıt doğrulandı</h3>
      <p>Kaynak SHA-256: <code style={{overflowWrap:"anywhere"}}>{result.sourceHash}</code></p>
      <label><input type="checkbox" checked={allowed} onChange={e=>setAllowed(e.target.checked)}/> Bu verileri kullanma hakkım var; kişisel ve gizli bilgileri kontrol ettim.</label>
      <p>Bu kontrol lisans veya anonimlik garantisi değildir. Eğitim başlatılmaz.</p>
      {(Object.keys(splitNames) as Split[]).map(s=><p key={s}>{splitNames[s]}: {result.parts[s].count} kayıt <button type="button" disabled={!allowed} onClick={()=>download(`nova10-${s}.jsonl`,result.parts[s].jsonl)}>İndir</button></p>)}
      <button type="button" disabled={!allowed} onClick={()=>download("nova10-dataset-manifest.json",JSON.stringify({schema:"nova10.dataset.preview.v1",source_sha256:result.sourceHash,count:result.count,parts:Object.fromEntries((Object.keys(splitNames) as Split[]).map(s=>[s,{count:result.parts[s].count,sha256:result.parts[s].sha256}]))},null,2)+"\n")}>Özet ve SHA-256 indir</button>
    </div>}
  </section>;
}
