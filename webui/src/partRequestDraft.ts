// Dosya Yolu: REPO_ROOT/webui/src/partRequestDraft.ts
// Amac: Açık seçilen yerel metinden araç/parça talebi ve insan-onaylı taslak
// Modul - TypeScript | Version: 0.1.0
// No file scanning, network, model, database, customer identity or send.
export const INTAKE_MAX_BYTES=64*1024;
export const INTAKE_MAX_ROWS=100;
const enc=new TextEncoder();
export type VinCandidate={value:string;line:number};
export type IntakeRow={line:number;description:string;quantity:number|null};
export type IntakePreview={vins:VinCandidate[];rows:IntakeRow[];excluded:number[];sourceHash:string};
export type ReviewedPart={description:string;quantity:number|null;oem:string;oemVerified:boolean;selected:boolean};
const invalid=()=>{throw Error("Metin veya kayıt sınırı aşıldı.");};
function validText(value:string,max=INTAKE_MAX_BYTES){
  if(typeof value!=="string"||enc.encode(value).length>max||/[\u0000-\u0008\u000b\u000c\u000e-\u001f\u007f]/u.test(value))invalid();
}
async function digest(value:string){
  return Array.from(new Uint8Array(await crypto.subtle.digest("SHA-256",enc.encode(value))),b=>b.toString(16).padStart(2,"0")).join("");
}
const vinPattern=/(?<![A-Z0-9])[A-HJ-NPR-Z0-9]{17}(?![A-Z0-9])/g;
function personalLine(line:string){
  return /^\s*(?:t[.\s]*c[.\s]*|kimlik|ad[ıi]?\s*soyad[ıi]?|adres|telefon|tel\.?|e[- ]?posta|mail|plaka|şasi|sasi|vin|müşteri)\s*[:=]/iu.test(line)
    ||/(?<!\d)\d{11}(?!\d)/u.test(line)||/(?:\+90|\b0)[ ()-]*5\d{2}[ ()-]*\d{3}[ ()-]*\d{2}[ ()-]*\d{2}\b/u.test(line)
    ||/[\w.+-]+@[\w.-]+\.[A-Za-z]{2,}/u.test(line)
    ||/(?<![A-Z0-9])[A-HJ-NPR-Z0-9]{17}(?![A-Z0-9])/u.test(line.toUpperCase());
}
function qty(s:string):number|null{
  const n=Number(s);return Number.isInteger(n)&&n>=1&&n<=999?n:null;
}
function parseLine(raw:string,line:number):IntakeRow|null{
  const text=raw.trim().replace(/^[-•*]\s+/u,"");
  if(!text||text.length>300||personalLine(text))return null;
  // Quantity only with explicit markers. A bare number might be an OEM code.
  let description=text,quantity:null|number=null;
  const prefix=text.match(/^(\d{1,4})\s*(?:adet|pcs|x|×)\s+(.+)$/iu);
  const suffix=text.match(/^(.+?)\s+(?:x|×)\s*(\d{1,4})$/iu)??text.match(/^(.+?)\s+(\d{1,4})\s*(?:adet|pcs)$/iu);
  if(prefix){quantity=qty(prefix[1]);description=prefix[2].trim();}
  else if(suffix){quantity=qty(suffix[2]);description=suffix[1].trim();}
  if(!description||description.length>300||(prefix||suffix)&&quantity===null)return null;
  return {line,description,quantity};
}
// @dev-id NOVA10-PARTS-INTAKE-001
// @contract VIN format candidate only; never assert identity or fitment.
// Ignore likely personal rows. Review is required because masking is not complete.
export async function inspectPartRequest(licenseText:string,partsText:string):Promise<IntakePreview>{
  validText(licenseText);validText(partsText);
  const vins:VinCandidate[]=[],seen=new Set<string>();
  for(const [i,line] of licenseText.split(/\r?\n/u).entries()){
    for(const match of line.toUpperCase().matchAll(vinPattern)){
      const value=match[0];
      if(!/[A-Z]/u.test(value)||!/\d/u.test(value)||seen.has(value))continue;
      if(vins.length>=16)invalid();
      seen.add(value);vins.push({value,line:i+1});
    }
  }
  const rows:IntakeRow[]=[],excluded:number[]=[];
  const lines=partsText.split(/\r?\n/u);
  if(lines.length>INTAKE_MAX_ROWS+1)invalid();
  for(const [i,line] of lines.entries()){
    if(!line.trim())continue;
    const row=parseLine(line,i+1);
    if(row)rows.push(row);else excluded.push(i+1);
  }
  return {vins,rows,excluded,sourceHash:await digest(JSON.stringify([licenseText,partsText]))};
}
// @dev-id NOVA10-PARTS-REPLY-001
// @contract Local reviewed text only. No VIN, customer identity, prices or stock
// invented/sent; verified OEM codes are explicit user statements.
export function composePartsReply(parts:readonly ReviewedPart[]):string{
  if(!Array.isArray(parts)||parts.length>INTAKE_MAX_ROWS)invalid();
  const selected=parts.filter(p=>p.selected);
  if(!selected.length)throw Error("En az bir kontrol edilmiş parça seç.");
  const lines=selected.map(p=>{
    const d=p.description.trim();validText(d,1200);
    if(!d||d.length>300||/[\r\n]/u.test(d)||personalLine(d))throw Error("Parça açıklamasındaki olası kişisel bilgiyi kaldır.");
    const q=p.quantity;
    if(q!==null&&(!Number.isInteger(q)||q<1||q>999))invalid();
    const code=p.oem.trim();
    if(code&&(!p.oemVerified||!/^[A-Za-z0-9][A-Za-z0-9 .\/-]{0,39}$/u.test(code)))throw Error("OEM kodunu kontrol et veya boş bırak.");
    return "- "+(q!==null?q+" adet ":"")+d+(code?" (OEM: "+code+")":"");
  });
  return "Merhaba, parça talebinizi aldık. Aşağıdaki liste için uygunluk ve stok kontrolü yapacağız:\n\n"+lines.join("\n")+"\n\nKontrol tamamlandığında bilgi vereceğiz.";
}
