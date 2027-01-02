// Dosya Yolu: REPO_ROOT/webui/src/DatasetCenter.tsx
// Amac: Yerel veri seti onizleme ve elle indirme
// Modul - React TypeScript
// Version: 0.1.0
// Aciklama: Yonetim gorunumu, gecici tarayici bellegi
// Bagimli Oldugu Katman: datasetPreview | AdminPanel
import {useRef,useState,useEffect} from "react";
import {DATASET_MAX_BYTES,DATASET_MAX_CORRECTIONS,DATASET_MAX_REPLAY_BYTES,previewDataset,correctDataset,datasetJsonl,datasetReplayFile,restoreDataset,DATASET_MAX_BACKUP_BYTES,datasetBackupFile,restoreDatasetBackup} from "./datasetPreview";
import type {DatasetPreview,DatasetReplayStep,Split} from "./datasetPreview";
import {DatasetDraftBuilder} from "./DatasetDraftBuilder";
const splitNames:Record<Split,string>={train:"Eğitim",validation:"Doğrulama",test:"Test"};
function download(name:string,data:string|Uint8Array<ArrayBuffer>){
  const url=URL.createObjectURL(new Blob([data],{type:"application/octet-stream"}));
  const link=document.createElement("a");link.href=url;link.download=name;link.click();
  setTimeout(()=>URL.revokeObjectURL(url),1000);
}
export function DatasetCenter(){
  const [mode,setMode]=useState<"import"|"create"|"backup">("import"),[builderKey,setBuilderKey]=useState(0);
  const [result,setResult]=useState<DatasetPreview|null>(null),[error,setError]=useState("");
  const [source,setSource]=useState<Uint8Array<ArrayBuffer>|null>(null);
  const [original,setOriginal]=useState<DatasetPreview|null>(null),[history,setHistory]=useState<DatasetReplayStep[]>([]);
  const [row,setRow]=useState("1"),[answer,setAnswer]=useState(""),[reason,setReason]=useState(""),[reference,setReference]=useState("");
  const selected=Number(row)-1;
  const currentRow=result?.rows[Number.isSafeInteger(selected)&&selected>=0?selected:-1];
  function resetEditor(){setRow("1");setAnswer("");setReason("");setReference("");}
  const [allowed,setAllowed]=useState(false),[busy,setBusy]=useState(false);
  const generation=useRef(0),fileRef=useRef<HTMLInputElement>(null);
  useEffect(()=>()=>{generation.current++;},[]);
  async function select(file:File|undefined){
    const token=++generation.current;setResult(null);setOriginal(null);setSource(null);setHistory([]);resetEditor();setError("");setAllowed(false);setBusy(false);
    if(!file)return;
    if(!file.name.toLowerCase().endsWith(".jsonl")||file.size>DATASET_MAX_BYTES){setError("En fazla 2 MiB JSONL dosyası seç.");return;}
    setBusy(true);
    try{const bytes=new Uint8Array(await file.arrayBuffer());const data=await previewDataset(bytes);
      if(token===generation.current){setResult(data);setOriginal(data);setSource(bytes);}
    }catch(e){if(token===generation.current)setError(e instanceof Error?e.message:"Dosya okunamadı.");}
    finally{if(token===generation.current)setBusy(false);}
  }
  function clear(){setBuilderKey(v=>v+1);clearPreview();}
  function clearPreview(){generation.current++;setResult(null);setOriginal(null);setSource(null);setHistory([]);resetEditor();setAllowed(false);setError("");setBusy(false);if(fileRef.current)fileRef.current.value="";}
  function setBuildPreview(data:DatasetPreview){
    clearPreview();
    setResult(data);setOriginal(data);setSource(new TextEncoder().encode(datasetJsonl(data)));
  }
  function switchMode(next:"import"|"create"|"backup"){
    if(next===mode)return;
    clear();
    setMode(next);
  }
  async function selectBackup(file:File|undefined){
    clearPreview();const token=++generation.current;
    if(!file)return;
    if(!file.name.toLowerCase().endsWith(".json")||file.size>DATASET_MAX_BACKUP_BYTES){setError("En fazla 10 MiB veri seti yedeği seç.");return;}
    setBusy(true);
    try{
      const data=await restoreDatasetBackup(new Uint8Array(await file.arrayBuffer()),()=>token===generation.current);
      if(token===generation.current){setSource(data.source);setOriginal(data.original);setResult(data.preview);setHistory(data.steps);}
    }catch(e){if(token===generation.current)setError(e instanceof Error?e.message:"Yedek okunamadı.");}
    finally{if(token===generation.current)setBusy(false);}
  }
  function exportBackup(){
    if(!allowed||busy||!source||!original||!result)return;
    try{download("nova10-dataset-backup.json",datasetBackupFile(source,original,result,history));setError("");}
    catch(e){setError(e instanceof Error?e.message:"Yedek oluşturulamadı.");}
  }
  async function applyCorrection(){
    if(!result||!currentRow||busy||history.length>=DATASET_MAX_CORRECTIONS)return;
    const token=++generation.current;setAllowed(false);setError("");setBusy(true);
    try{
      const next=await correctDataset(result,selected,answer,reason,reference);
      if(token===generation.current){setResult(next.preview);setHistory([...history,{...next.correction,output:answer}]);setAnswer("");setReason("");setReference("");}
    }catch(e){if(token===generation.current)setError(e instanceof Error?e.message:"Düzeltme doğrulanamadı.");}
    finally{if(token===generation.current)setBusy(false);}
  }
  async function selectReplay(file:File|undefined){
    if(!file||!original||busy||history.length)return;
    const token=++generation.current;
    setAllowed(false);setError("");setBusy(true);
    try{
      if(!file.name.toLowerCase().endsWith(".json")||file.size>DATASET_MAX_REPLAY_BYTES)throw Error("En fazla 5 MiB geri yükleme JSON dosyası seç.");
      const data=await restoreDataset(original,new Uint8Array(await file.arrayBuffer()),()=>token===generation.current);
      if(token===generation.current){setResult(data.preview);setHistory(data.steps);resetEditor();}
    }catch(e){if(token===generation.current)setError(e instanceof Error?e.message:"Geri yükleme doğrulanamadı.");}
    finally{if(token===generation.current)setBusy(false);}
  }
  function restoreOriginal(){
    if(!original)return;generation.current++;setResult(original);setHistory([]);resetEditor();setAllowed(false);setError("");setBusy(false);
  }
  return <section className="nova-settings-panel" aria-label="Veri Seti Merkezi">
    <h2>Veri Seti Merkezi</h2>
    <p>Yerel JSONL dosyanı incele veya yeni veri seti hazırla. İçerik sunucuya, modele veya Hugging Face'e gönderilmez; kaydedilmez.</p>
    <p>Her satırda input, output, source, license, group ve split alanları olmalı. Bölümler: train, validation, test. Aynı grup farklı bölümlere giremez.</p>
    <div className="nova-settings-field">
      <button type="button" aria-pressed={mode==="import"} onClick={()=>switchMode("import")}>JSONL dosyası incele</button>
      <button type="button" aria-pressed={mode==="create"} onClick={()=>switchMode("create")}>Yeni veri seti oluştur</button>
      <button type="button" aria-pressed={mode==="backup"} onClick={()=>switchMode("backup")}>Tek dosya yedeğini aç</button>
      <small>Görünüm değiştirmek veya temizlemek kaydedilmemiş taslağı ve önizlemeyi sıfırlar.</small>
      <button type="button" onClick={clear}>Temizle</button>
    </div>
    {mode==="import"?<div className="nova-settings-field"><label htmlFor="dataset-file">JSONL seç (en fazla 2 MiB)</label>
      <input id="dataset-file" ref={fileRef} type="file" accept=".jsonl" onChange={e=>void select(e.target.files?.[0])}/>
    </div>:mode==="create"?<DatasetDraftBuilder key={builderKey} onPreview={setBuildPreview} onEdit={clearPreview}/>:<div className="nova-settings-field">
      <label htmlFor="dataset-backup-file">Veri seti yedeği (en fazla 10 MiB)</label>
      <p>Orijinal dosya, düzeltmeler ve bölüm özetleri birlikte doğrulanır. Yedek açmak kullanım hakkını onaylamaz; eğitim veya sunucuya aktarım başlatmaz.</p>
      <input id="dataset-backup-file" ref={fileRef} type="file" accept=".json" onChange={e=>void selectBackup(e.target.files?.[0])}/>
    </div>}
    {busy&&<p role="status">Yerelde doğrulanıyor…</p>}
    {error&&<p role="alert">{error}</p>}
    {result&&<div className="settings-card"><h3>{result.count} kayıt doğrulandı</h3>
      <p>Kaynak SHA-256: <code style={{overflowWrap:"anywhere"}}>{original?.sourceHash}</code></p>
      <details><summary>Yanıt düzelt ve sürüm hazırla</summary>
        <p>Orijinal kayıt değişmez. Yalnızca yanıt düzeltilir; kaynak, lisans, girdi ve bölüm korunur. Düzeltmenin dayanağını ayrıca belirt.</p>
        <div className="nova-settings-field"><label htmlFor="dataset-row">Kayıt numarası (1–{result.count})</label>
        <input id="dataset-row" type="number" min="1" max={result.count} step="1" value={row} disabled={busy} onChange={e=>{setRow(e.target.value);setAnswer("");setReason("");setReference("");}}/></div>
        {currentRow&&<div className="nova-settings-field nova-sourced-memory-form"><p>Girdi: <span style={{overflowWrap:"anywhere"}}>{currentRow.input}</span></p>
          <p>Mevcut yanıt: <span style={{overflowWrap:"anywhere"}}>{currentRow.output}</span></p>
          <p>Kaynak ve lisans: <span style={{overflowWrap:"anywhere"}}>{currentRow.source} / {currentRow.license}</span></p>
          <label htmlFor="dataset-answer">Düzeltilmiş yanıt</label><textarea id="dataset-answer" maxLength={6000} value={answer} disabled={busy} onChange={e=>setAnswer(e.target.value)}/>
          <label htmlFor="dataset-reason">Düzeltme nedeni</label><input id="dataset-reason" maxLength={300} value={reason} disabled={busy} onChange={e=>setReason(e.target.value)}/>
          <label htmlFor="dataset-reference">Düzeltme kaynağı</label><input id="dataset-reference" maxLength={300} value={reference} disabled={busy} onChange={e=>setReference(e.target.value)}/>
          <button type="button" disabled={busy||!answer.trim()||!reason.trim()||!reference.trim()||history.length>=DATASET_MAX_CORRECTIONS} onClick={()=>void applyCorrection()}>Düzeltmeyi uygula</button></div>}
        {history.length>0&&<><p role="status">{history.length} düzeltme hazır. Yeni SHA-256: <code style={{overflowWrap:"anywhere"}}>{result.sourceHash}</code></p>
          <button type="button" disabled={busy} onClick={restoreOriginal}>Orijinale dön</button></>}
      </details>
      {!history.length&&<div className="nova-settings-field">
        <label htmlFor="dataset-replay">Düzeltme sürümünü geri yükle (JSON)</label>
        <p>Önce birebir orijinal JSONL dosyasını seç. Sonra daha önce burada indirdiğin geri yükleme dosyasını seç; tüm düzeltmelerin veri bütünlüğü yerelde doğrulanır. SHA-256, gerekçenin doğruluğunu veya dosyayı kimin hazırladığını kanıtlamaz.</p>
        <input id="dataset-replay" type="file" accept=".json" disabled={busy} onChange={e=>{const file=e.target.files?.[0];e.target.value="";void selectReplay(file);}}/>
      </div>}
      <label><input type="checkbox" checked={allowed} disabled={busy} onChange={e=>setAllowed(e.target.checked)}/> Bu verileri kullanma hakkım var; kişisel ve gizli bilgileri kontrol ettim.</label>
      <p>Bu kontrol lisans veya anonimlik garantisi değildir. Eğitim başlatılmaz.</p>
      {(Object.keys(splitNames) as Split[]).map(s=><p key={s}>{splitNames[s]}: {result.parts[s].count} kayıt <button type="button" disabled={!allowed||busy} onClick={()=>download(`nova10-${s}.jsonl`,result.parts[s].jsonl)}>İndir</button></p>)}
      {source&&<button type="button" disabled={!allowed||busy} onClick={()=>download("nova10-dataset-original.jsonl",source)}>Tam orijinal JSONL indir</button>}
      {source&&<div className="nova-settings-field"><p>Tek dosya yedeği orijinal metni ve tüm düzeltmeleri içerir. Gizli bilgileri kontrol et ve güvenli yerde sakla.</p><button type="button" disabled={!allowed||busy} onClick={exportBackup}>Tek dosya yedeğini indir</button></div>}
      {history.length>0&&<button type="button" disabled={!allowed||busy} onClick={()=>download("nova10-dataset-revision.jsonl",datasetJsonl(result))}>Düzeltilmiş JSONL indir</button>}
      {original&&history.length>0&&<div className="nova-settings-field">
        <p>Geri yükleme dosyası düzeltilmiş yanıtları ve gerekçeleri içerir. Yerel olarak sakla; orijinal JSONL ayrıca gereklidir.</p>
        <button type="button" disabled={!allowed||busy} onClick={()=>download("nova10-dataset-replay.json",datasetReplayFile(original,result,history))}>Geri yükleme dosyasını indir</button>
      </div>}
      <button type="button" disabled={!allowed||busy} onClick={()=>download("nova10-dataset-manifest.json",JSON.stringify({schema:history.length?"nova10.dataset.revision.v1":"nova10.dataset.preview.v1",source_sha256:original?.sourceHash,count:result.count,...(history.length?{revision_sha256:result.sourceHash,corrections:history.map(({output:_,...entry})=>entry)}:{}),parts:Object.fromEntries((Object.keys(splitNames) as Split[]).map(s=>[s,{count:result.parts[s].count,sha256:result.parts[s].sha256}]))},null,2)+"\n")}>Özet ve SHA-256 indir</button>
    </div>}
  </section>;
}
