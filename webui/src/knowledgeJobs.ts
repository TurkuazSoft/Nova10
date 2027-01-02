// Dosya Yolu: REPO_ROOT/webui/src/knowledgeJobs.ts
// Amac: PDF ve OCR ortak gorevleri ile kaynak bagli gecici OCR sonucunu dogrula.
// Modul - TypeScript Data Contract
// Version: 0.1.0
// Aciklama: OCR sonucu kaydedilmis belge veya dogrulanmis OEM degildir.
// Bagimli Oldugu Katman: KnowledgeAdmin | KnowledgeOwner
const SHA=/^[a-f0-9]{64}$/;
const ID=/^[a-f0-9]{32}$/;
const PHASES=["running","cancelling","cancelled","completed","failed"] as const;
type Phase=typeof PHASES[number];
type JobBase={job_id:string;sha256:string;phase:Phase;error:string|null};
export type OcrPreview={method:"tesseract";languages:["tur","eng"];page:1;source_sha256:string;
  width:number;height:number;engine_sha256:string;text_sha256:string;text:string;
  verified:false;persisted:false;confidence:null};
export type PdfOcrPreview=Omit<OcrPreview,"page">&{input_kind:"pdf";page:number;page_count:number;
  raster:{sha256:string;renderer_sha256:string;dpi:number};original_page_sha:string;
  text_revision:number;prior_text_sha256:string};
export type KnowledgeJob=(JobBase&{operation:"ingest"|"restore";collection:string;name:string})|
  (JobBase&{operation:"ocr_preview";result?:OcrPreview})|
  (JobBase&{operation:"ocr_pdf_preview";collection:string;page:number;page_count:number;revision:number;result?:PdfOcrPreview});
export function isOcrJob(job:KnowledgeJob|null|undefined){
  return job?.operation==="ocr_preview"||job?.operation==="ocr_pdf_preview";
}

