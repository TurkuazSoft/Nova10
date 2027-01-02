// Dosya Yolu: REPO_ROOT/webui/src/datasetPreview.ts
// Amac: Acik secilen yerel JSONL verisini incele ve ayir
// Modul - TypeScript
// Version: 0.1.0
// Aciklama: Tarayici belleğinde doğrulama; ag ve DB erisimi yok
// Bagimli Oldugu Katman: Web Crypto | DatasetCenter
export const DATASET_MAX_BYTES=2*1024*1024;
const splits=["train","validation","test"] as const;
export type Split=typeof splits[number];
export type Row={input:string;output:string;source:string;license:string;group:string;split:Split};
export type DatasetPreview={sourceHash:string;count:number;rows:readonly Row[];parts:Record<Split,{count:number;jsonl:string;sha256:string}>};
const encoder=new TextEncoder();
async function sha(bytes:Uint8Array<ArrayBuffer>):Promise<string>{
  const digest=await crypto.subtle.digest("SHA-256",bytes);
  return Array.from(new Uint8Array(digest),b=>b.toString(16).padStart(2,"0")).join("");
}
const normalized=(s:string)=>s.normalize("NFKC").trim().replace(/\s+/gu," ").toLocaleLowerCase("tr");
function fail(line:number,code:string):never{throw new Error(`Satır ${line}: ${code}`);}
// @dev-id NOVA10-DATASET-001
// @purpose Validate explicit dataset rows and isolate evaluation groups.
// @reason Avoid cross-split leakage or silent conflicting examples.
// @contract No inferred rights, no auto correction, no network, no source writes.
function parseDatasetRows(bytes:Uint8Array<ArrayBuffer>,requireAllSplits:boolean):{rows:Row[];parts:Record<Split,Row[]>}{
  if(!bytes.length||bytes.length>DATASET_MAX_BYTES)throw Error("Dosya sınırı: 2 MiB.");
  const text=new TextDecoder("utf-8",{fatal:true}).decode(bytes);
  const lines=text.split(/\r?\n/u);if(lines.at(-1)==="")lines.pop();
  if(!lines.length||lines.length>5000)throw Error("1–5000 kayıt gerekli.");
  const parts:Record<Split,Row[]>={train:[],validation:[],test:[]};
  const groups=new Map<string,Split>(),inputs=new Set<string>(),rows:Row[]=[];
  for(const [index,line] of lines.entries()){
    const n=index+1;if(!line.trim()||line.length>16000)fail(n,"Boş veya uzun kayıt");
    let data:unknown;try{data=JSON.parse(line);}catch{fail(n,"Geçersiz JSON");}
    // JSON.parse collapses duplicate keys; a flat six-string object has 25 tokens.
    if(line.match(/"(?:[^"\\]|\\.)*"|[{}:,]|[^\s{}:,"]+/gu)?.length!==25)fail(n,"Tekil ve düz alanlar gerekli");
    const keys=["input","output","source","license","group","split"];
    if(!data||typeof data!=="object"||Array.isArray(data)||Object.keys(data).length!==keys.length||!keys.every(k=>Object.hasOwn(data,k)))fail(n,"Beklenen altı alan gerekli");
    const r=data as Row;
    for(const k of keys as (keyof Row)[]){
      if(typeof r[k]!=="string"||!r[k].trim()||r[k].length>(k==="input"||k==="output"?6000:300)||/[\u0000-\u0008\u000b\u000c\u000e-\u001f\u007f]/u.test(r[k]))fail(n,"Geçersiz alan");
    }
    if(!splits.includes(r.split))fail(n,"Geçersiz veri bölümü");
    const g=normalized(r.group),input=normalized(r.input);
    if(inputs.has(input))fail(n,"Mükerrer veya çelişkili girdi");
    if(groups.has(g)&&groups.get(g)!==r.split)fail(n,"Grup birden fazla bölüme ayrılmış");
    groups.set(g,r.split);inputs.add(input);
    const row={input:r.input,output:r.output,source:r.source,license:r.license,group:r.group,split:r.split};
    rows.push(row);parts[r.split].push(row);
  }
  if(requireAllSplits&&splits.some(s=>!parts[s].length))throw Error("Her bölümde en az bir ayrı grup olmalı.");
  return {rows,parts};
}
export async function previewDataset(bytes:Uint8Array<ArrayBuffer>):Promise<DatasetPreview>{
  const {rows,parts}=parseDatasetRows(bytes,true);
  const result={} as DatasetPreview["parts"];
  for(const s of splits){
    const jsonl=parts[s].map(row=>JSON.stringify(row)).join("\n")+"\n";
    result[s]={count:parts[s].length,jsonl,sha256:await sha(encoder.encode(jsonl))};
  }
  return {sourceHash:await sha(bytes),count:rows.length,rows,parts:result};
}

