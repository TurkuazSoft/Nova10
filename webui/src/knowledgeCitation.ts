// Dosya Yolu: REPO_ROOT/webui/src/knowledgeCitation.ts
// Amac: Tarihsel PDF kaynak kimligi, model yanitindan ayri sunum.
// Modul - TypeScript | BURAK DEV STANDARD
// Bagimli Oldugu Katman: Workspace | Knowledge
export type KnowledgeCitation = {
  schema: "nova10.knowledge-citation.v1";
  collection: string;
  query: string;
  ref: {sha256:string; page:number; offset:number; original_page_sha:string; text_sha:string; revision:number};
  text: string;
};
const id=/^[a-f0-9]{32}$/;
const sha=/^[a-f0-9]{64}$/;
const query=/^[A-Za-z0-9][A-Za-z0-9 ./-]{1,62}[A-Za-z0-9]$/;
function obj(v:unknown): v is Record<string,unknown> {return typeof v==="object"&&v!==null&&!Array.isArray(v);}
function exact(v:Record<string,unknown>,keys:string[]) {return Object.keys(v).length===keys.length&&keys.every(k=>Object.hasOwn(v,k));}
function number(v:unknown,min:number,max:number): v is number {return typeof v==="number"&&Number.isInteger(v)&&v>=min&&v<=max;}
function hex(v:unknown): v is string {return typeof v==="string"&&v.length===64&&sha.test(v);}
export function parseKnowledgeCitation(value:unknown):KnowledgeCitation {
  if(!obj(value)||!exact(value,["schema","collection","query","ref","text"])||
    value.schema!=="nova10.knowledge-citation.v1"||typeof value.collection!=="string"||value.collection.length!==32||!id.test(value.collection)||
    typeof value.query!=="string"||value.query!==value.query.trim()||!query.test(value.query)||!/[0-9]/.test(value.query)||!obj(value.ref))
    throw new Error("KNOWLEDGE_CITATION_INVALID");
  const ref=value.ref;
  if(!exact(ref,["sha256","page","offset","original_page_sha","text_sha","revision"])||
     !hex(ref.sha256)||!hex(ref.original_page_sha)||!hex(ref.text_sha)||
     !number(ref.page,1,100)||!number(ref.offset,0,32768)||!number(ref.revision,0,16))
    throw new Error("KNOWLEDGE_CITATION_INVALID");
  const text="Kaynak (yerel OEM araması, üretici doğrulaması değildir): PDF SHA-256 "+ref.sha256+
    ", sayfa "+ref.page+", revizyon "+ref.revision+(ref.revision?" (kullanıcı düzeltmesi)":" (orijinal metin)")+
    ", orijinal sayfa SHA-256 "+ref.original_page_sha+", metin SHA-256 "+ref.text_sha+".";
  if(value.text!==text)throw new Error("KNOWLEDGE_CITATION_INVALID");
  return {schema:value.schema,collection:value.collection,query:value.query,ref:{sha256:ref.sha256,page:ref.page,offset:ref.offset,original_page_sha:ref.original_page_sha,text_sha:ref.text_sha,revision:ref.revision},text};
}
