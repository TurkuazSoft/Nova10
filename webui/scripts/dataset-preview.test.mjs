// Dosya Yolu: REPO_ROOT/webui/scripts/dataset-preview.test.mjs
// Amac: Yerel veri seti dogrulama ve sizinti negatifleri
// Modul - Node Test
// Version: 0.1.0
// Aciklama: Sentetik veri, ag/DB yok
// Bagimli Oldugu Katman: datasetPreview
import test from "node:test";
import assert from "node:assert/strict";
import {createHash} from "node:crypto";
import {previewDataset,DATASET_MAX_BYTES} from "../src/datasetPreview.ts";
const rows=["train","validation","test"].map((split,i)=>({input:"Soru "+i,output:"Yanıt "+i,source:"synthetic",license:"CC0",group:"group "+i,split}));
const enc=new TextEncoder();
const bytes=r=>enc.encode(r.map(x=>JSON.stringify(x)).join("\n")+"\n");
test("dataset preserves rows and exact source/export hashes",async()=>{
 const b=bytes(rows),r=await previewDataset(b);assert.equal(r.count,3);
 assert.equal(r.sourceHash,createHash("sha256").update(b).digest("hex"));
 for(const row of rows){const p=r.parts[row.split];assert.equal(p.count,1);assert.deepEqual(JSON.parse(p.jsonl),row);assert.equal(p.sha256,createHash("sha256").update(p.jsonl).digest("hex"));}
});
test("dataset rejects duplicate input, group leakage, incomplete partitions, extra fields",async()=>{
 for(const bad of [[...rows,{...rows[0],input:" SORU  0 ",output:"different"}],[...rows,{...rows[0],input:"new",group:" GROUP 1 "}],rows.slice(0,2),[{...rows[0],secret:"no"},...rows.slice(1)],[{...rows[0],license:""},...rows.slice(1)]]){
  await assert.rejects(previewDataset(bytes(bad)));
 }
});
test("dataset rejects invalid encoding, size, malformed JSON and empty rows",async()=>{
 for(const b of [new Uint8Array([255]),new Uint8Array(DATASET_MAX_BYTES+1),enc.encode("{bad}"),enc.encode("\n"),new Uint8Array()])await assert.rejects(previewDataset(b));
});

test("dataset refuses duplicate JSON keys",async()=>{
 const b=enc.encode(JSON.stringify(rows[0]).replace("\"input\":","\"input\":\"shadow\",\"input\":")+"\n"+rows.slice(1).map(x=>JSON.stringify(x)).join("\n"));
 await assert.rejects(previewDataset(b));
});

test("dataset corrections retain immutable originals, metadata and chained exact revision hashes",async()=>{
 const {correctDataset,datasetJsonl}=await import("../src/datasetPreview.ts");
 const original=await previewDataset(bytes(rows));
 const first=await correctDataset(original,0,"Doğru yanıt","Hata düzeltildi","Synthetic reference");
 assert.deepEqual(original.rows,rows);
 assert.deepEqual(first.preview.rows[0],{...rows[0],output:"Doğru yanıt"});
 assert.deepEqual(first.preview.rows.slice(1),rows.slice(1));
 const hash=s=>createHash("sha256").update(s).digest("hex");
 assert.equal(first.correction.parent_sha256,original.sourceHash);
 assert.equal(first.correction.revision_sha256,hash(datasetJsonl(first.preview)));
 assert.equal(first.correction.before_sha256,hash(JSON.stringify(rows[0])));
 assert.equal(first.correction.after_sha256,hash(JSON.stringify(first.preview.rows[0])));
 const second=await correctDataset(first.preview,0,"Başka doğru yanıt","İkinci doğrulama","Synthetic ref 2");
 assert.equal(second.correction.parent_sha256,first.correction.revision_sha256);
 assert.equal(second.correction.before_sha256,first.correction.after_sha256);
 assert.equal(second.preview.parts.validation.sha256,original.parts.validation.sha256);
 assert.equal(second.preview.parts.test.sha256,original.parts.test.sha256);
});
test("dataset corrections reject invalid rows, unchanged responses, empty provenance and oversized or invalid values",async()=>{
 const {correctDataset}=await import("../src/datasetPreview.ts");
 const original=await previewDataset(bytes(rows));
 for(const [i,output,reason,ref] of [[-1,"new","reason","ref"],[3,"new","reason","ref"],[0.2,"new","reason","ref"],[0,rows[0].output,"reason","ref"],[0," ","reason","ref"],[0,"new","","ref"],[0,"new","reason"," "],[0,"new","a".repeat(301),"ref"],[0,"a".repeat(6001),"reason","ref"],[0,"new\0","reason","ref"]]){
   await assert.rejects(correctDataset(original,i,output,reason,ref));
 }
 assert.deepEqual(original.rows,rows);
});

