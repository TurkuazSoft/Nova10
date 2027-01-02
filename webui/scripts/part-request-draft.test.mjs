import test from "node:test";
import assert from "node:assert/strict";
import {inspectPartRequest,composePartsReply,INTAKE_MAX_BYTES} from "../src/partRequestDraft.ts";
test("local VIN candidates only; explicit quantities; personal and malformed lines omitted",async()=>{
 const r=await inspectPartRequest("Ad Soyad: synthetic private\nVIN: VF3ABCD1234567890\n12345678901\ninvalid ABCDEFGHIJKLMNOPQ",
 "2 adet Yağ filtresi\nTermostat x3\n9807289880 Hava filtresi\nTelefon: +90 555 123 45 67\n12345678901\nTC: 12345678901\n9999 adet tampon");
 assert.deepEqual(r.vins,[{value:"VF3ABCD1234567890",line:2}]);
 assert.deepEqual(r.rows,[{line:1,description:"Yağ filtresi",quantity:2},{line:2,description:"Termostat",quantity:3},{line:3,description:"9807289880 Hava filtresi",quantity:null}]);
 assert.deepEqual(r.excluded,[4,5,6,7]);
 assert.match(r.sourceHash,/^[a-f0-9]{64}$/);
});
test("draft is explicit selected reviewed parts only; not VIN or stock/price promise",()=>{
 const rows=[{description:"Yağ filtresi",quantity:2,oem:"9807289880",oemVerified:true,selected:true},{description:"Termostat",quantity:null,oem:"",oemVerified:false,selected:false}];
 const reply=composePartsReply(rows);
 assert.match(reply,/2 adet Yağ filtresi \(OEM: 9807289880\)/);
 assert.match(reply,/stok kontrolü yapacağız/);
 assert.doesNotMatch(reply,/Termostat|VIN|TC|fiyat/);
 assert.throws(()=>composePartsReply([{...rows[0],oemVerified:false}]));
 assert.throws(()=>composePartsReply([{...rows[0],description:"Telefon: +90 555 123 45 67"}]));
 assert.throws(()=>composePartsReply([{...rows[0],selected:false}]));
 assert.throws(()=>composePartsReply([{...rows[0],quantity:0}]));
});
test("source preview bounds and raw text not projected as vehicle owner identity",async()=>{
 await assert.rejects(inspectPartRequest("a".repeat(INTAKE_MAX_BYTES+1),""));
 await assert.rejects(inspectPartRequest("",Array(102).fill("parça").join("\n")));
 const r=await inspectPartRequest("Ad Soyad: Gizli kişi\nVF3ABCD1234567890","Pompa");
 assert.doesNotMatch(JSON.stringify(r),/Gizli kişi/);
});