export type DatasetCorrection={row:number;before_sha256:string;after_sha256:string;parent_sha256:string;revision_sha256:string;reason:string;reference:string};
export const DATASET_MAX_CORRECTIONS=100;
export const DATASET_MAX_REPLAY_BYTES=5*1024*1024;
export type DatasetReplayStep=DatasetCorrection&{output:string};
const rowHash=(row:Row)=>sha(encoder.encode(JSON.stringify(row)));
export function datasetJsonl(data:DatasetPreview):string{return data.rows.map(row=>JSON.stringify(row)).join("\n")+"\n";}
// @dev-id NOVA10-DATASET-002
// @purpose Retain original example and track an explicit corrected output.
// @reason A reviewed correction must not silently alter source, rights, or split.
// @contract Return a new validated bounded revision; no originals mutated, no network/storage.
export async function correctDataset(current:DatasetPreview,index:number,output:string,reason:string,reference:string):Promise<{preview:DatasetPreview;correction:DatasetCorrection}>{
  if(!Number.isSafeInteger(index)||index<0||index>=current.count)throw Error("Geçersiz kayıt numarası.");
  for(const s of [reason,reference])if(typeof s!=="string"||!s.trim()||s.length>300||/[\u0000-\u001f\u007f]/u.test(s))throw Error("Düzeltme nedeni ve kaynak bilgisi gerekli (en fazla 300 karakter).");
  const before=current.rows[index];
  if(typeof output!=="string"||output===before.output)throw Error("Farklı bir yanıt gir.");
  const after={...before,output};
  const revised=current.rows.map((row,i)=>i===index?after:row).map(row=>JSON.stringify(row)).join("\n")+"\n";
  const preview=await previewDataset(encoder.encode(revised));
  return {preview,correction:{row:index+1,before_sha256:await rowHash(before),after_sha256:await rowHash(after),parent_sha256:current.sourceHash,revision_sha256:preview.sourceHash,reason:reason.trim(),reference:reference.trim()}};
}

