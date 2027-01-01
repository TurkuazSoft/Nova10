// Dosya Yolu: REPO_ROOT/webui/scripts/studio-sources.test.mjs
// Amac: Studio salt okunur tarihsel kaynaklarinin ozet siniri.
import test from "node:test";
import assert from "node:assert/strict";
import { studioSources, STUDIO_SOURCE_LIMIT } from "../src/studioSources.ts";

const file=(id,sha256="a",truncated=false)=>({id,sha256,name:"Dosya "+id,truncated});
const note=(id,sha256="a")=>({id,sha256,title:"Not "+id});
const citation=(revision,text_sha)=>({collection:"c",query:"9807289880",ref:{sha256:"p",page:1,offset:0,revision,text_sha}});
test("only current supplied historical references, latest version first",()=>{
  const input=[{fileRefs:[file("old"),file("same","a")],noteRefs:[note("same")]},
    {fileRefs:[file("same","b",true)],knowledgeCitation:citation(1,"v1")},
    {fileRefs:[file("same","a")],knowledgeCitation:citation(2,"v2")}];
  const snapshot=structuredClone(input);
  const result=studioSources(input);
  assert.deepEqual(result.map(x=>x.message),[3,3,2,2,1,1]);
  assert.equal(result.filter(x=>x.title==="Dosya same").length,2);
  assert.ok(result.some(x=>x.detail.includes("Kısmi")));
  assert.equal(result.filter(x=>x.title.startsWith("PDF")).length,2);
  assert.deepEqual(input,snapshot);
  assert.deepEqual(studioSources([]),[]);
});
test("bounded distinct source metadata and no payload grant",()=>{
  const result=studioSources([{fileRefs:Array.from({length:30},(_,i)=>file(String(i)))}]);
  assert.equal(result.length,STUDIO_SOURCE_LIMIT);
  assert.ok(result.every(x=>Object.keys(x).sort().join(",")==="detail,key,message,title"));
});
