// Dosya Yolu: REPO_ROOT/webui/scripts/research-status.test.mjs
// Amac: Saglayici izin listesi ve oturum kaybi regresyonu.
// Modul - Node Test | Version: 0.1.0
import test from "node:test";
import assert from "node:assert/strict";
import {closedResearchStatus,readResearchStatus,sameResearchSelection} from "../src/researchStatus.ts";
test("explicit local-only server never displays cloud credential or silently switches to it",()=>{
  const local=readResearchStatus({provider:"searxng-local",available_providers:["searxng-local"],configured:true});
  assert.deepEqual(local,{provider:"searxng-local",configured:true,available:["searxng-local"]});
  assert.deepEqual(readResearchStatus({provider:"ollama-web-search",available_providers:["searxng-local"],configured:true}),{...local,configured:false});
});
test("withdrawn/malformed explicit provider list denies even if configured is true",()=>{
  for(const available_providers of [[],null,"searxng-local",["unknown"]]){
    assert.deepEqual(readResearchStatus({provider:"searxng-local",available_providers,configured:true}),closedResearchStatus());
  }
  assert.deepEqual(readResearchStatus(null),closedResearchStatus());
});
test("legacy explicit paired Ollama status stays compatible, other omitted lists deny",()=>{
  assert.deepEqual(readResearchStatus({provider:"ollama-web-search",configured:true}),{provider:"ollama-web-search",configured:true,available:["ollama-web-search"]});
  assert.deepEqual(readResearchStatus({provider:"searxng-local",configured:true}),closedResearchStatus());
});
test("owner revocation, provider switch and withdrawal invalidate visible results",()=>{
  const original=readResearchStatus({provider:"searxng-local",available_providers:["searxng-local"],configured:true});
  assert.equal(sameResearchSelection(original,{...original}),true);
  for(const next of [closedResearchStatus(),{...original,configured:false},
    readResearchStatus({provider:"ollama-web-search",available_providers:["ollama-web-search"],configured:true})]){
    assert.equal(sameResearchSelection(original,next),false);
  }
});

test("same-provider selection revision changes invalidate old results",()=>{
  const read=(selection_revision)=>readResearchStatus({provider:"searxng-local",available_providers:["searxng-local"],configured:true,selection_revision});
  const original=read(1);
  assert.equal(original.revision,1);
  assert.equal(sameResearchSelection(original,read(1)),true);
  assert.equal(sameResearchSelection(original,read(2)),false);
  for(const bad of [null,0,-1,1.2,"1",Infinity,Number.MAX_SAFE_INTEGER+1]){
    assert.deepEqual(read(bad),closedResearchStatus());
  }
});
