// Dosya Yolu: REPO_ROOT/webui/scripts/knowledge-citation.test.mjs
// Amac: Kaynakli yanitin metadata sunumu ve kesin alan kontrati.
// Modul - Node Test | BURAK DEV STANDARD
import test from "node:test";
import assert from "node:assert/strict";
import {parseKnowledgeCitation} from "../src/knowledgeCitation.ts";
const ref={sha256:"a".repeat(64),page:1,offset:4,original_page_sha:"b".repeat(64),text_sha:"c".repeat(64),revision:1};
const sample={schema:"nova10.knowledge-citation.v1",collection:"a".repeat(32),query:"9807289880",ref,
  text:"Kaynak (yerel OEM araması, üretici doğrulaması değildir): PDF SHA-256 "+ref.sha256+
    ", sayfa 1, revizyon 1 (kullanıcı düzeltmesi), orijinal sayfa SHA-256 "+ref.original_page_sha+", metin SHA-256 "+ref.text_sha+"."};
test("source identity is separate from answer and never an authority token",()=>assert.deepEqual(parseKnowledgeCitation(sample),sample));
test("reject stale/malformed metadata, authority fields, spoofed citation text",()=>{
  for(const value of [{...sample,epoch:"a".repeat(32)},{...sample,text:"fake"},{...sample,ref:{...ref,page:true}},
      {...sample,ref:{...ref,sha256:"fake"}},{...sample,query:"no-code"},{...sample,query:sample.query+"\n"},{...sample,ref:{...ref,sha256:ref.sha256+"\n"}},{...sample,ref:{...ref,revision:17}}])
    assert.throws(()=>parseKnowledgeCitation(value),/KNOWLEDGE_CITATION_INVALID/);
});
