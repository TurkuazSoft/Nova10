import test from "node:test";
import assert from "node:assert/strict";
import {selectedOcrTransfer,editableOcrText} from "../src/intakeOcr.ts";
const SHA="a".repeat(64), TEXT="b".repeat(64), ENGINE="c".repeat(64), RASTER="d".repeat(64);
const base={job_id:"1".repeat(32),sha256:SHA,phase:"completed",error:null};
const result={method:"tesseract",languages:["tur","eng"],page:1,source_sha256:SHA,width:100,height:100,engine_sha256:ENGINE,text_sha256:TEXT,text:"Türkçe OEM 9807289880\n",verified:false,persisted:false,confidence:null};
const png={...base,operation:"ocr_preview",result};
const pdf={...base,operation:"ocr_pdf_preview",collection:"2".repeat(32),page:2,page_count:3,revision:1,result:{...result,input_kind:"pdf",page:2,page_count:3,raster:{sha256:RASTER,renderer_sha256:ENGINE,dpi:150},original_page_sha:SHA,text_revision:1,prior_text_sha256:TEXT}};
test("exact fresh selected OCR only; project portable provenance without identity or credentials",()=>{
 assert.deepEqual(selectedOcrTransfer(png,structuredClone(png)),{text:result.text,source:{kind:"png",sourceSha:SHA,textSha:TEXT,engineSha:ENGINE,page:1,revision:null,rasterSha:null}});
 const value=selectedOcrTransfer(pdf,structuredClone(pdf));
 assert.deepEqual(value.source,{kind:"pdf",sourceSha:SHA,textSha:TEXT,engineSha:ENGINE,page:2,revision:1,rasterSha:RASTER});
 assert.doesNotMatch(JSON.stringify(value),/job_id|collection|verified|persisted/);
});
test("discard, changed job/text/source, changed PDF collection/page/revision/raster all fail closed",()=>{
 for(const fresh of [null,{...png,phase:"cancelled"},{...png,job_id:"3".repeat(32)},{...png,sha256:TEXT},{...png,result:{...result,text:"changed"}},{...png,result:{...result,text_sha256:SHA}},pdf])assert.throws(()=>selectedOcrTransfer(png,fresh));
 for(const fresh of [{...pdf,collection:"3".repeat(32)},{...pdf,page:3},{...pdf,revision:2},{...pdf,result:{...pdf.result,raster:{...pdf.result.raster,sha256:TEXT}}},{...pdf,result:{...pdf.result,prior_text_sha256:SHA}}])assert.throws(()=>selectedOcrTransfer(pdf,fresh));
});

test("native CRLF, CR and form-feed are explicitly converted only for the editable draft",async()=>{
 const raw="OEM 9807289880\r\nTürkçe\rparça\f2 adet Vida";
 const textSha=Array.from(new Uint8Array(await crypto.subtle.digest("SHA-256",new TextEncoder().encode(raw))),b=>b.toString(16).padStart(2,"0")).join("");
 const original={...png,result:{...result,text:raw,text_sha256:textSha}};
 const value=selectedOcrTransfer(original,structuredClone(original));
 assert.equal(value.text,raw);assert.equal(value.source.textSha,textSha);
 const draft=editableOcrText(value.text);assert.equal(draft,"OEM 9807289880\nTürkçe\nparça\n2 adet Vida");
 assert.equal(editableOcrText(draft),draft);assert.equal(value.text,raw);
 const {inspectPartRequest}=await import("../src/partRequestDraft.ts");
 const inspected=await inspectPartRequest(draft,"");assert.equal(inspected.rows.length,0);
 assert.equal((await inspectPartRequest("",draft)).rows.at(-1).quantity,2);
});
