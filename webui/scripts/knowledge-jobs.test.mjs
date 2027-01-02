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

test("Selected PDF OCR stays distinct and page/revision/provenance bound",async()=>{
  const pdf={...base,operation:"ocr_pdf_preview",collection:ident,page:2,page_count:3,revision:0};
  const r={...result,input_kind:"pdf",page:2,page_count:3,raster:{sha256:"d".repeat(64),
    renderer_sha256:"e".repeat(64),dpi:200},original_page_sha:"f".repeat(64),
    text_revision:0,prior_text_sha256:"0".repeat(64)};
  const final={...pdf,phase:"completed",result:r};
  assert.deepEqual(await readKnowledgeJob(pdf,true,true),pdf);
  assert.deepEqual(await readKnowledgeJob(final,true,true),final);
  await assert.rejects(readKnowledgeJob(final,true,false));
  for(const change of [{page:1},{text_revision:1},{page_count:4},{input_kind:"png"},
    {prior_text_sha256:"!"},{original_page_sha:"!"},{raster:{...r.raster,dpi:201}},
    {raster:{...r.raster,renderer_sha256:"!"}},{width:3000,height:1000},{verified:true},{persisted:true}]){
    await assert.rejects(readKnowledgeJob({...final,result:{...r,...change}},true,true));
  }
  await assert.rejects(readKnowledgeJob({...final,phase:"cancelled"},true,true));
});

test("actual completed document ingest and restore receipts refresh the list without exposing result",async()=>{
  const job={...base,phase:"completed",operation:"ingest",collection:ident,name:"selected-qa.pdf"};
  const receipt={sha256:sha,name:job.name,deduplicated:false,pages:3,text_pages:1,state:"partial_text",ocr_performed:false};
  assert.deepEqual(await readKnowledgeJob({...job,result:receipt},true,true),job);
  assert.deepEqual(await readKnowledgeJob({...job,result:{...receipt,deduplicated:true,name:"prior.pdf"}},true,true),job);
  const {deduplicated,...rest}=receipt;
  const restored={...job,operation:"restore"};
  assert.deepEqual(await readKnowledgeJob({...restored,result:{...rest,revisions:2}},true,true),restored);
  for(const bad of [{sha256:"0".repeat(64)},{name:"changed.pdf"},{pages:0},{text_pages:4},{state:"text_extracted"},
    {ocr_performed:true},{deduplicated:0},{owner_id:"leak"},{verified:true}]){
    await assert.rejects(readKnowledgeJob({...job,result:{...receipt,...bad}},true,true));
  }
  await assert.rejects(readKnowledgeJob(job,true,true));
  await assert.rejects(readKnowledgeJob({...restored,result:receipt},true,true));
  await assert.rejects(readKnowledgeJob({...job,phase:"running",result:receipt},true,true));
  await assert.rejects(readKnowledgeJob({...restored,result:{...rest,revisions:1601}},true,true));
});

import {canOpenOcrIntake} from "../src/knowledgeJobs.ts";
test("OCR handoff action is disabled until the completed native worker is idle",()=>{
 const png={operation:"ocr_preview",phase:"completed",result:{text:"OEM sample"}};
 const pdf={...png,operation:"ocr_pdf_preview"};
 for(const job of [png,pdf]){
  assert.equal(canOpenOcrIntake(job,true,false,false),true);
  assert.equal(canOpenOcrIntake(job,true,false,true),false);
  assert.equal(canOpenOcrIntake(job,true,true,false),false);
  assert.equal(canOpenOcrIntake(job,false,false,false),false);
  assert.equal(canOpenOcrIntake({...job,phase:"running"},true,false,false),false);
  assert.equal(canOpenOcrIntake({...job,result:{text:" "}},true,false,false),false);
 }
 assert.equal(canOpenOcrIntake(null,true,false,false),false);
});
