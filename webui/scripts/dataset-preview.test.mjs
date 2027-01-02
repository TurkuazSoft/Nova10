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