// @dev-id NOVA10-DATASET-003
// @purpose Export an explicitly selected local revision journal that can be replayed.
// @reason Hash-only manifests cannot reconstruct intermediate outputs or prove their chain.
// @contract Canonical JSON; no implicit upload or persistence. The journal contains answer text.
export function datasetReplayFile(original:DatasetPreview,current:DatasetPreview,steps:readonly DatasetReplayStep[]):string{
  return JSON.stringify({schema:"nova10.dataset.replay.v1",source_sha256:original.sourceHash,
    revision_sha256:current.sourceHash,count:current.count,steps,parts:Object.fromEntries(splits.map(s=>[s,{count:current.parts[s].count,sha256:current.parts[s].sha256}]))},null,2)+"\n";
}
// @dev-id NOVA10-DATASET-004
// @purpose Verify and reconstruct a revision from its exact original and local journal.
// @reason Do not trust a claimed digest, changed rights or a hash-only audit record.
// @contract Recompute every step; reject noncanonical, duplicate or unknown fields and stale selection.
export async function restoreDataset(original:DatasetPreview,bytes:Uint8Array<ArrayBuffer>,active=()=>true):Promise<{preview:DatasetPreview;steps:DatasetReplayStep[]}>{
  const reject=()=>{throw Error("Geri yükleme dosyası bu kaynakla doğrulanamadı.");};
  if(!bytes.length||bytes.length>DATASET_MAX_REPLAY_BYTES)reject();
  const object=(value:unknown):value is Record<string,unknown>=>typeof value==="object"&&value!==null&&!Array.isArray(value);
  let raw:string,packet:unknown;
  try{raw=new TextDecoder("utf-8",{fatal:true,ignoreBOM:true}).decode(bytes);packet=JSON.parse(raw);}catch{return reject();}
  if(!object(packet)||packet.schema!=="nova10.dataset.replay.v1"||packet.source_sha256!==original.sourceHash||packet.count!==original.count||
    !Array.isArray(packet.steps)||packet.steps.length<1||packet.steps.length>DATASET_MAX_CORRECTIONS)return reject();
  let preview=original;
  const steps:DatasetReplayStep[]=[];
  for(const supplied of packet.steps){
    if(!active())throw Error("Geri yükleme iptal edildi.");
    if(!object(supplied)||typeof supplied.row!=="number"||!Number.isSafeInteger(supplied.row)||supplied.parent_sha256!==preview.sourceHash||
      typeof supplied.output!=="string"||typeof supplied.reason!=="string"||typeof supplied.reference!=="string")return reject();
    const next=await correctDataset(preview,supplied.row-1,supplied.output,supplied.reason,supplied.reference);
    const step={...next.correction,output:supplied.output};
    // Only compare bounded known fields; unknown and duplicate keys are
    // also rejected by the exact canonical whole-file check below.
    if(step.before_sha256!==supplied.before_sha256||step.after_sha256!==supplied.after_sha256||step.revision_sha256!==supplied.revision_sha256)return reject();
    preview=next.preview;steps.push(step);
  }
  if(!active())throw Error("Geri yükleme iptal edildi.");
  if(raw!==datasetReplayFile(original,preview,steps))return reject();
  return {preview,steps};
}

// @dev-id NOVA10-DATASET-005
// @purpose Create/edit a bounded local dataset without weakening final split validation.
// @contract Draft can be incomplete; export always uses strict previewDataset.
// No inferred licence, network, automatic training or persistence.
export const DATASET_BUILDER_MAX_ROWS=1000;
const DRAFT_KEYS=["input","output","source","license","group","split"] as const;
export function validateDatasetDraft(rows:readonly Row[]):readonly Row[]{
  if(!Array.isArray(rows)||rows.length>DATASET_BUILDER_MAX_ROWS)throw Error("En fazla 1000 taslak kayıt oluşturulabilir.");
  if(!rows.length)return [];
  // Exact own keys; do not project away undefined/extra fields.
  if(rows.some(r=>!r||typeof r!=="object"||Array.isArray(r)||Object.keys(r).length!==DRAFT_KEYS.length||!DRAFT_KEYS.every(k=>Object.hasOwn(r,k)&&typeof r[k]==="string")))throw Error("Altı alan gerekli.");
  const bytes=encoder.encode(rows.map(r=>JSON.stringify(r)).join("\n")+"\n");
  return parseDatasetRows(bytes,false).rows;
}
export async function previewDatasetDraft(rows:readonly Row[]):Promise<DatasetPreview>{
  const validated=validateDatasetDraft(rows);
  return previewDataset(encoder.encode(validated.map(r=>JSON.stringify(r)).join("\n")+"\n"));
}
// Excel'den düz TSV: kesin başlık, altı sütun; alıntı/satır içi sekme
// varsayılmaz. Çok satırlı metin için normal kayıt düzenleyicisini kullan.
export function parseDatasetTsv(text:string):readonly Row[]{
  if(typeof text!=="string"||encoder.encode(text).length>DATASET_MAX_BYTES)throw Error("Yapıştırma sınırı: 2 MiB.");
  const lines=text.replace(/^\uFEFF/u,"").split(/\r?\n/u);
  if(lines.at(-1)==="")lines.pop();
  if(lines.shift()!==DRAFT_KEYS.join("\t"))throw Error("Başlık sırası: input, output, source, license, group, split (sekme ayrılmış).");
  if(!lines.length||lines.length>DATASET_BUILDER_MAX_ROWS)throw Error("1–1000 kayıt gerekli.");
  const rows=lines.map((line,index)=>{
    const fields=line.split("\t");
    if(fields.length!==6)fail(index+2,"Altı sekme ayrılmış alan gerekli");
    const [input,output,source,license,group,split]=fields;
    return {input,output,source,license,group,split:split as Split};
  });
  return validateDatasetDraft(rows);
}

