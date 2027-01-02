// Dosya Yolu: REPO_ROOT/webui/src/intakeOcr.ts
// Amac: Doğrulanmış geçici OCR sonucunu aynı oturumda yerel talep alanına bağlamak.
// No credentials, persistence, model, upload, collection mutation or sending.
import type {KnowledgeJob} from "./knowledgeJobs";
export type IntakeOcrSource={
  kind:"png"|"pdf";sourceSha:string;textSha:string;engineSha:string;
  page:number;revision:number|null;rasterSha:string|null;
};
export type IntakeOcrTransfer={text:string;source:IntakeOcrSource};
// The two jobs must be independently readKnowledgeJob-validated. An old
// preview, revoked/failed status, another document/page or changed text
// cannot be transferred. No normalization changes the source text hash.
export function selectedOcrTransfer(expected:KnowledgeJob,fresh:KnowledgeJob|null):IntakeOcrTransfer{
  if(expected.operation!=="ocr_preview"&&expected.operation!=="ocr_pdf_preview")
    throw Error("OCR önizlemesi geçerli değil.");
  if(!fresh||fresh.operation!==expected.operation||fresh.phase!=="completed"||
      expected.phase!=="completed"||fresh.job_id!==expected.job_id||fresh.sha256!==expected.sha256||
      !fresh.result||!expected.result||!fresh.result.text.trim()||
      fresh.result.text!==expected.result.text||fresh.result.text_sha256!==expected.result.text_sha256||
      fresh.result.engine_sha256!==expected.result.engine_sha256||
      fresh.result.source_sha256!==expected.sha256||expected.result.source_sha256!==expected.sha256)
    throw Error("OCR önizlemesi değişti veya artık erişilebilir değil.");
  const result=fresh.result;
  if(fresh.operation==="ocr_pdf_preview"){
    if(expected.operation!=="ocr_pdf_preview"||!expected.result||
        fresh.collection!==expected.collection||fresh.page!==expected.page||
        fresh.revision!==expected.revision||fresh.page_count!==expected.page_count||
        fresh.result.original_page_sha!==expected.result.original_page_sha||
        fresh.result.prior_text_sha256!==expected.result.prior_text_sha256||
        fresh.result.raster.sha256!==expected.result.raster.sha256||
        fresh.result.raster.renderer_sha256!==expected.result.raster.renderer_sha256||
        fresh.result.raster.dpi!==expected.result.raster.dpi)
      throw Error("Seçili PDF sayfası veya revizyonu değişti.");
    return {text:result.text,source:{kind:"pdf",sourceSha:result.source_sha256,textSha:result.text_sha256,
      engineSha:result.engine_sha256,page:fresh.page,revision:fresh.revision,rasterSha:fresh.result.raster.sha256}};
  }
  return {text:result.text,source:{kind:"png",sourceSha:result.source_sha256,textSha:result.text_sha256,
    engineSha:result.engine_sha256,page:1,revision:null,rasterSha:null}};
}

// @dev-id NOVA10-OCRINTAKE-002
// @purpose Map native line/page separators to the editable textarea's LF text.
// @reason HTML textarea normalizes CRLF/CR even when its raw source is retained;
// OCR may also carry a form feed that is not an intake record.
// @contract Raw OCR result and source SHA remain unchanged; only the draft
// line separators are transformed. A subsequent edit clears provenance.
export function editableOcrText(raw:string):string{
  return raw.replace(/\r\n?|\f/gu,"\n");
}
