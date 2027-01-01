// Dosya Yolu: REPO_ROOT/webui/scripts/knowledge-jobs.test.mjs
// Amac: Ortak PDF/OCR gorev gorunumu, kaynak ve metin digest siniri.
// Modul - Node Test
// Version: 0.1.0
// Aciklama: Gecici OCR sonucunun PDF revizyonu gibi gosterilmesini engelle.
// Bagimli Oldugu Katman: KnowledgeAdmin | Data Contract
import test from "node:test";
import assert from "node:assert/strict";
import { readFileSync } from "node:fs";
import { createHash } from "node:crypto";
import { readKnowledgeJob, checkOcrHeader, MAX_OCR_PNG } from "../src/knowledgeJobs.ts";

const text="OEM 9807289880\nTürkçe: Ön kapı sağ çıtası\n";
const sha="a".repeat(64);
const ident="b".repeat(32);
const base={job_id:ident,sha256:sha,phase:"running",error:null};
const result={method:"tesseract",languages:["tur","eng"],page:1,source_sha256:sha,width:2000,height:850,
  engine_sha256:"c".repeat(64),text_sha256:createHash("sha256").update(text).digest("hex"),text,
  verified:false,persisted:false,confidence:null};
const completed={...base,phase:"completed",operation:"ocr_preview",result};
test("PDF intact and OCR only when specifically admitted",async()=>{
  for(const operation of ["ingest","restore"]){
    const job={...base,operation,collection:"d".repeat(32),name:"a.pdf"};
    assert.deepEqual(await readKnowledgeJob(job,false),job);
  }
  assert.deepEqual(await readKnowledgeJob(completed,true),completed);
  await assert.rejects(readKnowledgeJob(completed,false));
  assert.equal(await readKnowledgeJob(null,false),null);
});
test("reject unbound or persisted/misleading OCR and stale failed-result metadata",async()=>{
  for(const r of [{...result,source_sha256:"0".repeat(64)},{...result,text:"tamper"},
    {...result,verified:true},{...result,persisted:true},{...result,confidence:99},
    {...result,page:2},{...result,languages:["eng"]},{...result,width:4096,height:4096},
    {...result,engine_sha256:"x"},{...result,owner_id:"leak"},{...result,text:"a".repeat(8193)},
    {...result,text:"\u0000"}]){
    await assert.rejects(readKnowledgeJob({...completed,result:r},true));
  }
  for(const phase of ["running","failed","cancelled","cancelling"]){
    await assert.rejects(readKnowledgeJob({...completed,phase},true));
    const pending={...base,phase,operation:"ocr_preview"};
    assert.deepEqual(await readKnowledgeJob(pending,true),pending);
  }
  await assert.rejects(readKnowledgeJob({...completed,collection:ident},true));
  await assert.rejects(readKnowledgeJob({...base,operation:"ingest",collection:ident,name:"a.pdf",result},true));
});
test("PNG browser header preflight does not parse or inflate; native checks full payload",()=>{
  const png=readFileSync(new URL("../../tools/ocr-qa/synthetic-tr-en.png",import.meta.url));
  const bytes=png.buffer.slice(png.byteOffset,png.byteOffset+png.byteLength);
  checkOcrHeader(bytes);
  for(const [at,value] of [[0,0],[25,6],[28,1]]) {
    const bad=bytes.slice(0);new Uint8Array(bad)[at]=value;assert.throws(()=>checkOcrHeader(bad));
  }
  const oversized=bytes.slice(0);new DataView(oversized).setUint32(16,4097);
  assert.throws(()=>checkOcrHeader(oversized));
  assert.throws(()=>checkOcrHeader(new ArrayBuffer(MAX_OCR_PNG+1)));
});
