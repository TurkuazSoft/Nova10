// Dosya Yolu: REPO_ROOT/webui/src/officePreviewContract.ts
// Amac: Doğrulanmış salt okunur Office önizleme cevabı
export const MAX_OFFICE_BYTES=4*1024*1024;
export type Kind="docx"|"xlsx";
export type Preview={kind:Kind;source_sha256:string;text:string;lines:number;formula_cells:number};
const SHA=/^[a-f0-9]{64}$/;

export function readOfficePreview(raw:unknown,sha:string,kind:Kind):Preview|null {
  if(typeof raw!=="object"||raw===null||Array.isArray(raw))return null;
  const r=raw as Record<string,unknown>;
  if(Object.keys(r).sort().join(",")!=="formula_cells,kind,lines,ok,preview_only,schema,source_sha256,stored,text"||
     r.ok!==true||r.schema!=="nova10.office-preview.v1"||r.preview_only!==true||r.stored!==false||
     r.kind!==kind||r.source_sha256!==sha||!SHA.test(sha)||typeof r.text!=="string"||
     new TextEncoder().encode(r.text).byteLength>32768||r.text.includes("\0")||
     typeof r.lines!=="number"||!Number.isSafeInteger(r.lines)||r.lines<0||r.lines>1000||
     typeof r.formula_cells!=="number"||!Number.isSafeInteger(r.formula_cells)||r.formula_cells<0||
     r.formula_cells>r.lines||kind==="docx"&&r.formula_cells!==0)return null;
  return {kind,source_sha256:sha,text:r.text,lines:r.lines,formula_cells:r.formula_cells};
}