// @dev-id NOVA10-DATASET-006
// @purpose A single local archive preserves exact original bytes and every correction.
// @reason A normalized JSONL export cannot reconstruct a noncanonical source hash.
// @contract Bounded canonical container; recompute source, replay and split hashes;
// no rights grant, upload, persistence or training. Original BOM/CRLF/order retained.
export const DATASET_MAX_BACKUP_BYTES=10*1024*1024;
function encode64(bytes:Uint8Array<ArrayBuffer>):string{
  let binary="";
  for(let i=0;i<bytes.length;i+=16384)binary+=String.fromCharCode(...bytes.subarray(i,i+16384));
  return btoa(binary);
}
function decode64(value:unknown,max:number):Uint8Array<ArrayBuffer>{
  if(typeof value!=="string"||!value.length||value.length>4*Math.ceil(max/3)||value.length%4!==0||!/^[A-Za-z0-9+/]+={0,2}$/u.test(value))throw Error("Geçersiz yedek içeriği.");
  const binary=atob(value);
  if(!binary.length||binary.length>max)throw Error("Yedek içeriği sınırı aşıldı.");
  const bytes=Uint8Array.from(binary,c=>c.charCodeAt(0));
  if(encode64(bytes)!==value)throw Error("Geçersiz yedek kodlaması.");
  return bytes;
}
export function datasetBackupFile(source:Uint8Array<ArrayBuffer>,original:DatasetPreview,current:DatasetPreview,steps:readonly DatasetReplayStep[]):string{
  const replay=steps.length?encoder.encode(datasetReplayFile(original,current,steps)):null;
  if(source.length<1||source.length>DATASET_MAX_BYTES||steps.length>DATASET_MAX_CORRECTIONS||(replay&&replay.length>DATASET_MAX_REPLAY_BYTES))throw Error("Yedek sınırı aşıldı.");
  const raw=JSON.stringify({schema:"nova10.dataset.backup.v1",original_base64:encode64(source),
    source_sha256:original.sourceHash,revision_sha256:current.sourceHash,count:current.count,
    replay_base64:replay?encode64(replay):null,
    parts:Object.fromEntries(splits.map(s=>[s,{count:current.parts[s].count,sha256:current.parts[s].sha256}]))},null,2)+"\n";
  if(encoder.encode(raw).length>DATASET_MAX_BACKUP_BYTES)throw Error("Yedek sınırı aşıldı.");
  return raw;
}
export async function restoreDatasetBackup(bytes:Uint8Array<ArrayBuffer>,active=()=>true):Promise<{source:Uint8Array<ArrayBuffer>;original:DatasetPreview;preview:DatasetPreview;steps:DatasetReplayStep[]}>{
  const reject=()=>{throw Error("Veri seti yedeği doğrulanamadı.");};
  if(!bytes.length||bytes.length>DATASET_MAX_BACKUP_BYTES)return reject();
  let raw:string,p:unknown;
  try{raw=new TextDecoder("utf-8",{fatal:true,ignoreBOM:true}).decode(bytes);p=JSON.parse(raw);}catch{return reject();}
  if(!p||typeof p!=="object"||Array.isArray(p))return reject();
  const packet=p as Record<string,unknown>;
  if(packet.schema!=="nova10.dataset.backup.v1"||!active())return reject();
  const source=decode64(packet.original_base64,DATASET_MAX_BYTES);
  const original=await previewDataset(source);
  if(original.sourceHash!==packet.source_sha256||!active())return reject();
  const result=packet.replay_base64===null?{preview:original,steps:[]}:
    await restoreDataset(original,decode64(packet.replay_base64,DATASET_MAX_REPLAY_BYTES),active);
  if(!active())return reject();
  // Exact whole-file canonicalization rejects duplicate/unknown fields, altered
  // counts/split digests, noncanonical base64 and any changed journal or source.
  if(raw!==datasetBackupFile(source,original,result.preview,result.steps))return reject();
  return {source,original,...result};
}