function record(value:unknown):value is Record<string,unknown>{
  return typeof value==="object"&&value!==null&&!Array.isArray(value);
}
function string(value:unknown,cap:number):value is string{
  return typeof value==="string"&&value.length<=cap;
}
function dimension(value:unknown):value is number{
  return typeof value==="number"&&Number.isInteger(value)&&value>=1&&value<=4096;
}
function sha(value:unknown):value is string{return string(value,64)&&SHA.test(value);}
function id(value:unknown):value is string{return string(value,32)&&ID.test(value);}
function invalid():never{throw new Error("Belge görevi doğrulanamadı.");}
export async function fingerprint(bytes:BufferSource){
  return Array.from(new Uint8Array(await crypto.subtle.digest("SHA-256",bytes)),b=>b.toString(16).padStart(2,"0")).join("");
}
function integer(value:unknown,min:number,max:number):value is number{
  return typeof value==="number"&&Number.isInteger(value)&&value>=min&&value<=max;
}
export async function readKnowledgeJob(value:unknown,ocrEnabled:boolean,pdfOcrEnabled=false):Promise<KnowledgeJob|null>{
  if(value===null)return null;
  if(!record(value)||!id(value.job_id)||!sha(value.sha256)||!string(value.phase,16)||
      !PHASES.includes(value.phase as Phase)||!(value.error===null||string(value.error,128)))return invalid();
  const base={job_id:value.job_id,sha256:value.sha256,phase:value.phase as Phase,error:value.error};
  if(value.operation==="ingest"||value.operation==="restore"){
    if(!id(value.collection)||!string(value.name,256))return invalid();
    // @dev-id NOVA10-PDFJOB-001
    // The actual owner worker emits an exact completion receipt for a
    // persisted document. Validate it, then project only status metadata.
    // Do not interpret a document receipt as an OCR result or retain it.
    if(base.phase==="completed"){
      const r=value.result;
      if(!record(r)||Object.keys(r).length!==7||r.sha256!==base.sha256||
        !string(r.name,256)||!r.name.trim()||!integer(r.pages,1,100)||
        !integer(r.text_pages,0,r.pages)||r.ocr_performed!==false||base.error!==null||
        r.state!==(r.text_pages===r.pages?"text_extracted":r.text_pages===0?"no_extractable_text":"partial_text"))return invalid();
      if(value.operation==="ingest"){
        // Deduplication may legitimately retain an earlier file name.
        if(typeof r.deduplicated!=="boolean"||!r.deduplicated&&r.name!==value.name)return invalid();
      }else if(!integer(r.revisions,0,1600)||r.name!==value.name)return invalid();
    }else if("result" in value)return invalid();
    return {...base,operation:value.operation,collection:value.collection,name:value.name};
  }
  if(value.operation==="ocr_pdf_preview"){
    if(!pdfOcrEnabled||!id(value.collection)||!integer(value.page_count,1,100)||
      !integer(value.page,1,value.page_count)||!integer(value.revision,0,16)||"name" in value)return invalid();
    const pdf={...base,operation:"ocr_pdf_preview" as const,collection:value.collection,
      page:value.page,page_count:value.page_count,revision:value.revision};
    if(base.phase!=="completed"){
      if("result" in value)return invalid();
      return pdf;
    }
    const r=value.result;
    if(!record(r)||Object.keys(r).length!==18||r.input_kind!=="pdf"||r.page!==pdf.page||
      r.page_count!==pdf.page_count||r.text_revision!==pdf.revision||!sha(r.original_page_sha)||
      !sha(r.prior_text_sha256)||!record(r.raster)||Object.keys(r.raster).length!==3||
      !sha(r.raster.sha256)||!sha(r.raster.renderer_sha256)||!integer(r.raster.dpi,100,200)||
      r.source_sha256!==base.sha256||!dimension(r.width)||!dimension(r.height)||r.width*r.height>2_000_000)return invalid();
    // Reuse identical OCR output validation, excluding only PDF provenance.
    const rasterProof={sha256:r.raster.sha256,renderer_sha256:r.raster.renderer_sha256,dpi:r.raster.dpi};
    const {input_kind,page_count,raster,original_page_sha,text_revision,prior_text_sha256,...common}=r;
    const png=await readKnowledgeJob({...base,sha256:rasterProof.sha256,operation:"ocr_preview",
      result:{...common,page:1,source_sha256:rasterProof.sha256}},true,false);
    if(png?.operation!=="ocr_preview"||!png.result)return invalid();
    return {...pdf,result:{...png.result,source_sha256:base.sha256,input_kind:"pdf",
      page:pdf.page,page_count:pdf.page_count,raster:rasterProof,
      original_page_sha,text_revision:pdf.revision,prior_text_sha256}};
  }
  if(value.operation!=="ocr_preview"||!ocrEnabled||"collection" in value||"name" in value)return invalid();
  if(base.phase!=="completed"){
    if("result" in value)return invalid();
    return {...base,operation:"ocr_preview"};
  }
  const r=value.result;
  if(!record(r)||Object.keys(r).length!==12||r.method!=="tesseract"||r.page!==1||
      !Array.isArray(r.languages)||r.languages.length!==2||r.languages[0]!=="tur"||r.languages[1]!=="eng"||
      r.source_sha256!==base.sha256||!sha(r.engine_sha256)||!sha(r.text_sha256)||
      !dimension(r.width)||!dimension(r.height)||r.width*r.height>4_000_000||
      !string(r.text,8192)||r.verified!==false||r.persisted!==false||r.confidence!==null||
      /[\x00-\x08\x0b\x0e-\x1f\x7f-\x9f]/.test(r.text))return invalid();
  const bytes=new TextEncoder().encode(r.text);
  if(bytes.byteLength>8192||await fingerprint(bytes)!==r.text_sha256)return invalid();
  return {...base,operation:"ocr_preview",result:{method:"tesseract",languages:["tur","eng"],page:1,
    source_sha256:base.sha256,width:r.width,height:r.height,engine_sha256:r.engine_sha256,
    text_sha256:r.text_sha256,text:r.text,verified:false,persisted:false,confidence:null}};
}
export const MAX_OCR_PNG=8*1024*1024;
// Preliminary browser-side only; native host verifies every chunk/CRC.
export function checkOcrHeader(bytes:ArrayBuffer){
  if(bytes.byteLength<33||bytes.byteLength>MAX_OCR_PNG)throw new Error("En fazla 8 MB PNG seç.");
  const b=new Uint8Array(bytes),v=new DataView(bytes);
  const w=v.getUint32(16),h=v.getUint32(20);
  if(![137,80,78,71,13,10,26,10].every((x,i)=>b[i]===x)||v.getUint32(8)!==13||
      v.getUint32(12)!==0x49484452||!dimension(w)||!dimension(h)||w*h>4_000_000||
      b[24]!==8||![0,2].includes(b[25])||b[26]!==0||b[27]!==0||b[28]!==0)
    throw new Error("8 bit RGB/gri, geçişsiz PNG gerekli (en çok 4096 kenar / 4 milyon piksel).");
}

// @dev-id NOVA10-OCRINTAKE-003
// @purpose The visible action and its handler share an idle completed gate.
// @reason Native worker exit may trail publication of its preview.
export function canOpenOcrIntake(job:KnowledgeJob|null,statusReady:boolean,busy:boolean,working:boolean):boolean{
  return statusReady&&!busy&&!working&&!!job&&(job.operation==="ocr_preview"||job.operation==="ocr_pdf_preview")&&
    job.phase==="completed"&&!!job.result?.text.trim();
}
