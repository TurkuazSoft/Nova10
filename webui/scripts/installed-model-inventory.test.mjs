import test from "node:test";
import assert from "node:assert/strict";
import {readInstalledInventory, installedIdentity} from "../src/installedModelInventory.ts";

test("installed inventory preserves real names including imported noncatalog tags", () => {
  assert.deepEqual(readInstalledInventory({ok:true,engine_ready:true,models:[
    {name:"smollm2:135m"},{name:"custom/MyModel:latest"}
  ]}),{engineReady:true,names:["smollm2:135m","custom/MyModel:latest"]});
});

test("empty installed inventory and unavailable engine are different", () => {
  assert.deepEqual(readInstalledInventory({ok:true,engine_ready:true,models:[]}),
    {engineReady:true,names:[]});
  assert.deepEqual(readInstalledInventory({ok:true,engine_ready:false,models:[]}),
    {engineReady:false,names:[]});
});

test("reject malformed, duplicate, oversized or contradictory inventory", () => {
  for (const body of [null, {ok:false,engine_ready:true,models:[]},
    {ok:true,engine_ready:false,models:[{name:"x"}]},
    {ok:true,engine_ready:true,models:[{name:"x"},{name:"X"}]},
    {ok:true,engine_ready:true,models:[{name:""}]},
    {ok:true,engine_ready:true,models:[{name:"a".repeat(257)}]},
    {ok:true,engine_ready:true,models:[{name:" x"}]},
    {ok:true,engine_ready:true,models:Array.from({length:513},(_,i)=>({name:"m"+i}))}
  ]) assert.throws(()=>readInstalledInventory(body),/INVALID_MODEL_INVENTORY/);
});

test("catalog status recognizes provider aliases without confusing registries", () => {
  assert.equal(installedIdentity("smollm2:135m"),installedIdentity("registry.ollama.ai/library/SMOLLM2:135m"));
  assert.equal(installedIdentity("example"),installedIdentity("library/example:latest"));
  assert.notEqual(installedIdentity("hf.co/example/model:latest"),installedIdentity("example/model:latest"));
  assert.equal(installedIdentity("hf.co/example"),null);
  assert.equal(installedIdentity("example-cloud:latest"),null);
});
