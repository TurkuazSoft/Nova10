// Dosya Yolu: REPO_ROOT/webui/scripts/office-preview.test.mjs
// Amac: Office önizleme sözleşmesi, boyut ve kaynak bağı regresyonu
import {test} from "node:test";
import assert from "node:assert/strict";
import {readOfficePreview} from "../src/officePreviewContract.ts";
const sha="a".repeat(64);
const raw={ok:true,schema:"nova10.office-preview.v1",kind:"xlsx",source_sha256:sha,
 text:"A1: 0012345\nB1: Ön kapı",lines:2,formula_cells:0,preview_only:true,stored:false};
test("exact source and type, bounded text and no persistent authority",()=>{
 assert.equal(readOfficePreview(raw,sha,"xlsx").text,raw.text);
 for(const change of [{stored:true},{preview_only:false},{kind:"docx"},{source_sha256:"b".repeat(64)},
  {text:"ı".repeat(20000)},{lines:1001},{formula_cells:3},{owner_id:"x"},{schema:"wrong"}])
  assert.equal(readOfficePreview({...raw,...change},sha,"xlsx"),null);
 assert.equal(readOfficePreview({...raw,kind:"docx",formula_cells:1},sha,"docx"),null);
});