test("replay journal rebuilds every correction, exact revised bytes and legacy partition hashes from immutable original",async()=>{
 const {correctDataset,datasetReplayFile,restoreDataset,datasetJsonl}=await import("../src/datasetPreview.ts");
 const original=await previewDataset(bytes(rows));
 const a=await correctDataset(original,0,"Düzeltme 1","review one","ref-1");
 const b=await correctDataset(a.preview,0,"Düzeltme 2","review two","ref-2");
 const steps=[{...a.correction,output:"Düzeltme 1"},{...b.correction,output:"Düzeltme 2"}];
 const journal=datasetReplayFile(original,b.preview,steps);
 const restored=await restoreDataset(original,enc.encode(journal));
 assert.deepEqual(restored.steps,steps);
 assert.deepEqual(restored.preview,b.preview);
 assert.equal(datasetJsonl(restored.preview),datasetJsonl(b.preview));
 assert.deepEqual(original.rows,rows);
});
test("replay rejects tampered intermediate, duplicate and unknown fields, mismatched original, size, BOM and cancellation",async()=>{
 const {correctDataset,datasetReplayFile,restoreDataset,DATASET_MAX_REPLAY_BYTES}=await import("../src/datasetPreview.ts");
 const original=await previewDataset(bytes(rows));
 const a=await correctDataset(original,0,"Düzeltme 1","reason","ref");
 const b=await correctDataset(a.preview,0,"Düzeltme 2","reason","ref");
 const steps=[{...a.correction,output:"Düzeltme 1"},{...b.correction,output:"Düzeltme 2"}];
 const journal=datasetReplayFile(original,b.preview,steps);
 const bad=[journal.replace("Düzeltme 1","Değiştirilmiş"),journal.replace('"schema":','"schema":"shadow","schema":'),journal.replace('"count": 3','"count": 3,"extra":true'),journal.replace(a.correction.revision_sha256,"0".repeat(64)),journal.replace('"steps": [','"steps": [null,'),"\ufeff"+journal];
 for(const text of bad)await assert.rejects(restoreDataset(original,enc.encode(text)));
 await assert.rejects(restoreDataset(await previewDataset(bytes([{...rows[0],input:"different"},...rows.slice(1)])),enc.encode(journal)));
 await assert.rejects(restoreDataset(original,new Uint8Array(DATASET_MAX_REPLAY_BYTES+1)));
 let calls=0;
 await assert.rejects(restoreDataset(original,enc.encode(journal),()=>++calls<2));
 assert.deepEqual(original.rows,rows);
});

