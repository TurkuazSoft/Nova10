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
export async function previewDataset(bytes:Uint8Array<ArrayBuffer>):Promise<DatasetPreview>{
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
  if(splits.some(s=>!parts[s].length))throw Error("Her bölümde en az bir ayrı grup olmalı.");
  const result={} as DatasetPreview["parts"];
  for(const s of splits){
    const jsonl=parts[s].map(row=>JSON.stringify(row)).join("\n")+"\n";
    result[s]={count:parts[s].length,jsonl,sha256:await sha(encoder.encode(jsonl))};
  }
  return {sourceHash:await sha(bytes),count:lines.length,rows,parts:result};
}

export type DatasetCorrection={row:number;before_sha256:string;after_sha256:string;parent_sha256:string;revision_sha256:string;reason:string;reference:string};
export const DATASET_MAX_CORRECTIONS=100;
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
