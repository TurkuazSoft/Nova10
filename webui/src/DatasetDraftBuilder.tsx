// Dosya Yolu: REPO_ROOT/webui/src/DatasetDraftBuilder.tsx
// Amac: Tarayıcı belleğinde açık elle kayıt oluşturma; doğrulanmış JSONL taslağı
import {useState,useRef,useEffect} from "react";
import {DATASET_BUILDER_MAX_ROWS,DATASET_MAX_BYTES,validateDatasetDraft,previewDatasetDraft,parseDatasetTsv} from "./datasetPreview";
import type {DatasetPreview,Row,Split} from "./datasetPreview";

const empty=():Row=>({input:"",output:"",source:"",license:"",group:"",split:"train"});
const labels:Record<Split,string>={train:"Eğitim",validation:"Doğrulama",test:"Test"};

export function DatasetDraftBuilder({onPreview,onEdit}:{onPreview:(value:DatasetPreview)=>void;onEdit:()=>void}){
  const [rows,setRows]=useState<readonly Row[]>([]);
  const [form,setForm]=useState<Row>(empty);
  const [index,setIndex]=useState<number|null>(null);
  const [tsv,setTsv]=useState("");
  const [error,setError]=useState("");
  const [busy,setBusy]=useState(false);
  const [notice,setNotice]=useState("");
  const [dirty,setDirty]=useState(false);
  const generation=useRef(0);
  useEffect(()=>()=>{generation.current++;},[]);
  function change<K extends keyof Row>(key:K,value:Row[K]){
    generation.current++;setBusy(false);setForm(r=>({...r,[key]:value}));setDirty(true);setNotice("");onEdit();
  }
  function commit(next:readonly Row[],message:string){
    try{
      const valid=validateDatasetDraft(next);
      generation.current++;setRows(valid);setError("");setNotice(message);onEdit();return true;
    }catch(e){setError(e instanceof Error?e.message:"Taslak doğrulanamadı.");return false;}
  }
  function reset(){
    setIndex(null);setForm(empty());setDirty(false);setError("");
  }
  function save(){
    const next=index===null?[...rows,form]:rows.map((r,i)=>i===index?form:r);
    if(commit(next,index===null?"Kayıt eklendi.":"Kayıt düzenlendi."))reset();
  }
  function choose(i:number){generation.current++;setBusy(false);setIndex(i);setForm({...rows[i]});setDirty(false);setError("");setNotice("");}
  function remove(){
    if(index!==null&&commit(rows.filter((_,i)=>i!==index),"Kayıt taslaktan çıkarıldı."))reset();
  }
  function paste(){
    try{
      const batch=parseDatasetTsv(tsv);
      if(commit([...rows,...batch],batch.length+" kayıt eklendi.")){setTsv("");reset();}
    }catch(e){setError(e instanceof Error?e.message:"Yapıştırılan kayıtlar doğrulanamadı.");}
  }
  async function preview(){
    const token=++generation.current;setBusy(true);setError("");setNotice("");
    try{const data=await previewDatasetDraft(rows);
      if(token===generation.current){onPreview(data);setNotice("Taslak doğrulandı. İndirmek için kullanım hakkını ayrıca teyit et.");}
    }catch(e){if(token===generation.current)setError(e instanceof Error?e.message:"Veri seti doğrulanamadı.");}
    finally{if(token===generation.current)setBusy(false);}
  }
  return <div role="region" className="settings-card" aria-label="Yeni yerel veri seti">
    <h3>Yeni veri seti</h3>
    <p>Yalnız kullanma hakkın olan, kontrol ettiğin kayıtları ekle. Müşteri bilgisi, kişisel veri, gizli anahtar veya lisanssız katalog verisi ekleme. Taslak tarayıcı belleğindedir; sayfa kapanınca kaybolur.</p>
    <p>{rows.length}/{DATASET_BUILDER_MAX_ROWS} kayıt · {Object.keys(labels).map(s=>labels[s as Split]+": "+rows.filter(r=>r.split===s).length).join(" · ")}</p>
    <div className="nova-settings-field">
      <label htmlFor="dataset-draft-record">Mevcut kayıt</label>
      <select id="dataset-draft-record" value={index===null?"":String(index)} disabled={busy||dirty} onChange={e=>{if(e.target.value==="")reset();else choose(Number(e.target.value));}}>
        <option value="">Yeni kayıt</option>
        {rows.map((r,i)=><option key={i} value={i}>#{i+1} · {r.input.slice(0,75)}</option>)}
      </select>
      <label htmlFor="dataset-draft-input">Girdi / soru</label><textarea id="dataset-draft-input" maxLength={6000} value={form.input} disabled={busy} onChange={e=>change("input",e.target.value)}/>
      <label htmlFor="dataset-draft-output">Doğrulanmış yanıt</label><textarea id="dataset-draft-output" maxLength={6000} value={form.output} disabled={busy} onChange={e=>change("output",e.target.value)}/>
      <label htmlFor="dataset-draft-source">Kaynak ve dayanak</label><input id="dataset-draft-source" maxLength={300} value={form.source} disabled={busy} onChange={e=>change("source",e.target.value)}/>
      <label htmlFor="dataset-draft-license">Kullanım hakkı / lisans</label><input id="dataset-draft-license" maxLength={300} value={form.license} disabled={busy} onChange={e=>change("license",e.target.value)}/>
      <label htmlFor="dataset-draft-group">Grup (aynı araç / aynı örnek ailesi)</label><input id="dataset-draft-group" maxLength={300} value={form.group} disabled={busy} onChange={e=>change("group",e.target.value)}/>
      <label htmlFor="dataset-draft-split">Bölüm</label><select id="dataset-draft-split" value={form.split} disabled={busy} onChange={e=>change("split",e.target.value as Split)}>
        {(Object.keys(labels) as Split[]).map(s=><option key={s} value={s}>{labels[s]}</option>)}
      </select>
      <button type="button" disabled={busy||!dirty||(index===null&&rows.length>=DATASET_BUILDER_MAX_ROWS)} onClick={save}>{index===null?"Kaydı ekle":"Kaydı düzenle"}</button>
      <button type="button" disabled={busy||!dirty} onClick={()=>{if(index===null)reset();else choose(index);}}>Düzenlemeyi bırak</button>
      <button type="button" disabled={busy||dirty||index===null} onClick={remove}>Seçili kaydı çıkar</button>
    </div>
    <details><summary>Excel'den kayıt yapıştır (TSV)</summary>
      <p>Başlık ve sütun sırası: <code>input, output, source, license, group, split</code> (sekme ayrılmış). Bölüm değerleri train, validation, test; satır içinde sekme veya yeni satır olmamalı. Geçersiz veri topluca reddedilir.</p>
      <label htmlFor="dataset-draft-tsv">Sekme ayrılmış kayıtlar</label><textarea id="dataset-draft-tsv" maxLength={DATASET_MAX_BYTES} value={tsv} disabled={busy||dirty} onChange={e=>setTsv(e.target.value)}/>
      <button type="button" onClick={paste} disabled={busy||dirty||!tsv.trim()}>Yapıştırılan kayıtları ekle</button>
    </details>
    <button type="button" disabled={busy||dirty||rows.length===0} onClick={()=>void preview()}>Taslağı doğrula ve önizle</button>
    {dirty&&<p>Önizlemeden önce açık düzenlemeyi kaydet veya bırak.</p>}
    {notice&&<p role="status">{notice}</p>}{error&&<p role="alert">{error}</p>}
  </div>;
}