test("manual draft permits incomplete splits but final preview stays strict",async()=>{
 const {validateDatasetDraft,previewDatasetDraft}=await import("../src/datasetPreview.ts");
 const first=validateDatasetDraft([rows[0]]);
 assert.deepEqual(first,[rows[0]]);
 await assert.rejects(previewDatasetDraft(first),/Her bölüm/);
 const complete=validateDatasetDraft([...first,...rows.slice(1)]);
 const result=await previewDatasetDraft(complete);
 assert.equal(result.sourceHash,createHash("sha256").update(bytes(rows)).digest("hex"));
 assert.deepEqual(result.rows,rows);
 assert.deepEqual(first,[rows[0]]);
});
test("draft rejects duplicate and conflicting groups before complete",async()=>{
 const {validateDatasetDraft}=await import("../src/datasetPreview.ts");
 for(const bad of [
  [rows[0],{...rows[0],input:" SORU  0 ",output:"new"}],
  [rows[0],{...rows[1],group:" GROUP 0 "}],
  [{...rows[0],license:""}],
  [{...rows[0],extra:"secret"}],
  [{...rows[0],input:{toJSON:()=>"ignored"}}],
  [{...rows[0],split:"other"}]
 ])assert.throws(()=>validateDatasetDraft(bad));
 assert.throws(()=>validateDatasetDraft(Array(1001).fill(rows[0])));
});
test("TSV imports exact six columns; all-or-nothing malformed rows and explicit rights",async()=>{
 const {parseDatasetTsv,validateDatasetDraft,previewDatasetDraft}=await import("../src/datasetPreview.ts");
 const keys=["input","output","source","license","group","split"];
 const tsv=keys.join("\t")+"\r\n"+rows.slice(1).map(r=>keys.map(k=>r[k]).join("\t")).join("\r\n")+"\r\n";
 assert.deepEqual(parseDatasetTsv(tsv),rows.slice(1));
 assert.deepEqual(parseDatasetTsv("\uFEFF"+tsv),rows.slice(1));
 const before=validateDatasetDraft([rows[0]]);
 assert.deepEqual((await previewDatasetDraft([...before,...parseDatasetTsv(tsv)])).rows,rows);
 for(const bad of [tsv.replace("license","rights"),tsv+"\t\t\t\t\t\n",tsv.replace("CC0",""),tsv+"bad",tsv.replace("validation","bogus")])
   assert.throws(()=>parseDatasetTsv(bad));
 assert.deepEqual(before,[rows[0]]);
});

test("single archive restores exact noncanonical original and every correction, including BOM and CRLF",async()=>{
 const {correctDataset,datasetBackupFile,restoreDatasetBackup}=await import("../src/datasetPreview.ts");
 const source=enc.encode("\ufeff"+rows.map(({output,...r})=>JSON.stringify({output,...r}).replaceAll('":','": ')).join("\r\n")+"\r\n");
 const original=await previewDataset(source);
 const a=await correctDataset(original,0,"Düzeltilmiş 1","review","source");
 const b=await correctDataset(a.preview,0,"Düzeltilmiş 2","review2","source2");
 const steps=[{...a.correction,output:"Düzeltilmiş 1"},{...b.correction,output:"Düzeltilmiş 2"}];
 for(const [current,history] of [[original,[]],[b.preview,steps]]){
   const backup=datasetBackupFile(source,original,current,history);
   const restored=await restoreDatasetBackup(enc.encode(backup));
   assert.deepEqual(restored.source,source);
   assert.deepEqual(restored.original,original);
   assert.deepEqual(restored.preview,current);
   assert.deepEqual(restored.steps,history);
   assert.equal(datasetBackupFile(restored.source,restored.original,restored.preview,restored.steps),backup);
 }
});
test("single archive rejects tampering, stale cancellation, bad base64, duplicate, noncanonical and unbounded packets",async()=>{
 const {correctDataset,datasetBackupFile,restoreDatasetBackup,DATASET_MAX_BACKUP_BYTES}=await import("../src/datasetPreview.ts");
 const source=bytes(rows),original=await previewDataset(source);
 const a=await correctDataset(original,0,"New output","reason","source");
 const backup=datasetBackupFile(source,original,a.preview,[{...a.correction,output:"New output"}]);
 const p=JSON.parse(backup),pack=o=>JSON.stringify(o,null,2)+"\n";
 const alteredReplay=Buffer.from(p.replay_base64,"base64").toString().replace("New output","Other output");
 for(const bad of [pack({...p,original_base64:Buffer.from(bytes([{...rows[0],input:"changed"},...rows.slice(1)])).toString("base64")}),
  pack({...p,replay_base64:Buffer.from(alteredReplay).toString("base64")}),pack({...p,replay_base64:null}),pack({...p,source_sha256:"0".repeat(64)}),
  pack({...p,revision_sha256:"0".repeat(64)}),pack({...p,count:4}),pack({...p,parts:{...p.parts,train:{...p.parts.train,count:2}}}),
  pack({...p,extra:"unknown"}),backup.replace('"schema":','"schema":"shadow","schema":'),pack({...p,original_base64:"////===="}),"\ufeff"+backup,JSON.stringify(p)]){
   await assert.rejects(restoreDatasetBackup(enc.encode(bad)));
 }
 await assert.rejects(restoreDatasetBackup(new Uint8Array(DATASET_MAX_BACKUP_BYTES+1)));
 let calls=0;await assert.rejects(restoreDatasetBackup(enc.encode(backup),()=>++calls<3));
});
